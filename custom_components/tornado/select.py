"""Platform for Tornado AC select integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory

from .boost import PROFILES
from .climate import FAN_MODE_MAP
from .const import (
    BOOST_DURATION_MAP,
    DOMAIN,
    OFF_TIMER_DURATION_MAP,
    OFF_TIMER_OPTION_OFF,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .boost import BoostManager
    from .coordinator import AuxCloudCoordinator
    from .timer import OffTimerManager

_LOGGER = logging.getLogger(__name__)

FAN_MODE_OPTIONS = list(FAN_MODE_MAP.values())


@dataclass(frozen=True, slots=True)
class BoostSettingDescription:
    """One CoolDown/WarmUp setting exposed as a select."""

    setting: str  # BoostSettings field
    suffix: str  # unique_id / translation_key suffix after the profile key
    name: str
    icon: str
    options: tuple[str, ...]


BOOST_SETTINGS = (
    BoostSettingDescription(
        "duration", "duration", "Duration", "mdi:timer-cog", tuple(BOOST_DURATION_MAP)
    ),
    BoostSettingDescription(
        "start_fan",
        "starting_fan",
        "Starting Fan",
        "mdi:fan-chevron-up",
        tuple(FAN_MODE_OPTIONS),
    ),
    BoostSettingDescription(
        "target_fan",
        "target_fan",
        "Target Fan",
        "mdi:fan-chevron-down",
        tuple(FAN_MODE_OPTIONS),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tornado select platform."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: AuxCloudCoordinator = entry_data["coordinator"]
    entities: list[SelectEntity] = []
    for device in (coordinator.data or {}).values():
        entities.append(
            TornadoOffTimerSelect(coordinator, entry_data["off_timers"], device)
        )
        entities.extend(
            TornadoBoostSettingSelect(
                coordinator, entry_data[profile.key], device, description
            )
            for profile in PROFILES
            for description in BOOST_SETTINGS
        )
    async_add_entities(entities)


class TornadoBoostSettingSelect(SelectEntity):
    """A CoolDown/WarmUp setting; changes apply to the next run."""

    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        boost: BoostManager,
        device: dict,
        description: BoostSettingDescription,
    ) -> None:
        """Initialize the setting select."""
        profile = boost.profile
        self._coordinator = coordinator
        self._boost = boost
        self._description = description
        self._device_id = device["endpointId"]
        self._attr_unique_id = (
            f"{device['endpointId']}_{profile.key}_{description.suffix}"
        )
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }
        device_name = f"Tornado AC {device.get('friendlyName')}"
        self._attr_name = f"{device_name} {profile.label} {description.name}"
        self._attr_translation_key = f"{DOMAIN}_{profile.key}_{description.suffix}"
        self._attr_icon = description.icon
        self._attr_options = list(description.options)

    @property
    def available(self) -> bool:
        """Return whether the device is known to the coordinator."""
        return self._coordinator.get_device(self._device_id) is not None

    @property
    def current_option(self) -> str:
        """Return the stored setting."""
        settings = self._boost.get_settings(self._device_id)
        return getattr(settings, self._description.setting)

    async def async_added_to_hass(self) -> None:
        """Follow setting and availability changes."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._boost.signal(self._device_id),
                self.async_write_ha_state,
            )
        )
        self.async_on_remove(
            self._coordinator.async_add_listener(self.async_write_ha_state)
        )

    async def async_select_option(self, option: str) -> None:
        """Store the new setting."""
        if option not in self._attr_options:
            msg = f"Invalid option: {option}"
            raise ValueError(msg)
        await self._boost.async_update_settings(
            self._device_id, **{self._description.setting: option}
        )


class TornadoOffTimerSelect(SelectEntity):
    """Off timer: pick a duration to start it, "off" to cancel it."""

    _attr_should_poll = False
    _attr_icon = "mdi:timer-outline"

    def __init__(
        self,
        coordinator: AuxCloudCoordinator,
        timers: OffTimerManager,
        device: dict,
    ) -> None:
        """Initialize the off timer select."""
        self._coordinator = coordinator
        self._timers = timers
        self._device_id = device["endpointId"]
        # Keeps the unique_id (and entity_id) of the former duration select.
        self._attr_unique_id = f"{device['endpointId']}_off_timer_duration"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, device["endpointId"])},
            "name": f"Tornado AC {device.get('friendlyName')}",
            "manufacturer": "Tornado",
            "model": "AUX Cloud",
        }
        self._attr_name = f"Tornado AC {device.get('friendlyName')} Off Timer"
        self._attr_translation_key = f"{DOMAIN}_off_timer"
        self._attr_options = [OFF_TIMER_OPTION_OFF, *OFF_TIMER_DURATION_MAP]

    @property
    def available(self) -> bool:
        """Return whether the device is known to the coordinator."""
        return self._coordinator.get_device(self._device_id) is not None

    @property
    def current_option(self) -> str:
        """Return the running timer's duration, or "off"."""
        timer = self._timers.get(self._device_id)
        return timer.duration if timer else OFF_TIMER_OPTION_OFF

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the turn-off time for automations."""
        timer = self._timers.get(self._device_id)
        return {"end_time": timer.end.isoformat() if timer else None}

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

    async def async_select_option(self, option: str) -> None:
        """Start or cancel the off timer."""
        if option == OFF_TIMER_OPTION_OFF:
            await self._timers.async_cancel(self._device_id)
        elif option in OFF_TIMER_DURATION_MAP:
            await self._timers.async_set(self._device_id, option)
        else:
            msg = f"Invalid off timer option: {option}"
            raise ValueError(msg)
