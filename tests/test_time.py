"""Tests for the per-weekday Enode departure-time entities."""

from datetime import time
from unittest.mock import MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.frank_energie.const import (
    DATA_ENODE_CHARGERS,
    DATA_ENODE_VEHICLES,
    DOMAIN,
)
from custom_components.frank_energie.time import (
    DEPARTURE_TIME_DESCRIPTIONS,
    FrankEnergieEnodeDepartureTime,
)

DESCRIPTION = {
    d.key.removeprefix("departure_time_"): d for d in DEPARTURE_TIME_DESCRIPTIONS
}


def _with_vehicle(coordinator: MagicMock, vehicle: MagicMock) -> None:
    """Expose one vehicle through the coordinator data."""
    coordinator.data = {DATA_ENODE_VEHICLES: MagicMock(vehicles=[vehicle])}


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, time(0, 0)), (390, time(6, 30)), (1439, time(23, 59))],
)
def test_departure_time_value(
    mock_coordinator, create_mock_vehicle, minutes: int, expected: time
) -> None:
    """Minutes after midnight become a local time of day."""
    _with_vehicle(
        mock_coordinator,
        create_mock_vehicle(charge_settings_kwargs={"hour_saturday": minutes}),
    )
    entity = FrankEnergieEnodeDepartureTime(
        mock_coordinator, "veh_123", True, DESCRIPTION["saturday"]
    )

    assert entity.native_value == expected
    assert entity.unique_id == f"{DOMAIN}_veh_123_departure_time_saturday"
    assert entity.translation_key == "departure_time_saturday"
    assert entity.available


@pytest.mark.parametrize("minutes", [None, -1, 1440, "390", True])
def test_departure_time_invalid_upstream_value(
    mock_coordinator, create_mock_vehicle, minutes: object
) -> None:
    """Missing or out-of-range minutes give no value instead of a wrong time."""
    _with_vehicle(
        mock_coordinator,
        create_mock_vehicle(charge_settings_kwargs={"hour_monday": minutes}),
    )
    entity = FrankEnergieEnodeDepartureTime(
        mock_coordinator, "veh_123", True, DESCRIPTION["monday"]
    )

    assert entity.native_value is None


def test_departure_time_unavailable_without_device(mock_coordinator) -> None:
    """An entity whose vehicle disappeared reports unavailable."""
    mock_coordinator.data = {}
    entity = FrankEnergieEnodeDepartureTime(
        mock_coordinator, "veh_123", True, DESCRIPTION["monday"]
    )

    assert entity.native_value is None
    assert not entity.available
    assert entity.device_info["model"] == "Vehicle"


@pytest.mark.asyncio
async def test_departure_time_set_value(mock_coordinator, create_mock_vehicle) -> None:
    """Setting a time sends minutes after midnight and refreshes."""
    _with_vehicle(mock_coordinator, create_mock_vehicle())
    mock_coordinator.async_update_enode_charge_settings.return_value = True
    entity = FrankEnergieEnodeDepartureTime(
        mock_coordinator, "veh_123", True, DESCRIPTION["sunday"]
    )
    entity.async_write_ha_state = MagicMock()

    await entity.async_set_value(time(10, 15, 42))

    mock_coordinator.async_update_enode_charge_settings.assert_awaited_once_with(
        "veh_123", True, {"hourSunday": 615}
    )
    entity.async_write_ha_state.assert_called_once()
    mock_coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_departure_time_set_value_failure(
    mock_coordinator, create_mock_charger
) -> None:
    """A rejected update raises a translated error and does not refresh."""
    mock_coordinator.data = {
        DATA_ENODE_CHARGERS: MagicMock(chargers=[create_mock_charger()])
    }
    mock_coordinator.async_update_enode_charge_settings.return_value = False
    entity = FrankEnergieEnodeDepartureTime(
        mock_coordinator, "chg_123", False, DESCRIPTION["friday"]
    )

    with pytest.raises(HomeAssistantError) as err:
        await entity.async_set_value(time(7, 0))

    assert err.value.translation_key == "charge_settings_update_failed"
    mock_coordinator.async_update_enode_charge_settings.assert_awaited_once_with(
        "chg_123", False, {"hourFriday": 420}
    )
    mock_coordinator.async_request_refresh.assert_not_awaited()


def test_one_description_per_weekday() -> None:
    """All seven weekdays map to the matching API field and model attribute."""
    days = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )
    assert tuple(DESCRIPTION) == days
    for day, description in DESCRIPTION.items():
        assert description.translation_key == f"departure_time_{day}"
        assert description.api_field == f"hour{day.capitalize()}"
        assert description.attribute == f"hour_{day}"
