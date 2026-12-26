"""Platform for Tornado AC sensor integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN
from .timer import TIMER_PROFILES

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import AuxCloudCoordinator
    from .timer import PowerTimerManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tornado sensor platform."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: AuxCloudCoordinator = entry_data["coordinator"]

    async_add_entities(
        TornadoTimerEndSensor(coordinator, entry_data[profile.store_key], device)
        for device in (coordinator.data or {}).values()
        for profile in TIMER_PROFILES
    )


class TornadoTimerEndSensor(SensorEntity):
    """When the off/on timer will switch the AC (empty when no timer runs)."""

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        timers: PowerTimerManager,
        device: dict,
    ) -> None:
        """Initialize the sensor."""
        key = timers.profile.key
        self._attr_icon = (
            "mdi:timer-play-outline"
            if timers.profile.power
            else "mdi:timer-off-outline"
        )
        self._coordinator = coordinator
        self._timers = timers
        self._device_id = device["endpointId"]
        # Keeps the unique_id (and entity_id) of the former remaining-minutes sensor.
        self._attr_unique_id = f"{device['endpointId']}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }
        self._attr_has_entity_name = True
        self._attr_translation_key = f"{DOMAIN}_{key}_end"

    @property
    def available(self) -> bool:
        """Return whether the device is known to the coordinator."""
        return self._coordinator.get_device(self._device_id) is not None

    @property
    def native_value(self) -> datetime | None:
        """Return the end time of the running timer."""
        timer = self._timers.get(self._device_id)
        return timer.end if timer else None

    async def async_added_to_hass(self) -> None:
        """Follow timer changes."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._timers.signal(self._device_id),
                self.async_write_ha_state,
            )
        )
        # Availability follows the device in coordinator data.
        self.async_on_remove(
            self._coordinator.async_add_listener(self.async_write_ha_state)
        )
