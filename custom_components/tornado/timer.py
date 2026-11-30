"""
Off timer: turn an AC off at a stored time, surviving Home Assistant restarts.

The end time of every active timer is persisted immediately in a ``Store``
(``.storage/tornado.<entry_id>.off_timers``) and Home Assistant schedules the
turn-off for that exact moment. Firing is strict: the timer only counts as done
once the AC itself reports ``pwr: 0`` (a live relay push, or an HTTP read while
the relay is down). Otherwise it retries, and finally notifies the user.

A timer is cancelled when the user picks "off", or when the AC is turned off
through Home Assistant. Turning the AC off with the remote or the vendor app
does not cancel it; the timer then finds the AC already off and just clears.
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

from .const import DOMAIN, OFF_TIMER_DURATION_MAP

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Origin tag for the timer's own turn-off command.
ORIGIN_OFF_TIMER = "off_timer"
# Delay before each retry after the first attempt (seconds).
RETRY_DELAYS: tuple[float, ...] = (30, 60, 120, 300)
# How long to wait for the AC to report "off" after the command was accepted.
CONFIRM_TIMEOUT = 30.0
# Without a relay there is no push: wait this long, then read the state over HTTP.
HTTP_VERIFY_DELAY = 5.0


@dataclass(frozen=True, slots=True)
class OffTimer:
    """One active off timer."""

    end: datetime
    duration: str


def off_timer_signal(entry_id: str, endpoint_id: str) -> str:
    """Dispatcher signal sent when a device's off timer changes."""
    return f"{DOMAIN}_off_timer_{entry_id}_{endpoint_id}"


class OffTimerManager:
    """Own, persist, schedule and execute the off timers of one config entry."""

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
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.off_timers"
        )
        self._timers: dict[str, OffTimer] = {}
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
                _LOGGER.warning("Ignoring invalid stored off timer for %s", endpoint_id)
                continue
            self._timers[endpoint_id] = OffTimer(dt_util.as_utc(end), duration)

    @callback
    def async_start(self) -> None:
        """Schedule loaded timers and follow user power-off commands."""
        self._unsub_commands = self._coordinator.async_add_command_listener(
            self._handle_command
        )
        for endpoint_id in list(self._timers):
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

    def get(self, endpoint_id: str) -> OffTimer | None:
        """Return the active timer of a device, if any."""
        return self._timers.get(endpoint_id)

    def signal(self, endpoint_id: str) -> str:
        """Return the dispatcher signal for a device's timer changes."""
        return off_timer_signal(self._entry.entry_id, endpoint_id)

    def manages(self, endpoint_id: str) -> bool:
        """Return whether the device belongs to this config entry."""
        return self._coordinator.get_device(endpoint_id) is not None

    async def async_set(self, endpoint_id: str, duration: str) -> OffTimer:
        """Start (or replace) a timer; the AC is not turned on."""
        minutes = OFF_TIMER_DURATION_MAP[duration]
        # Whole seconds: the end time is shown and stored without microseconds.
        now = dt_util.utcnow().replace(microsecond=0)
        timer = OffTimer(now + timedelta(minutes=minutes), duration)
        self._stop(endpoint_id)
        self._timers[endpoint_id] = timer
        await self._async_save()
        self._schedule(endpoint_id)
        self._notify(endpoint_id)
        _LOGGER.info(
            "Off timer for %s set to %s (at %s)",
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
        _LOGGER.info("Off timer for %s cancelled", endpoint_id)

    # ------------------------------------------------------------------ internals

    @callback
    def _handle_command(
        self, endpoint_id: str, params: dict[str, Any], origin: str | None
    ) -> None:
        """Cancel the timer when the AC is turned off through Home Assistant."""
        if origin == ORIGIN_OFF_TIMER or params.get("pwr") != 0:
            return
        if endpoint_id in self._timers:
            _LOGGER.info("%s turned off from Home Assistant", endpoint_id)
            self._entry.async_create_task(
                self.hass,
                self.async_cancel(endpoint_id),
                f"{DOMAIN}_off_timer_cancel",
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
            f"{DOMAIN}_off_timer_fire_{endpoint_id}",
        )

    def _is_current(self, endpoint_id: str, generation: int) -> bool:
        return self._generation.get(endpoint_id) == generation

    async def _async_fire(self, endpoint_id: str, generation: int) -> None:
        """Turn the AC off, confirm it, retry on failure."""
        _LOGGER.info("Off timer for %s expired", endpoint_id)
        for attempt, delay in enumerate((0.0, *RETRY_DELAYS), start=1):
            if delay:
                await asyncio.sleep(delay)
            if not self._is_current(endpoint_id, generation):
                return
            try:
                if await self._async_is_off(endpoint_id):
                    _LOGGER.info("%s is off; off timer done", endpoint_id)
                    await self._async_finish(endpoint_id, generation)
                    return
                if await self._async_turn_off_and_confirm(endpoint_id):
                    _LOGGER.info("%s turned off by off timer", endpoint_id)
                    await self._async_finish(endpoint_id, generation)
                    return
                _LOGGER.warning(
                    "Off timer attempt %d for %s: AC did not confirm power off",
                    attempt,
                    endpoint_id,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning(
                    "Off timer attempt %d for %s failed: %s", attempt, endpoint_id, exc
                )
            # Drop any optimistic "off" shown in the UI.
            await self._coordinator.async_request_refresh()

        if not self._is_current(endpoint_id, generation):
            return
        _LOGGER.error("Off timer could not turn off %s", endpoint_id)
        self._report_failure(endpoint_id)
        await self._async_finish(endpoint_id, generation)

    async def _async_is_off(self, endpoint_id: str) -> bool:
        """Read the real power state from the cloud (not the optimistic cache)."""
        params = await self._coordinator.async_query_device_params(endpoint_id)
        return params.get("pwr") == 0

    async def _async_turn_off_and_confirm(self, endpoint_id: str) -> bool:
        """Send pwr=0 and wait until the AC itself reports it."""
        future, remove = self._coordinator.async_wait_for_push(
            endpoint_id, lambda params: params.get("pwr") == 0
        )
        try:
            await self._coordinator.async_set_device_params(
                endpoint_id, {"pwr": 0}, origin=ORIGIN_OFF_TIMER
            )
            if self._coordinator.websocket_connected:
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(CONFIRM_TIMEOUT):
                        await future
                        return True
            else:
                await asyncio.sleep(HTTP_VERIFY_DELAY)
            # No push (relay down or push lost): ask the cloud directly.
            return await self._async_is_off(endpoint_id)
        finally:
            remove()

    async def _async_finish(self, endpoint_id: str, generation: int) -> None:
        if not self._is_current(endpoint_id, generation):
            return
        self._tasks.pop(endpoint_id, None)
        self._unsub_time.pop(endpoint_id, None)
        if self._timers.pop(endpoint_id, None) is not None:
            await self._async_save()
            self._notify(endpoint_id)

    @callback
    def _report_failure(self, endpoint_id: str) -> None:
        device = self._coordinator.get_device(endpoint_id) or {}
        name = device.get("friendlyName") or endpoint_id
        persistent_notification.async_create(
            self.hass,
            (
                f"The off timer could not turn off **{name}**: the AUX cloud did not "
                "confirm the command after several attempts. The air conditioner "
                "may still be running."
            ),
            title="Tornado off timer failed",
            notification_id=f"{DOMAIN}_off_timer_failed_{endpoint_id}",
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
