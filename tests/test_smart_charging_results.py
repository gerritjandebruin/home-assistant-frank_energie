"""Tests for the Smart Charging savings, bonus and congestion compensation."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from python_frank_energie import FrankEnergie
from python_frank_energie.exceptions import AuthException
from python_frank_energie.models import EnodeCongestionCompensation, EnodeSessionsTotals
from pytest_homeassistant.common import MockConfigEntry

from custom_components.frank_energie.const import DATA_SMART_CHARGING_RESULTS
from custom_components.frank_energie.coordinator import (
    FrankEnergieSettingsCoordinator,
    FrankEnergieVehicleCoordinator,
)
from custom_components.frank_energie.sensor import SENSOR_TYPES

RESULTS = EnodeSessionsTotals(
    total_charged_energy=2097.375,
    total_savings=23.0084,
    total_smart_charging_bonus=13.4196,
    total_congestion_compensation=EnodeCongestionCompensation(
        amount=2.1674, is_provisional=True
    ),
)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def mock_frank_energie() -> AsyncMock:
    """Return a mocked Frank Energie client."""
    return AsyncMock(spec=FrankEnergie)


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a signed-in config entry with a delivery site."""
    return MockConfigEntry(
        domain="frank_energie",
        data={"site_reference": "test_reference", "access_token": "test_token"},
        entry_id="123",
    )


def _vehicle_coordinator(mock_frank_energie, mock_config_entry):
    """Build a vehicle coordinator with a mocked API call wrapper."""
    hass = MagicMock()
    settings = FrankEnergieSettingsCoordinator(
        hass, mock_config_entry, mock_frank_energie
    )
    coordinator = FrankEnergieVehicleCoordinator(
        hass, mock_config_entry, mock_frank_energie, settings
    )
    coordinator.async_api_call = AsyncMock(return_value=RESULTS)
    return coordinator


VEHICLES = MagicMock(vehicles=[MagicMock()])


@pytest.mark.asyncio
async def test_results_are_throttled(mock_frank_energie, mock_config_entry) -> None:
    """Totals are fetched once per interval while vehicles poll every minute."""
    coordinator = _vehicle_coordinator(mock_frank_energie, mock_config_entry)

    first = await coordinator._async_smart_charging_results(VEHICLES, NOW)
    second = await coordinator._async_smart_charging_results(
        VEHICLES, NOW + timedelta(minutes=29)
    )
    third = await coordinator._async_smart_charging_results(
        VEHICLES, NOW + timedelta(minutes=30)
    )

    assert first is second is third is RESULTS
    assert coordinator.async_api_call.await_count == 2
    assert coordinator.async_api_call.await_args.args == (
        "enode_sessions_totals",
        mock_frank_energie.enode_sessions_totals,
    )


@pytest.mark.asyncio
async def test_failure_keeps_previous_results(
    mock_frank_energie, mock_config_entry
) -> None:
    """A failed refresh keeps the last totals and retries on the next poll."""
    coordinator = _vehicle_coordinator(mock_frank_energie, mock_config_entry)
    await coordinator._async_smart_charging_results(VEHICLES, NOW)

    coordinator.async_api_call.side_effect = ConnectionError("offline")
    later = NOW + timedelta(hours=1)

    assert await coordinator._async_smart_charging_results(VEHICLES, later) is RESULTS
    assert await coordinator._async_smart_charging_results(VEHICLES, later) is RESULTS
    assert coordinator.async_api_call.await_count == 3


@pytest.mark.asyncio
async def test_auth_failure_propagates(mock_frank_energie, mock_config_entry) -> None:
    """Authentication problems still reach the coordinator's reauth handling."""
    coordinator = _vehicle_coordinator(mock_frank_energie, mock_config_entry)
    coordinator.async_api_call.side_effect = AuthException("expired")

    with pytest.raises(AuthException):
        await coordinator._async_smart_charging_results(VEHICLES, NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize("vehicles", [None, MagicMock(vehicles=[])])
async def test_no_vehicles_no_fetch(
    mock_frank_energie, mock_config_entry, vehicles
) -> None:
    """Accounts without Smart Charging vehicles make no extra request."""
    coordinator = _vehicle_coordinator(mock_frank_energie, mock_config_entry)

    assert await coordinator._async_smart_charging_results(vehicles, NOW) is None
    coordinator.async_api_call.assert_not_awaited()


DESCRIPTIONS = {d.key: d for d in SENSOR_TYPES}


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("smart_charging_savings", 23.0084),
        ("smart_charging_bonus", 13.4196),
        ("congestion_compensation", 2.1674),
        ("smart_charging_charged_energy", 2097.375),
    ],
)
def test_sensor_values(key: str, expected: float) -> None:
    """Each sensor reports its total, or None without results."""
    description = DESCRIPTIONS[key]

    assert description.value_fn(
        {DATA_SMART_CHARGING_RESULTS: RESULTS}
    ) == pytest.approx(expected)
    assert description.value_fn({DATA_SMART_CHARGING_RESULTS: None}) is None
    assert description.authenticated


def test_congestion_compensation_provisional_attribute() -> None:
    """The compensation sensor tells whether the amount is still provisional."""
    description = DESCRIPTIONS["congestion_compensation"]

    assert description.attr_fn({DATA_SMART_CHARGING_RESULTS: RESULTS}) == {
        "provisional": True
    }
    assert description.attr_fn({DATA_SMART_CHARGING_RESULTS: None}) == {}


def test_congestion_compensation_without_object() -> None:
    """Without a compensation object the sensor reports no value."""
    description = DESCRIPTIONS["congestion_compensation"]
    results = EnodeSessionsTotals(1.0, 2.0, 3.0, None)

    assert description.value_fn({DATA_SMART_CHARGING_RESULTS: results}) is None
    assert description.attr_fn({DATA_SMART_CHARGING_RESULTS: results}) == {}
