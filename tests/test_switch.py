"""Tests for the Enode solar-charging switch."""

from unittest.mock import MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.frank_energie.const import (
    DATA_ENODE_CHARGERS,
    DATA_ENODE_VEHICLES,
    DOMAIN,
)
from custom_components.frank_energie.switch import (
    FrankEnergieEnodeSolarChargingSwitch,
)


@pytest.mark.parametrize(
    ("enabled", "expected"), [(True, True), (False, False), (None, None)]
)
def test_solar_switch_state(
    mock_coordinator, create_mock_vehicle, enabled: object, expected: bool | None
) -> None:
    """The switch mirrors isSolarChargingEnabled; unknown stays unknown."""
    vehicle = create_mock_vehicle(
        brand="Tesla",
        model="Model 3",
        charge_settings_kwargs={"is_solar_charging_enabled": enabled},
    )
    mock_coordinator.data = {DATA_ENODE_VEHICLES: MagicMock(vehicles=[vehicle])}
    entity = FrankEnergieEnodeSolarChargingSwitch(mock_coordinator, "veh_123", True)

    assert entity.is_on is expected
    assert entity.unique_id == f"{DOMAIN}_veh_123_solar_charging"
    assert entity.device_info["name"] == "Tesla Model 3"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "value"), [("async_turn_on", True), ("async_turn_off", False)]
)
async def test_solar_switch_turn(
    mock_coordinator, create_mock_charger, method: str, value: bool
) -> None:
    """Turning the switch sends the flag for a charger and refreshes."""
    mock_coordinator.data = {
        DATA_ENODE_CHARGERS: MagicMock(chargers=[create_mock_charger()])
    }
    mock_coordinator.async_update_enode_charge_settings.return_value = True
    entity = FrankEnergieEnodeSolarChargingSwitch(mock_coordinator, "chg_123", False)
    entity.async_write_ha_state = MagicMock()

    await getattr(entity, method)()

    mock_coordinator.async_update_enode_charge_settings.assert_awaited_once_with(
        "chg_123", False, {"isSolarChargingEnabled": value}
    )
    mock_coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_solar_switch_failure(mock_coordinator, create_mock_vehicle) -> None:
    """A rejected update raises a translated error."""
    mock_coordinator.data = {
        DATA_ENODE_VEHICLES: MagicMock(vehicles=[create_mock_vehicle()])
    }
    mock_coordinator.async_update_enode_charge_settings.return_value = False
    entity = FrankEnergieEnodeSolarChargingSwitch(mock_coordinator, "veh_123", True)

    with pytest.raises(HomeAssistantError) as err:
        await entity.async_turn_on()

    assert err.value.translation_key == "charge_settings_update_failed"
    mock_coordinator.async_request_refresh.assert_not_awaited()
