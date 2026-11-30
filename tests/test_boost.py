"""End-to-end tests for CoolDown and WarmUp (switches, setting selects, services)."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tornado import boost as boost_module
from custom_components.tornado import commands as commands_module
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
    "params": {"pwr": 0, "ac_mode": 1, "ac_mark": 0, "temp": 250, "envtemp": 270},
}
ENTRY_ID = "tornado_test_entry"
STORE_KEY = f"{DOMAIN}.{ENTRY_ID}.cooldown"
SWITCH = "switch.tornado_ac_small_ac_cooldown"
DURATION = "select.tornado_ac_small_ac_cooldown_duration"
START_FAN = "select.tornado_ac_small_ac_cooldown_starting_fan"
TARGET_FAN = "select.tornado_ac_small_ac_cooldown_target_fan"
CLIMATE = "climate.tornado_ac_small_ac"
WARMUP = "switch.tornado_ac_small_ac_warmup"
WARMUP_TARGET_FAN = "select.tornado_ac_small_ac_warmup_target_fan"
# Device state while CoolDown runs with the default settings (cool, high).
COOLING_HIGH = {"pwr": 1, "ac_mode": 0, "ac_mark": 3}


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make retries and confirmation waits instant."""
    monkeypatch.setattr(commands_module, "RETRY_DELAYS", (0, 0, 0, 0))
    monkeypatch.setattr(commands_module, "CONFIRM_TIMEOUT", 0.05)
    monkeypatch.setattr(commands_module, "HTTP_VERIFY_DELAY", 0)


@pytest.fixture
def api() -> MagicMock:
    """Fake AUX Cloud client."""
    fake = make_api([DEVICE])
    fake.get_device_params.return_value = dict(COOLING_HIGH)
    return fake


@pytest.fixture(autouse=True)
def patched_client(api: MagicMock) -> Generator[MagicMock]:
    """Use the fake client for the integration."""
    with patch("custom_components.tornado.DnaClient", return_value=api) as factory:
        yield factory


@pytest.fixture
def notify() -> Generator[MagicMock]:
    """Capture failure notifications."""
    with patch.object(boost_module.persistent_notification, "async_create") as create:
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


def _confirm_fan_by_push(hass: HomeAssistant, api: MagicMock) -> None:
    """Make the fake AC push back every fan change it receives."""
    listener, connection = _relay(api)
    connection(True)

    async def _set(device: dict, params: dict) -> dict:
        if "ac_mark" in params:
            hass.loop.call_soon(
                listener, (DeviceUpdate(device["endpointId"], dict(params)),)
            )
        return {}

    api.set_device_params.side_effect = _set


async def _service(hass: HomeAssistant, domain: str, service: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def _expire(hass: HomeAssistant, minutes: int) -> None:
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(minutes=minutes, seconds=1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)


def _commands(api: MagicMock) -> list[dict]:
    return [c.args[1] for c in api.set_device_params.call_args_list]


# --------------------------------------------------------------------- settings


async def test_defaults(hass: HomeAssistant) -> None:
    """Defaults: 15 minutes, high, then low."""
    await _setup(hass)

    assert hass.states.get(DURATION).state == "15min"
    assert hass.states.get(START_FAN).state == "high"
    assert hass.states.get(TARGET_FAN).state == "low"
    switch = hass.states.get(SWITCH)
    assert switch.state == "off"
    assert switch.attributes["duration"] == 15
    assert switch.attributes["starting_fan_mode"] == 3
    assert switch.attributes["target_fan_mode"] == 1
    assert switch.attributes["end_time"] is None


async def test_settings_are_stored_and_restored(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Changed settings survive a restart."""
    hass_storage[STORE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE_KEY,
        "data": {
            "settings": {
                DEVICE_ID: {
                    "duration": "20min",
                    "start_fan": "turbo",
                    "target_fan": "medium",
                }
            },
            "runs": {},
        },
    }
    await _setup(hass)
    assert hass.states.get(DURATION).state == "20min"
    assert hass.states.get(START_FAN).state == "turbo"
    assert hass.states.get(TARGET_FAN).state == "medium"

    await _service(
        hass, "select", "select_option", entity_id=TARGET_FAN, option="silent"
    )

    assert hass.states.get(TARGET_FAN).state == "silent"
    assert hass_storage[STORE_KEY]["data"]["settings"][DEVICE_ID] == {
        "duration": "20min",
        "start_fan": "turbo",
        "target_fan": "silent",
    }


# ------------------------------------------------------------------------ start


async def test_start_turns_on_cool_at_starting_speed(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """Starting powers on in cool mode at the starting speed, in one command."""
    await _setup(hass)

    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    assert _commands(api) == [{"pwr": 1, "ac_mode": 0, "ac_mark": 3}]
    switch = hass.states.get(SWITCH)
    assert switch.state == "on"
    end = dt_util.parse_datetime(switch.attributes["end_time"])
    assert abs((end - dt_util.utcnow()).total_seconds() - 900) <= 3
    assert DEVICE_ID in hass_storage[STORE_KEY]["data"]["runs"]
    assert hass.states.get(CLIMATE).state == "cool"


async def test_failed_start_does_not_run(hass: HomeAssistant, api: MagicMock) -> None:
    """If the cloud rejects the start command, nothing is scheduled."""
    await _setup(hass)
    api.set_device_params.side_effect = RuntimeError("cloud down")

    with pytest.raises(RuntimeError):
        await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    assert hass.states.get(SWITCH).state == "off"


# -------------------------------------------------------------------------- end


async def test_end_switches_to_target_speed(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """At the end the fan drops to the target speed, confirmed by the AC."""
    await _setup(hass)
    _confirm_fan_by_push(hass, api)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _expire(hass, 14)
    assert len(_commands(api)) == 1

    await _expire(hass, 15)
    assert _commands(api)[1:] == [{"ac_mark": 1}]
    assert hass.states.get(SWITCH).state == "off"
    assert hass.states.get(CLIMATE).attributes["fan_mode"] == "low"


async def test_end_leaves_user_changes_alone(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """If the fan was changed meanwhile (e.g. remote), CoolDown just ends."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)
    api.get_device_params.return_value = {"pwr": 1, "ac_mode": 0, "ac_mark": 2}

    await _expire(hass, 15)

    assert len(_commands(api)) == 1
    assert hass.states.get(SWITCH).state == "off"


async def test_end_when_ac_is_off_does_nothing(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """An AC that is off at the end is left off."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)
    api.get_device_params.return_value = {"pwr": 0, "ac_mode": 0, "ac_mark": 3}

    await _expire(hass, 15)

    assert len(_commands(api)) == 1
    assert hass.states.get(SWITCH).state == "off"


async def test_end_retries_then_notifies(
    hass: HomeAssistant, api: MagicMock, notify: MagicMock
) -> None:
    """Unconfirmed fan change: five attempts, then a notification."""
    await _setup(hass)
    _, connection = _relay(api)
    connection(True)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _expire(hass, 15)

    assert _commands(api)[1:] == [{"ac_mark": 1}] * 5
    notify.assert_called_once()
    assert hass.states.get(SWITCH).state == "off"


async def test_running_cooldown_keeps_its_settings(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Settings changed during a run apply to the next one."""
    await _setup(hass)
    _confirm_fan_by_push(hass, api)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)
    await _service(
        hass, "select", "select_option", entity_id=TARGET_FAN, option="medium"
    )

    assert hass.states.get(SWITCH).attributes["target_fan_mode"] == 1
    await _expire(hass, 15)

    assert _commands(api)[-1] == {"ac_mark": 1}
    assert hass.states.get(SWITCH).attributes["target_fan_mode"] == 2


# ------------------------------------------------------------------ cancellation


async def test_change_from_ha_ends_cooldown(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Changing the fan in HA ends CoolDown without touching the AC later."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _service(
        hass, "climate", "set_fan_mode", entity_id=CLIMATE, fan_mode="medium"
    )
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "off"

    await _expire(hass, 15)
    assert _commands(api) == [{"pwr": 1, "ac_mode": 0, "ac_mark": 3}, {"ac_mark": 2}]


async def test_off_timer_power_off_ends_cooldown(hass: HomeAssistant) -> None:
    """The off timer turning the AC off also ends CoolDown."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await hass.data[DOMAIN][ENTRY_ID]["coordinator"].async_set_device_params(
        DEVICE_ID, {"pwr": 0}, origin="off_timer"
    )
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "off"


async def test_power_off_push_ends_cooldown(
    hass: HomeAssistant, api: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turning the AC off with the remote/app ends CoolDown."""
    monkeypatch.setattr(boost_module, "START_GRACE", timedelta(0))
    await _setup(hass)
    listener, _ = _relay(api)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    listener((DeviceUpdate(DEVICE_ID, {"pwr": 0}),))
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "off"


async def test_stale_power_off_push_right_after_start_is_ignored(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A late 'off' report arriving right after the start does not cancel."""
    await _setup(hass)
    listener, _ = _relay(api)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    listener((DeviceUpdate(DEVICE_ID, {"pwr": 0}),))
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "on"


async def test_remote_fan_change_does_not_cancel(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A fan push from the remote is only acted on at the end."""
    await _setup(hass)
    listener, _ = _relay(api)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    listener((DeviceUpdate(DEVICE_ID, {"ac_mark": 5}),))
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "on"


async def test_explicit_stop_switches_to_target(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Turning the switch off stops early at the target speed."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _service(hass, "switch", "turn_off", entity_id=SWITCH)

    assert _commands(api)[-1] == {"ac_mark": 1}
    assert hass.states.get(SWITCH).state == "off"
    await _expire(hass, 15)
    assert len(_commands(api)) == 2


# ------------------------------------------------------------------ persistence


def _stored_run(hass_storage: dict[str, Any], minutes_from_now: int) -> None:
    now = dt_util.utcnow().replace(microsecond=0)
    hass_storage[STORE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE_KEY,
        "data": {
            "settings": {},
            "runs": {
                DEVICE_ID: {
                    "started": (now - timedelta(minutes=5)).isoformat(),
                    "end": (now + timedelta(minutes=minutes_from_now)).isoformat(),
                    "settings": {
                        "duration": "15min",
                        "start_fan": "high",
                        "target_fan": "low",
                    },
                }
            },
        },
    }


async def test_resumes_after_restart(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """A stored run is shown and still finishes."""
    _stored_run(hass_storage, 5)
    api.get_device_params.side_effect = [dict(COOLING_HIGH), {"ac_mark": 1}]
    await _setup(hass)
    assert hass.states.get(SWITCH).state == "on"

    await _expire(hass, 5)

    assert _commands(api) == [{"ac_mark": 1}]
    assert hass.states.get(SWITCH).state == "off"


async def test_overdue_run_finishes_at_startup(
    hass: HomeAssistant, api: MagicMock, hass_storage: dict[str, Any]
) -> None:
    """A run that ended while HA was down finishes right away."""
    _stored_run(hass_storage, -1)
    api.get_device_params.side_effect = [dict(COOLING_HIGH), {"ac_mark": 1}]

    await _setup(hass)

    assert _commands(api) == [{"ac_mark": 1}]
    assert hass.states.get(SWITCH).state == "off"


# --------------------------------------------------------------------- services


async def test_services(hass: HomeAssistant, api: MagicMock) -> None:
    """start_cooldown accepts overrides; cancel_cooldown stops it."""
    await _setup(hass)

    await _service(
        hass,
        DOMAIN,
        "start_cooldown",
        entity_id=CLIMATE,
        duration="20min",
        starting_fan_mode="turbo",
    )
    assert _commands(api) == [{"pwr": 1, "ac_mode": 0, "ac_mark": 4}]
    switch = hass.states.get(SWITCH)
    assert switch.state == "on"
    assert switch.attributes["duration"] == 20
    # Overrides do not change the stored settings.
    assert hass.states.get(START_FAN).state == "high"

    await _service(hass, DOMAIN, "cancel_cooldown", entity_id=SWITCH)
    assert _commands(api)[-1] == {"ac_mark": 1}
    assert hass.states.get(SWITCH).state == "off"


# ----------------------------------------------------------------------- WarmUp


async def test_warmup_uses_heat_mode(hass: HomeAssistant, api: MagicMock) -> None:
    """WarmUp is the same mechanism in heat mode, with its own settings."""
    await _setup(hass)
    _confirm_fan_by_push(hass, api)
    api.get_device_params.return_value = {"pwr": 1, "ac_mode": 1, "ac_mark": 3}
    assert hass.states.get(WARMUP_TARGET_FAN).state == "low"

    await _service(hass, "switch", "turn_on", entity_id=WARMUP)
    assert _commands(api) == [{"pwr": 1, "ac_mode": 1, "ac_mark": 3}]
    assert hass.states.get(WARMUP).state == "on"
    assert hass.states.get(SWITCH).state == "off"
    assert hass.states.get(CLIMATE).state == "heat"

    await _expire(hass, 15)
    assert _commands(api)[-1] == {"ac_mark": 1}
    assert hass.states.get(WARMUP).state == "off"


async def test_warmup_end_skipped_when_mode_changed(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """WarmUp leaves the AC alone if it is no longer heating at the end."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=WARMUP)
    api.get_device_params.return_value = dict(COOLING_HIGH)  # now cooling

    await _expire(hass, 15)

    assert len(_commands(api)) == 1
    assert hass.states.get(WARMUP).state == "off"


async def test_starting_one_profile_ends_the_other(hass: HomeAssistant) -> None:
    """CoolDown and WarmUp never run together."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _service(hass, "switch", "turn_on", entity_id=WARMUP)
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "off"
    assert hass.states.get(WARMUP).state == "on"


async def test_profiles_have_separate_settings(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Changing a WarmUp setting does not touch CoolDown."""
    await _setup(hass)

    await _service(
        hass, "select", "select_option", entity_id=WARMUP_TARGET_FAN, option="silent"
    )

    assert hass.states.get(WARMUP_TARGET_FAN).state == "silent"
    assert hass.states.get(TARGET_FAN).state == "low"
    warmup_key = f"{DOMAIN}.{ENTRY_ID}.warmup"
    assert (
        hass_storage[warmup_key]["data"]["settings"][DEVICE_ID]["target_fan"]
        == "silent"
    )


async def test_warmup_services(hass: HomeAssistant, api: MagicMock) -> None:
    """start_warmup / cancel_warmup work like their CoolDown counterparts."""
    await _setup(hass)

    await _service(
        hass, DOMAIN, "start_warmup", entity_id=CLIMATE, target_fan_mode="silent"
    )
    assert _commands(api) == [{"pwr": 1, "ac_mode": 1, "ac_mark": 3}]
    assert hass.states.get(WARMUP).attributes["target_fan_mode"] == 5

    await _service(hass, DOMAIN, "cancel_warmup", entity_id=WARMUP)
    assert _commands(api)[-1] == {"ac_mark": 5}
    assert hass.states.get(WARMUP).state == "off"


async def test_retired_duration_falls_back_to_default(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A stored duration that is no longer offered becomes the default."""
    hass_storage[STORE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE_KEY,
        "data": {
            "settings": {
                DEVICE_ID: {
                    "duration": "10min",
                    "start_fan": "turbo",
                    "target_fan": "low",
                }
            },
            "runs": {},
        },
    }
    await _setup(hass)

    assert hass.states.get(DURATION).state == "15min"
    assert hass.states.get(START_FAN).state == "turbo"
    assert hass.states.get(DURATION).attributes["options"] == [
        "15min",
        "20min",
        "30min",
    ]


async def test_repeating_current_mode_keeps_warmup(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """'Heat' while WarmUp is already heating changes nothing and keeps it."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=WARMUP)

    await _service(
        hass, "climate", "set_hvac_mode", entity_id=CLIMATE, hvac_mode="heat"
    )
    await hass.async_block_till_done()

    assert hass.states.get(WARMUP).state == "on"
    # The command is still sent (it may resync a drifted AC).
    assert _commands(api)[-1] == {"pwr": 1, "ac_mode": 1}


async def test_repeating_current_fan_keeps_cooldown(hass: HomeAssistant) -> None:
    """Re-selecting the running fan speed does not end CoolDown."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _service(hass, "climate", "set_fan_mode", entity_id=CLIMATE, fan_mode="high")
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "on"


async def test_temperature_change_keeps_cooldown(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Adjusting the target temperature during CoolDown keeps it running."""
    await _setup(hass)
    await _service(hass, "switch", "turn_on", entity_id=SWITCH)

    await _service(
        hass, "climate", "set_temperature", entity_id=CLIMATE, temperature=22
    )
    await hass.async_block_till_done()

    assert hass.states.get(SWITCH).state == "on"
    assert _commands(api)[-1] == {"temp": 220}
