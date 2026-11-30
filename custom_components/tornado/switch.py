"""Platform for Tornado AC switch integration."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import (
    SwitchEntity,
    SwitchEntityDescription,
    SwitchDeviceClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from .const import DOMAIN, COOLDOWN_DURATION_MAP
from .climate import FAN_MODE_MAP_REVERSE
from .utils import find_entity_by_unique_id

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tornado switch platform."""
    # Get the coordinator from the climate platform
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator = entry_data.get("coordinator")
    
    if not coordinator:
        _LOGGER.error("No coordinator found for switch setup")
        return

    try:
        devices = list((coordinator.data or {}).values())
        entities = []

        for device in devices:
            try:
                # Add Sleep Mode switch
                entities.append(
                    TornadoSleepModeSwitch(
                        coordinator,
                        device,
                    )
                )
                
                # Add Eco Mode switch
                entities.append(
                    TornadoEcoModeSwitch(
                        coordinator,
                        device,
                    )
                )
                
                # Add CoolDown switch (Configuration section) 
                entities.append(
                    TornadoCoolDownSwitch(
                        coordinator,
                        device,
                    )
                )
            except Exception:
                _LOGGER.exception(
                    "Error setting up switches for device %s", device.get("endpointId")
                )

        async_add_entities(entities)

    except Exception:
        _LOGGER.exception("Error setting up Tornado switch platform")


class TornadoSleepModeSwitch(CoordinatorEntity, SwitchEntity):
    """Representation of a Tornado AC Sleep Mode switch."""

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        device: dict,
    ) -> None:
        """Initialize the sleep mode switch."""
        super().__init__(coordinator)
        self._device_id = device["endpointId"]
        self._attr_unique_id = f"{device['endpointId']}_sleep_mode"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }

        # Set up switch entity attributes
        self.entity_description = SwitchEntityDescription(
            key=self._attr_unique_id,
            name=f"Tornado AC {device.get('friendlyName')} Sleep Mode",
            translation_key=f"{DOMAIN}_sleep_mode",
            device_class=SwitchDeviceClass.SWITCH,
            icon="mdi:sleep",
        )

        self._attr_name = f"Tornado AC {device.get('friendlyName')} Sleep Mode"
        self._attr_is_on = False

        _LOGGER.info("Sleep mode switch initialized for device %s", self._device_id)

    @property
    def _device(self) -> dict | None:
        """Get current device data from coordinator."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from coordinator."""
        _LOGGER.debug(
            "Handling coordinator update for sleep mode switch %s with data: %s",
            self._device_id,
            self._device,
        )

        if not self._device:
            self._attr_available = False
            self.async_write_ha_state()
            return

        try:
            device_params = self._device.get("params", {})
            
            # Update switch state based on sleep mode parameter
            self._attr_is_on = bool(device_params.get("ac_slp", 0))
            self._attr_available = True

            _LOGGER.debug(
                "Updated sleep mode switch state for %s: is_on=%s",
                self._device_id,
                self._attr_is_on,
            )

        except Exception:
            _LOGGER.exception("Error updating sleep mode switch state for %s", self._device_id)
            self._attr_available = False

        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on sleep mode."""
        try:
            _LOGGER.info("Turning on sleep mode for device %s", self._device_id)
            await self.coordinator.async_set_device_params(
                self._device_id, {"ac_slp": 1}
            )
        except Exception:
            _LOGGER.exception(
                "Error turning on sleep mode for device %s",
                self._device_id,
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off sleep mode."""
        try:
            _LOGGER.info("Turning off sleep mode for device %s", self._device_id)
            await self.coordinator.async_set_device_params(
                self._device_id, {"ac_slp": 0}
            )
        except Exception:
            _LOGGER.exception(
                "Error turning off sleep mode for device %s",
                self._device_id,
            )


class TornadoEcoModeSwitch(CoordinatorEntity, SwitchEntity):
    """Representation of a Tornado AC Eco Mode switch."""

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        device: dict,
    ) -> None:
        """Initialize the eco mode switch."""
        super().__init__(coordinator)
        self._device_id = device["endpointId"]
        self._attr_unique_id = f"{device['endpointId']}_eco_mode"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }

        # Set up switch entity attributes
        self.entity_description = SwitchEntityDescription(
            key=self._attr_unique_id,
            name=f"Tornado AC {device.get('friendlyName')} Eco Mode",
            translation_key=f"{DOMAIN}_eco_mode",
            device_class=SwitchDeviceClass.SWITCH,
            icon="mdi:leaf",
        )

        self._attr_name = f"Tornado AC {device.get('friendlyName')} Eco Mode"
        self._attr_is_on = False

        _LOGGER.info("Eco mode switch initialized for device %s", self._device_id)

    @property
    def _device(self) -> dict | None:
        """Get current device data from coordinator."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from coordinator."""
        _LOGGER.debug(
            "Handling coordinator update for eco mode switch %s with data: %s",
            self._device_id,
            self._device,
        )

        if not self._device:
            self._attr_available = False
            self.async_write_ha_state()
            return

        try:
            device_params = self._device.get("params", {})
            
            # Update switch state based on eco mode parameter
            self._attr_is_on = bool(device_params.get("ecomode", 0))
            self._attr_available = True

            _LOGGER.debug(
                "Updated eco mode switch state for %s: is_on=%s",
                self._device_id,
                self._attr_is_on,
            )

        except Exception:
            _LOGGER.exception("Error updating eco mode switch state for %s", self._device_id)
            self._attr_available = False

        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on eco mode."""
        try:
            _LOGGER.info("Turning on eco mode for device %s", self._device_id)
            await self.coordinator.async_set_device_params(
                self._device_id, {"ecomode": 1}
            )
        except Exception:
            _LOGGER.exception(
                "Error turning on eco mode for device %s",
                self._device_id,
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off eco mode."""
        try:
            _LOGGER.info("Turning off eco mode for device %s", self._device_id)
            await self.coordinator.async_set_device_params(
                self._device_id, {"ecomode": 0}
            )
        except Exception:
            _LOGGER.exception(
                "Error turning off eco mode for device %s",
                self._device_id,
            )


class TornadoCoolDownSwitch(CoordinatorEntity, SwitchEntity):
    """Representation of a Tornado AC CoolDown switch."""

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        device: dict,
    ) -> None:
        """Initialize the cooldown switch."""
        super().__init__(coordinator)
        self._device_id = device["endpointId"]
        self._attr_unique_id = f"{device['endpointId']}_cooldown"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }

        # Set up switch entity attributes
        self.entity_description = SwitchEntityDescription(
            key=self._attr_unique_id,
            name=f"Tornado AC {device.get('friendlyName')} CoolDown",
            translation_key=f"{DOMAIN}_cooldown",
            device_class=SwitchDeviceClass.SWITCH,
            icon="mdi:snowflake-thermometer",
        )

        self._attr_name = f"Tornado AC {device.get('friendlyName')} CoolDown"
        self._attr_is_on = False

        # CoolDown state management
        self._cooldown_active = False
        self._cooldown_timer_handle = None
        self._cooldown_start_time = None
        # Duration and fan modes are retrieved from select entities when needed
        
        # Store original state to restore after cooldown
        self._original_state = {}
        
        # Store the original starting fan mode used when cooldown was started
        # This prevents configuration changes from affecting active cooldown
        self._original_starting_fan_mode = None

        _LOGGER.info("CoolDown switch initialized for device %s", self._device_id)

    @property
    def entity_category(self) -> EntityCategory | None:
        """Return the entity category (Controls section)."""
        return None  # Controls section (no category)

    @property
    def _device(self) -> dict | None:
        """Get current device data from coordinator."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device_id)

    @property
    def extra_state_attributes(self) -> dict:
        """Return extra state attributes."""
        attributes = {
            "cooldown_active": self._cooldown_active,
            "cooldown_duration": self._get_cooldown_duration_from_select(),
            "starting_fan_mode": self._get_starting_fan_mode_from_select(),
            "target_fan_mode": self._get_target_fan_mode_from_select(),
        }
        
        if self._cooldown_active and self._cooldown_start_time:
            cooldown_duration = self._get_cooldown_duration_from_select()
            elapsed = (datetime.now() - self._cooldown_start_time).total_seconds()
            remaining = max(0, (cooldown_duration * 60) - elapsed)
            attributes.update({
                "cooldown_start_time": self._cooldown_start_time.isoformat(),
                "remaining_seconds": int(remaining),
                "remaining_minutes": int(remaining / 60) + (1 if remaining % 60 > 0 else 0),
            })
            
        return attributes

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from coordinator."""
        _LOGGER.debug(
            "Handling coordinator update for cooldown switch %s with data: %s",
            self._device_id,
            self._device,
        )

        if not self._device:
            self._attr_available = False
            if self._cooldown_active:
                _LOGGER.info("Device unavailable - cancelling CoolDown for %s", self._device_id)
                self.hass.async_create_task(self._cancel_cooldown())
            self.async_write_ha_state()
            return

        try:
            device_params = self._device.get("params", {})
            
            # SAFETY CHECK 1: AC turned off during cooldown
            if not device_params.get("pwr", 0):
                if self._cooldown_active:
                    _LOGGER.info("AC turned off - cancelling CoolDown for %s", self._device_id)
                    self.hass.async_create_task(self._cancel_cooldown())
                self._attr_available = True
                self.async_write_ha_state()
                return

            # SAFETY CHECK 2: User changed AC settings during cooldown (not configuration)
            if self._cooldown_active:
                current_mode = device_params.get("ac_mode", 0)
                current_fan = device_params.get("ac_mark", 0)
                current_power = device_params.get("pwr", 0)
                
                # Get the ORIGINAL starting fan mode that was used when cooldown started
                # We store this when cooldown starts to avoid configuration changes affecting active cooldown
                original_starting_fan = getattr(self, '_original_starting_fan_mode', None)
                if original_starting_fan is None:
                    # Fallback: use current starting fan mode if we don't have the original
                    original_starting_fan = self._get_starting_fan_mode_from_select()
                
                # Expected state during cooldown: Cool mode (0) + ORIGINAL starting fan mode + Power on (1)
                expected_state = (
                    current_power == 1 and 
                    current_mode == 0 and 
                    current_fan == original_starting_fan
                )
                
                if not expected_state:
                    _LOGGER.info(
                        "User changed AC hardware settings (pwr:%s, mode:%s, fan:%s, expected_original_fan:%s) - cancelling CoolDown for %s",
                        current_power, current_mode, current_fan, original_starting_fan, self._device_id
                    )
                    self.hass.async_create_task(self._cancel_cooldown())

            self._attr_available = True

            _LOGGER.debug(
                "Updated cooldown switch state for %s: is_on=%s, active=%s",
                self._device_id,
                self._attr_is_on,
                self._cooldown_active,
            )

        except Exception:
            _LOGGER.exception("Error updating cooldown switch state for %s", self._device_id)
            self._attr_available = False

        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on cooldown mode."""
        try:
            # Get current configuration from select entities
            starting_fan_mode = self._get_starting_fan_mode_from_select()
            target_fan_mode = self._get_target_fan_mode_from_select()
            cooldown_duration = self._get_cooldown_duration_from_select()

            _LOGGER.info("Starting CoolDown for device %s, using starting fan mode %s, will switch to fan mode %s in %d minutes",
                          self._device_id, starting_fan_mode, target_fan_mode, cooldown_duration)

            # Cancel any existing cooldown first
            if self._cooldown_active:
                await self._cancel_cooldown()
            
            # Store current state to restore later AND the original starting fan mode
            if self._device:
                device_params = self._device.get("params", {})
                self._original_state = {
                    "ac_mark": device_params.get("ac_mark", 1),  # Default to low if unknown
                    "was_on": bool(device_params.get("pwr", 0)),
                }
            
            # Store the starting fan mode that will be used for this cooldown session
            # This prevents configuration changes from affecting the active cooldown
            self._original_starting_fan_mode = starting_fan_mode
            
            # Step 1: Turn on AC, set to Cool mode with configurable starting fan
            cooldown_params = {
                "pwr": 1,                    # Turn on AC
                "ac_mode": 0,                # Cool mode
                "ac_mark": starting_fan_mode, # Configurable starting fan mode
            }
            
            await self.coordinator.async_set_device_params(
                self._device_id, cooldown_params
            )
            
            # Step 2: Set up cooldown timer
            self._cooldown_active = True
            self._attr_is_on = True
            self._cooldown_start_time = datetime.now()
            
            # Schedule transition to target fan mode
            end_time = dt_util.utcnow() + timedelta(minutes=cooldown_duration)
            self._cooldown_timer_handle = async_track_point_in_time(
                self.hass,
                self._complete_cooldown,
                end_time
            )
            
            _LOGGER.info(
                "CoolDown started for %s - using starting fan mode %s, will switch to fan mode %s in %d minutes",
                self._device_id,
                starting_fan_mode,
                target_fan_mode,
                cooldown_duration
            )
            
            self.async_write_ha_state()
            
        except Exception:
            _LOGGER.exception(
                "Error starting cooldown for device %s",
                self._device_id,
            )
            await self._cancel_cooldown()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off cooldown mode."""
        try:
            _LOGGER.info("Manually stopping CoolDown for device %s", self._device_id)
            await self._cancel_cooldown()
        except Exception:
            _LOGGER.exception(
                "Error stopping cooldown for device %s",
                self._device_id,
            )

    async def _cancel_cooldown(self) -> None:
        """Cancel the active cooldown and cleanup."""
        try:
            if self._cooldown_timer_handle:
                self._cooldown_timer_handle()
                self._cooldown_timer_handle = None
            
            self._cooldown_active = False
            self._attr_is_on = False
            self._cooldown_start_time = None
            # Clear the stored original starting fan mode
            self._original_starting_fan_mode = None
            
            _LOGGER.info("CoolDown cancelled for device %s", self._device_id)
            self.async_write_ha_state()
            
        except Exception:
            _LOGGER.exception("Error cancelling cooldown for device %s", self._device_id)

    async def _complete_cooldown(self, now) -> None:
        """Complete the cooldown by switching to target fan mode."""
        try:
            # Get current target fan mode from select
            target_fan_mode = self._get_target_fan_mode_from_select()
            
            _LOGGER.info(
                "CoolDown timer expired for %s - switching to fan mode %s",
                self._device_id,
                target_fan_mode
            )
            
            # Switch to target fan mode (keeping Cool mode and AC on)
            completion_params = {
                "ac_mark": target_fan_mode,  # Switch to target fan mode
            }

            # Mark cooldown inactive first: the coordinator publishes the new fan
            # mode optimistically, and the safety check must not treat our own
            # transition as a manual change.
            self._cooldown_active = False
            await self.coordinator.async_set_device_params(
                self._device_id, completion_params
            )

            # Mark cooldown as complete
            self._attr_is_on = False
            self._cooldown_start_time = None
            # Clear the stored original starting fan mode
            self._original_starting_fan_mode = None
            
            _LOGGER.info("CoolDown completed for device %s", self._device_id)
            self.async_write_ha_state()
            
        except Exception:
            _LOGGER.exception("Error completing cooldown for device %s", self._device_id)
            await self._cancel_cooldown()

    def _get_starting_fan_select(self):
        """Get the starting fan select entity for this device."""
        starting_fan_unique_id = f"{self._device_id}_cooldown_starting_fan"
        return find_entity_by_unique_id(self.hass, starting_fan_unique_id, "current_option")

    def _get_target_fan_select(self):
        """Get the target fan select entity for this device."""
        target_fan_unique_id = f"{self._device_id}_cooldown_target_fan"
        return find_entity_by_unique_id(self.hass, target_fan_unique_id, "current_option")

    def _get_starting_fan_mode_from_select(self) -> int:
        """Get starting fan mode from select entity."""
        starting_fan_select = self._get_starting_fan_select()
        if starting_fan_select and hasattr(starting_fan_select, 'current_option'):
            return FAN_MODE_MAP_REVERSE.get(starting_fan_select.current_option, 4)  # Default to turbo
        return 4  # Default to turbo if select not found

    def _get_target_fan_mode_from_select(self) -> int:
        """Get target fan mode from select entity."""
        target_fan_select = self._get_target_fan_select()
        if target_fan_select and hasattr(target_fan_select, 'current_option'):
            return FAN_MODE_MAP_REVERSE.get(target_fan_select.current_option, 5)  # Default to silent
        return 5  # Default to silent if select not found

    def _get_cooldown_duration_from_select(self) -> int:
        """Get cooldown duration from select entity."""
        cooldown_duration_unique_id = f"{self._device_id}_cooldown_duration"
        entity = find_entity_by_unique_id(self.hass, cooldown_duration_unique_id, "current_option")
        
        if entity and entity.current_option:
            return COOLDOWN_DURATION_MAP.get(entity.current_option, 5)  # Default to 5 minutes
        
        return 5  # Default to 5 minutes if select not found

    async def async_will_remove_from_hass(self) -> None:
        """Clean up when entity is removed."""
        if self._cooldown_timer_handle:
            self._cooldown_timer_handle.cancel()
            self._cooldown_timer_handle = None
