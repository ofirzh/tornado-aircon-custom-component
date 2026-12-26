"""Platform for Tornado AC climate integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityDescription,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate.const import SWING_OFF, SWING_ON
from homeassistant.const import (
    ATTR_TEMPERATURE,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback

from .aux_cloud.devices import encode_ac_temperature_command
from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

# Map Tornado modes to Home Assistant modes (updated to match remote)
HVAC_MODE_MAP = {
    0: HVACMode.COOL,
    1: HVACMode.HEAT,
    2: HVACMode.DRY,
    3: HVACMode.FAN_ONLY,
    4: HVACMode.AUTO,
}

# Reverse mapping for setting device params
HVAC_MODE_MAP_REVERSE = {v: k for k, v in HVAC_MODE_MAP.items()}

# Map Tornado fan modes to Home Assistant fan modes
FAN_MODE_MAP = {
    0: "auto",
    1: "low",
    2: "medium",
    3: "high",
    4: "turbo",
    5: "silent",
}

FAN_MODE_MAP_REVERSE = {v: k for k, v in FAN_MODE_MAP.items()}

# Available swing modes
SWING_MODES = [SWING_OFF, SWING_ON]

# Parameter validation
PARAMETER_VALIDATION = {
    "ac_vdir": {"type": int, "range": (0, 1), "required": False},
    "ac_hdir": {"type": int, "range": (0, 1), "required": False},
    "ac_mark": {"type": int, "range": (0, 5), "required": True},  # Fan modes
    "ac_mode": {"type": int, "range": (0, 4), "required": True},
    "ac_slp": {"type": int, "range": (0, 1), "required": True},
    "pwr": {"type": int, "range": (0, 1), "required": True},
    "ac_astheat": {"type": int, "range": (0, 1), "required": True},
    "ecomode": {"type": int, "range": (0, 1), "required": True},
    "ac_clean": {"type": int, "range": (0, 1), "required": False},
    "ac_health": {"type": int, "range": (0, 1), "required": False},
    "scrdisp": {"type": int, "range": (0, 1), "required": False},
    "mldprf": {"type": int, "range": (0, 1), "required": False},
    "pwrlimitswitch": {"type": int, "range": (0, 1), "required": False},
    "pwrlimit": {"type": int, "range": (0, 100), "required": False},
    "comfwind": {"type": int, "range": (0, 1), "required": True},
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tornado climate platform."""
    # Get the coordinator from the domain data (created in __init__.py)
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator = entry_data["coordinator"]

    _LOGGER.info("Climate platform using coordinator from __init__.py")

    try:
        devices = list((coordinator.data or {}).values())
        entities = []

        for device in devices:
            try:
                entities.append(
                    TornadoClimateEntity(
                        hass,
                        coordinator,
                        device,
                    )
                )
            except Exception:
                _LOGGER.exception(
                    "Error setting up device %s", device.get("endpointId")
                )

        async_add_entities(entities)

    except Exception:
        _LOGGER.exception("Error setting up Tornado climate platform")


class TornadoClimateEntity(ClimateEntity):
    """Representation of a Tornado AC Climate device."""

    # State arrives from the coordinator (relay push + slow scan); never poll.
    _attr_should_poll = False

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: AuxCloudCoordinator,
        device: dict,
        *_: Any,  # Using *_ to ignore additional arguments like config_entry
    ) -> None:
        """Initialize the climate device."""
        super().__init__()
        self.hass = hass
        self._coordinator = coordinator
        self._device_id = device["endpointId"]
        self._attr_unique_id = f"{device['endpointId']}_climate"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }

        self._attr_supported_features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.FAN_MODE
            | ClimateEntityFeature.SWING_MODE
            | ClimateEntityFeature.SWING_HORIZONTAL_MODE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )

        # Set available modes and temperature limits
        self._attr_hvac_modes = [*list(HVAC_MODE_MAP.values()), HVACMode.OFF]
        self._attr_hvac_mode = HVACMode.OFF
        self._attr_fan_modes = list(FAN_MODE_MAP.values())
        self._attr_fan_mode = FAN_MODE_MAP[0]
        self._attr_swing_modes = SWING_MODES
        self._attr_swing_horizontal_modes = SWING_MODES
        self._attr_min_temp = 16
        self._attr_max_temp = 32

        # Initialize other attributes
        self._attr_native_current_temperature = None
        self._attr_native_target_temperature = None
        self._attr_native_temperature_unit = UnitOfTemperature.CELSIUS
        self._attr_swing_mode = None
        self._attr_swing_horizontal_mode = None
        self._attr_hvac_action = HVACAction.OFF
        self._attr_available = False
        # Named after the device (no entity name of its own).
        self._attr_has_entity_name = True
        self._attr_name = None
        self.entity_description = ClimateEntityDescription(
            key=self._attr_unique_id,
            translation_key=DOMAIN,
        )

        _LOGGER.info("Entity initialized for device %s", self._device_id)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self._coordinator.last_update_success and self._device is not None

    @property
    def _device(self) -> dict | None:
        """Get current device data from coordinator."""
        if not self._coordinator.data:
            return None
        return self._coordinator.data.get(self._device_id)

    @property
    def icon(self) -> str:
        """Return the icon to use in the frontend."""
        return "mdi:air-conditioner"

    @property
    def device_info(self) -> dict:
        """Return device specific attributes."""
        return self._attr_device_info

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the mode the AC resumes when it is only powered on."""
        params = (self._device or {}).get("params") or {}
        return {"last_hvac_mode": HVAC_MODE_MAP.get(params.get("ac_mode"))}

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._coordinator.async_add_listener(self._handle_coordinator_update)
        )
        self._handle_coordinator_update()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from coordinator."""
        _LOGGER.debug(
            "Handling coordinator update for device %s with data: %s",
            self._device_id,
            self._device,
        )

        if not self._device:
            self._attr_available = False
            self.async_write_ha_state()
            return

        try:
            device_params = self._device.get("params", {})

            # Update power and HVAC mode/action
            if not device_params.get("pwr", 0):
                self._attr_hvac_mode = HVACMode.OFF
                self._attr_hvac_action = HVACAction.OFF
            else:
                self._attr_hvac_mode = HVAC_MODE_MAP.get(
                    device_params.get("ac_mode", 0), HVACMode.OFF
                )
                self._attr_hvac_action = {
                    HVACMode.COOL: HVACAction.COOLING,
                    HVACMode.HEAT: HVACAction.HEATING,
                    HVACMode.DRY: HVACAction.DRYING,
                    HVACMode.FAN_ONLY: HVACAction.FAN,
                    HVACMode.AUTO: HVACAction.IDLE,
                }.get(self._attr_hvac_mode, HVACAction.IDLE)

            # Update other attributes
            self._attr_fan_mode = FAN_MODE_MAP.get(
                device_params.get("ac_mark", 0), "auto"
            )
            self._attr_native_target_temperature = device_params.get("temp", 0) / 10
            self._attr_native_current_temperature = device_params.get("envtemp", 0) / 10
            # Update vertical and horizontal swing independently
            v_dir = device_params.get("ac_vdir", 0)
            h_dir = device_params.get("ac_hdir", 0)
            self._attr_swing_mode = SWING_ON if v_dir else SWING_OFF
            self._attr_swing_horizontal_mode = SWING_ON if h_dir else SWING_OFF

            self._attr_available = True

            _LOGGER.debug(
                "Updated state for %s: mode=%s, action=%s, fan=%s, temp=%s, envtemp=%s",
                self._device_id,
                self._attr_hvac_mode,
                self._attr_hvac_action,
                self._attr_fan_mode,
                self._attr_native_target_temperature,
                self._attr_native_current_temperature,
            )

        except Exception:
            _LOGGER.exception("Error updating state for %s", self._device_id)
            self._attr_available = False

        self.async_write_ha_state()

    async def _set_device_params(self, params: dict) -> None:
        """Set device parameters and handle any errors."""
        try:
            await self._coordinator.async_set_device_params(self._device_id, params)
        except Exception:
            _LOGGER.exception(
                "Error setting parameters for %s",
                self._device.get("endpointId", "Unknown"),
            )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is None:
            _LOGGER.info(
                "No temperature provided for %s %s",
                self._device.get("endpointId"),
                kwargs,
            )
            return

        _LOGGER.info(
            "Setting temperature to %s for %s", temp, self._device.get("endpointId")
        )
        await self._set_device_params(
            encode_ac_temperature_command(self._device, float(temp))
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target hvac mode."""
        _LOGGER.info(
            "Setting HVAC mode to %s for %s",
            hvac_mode,
            self._device.get("endpointId", "Unknown"),
        )
        params = (
            {"pwr": 0}
            if hvac_mode == HVACMode.OFF
            else {"pwr": 1, "ac_mode": HVAC_MODE_MAP_REVERSE.get(hvac_mode, 4)}
        )
        await self._set_device_params(params)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Set new target fan mode."""
        _LOGGER.info(
            "Setting fan mode (ac_mark) to %s for %s",
            fan_mode,
            self._device.get("endpointId", "Unknown"),
        )
        await self._set_device_params(
            {"ac_mark": FAN_MODE_MAP_REVERSE.get(fan_mode, 1)}
        )

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        """Set vertical swing mode."""
        device_id = self._device.get("endpointId", "Unknown")
        _LOGGER.info("Setting vertical swing mode to %s for %s", swing_mode, device_id)
        await self._set_device_params({"ac_vdir": 1 if swing_mode == SWING_ON else 0})

    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        """Set horizontal swing mode."""
        device_id = self._device.get("endpointId", "Unknown")
        _LOGGER.info(
            "Setting horizontal swing mode to %s for %s",
            swing_horizontal_mode,
            device_id,
        )
        await self._set_device_params(
            {"ac_hdir": 1 if swing_horizontal_mode == SWING_ON else 0}
        )

    async def async_turn_on(self) -> None:
        """Turn the device on."""
        _LOGGER.info("Turning on %s", self._device.get("endpointId", "Unknown"))
        await self._set_device_params({"pwr": 1})

    async def async_turn_off(self) -> None:
        """Turn the device off."""
        _LOGGER.info("Turning off %s", self._device.get("endpointId", "Unknown"))
        await self._set_device_params({"pwr": 0})

    if not hasattr(ClimateEntity, "native_current_temperature"):
        # Home Assistant < 2026.11 has no native temperature API on climate
        # entities: expose the native values under the legacy names.

        @property
        def temperature_unit(self) -> str:
            """Return the unit the entity reports temperatures in."""
            return self._attr_native_temperature_unit

        @property
        def current_temperature(self) -> float | None:
            """Return the current temperature."""
            return self._attr_native_current_temperature

        @property
        def target_temperature(self) -> float | None:
            """Return the target temperature."""
            return self._attr_native_target_temperature
