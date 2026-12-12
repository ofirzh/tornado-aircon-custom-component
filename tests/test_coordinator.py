"""End-to-end tests for setup, push updates, fallback polling and unload."""

from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tornado.aux_cloud.api import AuxAuthError, AuxNetworkError
from custom_components.tornado.aux_cloud.api.models import DeviceUpdate
from custom_components.tornado.const import CONF_EMAIL, CONF_PASSWORD, DOMAIN
from custom_components.tornado.coordinator import (
    FALLBACK_SCAN_INTERVAL,
    TOPOLOGY_SCAN_INTERVAL,
    AuxCloudCoordinator,
)

from .helpers import ENTRY_DATA, make_api, snapshot

DEVICE_ID = "00000000000000000000000000000001"
DEVICE = {
    "endpointId": DEVICE_ID,
    "friendlyName": "Small AC",
    "productId": "000000000000000000000000c0620000",
    "familyId": "family-1",
    "state": 1,
    "params": {
        "pwr": 0,
        "ac_mode": 1,
        "ac_mark": 0,
        "temp": 255,
        "envtemp": 276,
        "ac_vdir": 0,
        "ac_hdir": 0,
        "ac_slp": 0,
        "ecomode": 0,
    },
}
CLIMATE = "climate.tornado_ac_small_ac"


@pytest.fixture
def api() -> MagicMock:
    """Fake AUX Cloud client returned by the integration's DnaClient factory."""
    return make_api([DEVICE])


@pytest.fixture
def patched_client(api: MagicMock) -> Generator[MagicMock]:
    """Patch the client factory used by async_setup_entry."""
    with patch("custom_components.tornado.DnaClient", return_value=api) as factory:
        yield factory


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, unique_id=ENTRY_DATA[CONF_EMAIL]
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _coordinator(hass: HomeAssistant, entry: MockConfigEntry) -> AuxCloudCoordinator:
    return hass.data[DOMAIN][entry.entry_id]["coordinator"]


def _realtime_callbacks(api: MagicMock) -> tuple:
    kwargs = api.run_realtime.call_args.kwargs
    return kwargs["listener"], kwargs["connection_listener"]


async def test_setup_creates_entities_and_starts_relay(
    hass: HomeAssistant, api: MagicMock, patched_client: MagicMock
) -> None:
    """Setup scans once, creates entities and starts the push relay."""
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.LOADED
    assert patched_client.call_args.kwargs["region"] == "eu"
    api.scan_devices.assert_awaited_once()
    api.run_realtime.assert_awaited_once()

    state = hass.states.get(CLIMATE)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["temperature"] == 25.5
    assert state.attributes["current_temperature"] == 27.6

    registry = er.async_get(hass)
    unique_ids = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert f"{DEVICE_ID}_climate" in unique_ids


@pytest.mark.usefixtures("patched_client")
async def test_push_update_reaches_entity_without_http(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A relay push updates HA state without another inventory scan."""
    entry = await _setup(hass)
    listener, _ = _realtime_callbacks(api)

    listener((DeviceUpdate(DEVICE_ID, {"pwr": 1, "ac_mode": 0, "temp": 240}),))
    await hass.async_block_till_done()

    state = hass.states.get(CLIMATE)
    assert state.state == "cool"
    assert state.attributes["temperature"] == 24.0
    api.scan_devices.assert_awaited_once()
    assert _coordinator(hass, entry).data[DEVICE_ID]["params"]["pwr"] == 1


@pytest.mark.usefixtures("patched_client")
async def test_cached_subscription_does_not_replace_ambient_temperature(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A late subscription acknowledgement cannot replace a fresh room reading."""
    await _setup(hass)
    listener, _ = _realtime_callbacks(api)

    listener(
        (
            DeviceUpdate(
                DEVICE_ID, {"envtemp": 250, "pwr": 1}, available=True, cached=True
            ),
        )
    )
    await hass.async_block_till_done()

    state = hass.states.get(CLIMATE)
    assert state.attributes["current_temperature"] == 27.6
    assert state.state != STATE_OFF  # other cached values still apply

    listener((DeviceUpdate(DEVICE_ID, {"envtemp": 281}, available=True),))
    await hass.async_block_till_done()

    assert hass.states.get(CLIMATE).attributes["current_temperature"] == 28.1


@pytest.mark.usefixtures("patched_client")
async def test_relay_health_switches_polling_interval(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """Polling slows down while the relay is connected and speeds up when lost."""
    entry = await _setup(hass)
    coordinator = _coordinator(hass, entry)
    _, connection_listener = _realtime_callbacks(api)

    assert coordinator.update_interval == FALLBACK_SCAN_INTERVAL

    connection_listener(True)
    assert coordinator.websocket_connected
    assert coordinator.update_interval == TOPOLOGY_SCAN_INTERVAL

    connection_listener(False)
    await hass.async_block_till_done()
    assert not coordinator.websocket_connected
    assert coordinator.update_interval == FALLBACK_SCAN_INTERVAL
    # Losing the relay triggers an immediate authoritative refresh.
    assert api.scan_devices.await_count == 2


@pytest.mark.usefixtures("patched_client")
async def test_climate_command_goes_through_coordinator(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A climate service call sends one command and updates state at once."""
    await _setup(hass)

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": CLIMATE, "temperature": 23.5},
        blocking=True,
    )

    api.set_device_params.assert_awaited_once()
    assert api.set_device_params.call_args.args[1] == {"temp": 235}
    assert hass.states.get(CLIMATE).attributes["temperature"] == 23.5
    # No extra scan after a command.
    api.scan_devices.assert_awaited_once()


@pytest.mark.usefixtures("patched_client")
async def test_scan_picks_up_device_changes(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """The slow authoritative scan still reconciles state drift."""
    entry = await _setup(hass)
    changed = {**DEVICE, "params": {**DEVICE["params"], "pwr": 1, "ac_mode": 1}}
    api.scan_devices.return_value = snapshot([changed])

    await _coordinator(hass, entry).async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(CLIMATE).state == "heat"


@pytest.mark.usefixtures("patched_client")
async def test_network_failure_at_startup_retries(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """An unreachable cloud leaves the entry in setup-retry, not failed."""
    api.scan_devices.side_effect = AuxNetworkError("offline")
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    api.run_realtime.assert_not_called()


@pytest.mark.usefixtures("patched_client")
async def test_auth_failure_starts_reauth(hass: HomeAssistant, api: MagicMock) -> None:
    """Rejected credentials start the re-authentication flow."""
    api.is_logged_in.return_value = False
    api.login.side_effect = AuxAuthError("bad password")
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]
    assert flows[0]["step_id"] == "reauth_confirm"


@pytest.mark.usefixtures("patched_client")
async def test_reauth_flow_updates_password(
    hass: HomeAssistant, api: MagicMock
) -> None:
    """A valid new password is stored and the entry is reloaded."""
    api.is_logged_in.return_value = False
    api.login.side_effect = AuxAuthError("bad password")
    entry = await _setup(hass)
    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]

    api.login.side_effect = None
    api.is_logged_in.return_value = True
    with patch("custom_components.tornado.config_flow.DnaClient", return_value=api):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {CONF_PASSWORD: "new-secret"}
        )
        await hass.async_block_till_done()

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new-secret"
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.usefixtures("patched_client")
async def test_unload_closes_client(hass: HomeAssistant, api: MagicMock) -> None:
    """Unloading stops the relay and releases the client."""
    entry = await _setup(hass)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    api.close.assert_awaited()
    assert entry.entry_id not in hass.data[DOMAIN]


@pytest.mark.usefixtures("patched_client")
async def test_entity_names_are_short(hass: HomeAssistant) -> None:
    """Entities use has_entity_name: device name + short translated name."""
    entry = await _setup(hass)
    registry = er.async_get(hass)
    names = {
        e.entity_id: (e.has_entity_name, e.original_name)
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }

    assert names[CLIMATE] == (True, None)
    assert names["switch.tornado_ac_small_ac_warmup"] == (True, "WarmUp")
    assert names["select.tornado_ac_small_ac_off_timer"] == (True, "Off Timer")
    assert names["select.tornado_ac_small_ac_cooldown_duration"] == (
        True,
        "CoolDown Duration",
    )
    assert names["sensor.tornado_ac_small_ac_off_timer_end"] == (True, "Off Timer End")
    assert names["switch.tornado_ac_small_ac_sleep_mode"] == (True, "Sleep Mode")
    # Friendly names are composed by Home Assistant from the device name.
    assert (
        hass.states.get("switch.tornado_ac_small_ac_warmup").attributes["friendly_name"]
        == "Tornado AC Small AC WarmUp"
    )
