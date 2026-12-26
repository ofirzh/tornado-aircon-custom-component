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
from homeassistant.components.lovelace.const import LOVELACE_DATA, MODE_STORAGE
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_extract_entity_ids

from .aux_cloud import DnaClient
from .boost import PROFILES, BoostManager
from .climate import FAN_MODE_MAP_REVERSE
from .const import (
    BOOST_DURATION_MAP,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_REGION,
    DOMAIN,
    OFF_TIMER_DURATION_MAP,
)
from .coordinator import AuxCloudCoordinator
from .timer import OFF_TIMER, ON_TIMER, TIMER_PROFILES, PowerTimerManager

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
# Manager key -> service name suffix (set_... / cancel_...).
TIMER_SERVICE_SUFFIXES = {
    OFF_TIMER.store_key: "timer",
    ON_TIMER.store_key: "on_timer",
}
CANCEL_TIMER_SCHEMA = cv.make_entity_service_schema({})
BOOST_SERVICE_FIELDS = {
    "duration": "duration",
    "starting_fan_mode": "start_fan",
    "target_fan_mode": "target_fan",
}
START_BOOST_SCHEMA = cv.make_entity_service_schema(
    {
        vol.Optional("duration"): vol.In(list(BOOST_DURATION_MAP)),
        vol.Optional("starting_fan_mode"): vol.In(list(FAN_MODE_MAP_REVERSE)),
        vol.Optional("target_fan_mode"): vol.In(list(FAN_MODE_MAP_REVERSE)),
    }
)
SET_TIMER_SCHEMA = cv.make_entity_service_schema(
    {vol.Required(ATTR_DURATION): vol.In(list(OFF_TIMER_DURATION_MAP))}
)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Serve the Tornado AC dashboard card and load it in the frontend."""
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve frontend/tornado-ac-card.js and load it on every dashboard."""
    path = Path(__file__).parent / "frontend" / CARD_FILENAME

    def _digest() -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:8]

    # Content hash in the URL so browsers pick up a new card after a deploy.
    version = await hass.async_add_executor_job(_digest)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=True)]
    )
    url = f"{CARD_URL}?v={version}"
    if not await _async_register_resource(hass, url):
        add_extra_js_url(hass, url)


async def _async_register_resource(hass: HomeAssistant, url: str) -> bool:
    """
    Keep the card in the dashboard resources; return False if that isn't possible.

    The cast receiver (e.g. a Nest Hub) loads only dashboard resources, not the
    frontend's extra modules, so the card has to be a resource to render there.
    YAML-mode resources are read-only; the caller then falls back to extra modules.
    """
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != MODE_STORAGE:
        return False
    resources = lovelace.resources
    await resources.async_get_info()  # loads the stored resources
    for item in resources.async_items():
        if item["url"].split("?")[0] != CARD_URL:
            continue
        if item["url"] != url or item["type"] != "module":
            await resources.async_update_item(
                item["id"], {"res_type": "module", "url": url}
            )
        return True
    await resources.async_create_item({"res_type": "module", "url": url})
    return True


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

    timers = {
        profile.store_key: PowerTimerManager(hass, entry, coordinator, profile)
        for profile in TIMER_PROFILES
    }
    for manager in timers.values():
        await manager.async_load()
    off_timers, on_timers = timers[OFF_TIMER.store_key], timers[ON_TIMER.store_key]
    await off_timers.async_drop_superseded(on_timers)
    await on_timers.async_drop_superseded(off_timers)
    boosts = {
        profile.key: BoostManager(hass, entry, coordinator, profile)
        for profile in PROFILES
    }
    for boost in boosts.values():
        await boost.async_load()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
        **timers,
        **boosts,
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
    for manager in timers.values():
        manager.async_start()
    for boost in boosts.values():
        boost.async_start()

    _async_register_services(hass)
    return True


def _async_register_services(hass: HomeAssistant) -> None:
    """Register the timer, CoolDown and WarmUp services."""

    def timer_handlers(key: str) -> tuple:
        async def handle_set(call: ServiceCall) -> None:
            """Start the timer of the targeted air conditioners."""
            for timers, endpoint_id in await _async_targets(hass, call, key):
                await timers.async_set(endpoint_id, call.data[ATTR_DURATION])

        async def handle_cancel(call: ServiceCall) -> None:
            """Cancel the timer of the targeted air conditioners."""
            for timers, endpoint_id in await _async_targets(hass, call, key):
                await timers.async_cancel(endpoint_id)

        return handle_set, handle_cancel

    def boost_handlers(key: str) -> tuple:
        async def handle_start(call: ServiceCall) -> None:
            """Start the boost, optionally overriding the stored settings."""
            overrides = {
                setting: call.data[field]
                for field, setting in BOOST_SERVICE_FIELDS.items()
                if field in call.data
            }
            for boost, endpoint_id in await _async_targets(hass, call, key):
                await boost.async_begin(endpoint_id, overrides)

        async def handle_stop(call: ServiceCall) -> None:
            """Stop the boost early and switch to the target fan speed."""
            for boost, endpoint_id in await _async_targets(hass, call, key):
                await boost.async_stop(endpoint_id)

        return handle_start, handle_stop

    for key, suffix in TIMER_SERVICE_SUFFIXES.items():
        handle_set, handle_cancel = timer_handlers(key)
        hass.services.async_register(
            DOMAIN, f"set_{suffix}", handle_set, schema=SET_TIMER_SCHEMA
        )
        hass.services.async_register(
            DOMAIN, f"cancel_{suffix}", handle_cancel, schema=CANCEL_TIMER_SCHEMA
        )
    for profile in PROFILES:
        handle_start, handle_stop = boost_handlers(profile.key)
        hass.services.async_register(
            DOMAIN, f"start_{profile.key}", handle_start, schema=START_BOOST_SCHEMA
        )
        hass.services.async_register(
            DOMAIN, f"cancel_{profile.key}", handle_stop, schema=CANCEL_TIMER_SCHEMA
        )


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


async def _async_targets(
    hass: HomeAssistant, call: ServiceCall, manager_key: str
) -> list[tuple[Any, str]]:
    """Resolve a service target (entities/devices/areas) to (manager, AC)."""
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
        data[manager_key]
        for data in hass.data.get(DOMAIN, {}).values()
        if manager_key in data
    ]
    targets = [
        (manager, endpoint_id)
        for endpoint_id in sorted(endpoint_ids)
        for manager in managers
        if manager.manages(endpoint_id)
    ]
    if not targets:
        msg = "No Tornado air conditioner matches the service target"
        raise ServiceValidationError(msg)
    return targets


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # Unregister services
    for suffix in TIMER_SERVICE_SUFFIXES.values():
        hass.services.async_remove(DOMAIN, f"set_{suffix}")
        hass.services.async_remove(DOMAIN, f"cancel_{suffix}")
    for profile in PROFILES:
        hass.services.async_remove(DOMAIN, f"start_{profile.key}")
        hass.services.async_remove(DOMAIN, f"cancel_{profile.key}")

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, {})
        for key in (
            *(profile.store_key for profile in TIMER_PROFILES),
            *(profile.key for profile in PROFILES),
        ):
            if (manager := entry_data.get(key)) is not None:
                await manager.async_unload()
        coordinator: AuxCloudCoordinator | None = entry_data.get("coordinator")
        if coordinator is not None:
            await coordinator.async_close()
    return unload_ok
