"""
Off and on timers: switch an AC off or on at a stored time, surviving restarts.

Both are profiles of the same mechanism. The end time of every active timer is
persisted immediately in a ``Store`` (``.storage/tornado.<entry_id>.off_timers``
and ``.on_timers``) and Home Assistant schedules the command for that exact
moment. Firing is strict: the timer only counts as done once the AC itself
reports the new power state (a live relay push, or an HTTP read while the relay
is down). Otherwise it retries, and finally notifies the user.

Off timer: cancelled when the user picks "off", or when the AC is turned off
through Home Assistant. Turning the AC off with the remote or the vendor app
does not cancel it; the timer then finds the AC already off and just clears.

On timer: only powers the AC on, so it resumes its last mode and temperature.
Turning the AC on earlier, by any means, does not cancel it; if the AC is on at
the end time the timer just clears. If Home Assistant was down at the end time
the AC is only turned on when that was less than ``ON_TIMER_MAX_DELAY`` ago.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .commands import async_retry, async_send_confirmed
from .const import DOMAIN, OFF_TIMER_DURATION_MAP

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Home Assistant was down at the end time: turn the AC on only if this recent.
ON_TIMER_MAX_DELAY = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class PowerTimerProfile:
    """What distinguishes the off timer from the on timer."""

    key: str  # command origin, signal and notification id
    power: int  # pwr value the timer sets
    max_delay: timedelta | None  # give up if overdue by more at startup

    @property
    def store_key(self) -> str:
        """Return the storage key, also used in the entry data."""
        return f"{self.key}s"

    @property
    def label(self) -> str:
        """Return the name for logs and notifications."""
        return self.key.replace("_", " ").capitalize()

    @property
    def action(self) -> str:
        """Return what the timer does to the AC."""
        return "turn on" if self.power else "turn off"


OFF_TIMER = PowerTimerProfile("off_timer", power=0, max_delay=None)
ON_TIMER = PowerTimerProfile("on_timer", power=1, max_delay=ON_TIMER_MAX_DELAY)
TIMER_PROFILES = (OFF_TIMER, ON_TIMER)


@dataclass(frozen=True, slots=True)
class PowerTimer:
    """One active timer."""

    end: datetime
    duration: str


class PowerTimerManager:
    """Own, persist, schedule and execute one kind of timer for a config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: AuxCloudCoordinator,
        profile: PowerTimerProfile,
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.profile = profile
        self._entry = entry
        self._coordinator = coordinator
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.{profile.store_key}"
        )
        self._timers: dict[str, PowerTimer] = {}
        self._unsub_time: dict[str, CALLBACK_TYPE] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        # Bumped on every set/cancel so in-flight firings notice they are stale.
        self._generation: dict[str, int] = {}
        self._unsub_commands: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------------ lifecycle

    async def async_load(self) -> None:
        """Load persisted timers (call before entities are created)."""
        data = await self._store.async_load() or {}
        for endpoint_id, raw in (data.get("timers") or {}).items():
            end = dt_util.parse_datetime(str(raw.get("end", "")))
            duration = raw.get("duration")
            if end is None or duration not in OFF_TIMER_DURATION_MAP:
                _LOGGER.warning(
                    "Ignoring invalid stored %s for %s", self.profile.key, endpoint_id
                )
                continue
            self._timers[endpoint_id] = PowerTimer(dt_util.as_utc(end), duration)

    @callback
    def async_start(self) -> None:
        """Schedule loaded timers and follow user power-off commands."""
        self._unsub_commands = self._coordinator.async_add_command_listener(
            self._handle_command
        )
        for endpoint_id, timer in list(self._timers.items()):
            if self.is_too_late(timer):
                del self._timers[endpoint_id]
                self._entry.async_create_task(
                    self.hass, self._async_save(), f"{DOMAIN}_{self.profile.key}_save"
                )
                self._notify(endpoint_id)
                self._report_missed(endpoint_id, timer.end)
            else:
                self._schedule(endpoint_id)

    async def async_unload(self) -> None:
        """Stop schedules and in-flight firings; stored timers are kept."""
        if self._unsub_commands is not None:
            self._unsub_commands()
            self._unsub_commands = None
        for unsub in self._unsub_time.values():
            unsub()
        self._unsub_time.clear()
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # ------------------------------------------------------------------ public API

    def is_too_late(self, timer: PowerTimer) -> bool:
        """Return whether an overdue timer should no longer be carried out."""
        max_delay = self.profile.max_delay
        return max_delay is not None and dt_util.utcnow() - timer.end > max_delay

    async def async_drop_superseded(self, other: PowerTimerManager) -> None:
        """
        Drop overdue timers that an overdue timer of the other kind overrides.

        If both ended while Home Assistant was down, only the later one counts.
        Call after loading both and before starting them.
        """
        now = dt_util.utcnow()
        dropped = [
            endpoint_id
            for endpoint_id, timer in self._timers.items()
            if (later := other.get(endpoint_id))
            and timer.end < later.end <= now
            and not other.is_too_late(later)
        ]
        for endpoint_id in dropped:
            del self._timers[endpoint_id]
        if dropped:
            await self._async_save()

    def get(self, endpoint_id: str) -> PowerTimer | None:
        """Return the active timer of a device, if any."""
        return self._timers.get(endpoint_id)

    def signal(self, endpoint_id: str) -> str:
        """Return the dispatcher signal for a device's timer changes."""
        return f"{DOMAIN}_{self.profile.key}_{self._entry.entry_id}_{endpoint_id}"

    def manages(self, endpoint_id: str) -> bool:
        """Return whether the device belongs to this config entry."""
        return self._coordinator.get_device(endpoint_id) is not None

    async def async_set(self, endpoint_id: str, duration: str) -> PowerTimer:
        """Start (or replace) a timer; the AC is not touched until it ends."""
        minutes = OFF_TIMER_DURATION_MAP[duration]
        # Whole seconds: the end time is shown and stored without microseconds.
        now = dt_util.utcnow().replace(microsecond=0)
        timer = PowerTimer(now + timedelta(minutes=minutes), duration)
        self._stop(endpoint_id)
        self._timers[endpoint_id] = timer
        await self._async_save()
        self._schedule(endpoint_id)
        self._notify(endpoint_id)
        _LOGGER.info(
            "%s for %s set to %s (at %s)",
            self.profile.label,
            endpoint_id,
            duration,
            timer.end.isoformat(),
        )
        return timer

    async def async_cancel(self, endpoint_id: str) -> None:
        """Cancel a device's timer, including any retries in progress."""
        self._stop(endpoint_id)
        if self._timers.pop(endpoint_id, None) is None:
            return
        await self._async_save()
        self._notify(endpoint_id)
        _LOGGER.info("%s for %s cancelled", self.profile.label, endpoint_id)

    # ------------------------------------------------------------------ internals

    @callback
    def _handle_command(
        self,
        endpoint_id: str,
        params: dict[str, Any],
        origin: str | None,
        _changed: dict[str, Any],
    ) -> None:
        """Cancel the timer when the AC is turned off through Home Assistant."""
        if origin == self.profile.key or params.get("pwr") != 0:
            return
        timer = self._timers.get(endpoint_id)
        if timer is None:
            return
        # An on timer still waiting is not affected; one that is already
        # retrying must not turn the AC back on after the user turned it off.
        if self.profile.power and timer.end > dt_util.utcnow():
            return
        _LOGGER.info("%s turned off from Home Assistant", endpoint_id)
        self._entry.async_create_task(
            self.hass,
            self.async_cancel(endpoint_id),
            f"{DOMAIN}_{self.profile.key}_cancel",
        )

    @callback
    def _stop(self, endpoint_id: str) -> None:
        """Invalidate schedules and in-flight firings for a device."""
        self._generation[endpoint_id] = self._generation.get(endpoint_id, 0) + 1
        if unsub := self._unsub_time.pop(endpoint_id, None):
            unsub()
        task = self._tasks.pop(endpoint_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    @callback
    def _schedule(self, endpoint_id: str) -> None:
        timer = self._timers[endpoint_id]
        generation = self._generation.setdefault(endpoint_id, 0)

        @callback
        def _fire(_now: datetime) -> None:
            self._unsub_time.pop(endpoint_id, None)
            self._start_firing(endpoint_id, generation)

        if timer.end <= dt_util.utcnow():
            # Expired while Home Assistant was down.
            self._start_firing(endpoint_id, generation)
        else:
            self._unsub_time[endpoint_id] = async_track_point_in_utc_time(
                self.hass, _fire, timer.end
            )

    @callback
    def _start_firing(self, endpoint_id: str, generation: int) -> None:
        self._tasks[endpoint_id] = self._entry.async_create_background_task(
            self.hass,
            self._async_fire(endpoint_id, generation),
            f"{DOMAIN}_{self.profile.key}_fire_{endpoint_id}",
        )

    def _is_current(self, endpoint_id: str, generation: int) -> bool:
        return self._generation.get(endpoint_id) == generation

    async def _async_fire(self, endpoint_id: str, generation: int) -> None:
        """Switch the AC, confirm it, retry on failure."""
        profile = self.profile
        _LOGGER.info("%s for %s expired", profile.label, endpoint_id)

        async def _attempt() -> bool:
            # The real state, not the optimistic cache.
            actual = await self._coordinator.async_query_device_params(endpoint_id)
            if actual.get("pwr") == profile.power:
                return True
            return await async_send_confirmed(
                self._coordinator,
                endpoint_id,
                {"pwr": profile.power},
                origin=profile.key,
            )

        result = await async_retry(
            _attempt,
            is_current=lambda: self._is_current(endpoint_id, generation),
            # Drop any optimistic power state shown in the UI.
            on_failed_attempt=self._coordinator.async_request_refresh,
            description=f"{profile.label} for {endpoint_id}",
        )
        if result is None:
            return
        if result:
            _LOGGER.info("%s for %s done", profile.label, endpoint_id)
        else:
            _LOGGER.error(
                "%s could not %s %s", profile.label, profile.action, endpoint_id
            )
            self._report_failure(endpoint_id)
        await self._async_finish(endpoint_id, generation)

    async def _async_finish(self, endpoint_id: str, generation: int) -> None:
        if not self._is_current(endpoint_id, generation):
            return
        self._tasks.pop(endpoint_id, None)
        self._unsub_time.pop(endpoint_id, None)
        if self._timers.pop(endpoint_id, None) is not None:
            await self._async_save()
            self._notify(endpoint_id)

    def _device_name(self, endpoint_id: str) -> str:
        device = self._coordinator.get_device(endpoint_id) or {}
        return device.get("friendlyName") or endpoint_id

    @callback
    def _report_failure(self, endpoint_id: str) -> None:
        profile = self.profile
        consequence = (
            "The air conditioner may still be off."
            if profile.power
            else "The air conditioner may still be running."
        )
        persistent_notification.async_create(
            self.hass,
            (
                f"The {profile.label.lower()} could not {profile.action} "
                f"**{self._device_name(endpoint_id)}**: the AUX cloud did not "
                f"confirm the command after several attempts. {consequence}"
            ),
            title=f"Tornado {profile.label.lower()} failed",
            notification_id=f"{DOMAIN}_{profile.key}_failed_{endpoint_id}",
        )

    @callback
    def _report_missed(self, endpoint_id: str, end: datetime) -> None:
        profile = self.profile
        due = dt_util.as_local(end).strftime("%Y-%m-%d %H:%M")
        _LOGGER.warning("%s for %s missed (due %s)", profile.label, endpoint_id, due)
        persistent_notification.async_create(
            self.hass,
            (
                f"Home Assistant was not running at {due}, when the "
                f"{profile.label.lower()} was due to {profile.action} "
                f"**{self._device_name(endpoint_id)}**. It is too late now, so the "
                "air conditioner was left as it is."
            ),
            title=f"Tornado {profile.label.lower()} missed",
            notification_id=f"{DOMAIN}_{profile.key}_missed_{endpoint_id}",
        )

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "timers": {
                    endpoint_id: {
                        "end": timer.end.isoformat(),
                        "duration": timer.duration,
                    }
                    for endpoint_id, timer in self._timers.items()
                }
            }
        )

    @callback
    def _notify(self, endpoint_id: str) -> None:
        async_dispatcher_send(self.hass, self.signal(endpoint_id))
