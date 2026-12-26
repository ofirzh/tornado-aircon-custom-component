"""End-to-end tests for the on timer (select + end-time sensor + services)."""

from __future__ import annotations

import asyncio
import copy
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import STATE_UNKNOWN
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tornado import commands as commands_module
from custom_components.tornado import timer as timer_module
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
    "params": {"pwr": 0, "ac_mode": 1, "ac_mark": 1, "temp": 250, "envtemp": 270},
}
ENTRY_ID = "tornado_test_entry"
SELECT = "select.tornado_ac_small_ac_on_timer"
SENSOR = "sensor.tornado_ac_small_ac_on_timer_end"
OFF_SELECT = "select.tornado_ac_small_ac_off_timer"
CLIMATE = "climate.tornado_ac_small_ac"


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make retries and confirmation waits instant."""
    monkeypatch.setattr(commands_module, "RETRY_DELAYS", (0, 0, 0, 0))
    monkeypatch.setattr(commands_module, "CONFIRM_TIMEOUT", 0.05)
    monkeypatch.setattr(commands_module, "HTTP_VERIFY_DELAY", 0)


@pytest.fixture
def api() -> MagicMock:
    """Fake AUX Cloud client; the AC reports what it was last told."""
    device = copy.deepcopy(DEVICE)
    fake = make_api([device])
    actual = dict(device["params"])

    async def _set(_device: dict, params: dict) -> dict:
        actual.update(params)
        # The periodic inventory scan sees the new state too.
        fake.scan_devices.return_value.devices[0]["params"] = dict(actual)
        return {}

    async def _get(*_args: Any) -> dict:
        return dict(actual)

    fake.set_device_params.side_effect = _set
    fake.get_device_params.side_effect = _get
    fake.actual = actual
    return fake


@pytest.fixture(autouse=True)
def patched_client(api: MagicMock) -> Generator[MagicMock]:
    """Use the fake client for the integration."""
    with patch("custom_components.tornado.DnaClient", return_value=api) as factory:
        yield factory


@pytest.fixture
def notify() -> Generator[MagicMock]:
    """Capture notifications."""
    with patch.object(timer_module.persistent_notification, "async_create") as create:
        yield create


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id=ENTRY_DATA[CONF_EMAIL],
        entry_id=ENTRY_ID,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _select(hass: HomeAssistant, option: str, entity_id: str = SELECT) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id, "option": option},
        blocking=True,
    )


async def _climate(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call(
        "climate", service, {"entity_id": CLIMATE}, blocking=True
    )
    await hass.async_block_till_done()


async def _expire(hass: HomeAssistant, minutes: int) -> None:
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(minutes=minutes, seconds=1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)


def _commands(api: MagicMock) -> list[dict]:
    return [c.args[1] for c in api.set_device_params.call_args_list]


def _store(
    hass_storage: dict[str, Any], kind: str, ago: timedelta, duration: str = "1h"
) -> str:
    key = f"{DOMAIN}.{ENTRY_ID}.{kind}"
    end = (dt_util.utcnow() - ago).isoformat()
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {"timers": {DEVICE_ID: {"end": end, "duration": duration}}},
    }
    return key


async def test_fires_with_last_mode(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """The timer only powers the AC on, which resumes its last mode."""
    await _setup(hass)
    state = hass.states.get(CLIMATE)
    assert state.state == "off"
    assert state.attributes["last_hvac_mode"] == "heat"

    await _select(hass, "15m")
    assert hass.states.get(SELECT).state == "15m"
    assert hass.states.get(SENSOR).state != STATE_UNKNOWN
    assert hass.states.get(OFF_SELECT).state == "off"
    stored = hass_storage[f"{DOMAIN}.{ENTRY_ID}.on_timers"]["data"]["timers"]
    assert stored[DEVICE_ID]["duration"] == "15m"

    await _expire(hass, 14)
    assert _commands(api) == []
    await _expire(hass, 15)

    assert _commands(api) == [{"pwr": 1}]
    assert hass.states.get(CLIMATE).state == "heat"
    assert hass.states.get(SELECT).state == "off"
    assert hass.states.get(SENSOR).state == STATE_UNKNOWN


async def test_turning_on_or_off_earlier_keeps_timer(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Power changes from HA or the remote before the end don't cancel it."""
    await _setup(hass)
    await _select(hass, "1h")

    await _climate(hass, "turn_on")
    assert hass.states.get(SELECT).state == "1h"
    await _climate(hass, "turn_off")
    assert hass.states.get(SELECT).state == "1h"
    listener = api.run_realtime.call_args.kwargs["listener"]
    listener((DeviceUpdate(DEVICE_ID, {"pwr": 1}),))
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "1h"


async def test_already_on_sends_nothing(hass: HomeAssistant, api: MagicMock) -> None:
    """If the AC is already on at the end time, the timer just clears."""
    await _setup(hass)
    await _select(hass, "15m")
    api.actual["pwr"] = 1

    await _expire(hass, 15)

    assert _commands(api) == []
    assert hass.states.get(SELECT).state == "off"


async def test_on_then_off(hass: HomeAssistant, api: MagicMock) -> None:
    """Both timers run independently."""
    await _setup(hass)
    await _select(hass, "15m")
    await _select(hass, "30m", OFF_SELECT)

    await _expire(hass, 15)
    assert _commands(api) == [{"pwr": 1}]
    assert hass.states.get(OFF_SELECT).state == "30m"
    await _expire(hass, 30)
    assert _commands(api) == [{"pwr": 1}, {"pwr": 0}]


async def test_off_timer_keeps_on_timer(hass: HomeAssistant, api: MagicMock) -> None:
    """The off timer switching the AC off leaves a waiting on timer."""
    api.actual["pwr"] = 1
    await _setup(hass)
    await _select(hass, "15m", OFF_SELECT)
    await _select(hass, "30m")

    await _expire(hass, 15)
    assert _commands(api) == [{"pwr": 0}]
    assert hass.states.get(SELECT).state == "30m"
    await _expire(hass, 30)
    assert _commands(api) == [{"pwr": 0}, {"pwr": 1}]


async def test_gives_up_and_notifies(
    hass: HomeAssistant, api: MagicMock, notify: MagicMock
) -> None:
    """The AC never confirms: five attempts, then a notification."""
    await _setup(hass)
    api.set_device_params.side_effect = None
    await _select(hass, "15m")

    await _expire(hass, 15)

    assert _commands(api) == [{"pwr": 1}] * 5
    notify.assert_called_once()
    assert "could not turn on **Small AC**" in notify.call_args.args[1]


async def test_turn_off_during_retries_stops_them(
    hass: HomeAssistant,
    api: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Turning the AC off after the timer fired must not be undone by a retry."""
    monkeypatch.setattr(commands_module, "RETRY_DELAYS", (3600,) * 4)
    await _setup(hass)
    api.set_device_params.side_effect = None
    await _select(hass, "15m")
    manager = hass.data[DOMAIN][ENTRY_ID]["on_timers"]
    later = dt_util.utcnow() + timedelta(minutes=15, seconds=1)
    with patch.object(timer_module.dt_util, "utcnow", return_value=later):
        async_fire_time_changed(hass, later)
        for _ in range(200):
            if api.set_device_params.call_count:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.2)
        assert manager.get(DEVICE_ID) is not None  # waiting for its retry
        await _climate(hass, "turn_off")
        await hass.async_block_till_done(wait_background_tasks=True)

    assert manager.get(DEVICE_ID) is None
    assert _commands(api) == [{"pwr": 1}, {"pwr": 0}]


async def test_slightly_overdue_fires_at_startup(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """A short Home Assistant outage only delays the timer."""
    _store(hass_storage, "on_timers", timedelta(minutes=5))
    await _setup(hass)
    assert _commands(api) == [{"pwr": 1}]


async def test_long_overdue_is_skipped_with_notification(
    hass: HomeAssistant,
    api: MagicMock,
    notify: MagicMock,
    hass_storage: dict[str, Any],
) -> None:
    """Long after the end time the AC is not turned on unexpectedly."""
    key = _store(hass_storage, "on_timers", timedelta(minutes=20))
    await _setup(hass)

    assert _commands(api) == []
    notify.assert_called_once()
    assert "Small AC" in notify.call_args.args[1]
    assert hass.states.get(SELECT).state == "off"
    assert hass_storage[key]["data"]["timers"] == {}


@pytest.mark.parametrize(
    ("on_ago", "off_ago", "power", "expected"),
    [
        (5, 60, 1, []),  # on is later and the AC is still on: nothing to do
        (5, 60, 0, [{"pwr": 1}]),
        (10, 5, 1, [{"pwr": 0}]),  # off is later
        (10, 5, 0, []),
        (20, 60, 1, [{"pwr": 0}]),  # on is too late, so off still counts
    ],
)
async def test_both_overdue_later_one_wins(  # noqa: PLR0913
    hass: HomeAssistant,
    api: MagicMock,
    hass_storage: dict[str, Any],
    on_ago: int,
    off_ago: int,
    power: int,
    expected: list[dict],
) -> None:
    """If both timers ended during an outage, only the later one is applied."""
    api.actual["pwr"] = power
    _store(hass_storage, "on_timers", timedelta(minutes=on_ago))
    _store(hass_storage, "off_timers", timedelta(minutes=off_ago))
    await _setup(hass)

    assert _commands(api) == expected
    assert hass.states.get(SELECT).state == "off"
    assert hass.states.get(OFF_SELECT).state == "off"


async def test_services(hass: HomeAssistant) -> None:
    """The on timer services don't touch the off timer."""
    await _setup(hass)
    await _select(hass, "2h", OFF_SELECT)
    await hass.services.async_call(
        DOMAIN, "set_on_timer", {"entity_id": CLIMATE, "duration": "30m"}, blocking=True
    )
    assert hass.states.get(SELECT).state == "30m"
    await hass.services.async_call(
        DOMAIN, "cancel_on_timer", {"entity_id": CLIMATE}, blocking=True
    )
    assert hass.states.get(SELECT).state == "off"
    assert hass.states.get(OFF_SELECT).state == "2h"
