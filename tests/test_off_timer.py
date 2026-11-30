"""End-to-end tests for the off timer (select + end-time sensor + services)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.const import STATE_UNKNOWN
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tornado import commands as commands_module
from custom_components.tornado import timer as timer_module
from custom_components.tornado.aux_cloud.api import AuxNetworkError
from custom_components.tornado.aux_cloud.api.models import DeviceUpdate
from custom_components.tornado.const import CONF_EMAIL, DOMAIN

from .helpers import ENTRY_DATA, make_api

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.core import HomeAssistant

DEVICE_ID = "00000000000000000000000000000001"
DEVICE = {
    "endpointId": DEVICE_ID,
    "friendlyName": "Small AC",
    "productId": "000000000000000000000000c0620000",
    "familyId": "family-1",
    "state": 1,
    "params": {"pwr": 1, "ac_mode": 0, "ac_mark": 1, "temp": 250, "envtemp": 270},
}
ENTRY_ID = "tornado_test_entry"
STORE_KEY = f"{DOMAIN}.{ENTRY_ID}.off_timers"
SELECT = "select.tornado_ac_small_ac_off_timer"
SENSOR = "sensor.tornado_ac_small_ac_off_timer_end"
CLIMATE = "climate.tornado_ac_small_ac"


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make retries and confirmation waits instant."""
    monkeypatch.setattr(commands_module, "RETRY_DELAYS", (0, 0, 0, 0))
    monkeypatch.setattr(commands_module, "CONFIRM_TIMEOUT", 0.05)
    monkeypatch.setattr(commands_module, "HTTP_VERIFY_DELAY", 0)


@pytest.fixture
def api() -> MagicMock:
    """Fake AUX Cloud client."""
    return make_api([DEVICE])


@pytest.fixture(autouse=True)
def patched_client(api: MagicMock) -> Generator[MagicMock]:
    """Use the fake client for the integration."""
    with patch("custom_components.tornado.DnaClient", return_value=api) as factory:
        yield factory


@pytest.fixture
def notify() -> Generator[MagicMock]:
    """Capture failure notifications."""
    with patch.object(timer_module.persistent_notification, "async_create") as create:
        yield create


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id=ENTRY_DATA[CONF_EMAIL],
        entry_id=ENTRY_ID,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


def _relay(api: MagicMock) -> tuple[Any, Any]:
    kwargs = api.run_realtime.call_args.kwargs
    return kwargs["listener"], kwargs["connection_listener"]


def _push_off_on_command(hass: HomeAssistant, api: MagicMock) -> None:
    """Make the fake AC report pwr=0 shortly after each pwr=0 command."""
    listener, _ = _relay(api)

    async def _set(device: dict, params: dict) -> dict:
        if params.get("pwr") == 0:
            hass.loop.call_soon(
                listener, (DeviceUpdate(device["endpointId"], {"pwr": 0}),)
            )
        return {}

    api.set_device_params.side_effect = _set


async def _select(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": SELECT, "option": option},
        blocking=True,
    )


async def _expire(hass: HomeAssistant, minutes: int) -> None:
    """Fire time listeners as if `minutes` (+1 s) had passed since now."""
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(minutes=minutes, seconds=1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)


def _pwr_commands(api: MagicMock) -> list[dict]:
    return [c.args[1] for c in api.set_device_params.call_args_list]


# --------------------------------------------------------------------- entities


async def test_entities_and_defaults(hass: HomeAssistant) -> None:
    """One select (off + durations) and an empty end-time sensor."""
    await _setup(hass)

    state = hass.states.get(SELECT)
    assert state.state == "off"
    assert state.attributes["options"] == [
        "off",
        "15m",
        "30m",
        *[f"{h}h" for h in range(1, 13)],
    ]
    sensor = hass.states.get(SENSOR)
    assert sensor.state == STATE_UNKNOWN
    assert sensor.attributes["device_class"] == "timestamp"


async def test_select_sets_timer_without_turning_ac_on(
    hass: HomeAssistant,
    api: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """Choosing a duration starts the timer and persists it immediately."""
    api.scan_devices.return_value.devices[0]["params"]["pwr"] = 0
    await _setup(hass)
    now = dt_util.utcnow().replace(microsecond=0)

    await _select(hass, "1h")

    end = dt_util.parse_datetime(hass.states.get(SENSOR).state)
    assert abs((end - (now + timedelta(hours=1))).total_seconds()) <= 2
    assert hass.states.get(SELECT).state == "1h"
    assert hass.states.get(SELECT).attributes["end_time"] == end.isoformat()
    api.set_device_params.assert_not_called()
    stored = hass_storage[STORE_KEY]["data"]["timers"][DEVICE_ID]
    assert stored == {"end": end.isoformat(), "duration": "1h"}


async def test_select_off_cancels(
    hass: HomeAssistant,
    api: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """Choosing "off" cancels the timer; it never fires."""
    await _setup(hass)
    await _select(hass, "15m")
    await _select(hass, "off")

    assert hass.states.get(SELECT).state == "off"
    assert hass.states.get(SENSOR).state == STATE_UNKNOWN
    assert hass_storage[STORE_KEY]["data"]["timers"] == {}

    await _expire(hass, 15)
    api.set_device_params.assert_not_called()


# ----------------------------------------------------------------------- firing


async def test_fires_and_confirms_by_push(hass: HomeAssistant, api: MagicMock) -> None:
    """At the end time the AC is turned off and the push confirms it."""
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    _push_off_on_command(hass, api)
    await _select(hass, "15m")

    await _expire(hass, 14)
    api.set_device_params.assert_not_called()

    await _expire(hass, 15)
    assert _pwr_commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "off"
    assert hass.states.get(SENSOR).state == STATE_UNKNOWN
    assert hass.states.get(CLIMATE).state == "off"


async def test_already_off_sends_nothing(hass: HomeAssistant, api: MagicMock) -> None:
    """If the AC was switched off elsewhere, the timer just clears."""
    await _setup(hass)
    await _select(hass, "15m")
    api.get_device_params.return_value = {"pwr": 0}

    await _expire(hass, 15)

    api.set_device_params.assert_not_called()
    assert hass.states.get(SELECT).state == "off"


async def test_missing_push_verified_over_http(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """No push in time, but the cloud reports the AC off: done in one attempt."""
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    api.get_device_params.side_effect = [{"pwr": 1}, {"pwr": 0}]
    await _select(hass, "15m")

    await _expire(hass, 15)

    assert _pwr_commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "off"


async def test_relay_down_verifies_over_http(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Without the relay the result is read over HTTP."""
    await _setup(hass)
    api.get_device_params.side_effect = [{"pwr": 1}, {"pwr": 0}]
    await _select(hass, "15m")

    await _expire(hass, 15)

    assert _pwr_commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "off"


async def test_command_error_is_retried(
    hass: HomeAssistant, api: MagicMock, notify: MagicMock
) -> None:
    """A failed command is retried and the retry succeeds."""
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    _push_off_on_command(hass, api)
    succeed = api.set_device_params.side_effect
    calls = 0

    async def _flaky(device: dict, params: dict) -> dict:
        nonlocal calls
        calls += 1
        if calls == 1:
            msg = "offline"
            raise AuxNetworkError(msg)
        return await succeed(device, params)

    api.set_device_params.side_effect = _flaky
    await _select(hass, "15m")

    await _expire(hass, 15)

    assert calls == 2
    assert hass.states.get(SELECT).state == "off"
    notify.assert_not_called()


async def test_gives_up_and_notifies(
    hass: HomeAssistant,
    api: MagicMock,
    notify: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """The AC never confirms: five attempts, then a notification."""
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    await _select(hass, "15m")

    await _expire(hass, 15)

    assert _pwr_commands(api) == [{"pwr": 0}] * 5
    notify.assert_called_once()
    assert "Small AC" in notify.call_args.args[1]
    assert hass.states.get(SELECT).state == "off"
    assert hass_storage[STORE_KEY]["data"]["timers"] == {}


async def test_user_change_stops_retries(
    hass: HomeAssistant,
    api: MagicMock,
    notify: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling while a retry is pending abandons the old firing."""
    monkeypatch.setattr(commands_module, "RETRY_DELAYS", (3600, 3600, 3600, 3600))
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    await _select(hass, "15m")
    # The firing now sleeps an hour before its retry: do not wait for it.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=15, seconds=1))
    for _ in range(200):
        if api.set_device_params.call_count:
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)  # first attempt's confirmation wait runs out
    assert _pwr_commands(api) == [{"pwr": 0}]

    await _select(hass, "off")
    await hass.async_block_till_done(wait_background_tasks=True)

    assert _pwr_commands(api) == [{"pwr": 0}]
    notify.assert_not_called()
    assert hass.states.get(SELECT).state == "off"


# ----------------------------------------------------------------- cancellation


async def test_turn_off_from_ha_cancels(hass: HomeAssistant) -> None:
    """Turning the AC off through Home Assistant cancels its timer."""
    await _setup(hass)
    await _select(hass, "2h")

    await hass.services.async_call(
        "climate", "turn_off", {"entity_id": CLIMATE}, blocking=True
    )
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == "off"


async def test_remote_off_keeps_timer(hass: HomeAssistant, api: MagicMock) -> None:
    """Turning the AC off with the remote/app (a push) keeps the timer."""
    await _setup(hass)
    listener, connection = _relay(api)
    connection(True)
    await _select(hass, "2h")

    listener((DeviceUpdate(DEVICE_ID, {"pwr": 0}),))
    await hass.async_block_till_done()

    assert hass.states.get(CLIMATE).state == "off"
    assert hass.states.get(SELECT).state == "2h"


async def test_other_commands_keep_timer(hass: HomeAssistant) -> None:
    """Changing other settings from HA does not touch the timer."""
    await _setup(hass)
    await _select(hass, "2h")

    await hass.services.async_call(
        "climate",
        "set_fan_mode",
        {"entity_id": CLIMATE, "fan_mode": "high"},
        blocking=True,
    )

    assert hass.states.get(SELECT).state == "2h"


# ------------------------------------------------------------------ persistence


def _stored(hass_storage: dict[str, Any], end: str, duration: str) -> None:
    hass_storage[STORE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE_KEY,
        "data": {"timers": {DEVICE_ID: {"end": end, "duration": duration}}},
    }


async def test_restores_after_restart(
    hass: HomeAssistant,
    api: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """A stored future timer is shown and still fires."""
    end = dt_util.utcnow().replace(microsecond=0) + timedelta(minutes=40)
    _stored(hass_storage, end.isoformat(), "1h")
    await _setup(hass)

    assert hass.states.get(SELECT).state == "1h"
    assert dt_util.parse_datetime(hass.states.get(SENSOR).state) == end

    api.get_device_params.side_effect = [{"pwr": 1}, {"pwr": 0}]
    await _expire(hass, 40)
    assert _pwr_commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "off"


async def test_overdue_timer_fires_at_startup(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """A timer that expired while HA was down turns the AC off right away."""
    end = dt_util.utcnow() - timedelta(minutes=5)
    _stored(hass_storage, end.isoformat(), "30m")
    api.get_device_params.side_effect = [{"pwr": 1}, {"pwr": 0}]

    await _setup(hass)

    assert _pwr_commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "off"


async def test_invalid_stored_timer_ignored(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """Corrupt storage does not break setup."""
    _stored(hass_storage, "not-a-date", "1h")
    await _setup(hass)

    assert hass.states.get(SELECT).state == "off"
    api.set_device_params.assert_not_called()


async def test_legacy_switch_removed(hass: HomeAssistant) -> None:
    """The old off timer switch is removed from the entity registry."""
    registry = er.async_get(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id=ENTRY_DATA[CONF_EMAIL],
        entry_id=ENTRY_ID,
    )
    entry.add_to_hass(hass)
    legacy = registry.async_get_or_create(
        "switch",
        DOMAIN,
        f"{DEVICE_ID}_off_timer_control",
        config_entry=entry,
        suggested_object_id="tornado_ac_small_ac_off_timer",
    )

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(legacy.entity_id) is None
    assert hass.states.get(SELECT) is not None


# --------------------------------------------------------------------- services


async def test_set_and_cancel_timer_services(hass: HomeAssistant) -> None:
    """Services accept any entity of the AC as target."""
    await _setup(hass)

    await hass.services.async_call(
        DOMAIN,
        "set_timer",
        {"entity_id": CLIMATE, "duration": "30m"},
        blocking=True,
    )
    assert hass.states.get(SELECT).state == "30m"

    await hass.services.async_call(
        DOMAIN, "cancel_timer", {"entity_id": SENSOR}, blocking=True
    )
    assert hass.states.get(SELECT).state == "off"


async def test_set_timer_service_validation(hass: HomeAssistant) -> None:
    """Durations outside the list and unknown targets are rejected."""
    await _setup(hass)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "set_timer",
            {"entity_id": CLIMATE, "duration": "45m"},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_timer",
            {"entity_id": "light.kitchen", "duration": "1h"},
            blocking=True,
        )


async def test_unload_keeps_stored_timer(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """Unloading stops scheduling but keeps the timer for the next start."""
    entry = await _setup(hass)
    await _select(hass, "3h")

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert DEVICE_ID in hass_storage[STORE_KEY]["data"]["timers"]
    api.set_device_params.assert_not_called()
