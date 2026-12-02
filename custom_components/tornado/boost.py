"""
CoolDown and WarmUp: run hard for a few minutes, then drop to a quiet fan.

Both are profiles of the same mechanism and differ only in the AC mode
(CoolDown: cool, WarmUp: heat).

Start: power on, the profile's mode, starting fan speed (one command).
End:   switch the fan to the target speed, but only if the AC is still on,
       in that mode and at the starting speed; if the user changed any of that
       in the meantime (HA, remote or app), it just ends and leaves the AC.

Settings and the running boost are stored right away in a ``Store``
(``.storage/tornado.<entry_id>.<profile>``), so a restart resumes it, and the
end step is confirmed by the AC and retried like the off timer.

A running boost ends without touching the AC when power, mode or fan is
changed from Home Assistant (including by the other profile or the off
timer), or when the AC reports it was turned off. An explicit stop (switch
off / service) switches to the target speed right away.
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
from .const import BOOST_DURATION_MAP, DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# A power-off push this soon after the start is a stale report, not the user.
START_GRACE = timedelta(seconds=15)
# Commands touching these mean the user took over.
_USER_CONTROLLED = ("pwr", "ac_mode", "ac_mark")


@dataclass(frozen=True, slots=True)
class BoostProfile:
    """What distinguishes CoolDown from WarmUp."""

    key: str  # storage key, entity/unique_id suffix, command origin
    label: str  # for logs and notifications
    ac_mode: int  # AUX ac_mode while it runs
    icon: str


COOLDOWN = BoostProfile("cooldown", "CoolDown", 0, "mdi:snowflake-thermometer")
WARMUP = BoostProfile("warmup", "WarmUp", 1, "mdi:sun-thermometer")
PROFILES = (COOLDOWN, WARMUP)


@dataclass(frozen=True, slots=True)
class BoostSettings:
    """Boost configuration of one AC (select option keys)."""

    duration: str = "15min"
    start_fan: str = "high"
    target_fan: str = "low"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BoostSettings:
        """Build settings, falling back to defaults for unknown values."""
        defaults = cls()
        duration = raw.get("duration")
        start_fan = raw.get("start_fan")
        target_fan = raw.get("target_fan")
        return cls(
            duration if duration in BOOST_DURATION_MAP else defaults.duration,
            start_fan if start_fan in FAN_MODE_MAP_REVERSE else defaults.start_fan,
            target_fan if target_fan in FAN_MODE_MAP_REVERSE else defaults.target_fan,
        )


@dataclass(frozen=True, slots=True)
class BoostRun:
    """A running boost; settings are fixed when it starts."""

    started: datetime
    end: datetime
    settings: BoostSettings


def boost_signal(profile: BoostProfile, entry_id: str, endpoint_id: str) -> str:
    """Dispatcher signal sent when a device's boost state or settings change."""
    return f"{DOMAIN}_{profile.key}_{entry_id}_{endpoint_id}"


class BoostManager:
    """Own, persist, schedule and execute one boost profile for a config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: AuxCloudCoordinator,
        profile: BoostProfile,
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.profile = profile
        self._entry = entry
        self._coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.{profile.key}"
        )
        self._settings: dict[str, BoostSettings] = {}
        self._runs: dict[str, BoostRun] = {}
        self._unsub_time: dict[str, CALLBACK_TYPE] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._generation: dict[str, int] = {}
        self._unsubs: list[CALLBACK_TYPE] = []

    # ------------------------------------------------------------------ lifecycle

    async def async_load(self) -> None:
        """Load stored settings and runs (call before entities are created)."""
        profile = self.profile
        data = await self._store.async_load() or {}
        for endpoint_id, raw in (data.get("settings") or {}).items():
            self._settings[endpoint_id] = BoostSettings.from_dict(raw)
        for endpoint_id, raw in (data.get("runs") or {}).items():
            started = dt_util.parse_datetime(str(raw.get("started", "")))
            end = dt_util.parse_datetime(str(raw.get("end", "")))
            if started is None or end is None:
                _LOGGER.warning(
                    "Ignoring invalid stored %s for %s", profile.label, endpoint_id
                )
                continue
            self._runs[endpoint_id] = BoostRun(
                dt_util.as_utc(started),
                dt_util.as_utc(end),
                BoostSettings.from_dict(raw.get("settings") or {}),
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
        return boost_signal(self.profile, self._entry.entry_id, endpoint_id)

    def manages(self, endpoint_id: str) -> bool:
        """Return whether the device belongs to this config entry."""
        return self._coordinator.get_device(endpoint_id) is not None

    def get_settings(self, endpoint_id: str) -> BoostSettings:
        """Return a device's settings for this profile."""
        return self._settings.get(endpoint_id, BoostSettings())

    def get_run(self, endpoint_id: str) -> BoostRun | None:
        """Return the running boost of a device, if any."""
        return self._runs.get(endpoint_id)

    async def async_update_settings(self, endpoint_id: str, **changes: str) -> None:
        """Change settings; a running boost keeps the ones it started with."""
        current = self.get_settings(endpoint_id)
        updated = BoostSettings.from_dict({**asdict(current), **changes})
        if updated == current:
            return
        self._settings[endpoint_id] = updated
        await self._async_save()
        self._notify(endpoint_id)

    async def async_begin(
        self, endpoint_id: str, overrides: dict[str, str] | None = None
    ) -> BoostRun:
        """Start (or restart): power on, the profile's mode, starting fan speed."""
        settings = BoostSettings.from_dict(
            {**asdict(self.get_settings(endpoint_id)), **(overrides or {})}
        )
        self._stop(endpoint_id)
        self._runs.pop(endpoint_id, None)
        await self._coordinator.async_set_device_params(
            endpoint_id,
            {
                "pwr": 1,
                "ac_mode": self.profile.ac_mode,
                "ac_mark": FAN_MODE_MAP_REVERSE[settings.start_fan],
            },
            origin=self.profile.key,
        )
        now = dt_util.utcnow().replace(microsecond=0)
        run = BoostRun(
            now,
            now + timedelta(minutes=BOOST_DURATION_MAP[settings.duration]),
            settings,
        )
        self._runs[endpoint_id] = run
        await self._async_save()
        self._schedule(endpoint_id)
        self._notify(endpoint_id)
        _LOGGER.info(
            "%s for %s: %s for %s, then %s",
            self.profile.label,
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
        if params.get("pwr") == 1 and params.get("ac_mode") == self.profile.ac_mode:
            await self._coordinator.async_set_device_params(
                endpoint_id,
                {"ac_mark": FAN_MODE_MAP_REVERSE[run.settings.target_fan]},
                origin=self.profile.key,
            )
        _LOGGER.info("%s for %s stopped", self.profile.label, endpoint_id)

    # ------------------------------------------------------------------ internals

    @callback
    def _handle_command(
        self,
        endpoint_id: str,
        _params: dict[str, Any],
        origin: str | None,
        changed: dict[str, Any],
    ) -> None:
        """
        End when power, mode or fan is changed from HA by anything else.

        Commands that repeat the current values (e.g. "heat" while already
        heating, from an automation or a voice assistant) do not end it.
        """
        if origin == self.profile.key or endpoint_id not in self._runs:
            return
        if any(key in changed for key in _USER_CONTROLLED):
            _LOGGER.info(
                "%s changed from Home Assistant; %s ends",
                endpoint_id,
                self.profile.label,
            )
            self._cancel_soon(endpoint_id)

    @callback
    def _handle_push(self, endpoint_id: str, params: dict[str, Any]) -> None:
        """End when the AC reports it was turned off."""
        run = self._runs.get(endpoint_id)
        if run is None or params.get("pwr") != 0:
            return
        if dt_util.utcnow() - run.started < START_GRACE:
            return
        _LOGGER.info("%s turned off; %s ends", endpoint_id, self.profile.label)
        self._cancel_soon(endpoint_id)

    @callback
    def _cancel_soon(self, endpoint_id: str) -> None:
        self._stop(endpoint_id)
        self._entry.async_create_task(
            self.hass,
            self._async_clear(endpoint_id),
            f"{DOMAIN}_{self.profile.key}_cancel",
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
            f"{DOMAIN}_{self.profile.key}_end_{endpoint_id}",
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
                or actual.get("ac_mode") != self.profile.ac_mode
                or actual.get("ac_mark") != start_value
            ):
                _LOGGER.info(
                    "%s was changed during %s; leaving it as is",
                    endpoint_id,
                    self.profile.label,
                )
                return True
            return await async_send_confirmed(
                self._coordinator, endpoint_id, target, origin=self.profile.key
            )

        result = await async_retry(
            _attempt,
            is_current=lambda: self._is_current(endpoint_id, generation),
            on_failed_attempt=self._coordinator.async_request_refresh,
            description=f"{self.profile.label} end for {endpoint_id}",
        )
        if result is None:
            return
        if result:
            _LOGGER.info("%s for %s finished", self.profile.label, endpoint_id)
        else:
            _LOGGER.error(
                "%s could not switch %s to the target fan",
                self.profile.label,
                endpoint_id,
            )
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
                f"{self.profile.label} could not switch **{name}** to fan speed "
                f"{target_fan}: "
                "the AUX cloud did not confirm the command after several attempts."
            ),
            title=f"Tornado {self.profile.label} failed",
            notification_id=f"{DOMAIN}_{self.profile.key}_failed_{endpoint_id}",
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
