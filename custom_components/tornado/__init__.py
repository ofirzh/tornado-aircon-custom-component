# __init__.py
"""The AUX AC integration."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_extract_entity_ids

from .aux_cloud import DnaClient
from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
    DOMAIN,
    OFF_TIMER_DURATION_MAP,
)
from .coordinator import AuxCloudCoordinator
from .timer import OffTimerManager
from .utils import find_entity_by_unique_id

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall
    from homeassistant.helpers.typing import ConfigType

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
]
_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_FILENAME = "tornado-ac-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"

ATTR_DURATION = "duration"
CANCEL_TIMER_SCHEMA = cv.make_entity_service_schema({})
SET_TIMER_SCHEMA = cv.make_entity_service_schema(
    {vol.Required(ATTR_DURATION): vol.In(list(OFF_TIMER_DURATION_MAP))}
)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Serve the Tornado AC dashboard card and load it in the frontend."""
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve frontend/tornado-ac-card.js and add it to every dashboard."""
    path = Path(__file__).parent / "frontend" / CARD_FILENAME

    def _digest() -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:8]

    # Content hash in the URL so browsers pick up a new card after a deploy.
    version = await hass.async_add_executor_job(_digest)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=True)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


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

    off_timers = OffTimerManager(hass, entry, coordinator)
    await off_timers.async_load()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
        "off_timers": off_timers,
    }

    _async_remove_legacy_entities(hass, entry)

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except (asyncio.CancelledError, Exception):
        await coordinator.async_close()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise

    # Start the push relay only after every platform has subscribed.
    coordinator.start_realtime()
    off_timers.async_start()

    _async_register_services(hass)
    return True


def _async_register_services(hass: HomeAssistant) -> None:
    """Register the timer and CoolDown services."""

    async def handle_set_timer(call: ServiceCall) -> None:
        """Start the off timer of the targeted air conditioners."""
        for timers, endpoint_id in await _async_off_timer_targets(hass, call):
            await timers.async_set(endpoint_id, call.data[ATTR_DURATION])

    async def handle_cancel_timer(call: ServiceCall) -> None:
        """Cancel the off timer of the targeted air conditioners."""
        for timers, endpoint_id in await _async_off_timer_targets(hass, call):
            await timers.async_cancel(endpoint_id)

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

    hass.services.async_register(
        DOMAIN, "set_timer", handle_set_timer, schema=SET_TIMER_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, "cancel_timer", handle_cancel_timer, schema=CANCEL_TIMER_SCHEMA
    )
    hass.services.async_register(DOMAIN, "start_cooldown", handle_start_cooldown)
    hass.services.async_register(DOMAIN, "cancel_cooldown", handle_cancel_cooldown)


@callback
def _async_remove_legacy_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove entities of features that no longer exist."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        # The off timer switch was merged into the off timer select.
        if entity.domain == "switch" and entity.unique_id.endswith(
            "_off_timer_control"
        ):
            _LOGGER.info("Removing legacy off timer switch %s", entity.entity_id)
            registry.async_remove(entity.entity_id)


async def _async_off_timer_targets(
    hass: HomeAssistant, call: ServiceCall
) -> list[tuple[OffTimerManager, str]]:
    """Resolve a service target (entities/devices/areas) to off timers."""
    entity_registry = er.async_get(hass)
    device_registry = dr.async_get(hass)
    device_ids = {
        entry.device_id
        for entity_id in await async_extract_entity_ids(call)
        if (entry := entity_registry.async_get(entity_id))
        and entry.platform == DOMAIN
        and entry.device_id
    }
    endpoint_ids = {
        identifier[1]
        for device_id in device_ids
        if (device := device_registry.async_get(device_id))
        for identifier in device.identifiers
        if identifier[0] == DOMAIN
    }
    managers = [
        data["off_timers"]
        for data in hass.data.get(DOMAIN, {}).values()
        if "off_timers" in data
    ]
    targets = [
        (timers, endpoint_id)
        for endpoint_id in sorted(endpoint_ids)
        for timers in managers
        if timers.manages(endpoint_id)
    ]
    if not targets:
        msg = "No Tornado air conditioner matches the service target"
        raise ServiceValidationError(msg)
    return targets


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
        off_timers: OffTimerManager | None = entry_data.get("off_timers")
        if off_timers is not None:
            await off_timers.async_unload()
        coordinator: AuxCloudCoordinator | None = entry_data.get("coordinator")
        if coordinator is not None:
            await coordinator.async_close()
    return unload_ok
