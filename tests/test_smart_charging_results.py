"""Tests for the Smart Charging savings, bonus and congestion compensation."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from python_frank_energie import FrankEnergie
from python_frank_energie.exceptions import AuthException
from pytest_homeassistant.common import MockConfigEntry

from custom_components.frank_energie.const import DATA_SMART_CHARGING_RESULTS
from custom_components.frank_energie.coordinator import (
    FrankEnergieSettingsCoordinator,
    FrankEnergieVehicleCoordinator,
)
from custom_components.frank_energie.sensor import SENSOR_TYPES
from custom_components.frank_energie.smart_charging_results import (
    SmartChargingResults,
    async_fetch_smart_charging_results,
    parse_smart_charging_results,
)

PAYLOAD = {
    "totalChargedEnergy": 2097.375,
    "totalSavings": 23.0084,
    "totalSmartChargingBonus": 13.4196,
    "totalCongestionCompensation": {"amount": 2.1674, "isProvisional": True},
}
RESULTS = SmartChargingResults(
    charged_energy=2097.375,
    savings=23.0084,
    smart_charging_bonus=13.4196,
    congestion_compensation=2.1674,
    congestion_compensation_provisional=True,
)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def test_parse_complete_payload() -> None:
    """All totals are read from the enodeSessions object."""
    assert parse_smart_charging_results(PAYLOAD) == RESULTS


@pytest.mark.parametrize(
    "payload",
    [
        {**PAYLOAD, "totalSavings": None},
        {**PAYLOAD, "totalSavings": "23.0"},
        {**PAYLOAD, "totalSavings": True},
        {**PAYLOAD, "totalSavings": float("nan")},
    ],
)
def test_parse_invalid_number_becomes_none(payload: dict) -> None:
    """Missing, textual, boolean or non-finite numbers are not reported."""
    assert parse_smart_charging_results(payload).savings is None


def test_parse_missing_compensation() -> None:
    """Without a compensation object the other totals remain usable."""
    payload = {k: v for k, v in PAYLOAD.items() if k != "totalCongestionCompensation"}
    results = parse_smart_charging_results(payload)

    assert results.savings == pytest.approx(23.0084)
    assert results.congestion_compensation is None
    assert results.congestion_compensation_provisional is None


@pytest.mark.parametrize("payload", [None, [], "x"])
def test_parse_not_an_object(payload: object) -> None:
    """A missing or malformed enodeSessions object gives no results."""
    assert parse_smart_charging_results(payload) is None


@pytest.mark.asyncio
async def test_fetch_reads_enode_sessions() -> None:
    """The query result is unwrapped from the GraphQL data envelope."""
    api = MagicMock()
    api._query = AsyncMock(return_value={"data": {"enodeSessions": PAYLOAD}})

    assert await async_fetch_smart_charging_results(api) == RESULTS
    query = api._query.await_args.args[0]
    assert query.operation_name == "EnodeSessions"


@pytest.mark.asyncio
async def test_fetch_without_data() -> None:
    """A response without data gives no results."""
    api = MagicMock()
    api._query = AsyncMock(return_value={"data": None})

    assert await async_fetch_smart_charging_results(api) is None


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
