"""Platform for Tornado AC switch integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import (
    SwitchDeviceClass,
    SwitchEntity,
    SwitchEntityDescription,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .climate import FAN_MODE_MAP_REVERSE
from .const import COOLDOWN_DURATION_MAP, DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .cooldown import CoolDownManager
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

                # Add CoolDown switch
                entities.append(
                    TornadoCoolDownSwitch(
                        coordinator,
                        entry_data["cooldown"],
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
            _LOGGER.exception(
                "Error updating sleep mode switch state for %s", self._device_id
            )
            self._attr_available = False

        self.async_write_ha_state()

    async def async_turn_on(self, **_kwargs: Any) -> None:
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

    async def async_turn_off(self, **_kwargs: Any) -> None:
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
            _LOGGER.exception(
                "Error updating eco mode switch state for %s", self._device_id
            )
            self._attr_available = False

        self.async_write_ha_state()

    async def async_turn_on(self, **_kwargs: Any) -> None:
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

    async def async_turn_off(self, **_kwargs: Any) -> None:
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


class TornadoCoolDownSwitch(SwitchEntity):
    """CoolDown: on while it runs; turning it off switches to the target speed."""

    _attr_should_poll = False
    _attr_icon = "mdi:snowflake-thermometer"

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        cooldown: CoolDownManager,
        device: dict,
    ) -> None:
        """Initialize the CoolDown switch."""
        self._coordinator = coordinator
        self._cooldown = cooldown
        self._device_id = device["endpointId"]
        self._attr_unique_id = f"{device['endpointId']}_cooldown"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }
        self._attr_name = f"Tornado AC {device.get('friendlyName')} CoolDown"
        self._attr_translation_key = f"{DOMAIN}_cooldown"

    @property
    def available(self) -> bool:
        """Return whether the device is known to the coordinator."""
        return self._coordinator.get_device(self._device_id) is not None

    @property
    def is_on(self) -> bool:
        """Return whether CoolDown is running."""
        return self._cooldown.get_run(self._device_id) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the plan (fan values as ac_mark numbers) and the end time."""
        run = self._cooldown.get_run(self._device_id)
        settings = run.settings if run else self._cooldown.get_settings(self._device_id)
        attributes: dict[str, Any] = {
            "cooldown_duration": COOLDOWN_DURATION_MAP[settings.duration],
            "starting_fan_mode": FAN_MODE_MAP_REVERSE[settings.start_fan],
            "target_fan_mode": FAN_MODE_MAP_REVERSE[settings.target_fan],
            "end_time": run.end.isoformat() if run else None,
        }
        if run:
            remaining = (run.end - dt_util.utcnow()).total_seconds()
            attributes["remaining_seconds"] = max(0, int(remaining))
        return attributes

    async def async_added_to_hass(self) -> None:
        """Follow CoolDown and device availability changes."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._cooldown.signal(self._device_id),
                self.async_write_ha_state,
            )
        )
        self.async_on_remove(
            self._coordinator.async_add_listener(self.async_write_ha_state)
        )

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Start CoolDown (turns the AC on in cool mode)."""
        await self._cooldown.async_begin(self._device_id)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop CoolDown early and switch to the target speed."""
        await self._cooldown.async_stop(self._device_id)
