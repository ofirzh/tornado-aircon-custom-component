"""Shared helpers for Tornado integration tests."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tornado.aux_cloud.api.models import InventorySnapshot
from custom_components.tornado.const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
    DOMAIN,
)
from custom_components.tornado.coordinator import AuxCloudCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

ENTRY_DATA = {
    CONF_EMAIL: "user@example.com",
    CONF_PASSWORD: "secret",
    CONF_REGION: "eu",
}


def snapshot(
    devices: list[dict[str, Any]], *, complete: bool = True
) -> InventorySnapshot:
    """Build an inventory scan result from plain device dicts."""
    return InventorySnapshot(tuple(copy.deepcopy(devices)), complete=complete)


def make_api(devices: list[dict[str, Any]]) -> MagicMock:
    """Return a fake AUX Cloud client implementing the AuxCloudClient contract."""
    api = MagicMock()
    api.user_id = "user-1"
    api.is_logged_in = MagicMock(return_value=True)
    api.login = AsyncMock()
    api.scan_devices = AsyncMock(return_value=snapshot(devices))
    api.set_device_params = AsyncMock(return_value={})
    api.get_device_params = AsyncMock(return_value={"pwr": 1})
    api.run_realtime = AsyncMock()
    api.update_realtime_devices = AsyncMock()
    api.close = AsyncMock()
    return api


async def make_coordinator(hass: HomeAssistant, api: MagicMock) -> AuxCloudCoordinator:
    """Create a coordinator bound to a mock config entry and run its first scan."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, unique_id=ENTRY_DATA[CONF_EMAIL]
    )
    entry.add_to_hass(hass)
    coordinator = AuxCloudCoordinator(hass, api, config_entry=entry)
    await coordinator.async_refresh()
    return coordinator


def assert_sent(api: MagicMock, params: dict[str, Any]) -> None:
    """Assert exactly one command with these parameters reached the cloud client."""
    api.set_device_params.assert_called_once()
    assert api.set_device_params.call_args.args[1] == params
