"""Integration tests for the CoolDown feature."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.tornado.const import DOMAIN
from custom_components.tornado.switch import TornadoCoolDownSwitch
from custom_components.tornado.select import (
    TornadoCoolDownStartingFanSelect,
    TornadoCoolDownTargetFanSelect,
    TornadoCoolDownDurationSelect,
)

# Mock device data
MOCK_DEVICE = {
    "endpointId": "test_device_id",
    "friendlyName": "Test AC",
    "params": {
        "pwr": 1,
        "ac_mode": 0,
        "ac_mark": 3,  # High fan mode
        "temp": 250,
        "envtemp": 270,
    },
}


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.data = {MOCK_DEVICE["endpointId"]: MOCK_DEVICE}
    coordinator.async_set_device_params = AsyncMock()
    return coordinator


@pytest.fixture
async def cooldown_components(
    hass: HomeAssistant, mock_coordinator: MagicMock
) -> tuple[TornadoCoolDownSwitch, TornadoCoolDownStartingFanSelect, TornadoCoolDownTargetFanSelect, TornadoCoolDownDurationSelect]:
    """Create all cooldown related components."""
    switch = TornadoCoolDownSwitch(mock_coordinator, MOCK_DEVICE)
    starting_fan_select = TornadoCoolDownStartingFanSelect(mock_coordinator, MOCK_DEVICE)
    target_fan_select = TornadoCoolDownTargetFanSelect(mock_coordinator, MOCK_DEVICE)
    duration_select = TornadoCoolDownDurationSelect(mock_coordinator, MOCK_DEVICE)
    
    # Set up Home Assistant references
    switch.hass = hass
    starting_fan_select.hass = hass
    target_fan_select.hass = hass
    duration_select.hass = hass
    
    # Set entity IDs and mock state writing
    switch.entity_id = "switch.test_ac_cooldown"
    starting_fan_select.entity_id = "select.test_ac_cooldown_starting_fan"
    target_fan_select.entity_id = "select.test_ac_cooldown_target_fan"
    duration_select.entity_id = "select.test_ac_cooldown_duration"
    
    switch.async_write_ha_state = MagicMock()
    starting_fan_select.async_write_ha_state = MagicMock()
    target_fan_select.async_write_ha_state = MagicMock()
    duration_select.async_write_ha_state = MagicMock()
    
    # Add to hass
    await switch.async_added_to_hass()
    await starting_fan_select.async_added_to_hass()
    await target_fan_select.async_added_to_hass()
    await duration_select.async_added_to_hass()
    
    return switch, starting_fan_select, target_fan_select, duration_select


class TestCoolDownIntegration:
    """Test integration between cooldown components."""

    async def test_cooldown_full_workflow(
        self, cooldown_components: tuple, mock_coordinator: MagicMock
    ) -> None:
        """Test complete cooldown workflow from configuration to completion."""
        switch, starting_fan_select, target_fan_select, duration_select = cooldown_components
        
        # Step 1: Configure cooldown settings
        await starting_fan_select.async_select_option("turbo")
        await target_fan_select.async_select_option("silent")
        await duration_select.async_select_option("10min")
        
        assert starting_fan_select.current_option == "turbo"
        assert target_fan_select.current_option == "silent"
        assert duration_select.current_option == "10min"
        
        # Step 2: Start cooldown
        with patch.object(switch, "_get_starting_fan_mode_from_select", return_value=4), \
             patch.object(switch, "_get_cooldown_duration_from_select", return_value=10), \
             patch("custom_components.tornado.switch.async_track_point_in_time") as mock_track:
            
            await switch.async_turn_on()
            
            # Verify switch state
            assert switch._cooldown_active is True
            
            # Verify starting fan mode was set
            expected_params = {"pwr": 1, "ac_mode": 0, "ac_mark": 4}
            mock_coordinator.async_set_device_params.assert_called_with(
                MOCK_DEVICE["endpointId"], expected_params
            )
            
            # Verify timer was set up
            mock_track.assert_called_once()
        
        # Step 3: Complete cooldown
        with patch.object(switch, "_get_target_fan_mode_from_select", return_value=5):
            await switch._complete_cooldown(dt_util.utcnow())
            
            # Verify target fan mode was set
            mock_coordinator.async_set_device_params.assert_called_with(
                MOCK_DEVICE["endpointId"], {"ac_mark": 5}
            )
            
            # Verify switch state reset
            assert switch._cooldown_active is False

    async def test_cooldown_configuration_affects_behavior(
        self, cooldown_components: tuple, mock_coordinator: MagicMock
    ) -> None:
        """Test that cooldown configuration affects actual behavior."""
        switch, starting_fan_select, target_fan_select, duration_select = cooldown_components
        
        # Test different configurations
        configurations = [
            ("high", "low", "5min", 3, 1, 5),
            ("turbo", "silent", "15min", 4, 5, 15),
            ("medium", "auto", "30min", 2, 0, 30),
        ]
        
        for start_fan, target_fan, duration, start_val, target_val, duration_val in configurations:
            # Configure
            await starting_fan_select.async_select_option(start_fan)
            await target_fan_select.async_select_option(target_fan)
            await duration_select.async_select_option(duration)
            
            # Start cooldown - only patch methods that are actually called during turn_on
            with patch.object(switch, "_get_starting_fan_mode_from_select", return_value=start_val), \
                 patch.object(switch, "_get_cooldown_duration_from_select", return_value=duration_val), \
                 patch("custom_components.tornado.switch.async_track_point_in_time"):
                
                # Reset mock
                mock_coordinator.async_set_device_params.reset_mock()
                
                # Start cooldown
                await switch.async_turn_on()
                
                # Verify starting fan mode was set correctly
                expected_params = {"pwr": 1, "ac_mode": 0, "ac_mark": start_val}
                mock_coordinator.async_set_device_params.assert_called_with(
                    MOCK_DEVICE["endpointId"], expected_params
                )
            
            # Complete cooldown - patch target fan mode only when it's actually called
            with patch.object(switch, "_get_target_fan_mode_from_select", return_value=target_val):
                await switch._complete_cooldown(dt_util.utcnow())
                
                # Verify target fan mode was set correctly
                mock_coordinator.async_set_device_params.assert_called_with(
                    MOCK_DEVICE["endpointId"], {"ac_mark": target_val}
                )
