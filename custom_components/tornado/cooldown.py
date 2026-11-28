"""
CoolDown: cool hard for a few minutes, then drop to a quiet fan speed.

Start: power on, cool mode, starting fan speed (one command).
End:   switch the fan to the target speed, but only if the AC is still on,
       cooling and at the starting speed; if the user changed any of that in
       the meantime (HA, remote or app), CoolDown just ends and leaves it.

Settings and the running CoolDown are stored right away in a ``Store``
(``.storage/tornado.<entry_id>.cooldown``), so a restart resumes it, and the
end step is confirmed by the AC and retried like the off timer.

A running CoolDown ends without touching the AC when power, mode or fan is
changed from Home Assistant, or when the AC reports it was turned off. An
explicit stop (switch off / service) switches to the target speed right away.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .climate import FAN_MODE_MAP_REVERSE
from .commands import async_retry, async_send_confirmed
from .const import COOLDOWN_DURATION_MAP, DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
ORIGIN_COOLDOWN = "cooldown"
AC_MODE_COOL = 0
# A power-off push this soon after the start is a stale report, not the user.
START_GRACE = timedelta(seconds=15)
# Commands touching these mean the user took over.
_USER_CONTROLLED = ("pwr", "ac_mode", "ac_mark")


@dataclass(frozen=True, slots=True)
class CoolDownSettings:
    """CoolDown configuration of one AC (select option keys)."""

    duration: str = "10min"
    start_fan: str = "high"
    target_fan: str = "low"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CoolDownSettings:
        """Build settings, falling back to defaults for unknown values."""
        defaults = cls()
        duration = raw.get("duration")
        start_fan = raw.get("start_fan")
        target_fan = raw.get("target_fan")
        return cls(
            duration if duration in COOLDOWN_DURATION_MAP else defaults.duration,
            start_fan if start_fan in FAN_MODE_MAP_REVERSE else defaults.start_fan,
            target_fan if target_fan in FAN_MODE_MAP_REVERSE else defaults.target_fan,
        )


@dataclass(frozen=True, slots=True)
class CoolDownRun:
    """A running CoolDown; settings are fixed when it starts."""

    started: datetime
    end: datetime
    settings: CoolDownSettings


def cooldown_signal(entry_id: str, endpoint_id: str) -> str:
    """Dispatcher signal sent when a device's CoolDown state or settings change."""
    return f"{DOMAIN}_cooldown_{entry_id}_{endpoint_id}"


class CoolDownManager:
    """Own, persist, schedule and execute CoolDown for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: AuxCloudCoordinator,
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self._entry = entry
        self._coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.cooldown"
        )
        self._settings: dict[str, CoolDownSettings] = {}
        self._runs: dict[str, CoolDownRun] = {}
        self._unsub_time: dict[str, CALLBACK_TYPE] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._generation: dict[str, int] = {}
        self._unsubs: list[CALLBACK_TYPE] = []

    # ------------------------------------------------------------------ lifecycle

    async def async_load(self) -> None:
        """Load stored settings and runs (call before entities are created)."""
        data = await self._store.async_load() or {}
        for endpoint_id, raw in (data.get("settings") or {}).items():
            self._settings[endpoint_id] = CoolDownSettings.from_dict(raw)
        for endpoint_id, raw in (data.get("runs") or {}).items():
            started = dt_util.parse_datetime(str(raw.get("started", "")))
            end = dt_util.parse_datetime(str(raw.get("end", "")))
            if started is None or end is None:
                _LOGGER.warning("Ignoring invalid stored CoolDown for %s", endpoint_id)
                continue
            self._runs[endpoint_id] = CoolDownRun(
                dt_util.as_utc(started),
                dt_util.as_utc(end),
                CoolDownSettings.from_dict(raw.get("settings") or {}),
            )

    @callback
    def async_start(self) -> None:
        """Schedule loaded runs and follow commands and pushes."""
        self._unsubs = [
            self._coordinator.async_add_command_listener(self._handle_command),
            self._coordinator.async_add_push_listener(self._handle_push),
        ]
        for endpoint_id in list(self._runs):
            self._schedule(endpoint_id)

    async def async_unload(self) -> None:
        """Stop schedules and in-flight steps; stored state is kept."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        for unsub in self._unsub_time.values():
            unsub()
        self._unsub_time.clear()
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ------------------------------------------------------------------ public API

    def signal(self, endpoint_id: str) -> str:
        """Return the dispatcher signal for a device."""
        return cooldown_signal(self._entry.entry_id, endpoint_id)

    def manages(self, endpoint_id: str) -> bool:
        """Return whether the device belongs to this config entry."""
        return self._coordinator.get_device(endpoint_id) is not None

    def get_settings(self, endpoint_id: str) -> CoolDownSettings:
        """Return a device's CoolDown settings."""
        return self._settings.get(endpoint_id, CoolDownSettings())

    def get_run(self, endpoint_id: str) -> CoolDownRun | None:
        """Return the running CoolDown of a device, if any."""
        return self._runs.get(endpoint_id)

    async def async_update_settings(self, endpoint_id: str, **changes: str) -> None:
        """Change settings; a running CoolDown keeps the ones it started with."""
        current = self.get_settings(endpoint_id)
        updated = CoolDownSettings.from_dict({**asdict(current), **changes})
        if updated == current:
            return
        self._settings[endpoint_id] = updated
        await self._async_save()
        self._notify(endpoint_id)

    async def async_begin(
        self, endpoint_id: str, overrides: dict[str, str] | None = None
    ) -> CoolDownRun:
        """Start (or restart) CoolDown: power on, cool, starting fan speed."""
        settings = CoolDownSettings.from_dict(
            {**asdict(self.get_settings(endpoint_id)), **(overrides or {})}
        )
        self._stop(endpoint_id)
        self._runs.pop(endpoint_id, None)
        await self._coordinator.async_set_device_params(
            endpoint_id,
            {
                "pwr": 1,
                "ac_mode": AC_MODE_COOL,
                "ac_mark": FAN_MODE_MAP_REVERSE[settings.start_fan],
            },
            origin=ORIGIN_COOLDOWN,
        )
        now = dt_util.utcnow().replace(microsecond=0)
        run = CoolDownRun(
            now,
            now + timedelta(minutes=COOLDOWN_DURATION_MAP[settings.duration]),
            settings,
        )
        self._runs[endpoint_id] = run
        await self._async_save()
        self._schedule(endpoint_id)
        self._notify(endpoint_id)
        _LOGGER.info(
            "CoolDown for %s: %s for %s, then %s",
            endpoint_id,
            settings.start_fan,
            settings.duration,
            settings.target_fan,
        )
        return run

    async def async_stop(self, endpoint_id: str) -> None:
        """Stop early on request: switch to the target speed right away."""
        run = self._runs.get(endpoint_id)
        if run is None:
            return
        await self._async_clear(endpoint_id)
        device = self._coordinator.get_device(endpoint_id) or {}
        params = device.get("params") or {}
        if params.get("pwr") == 1 and params.get("ac_mode") == AC_MODE_COOL:
            await self._coordinator.async_set_device_params(
                endpoint_id,
                {"ac_mark": FAN_MODE_MAP_REVERSE[run.settings.target_fan]},
                origin=ORIGIN_COOLDOWN,
            )
        _LOGGER.info("CoolDown for %s stopped", endpoint_id)

    # ------------------------------------------------------------------ internals

    @callback
    def _handle_command(
        self, endpoint_id: str, params: dict[str, Any], origin: str | None
    ) -> None:
        """End CoolDown when the user takes over from Home Assistant."""
        if origin == ORIGIN_COOLDOWN or endpoint_id not in self._runs:
            return
        if any(key in params for key in _USER_CONTROLLED):
            _LOGGER.info("%s changed from Home Assistant; CoolDown ends", endpoint_id)
            self._cancel_soon(endpoint_id)

    @callback
    def _handle_push(self, endpoint_id: str, params: dict[str, Any]) -> None:
        """End CoolDown when the AC reports it was turned off."""
        run = self._runs.get(endpoint_id)
        if run is None or params.get("pwr") != 0:
            return
        if dt_util.utcnow() - run.started < START_GRACE:
            return
        _LOGGER.info("%s turned off; CoolDown ends", endpoint_id)
        self._cancel_soon(endpoint_id)

    @callback
    def _cancel_soon(self, endpoint_id: str) -> None:
        self._stop(endpoint_id)
        self._entry.async_create_task(
            self.hass, self._async_clear(endpoint_id), f"{DOMAIN}_cooldown_cancel"
        )

    @callback
    def _stop(self, endpoint_id: str) -> None:
        """Invalidate the schedule and any in-flight end step."""
        self._generation[endpoint_id] = self._generation.get(endpoint_id, 0) + 1
        if unsub := self._unsub_time.pop(endpoint_id, None):
            unsub()
        task = self._tasks.pop(endpoint_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    async def _async_clear(self, endpoint_id: str) -> None:
        self._stop(endpoint_id)
        if self._runs.pop(endpoint_id, None) is not None:
            await self._async_save()
            self._notify(endpoint_id)

    @callback
    def _schedule(self, endpoint_id: str) -> None:
        run = self._runs[endpoint_id]
        generation = self._generation.setdefault(endpoint_id, 0)

        @callback
        def _fire(_now: datetime) -> None:
            self._unsub_time.pop(endpoint_id, None)
            self._start_end_step(endpoint_id, generation)

        if run.end <= dt_util.utcnow():
            self._start_end_step(endpoint_id, generation)
        else:
            self._unsub_time[endpoint_id] = async_track_point_in_utc_time(
                self.hass, _fire, run.end
            )

    @callback
    def _start_end_step(self, endpoint_id: str, generation: int) -> None:
        self._tasks[endpoint_id] = self._entry.async_create_background_task(
            self.hass,
            self._async_end_step(endpoint_id, generation),
            f"{DOMAIN}_cooldown_end_{endpoint_id}",
        )

    def _is_current(self, endpoint_id: str, generation: int) -> bool:
        return self._generation.get(endpoint_id) == generation

    async def _async_end_step(self, endpoint_id: str, generation: int) -> None:
        """Switch to the target speed unless the user changed the AC."""
        run = self._runs.get(endpoint_id)
        if run is None or not self._is_current(endpoint_id, generation):
            return
        start_value = FAN_MODE_MAP_REVERSE[run.settings.start_fan]
        target = {"ac_mark": FAN_MODE_MAP_REVERSE[run.settings.target_fan]}

        async def _attempt() -> bool:
            actual = await self._coordinator.async_query_device_params(endpoint_id)
            if (
                actual.get("pwr") != 1
                or actual.get("ac_mode") != AC_MODE_COOL
                or actual.get("ac_mark") != start_value
            ):
                _LOGGER.info(
                    "%s was changed during CoolDown; leaving it as is", endpoint_id
                )
                return True
            return await async_send_confirmed(
                self._coordinator, endpoint_id, target, origin=ORIGIN_COOLDOWN
            )

        result = await async_retry(
            _attempt,
            is_current=lambda: self._is_current(endpoint_id, generation),
            on_failed_attempt=self._coordinator.async_request_refresh,
            description=f"CoolDown end for {endpoint_id}",
        )
        if result is None:
            return
        if result:
            _LOGGER.info("CoolDown for %s finished", endpoint_id)
        else:
            _LOGGER.error("CoolDown could not switch %s to the target fan", endpoint_id)
            self._report_failure(endpoint_id, run.settings.target_fan)
        if self._is_current(endpoint_id, generation):
            self._tasks.pop(endpoint_id, None)
            await self._async_clear(endpoint_id)

    @callback
    def _report_failure(self, endpoint_id: str, target_fan: str) -> None:
        device = self._coordinator.get_device(endpoint_id) or {}
        name = device.get("friendlyName") or endpoint_id
        persistent_notification.async_create(
            self.hass,
            (
                f"CoolDown could not switch **{name}** to fan speed {target_fan}: "
                "the AUX cloud did not confirm the command after several attempts."
            ),
            title="Tornado CoolDown failed",
            notification_id=f"{DOMAIN}_cooldown_failed_{endpoint_id}",
        )

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "settings": {
                    endpoint_id: asdict(settings)
                    for endpoint_id, settings in self._settings.items()
                },
                "runs": {
                    endpoint_id: {
                        "started": run.started.isoformat(),
                        "end": run.end.isoformat(),
                        "settings": asdict(run.settings),
                    }
                    for endpoint_id, run in self._runs.items()
                },
            }
        )

    @callback
    def _notify(self, endpoint_id: str) -> None:
        async_dispatcher_send(self.hass, self.signal(endpoint_id))
