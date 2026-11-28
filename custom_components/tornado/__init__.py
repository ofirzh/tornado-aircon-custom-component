# __init__.py
"""The AUX AC integration."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .aux_cloud import DnaClient
from .const import CONF_EMAIL, CONF_PASSWORD, CONF_REGION, DOMAIN
from .coordinator import AuxCloudCoordinator
from .utils import find_entity_by_unique_id

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
]
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up AUX AC from a config entry."""
    if not entry.data.get(CONF_EMAIL) or not entry.data.get(CONF_PASSWORD):
        msg = "Missing required credentials for AUX Cloud"
        raise ConfigEntryAuthFailed(msg)

    client = DnaClient(
        region=entry.data.get(CONF_REGION, "eu"),
        session=async_get_clientsession(hass),
    )
    coordinator = AuxCloudCoordinator(hass, client, config_entry=entry)

    # Logs in and runs the first authoritative inventory scan; raises
    # ConfigEntryNotReady / ConfigEntryAuthFailed so HA retries or re-auths.
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
    }

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except (asyncio.CancelledError, Exception):
        await coordinator.async_close()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise

    # Start the push relay only after every platform has subscribed.
    coordinator.start_realtime()

    _async_register_services(hass)
    return True


def _async_register_services(hass: HomeAssistant) -> None:  # noqa: PLR0915
    """Register the timer and CoolDown services."""

    def get_timer_entity(entity_id: str) -> Any:
        """Get timer entity by entity_id."""
        entity_registry = er.async_get(hass)
        entity_entry = entity_registry.async_get(entity_id)

        if entity_entry and entity_entry.platform == DOMAIN:
            # Use shared utility to find entity by unique_id
            return find_entity_by_unique_id(
                hass, entity_entry.unique_id, "async_set_timer"
            )
        return None

    async def handle_set_timer(call: ServiceCall) -> None:
        """Handle set timer service call."""
        entity_id = call.data.get("entity_id")
        _LOGGER.debug("Setting timer for entity %s", entity_id)
        entity = get_timer_entity(entity_id)
        if entity:
            await entity.async_turn_on()
        else:
            _LOGGER.error("Timer entity not found: %s", entity_id)

    async def handle_cancel_timer(call: ServiceCall) -> None:
        """Handle cancel timer service call."""
        entity_id = call.data.get("entity_id")
        _LOGGER.debug("Handling cancel timer service call for entity %s", entity_id)
        entity = get_timer_entity(entity_id)
        if entity:
            await entity.async_turn_off()
        else:
            _LOGGER.error("Timer entity not found: %s", entity_id)

    def get_cooldown_entity(entity_id: str) -> Any:
        """Get cooldown entity by entity_id."""
        entity_registry = er.async_get(hass)
        entity_entry = entity_registry.async_get(entity_id)

        if entity_entry and entity_entry.platform == DOMAIN:
            # Use shared utility to find entity by unique_id
            return find_entity_by_unique_id(
                hass, entity_entry.unique_id, "_cooldown_active"
            )
        return None

    async def handle_start_cooldown(call: ServiceCall) -> None:
        """Handle start cooldown service call."""
        entity_id = call.data.get("entity_id")

        _LOGGER.debug("Handling start cooldown service call for entity %s ", entity_id)

        entity = get_cooldown_entity(entity_id)
        if entity:
            await entity.async_turn_on()
        else:
            _LOGGER.error("CoolDown entity not found: %s", entity_id)

    async def handle_cancel_cooldown(call: ServiceCall) -> None:
        """Handle cancel cooldown service call."""
        entity_id = call.data.get("entity_id")
        _LOGGER.debug("Handling cancel cooldown service call for entity %s", entity_id)

        entity = get_cooldown_entity(entity_id)
        if entity:
            await entity.async_turn_off()
        else:
            _LOGGER.error("CoolDown entity not found: %s", entity_id)

    hass.services.async_register(DOMAIN, "set_timer", handle_set_timer)
    hass.services.async_register(DOMAIN, "cancel_timer", handle_cancel_timer)
    hass.services.async_register(DOMAIN, "start_cooldown", handle_start_cooldown)
    hass.services.async_register(DOMAIN, "cancel_cooldown", handle_cancel_cooldown)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # Unregister services
    hass.services.async_remove(DOMAIN, "set_timer")
    hass.services.async_remove(DOMAIN, "cancel_timer")
    hass.services.async_remove(DOMAIN, "start_cooldown")
    hass.services.async_remove(DOMAIN, "cancel_cooldown")

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, {})
        coordinator: AuxCloudCoordinator | None = entry_data.get("coordinator")
        if coordinator is not None:
            await coordinator.async_close()
    return unload_ok
