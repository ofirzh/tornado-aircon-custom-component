"""Platform for Tornado AC sensor integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import AuxCloudCoordinator
    from .timer import OffTimerManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tornado sensor platform."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: AuxCloudCoordinator = entry_data["coordinator"]
    timers: OffTimerManager = entry_data["off_timers"]

    async_add_entities(
        TornadoOffTimerEndSensor(coordinator, timers, device)
        for device in (coordinator.data or {}).values()
    )


class TornadoOffTimerEndSensor(SensorEntity):
    """When the off timer will turn the AC off (empty when no timer runs)."""

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:timer-off-outline"

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        timers: OffTimerManager,
        device: dict,
    ) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._timers = timers
        self._device_id = device["endpointId"]
        # Keeps the unique_id (and entity_id) of the former remaining-minutes sensor.
        self._attr_unique_id = f"{device['endpointId']}_off_timer"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }
        self._attr_name = f"Tornado AC {device.get('friendlyName')} Off Timer End"
        self._attr_translation_key = f"{DOMAIN}_off_timer_end"

    @property
    def available(self) -> bool:
        """Return whether the device is known to the coordinator."""
        return self._coordinator.get_device(self._device_id) is not None

    @property
    def native_value(self) -> datetime | None:
        """Return the turn-off time of the running timer."""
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
