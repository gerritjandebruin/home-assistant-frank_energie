"""Time platform for Frank Energie: per-weekday EV departure times."""

# time.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import FrankEnergieCoordinator
from .enode_entity import FrankEnergieEnodeChargeSettingsEntity, enode_devices

MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True, kw_only=True)
class FrankEnergieDepartureTimeDescription(TimeEntityDescription):
    """Departure time of one weekday and its charge-settings field.

    ``api_field`` is the mutation field (``hourMonday``), ``attribute`` the
    matching ``ChargeSettings`` attribute (``hour_monday``).
    """

    api_field: str
    attribute: str


DEPARTURE_TIME_DESCRIPTIONS: tuple[FrankEnergieDepartureTimeDescription, ...] = (
    FrankEnergieDepartureTimeDescription(
        key="departure_time_monday",
        translation_key="departure_time_monday",
        api_field="hourMonday",
        attribute="hour_monday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_tuesday",
        translation_key="departure_time_tuesday",
        api_field="hourTuesday",
        attribute="hour_tuesday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_wednesday",
        translation_key="departure_time_wednesday",
        api_field="hourWednesday",
        attribute="hour_wednesday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_thursday",
        translation_key="departure_time_thursday",
        api_field="hourThursday",
        attribute="hour_thursday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_friday",
        translation_key="departure_time_friday",
        api_field="hourFriday",
        attribute="hour_friday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_saturday",
        translation_key="departure_time_saturday",
        api_field="hourSaturday",
        attribute="hour_saturday",
    ),
    FrankEnergieDepartureTimeDescription(
        key="departure_time_sunday",
        translation_key="departure_time_sunday",
        api_field="hourSunday",
        attribute="hour_sunday",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up departure-time entities for every Enode vehicle and charger."""
    runtime_data = config_entry.runtime_data
    entities: list[FrankEnergieEnodeDepartureTime] = []
    for coordinator, is_vehicle in (
        (runtime_data.vehicle_coordinator, True),
        (runtime_data.charger_coordinator, False),
    ):
        if not coordinator.api.is_authenticated:
            continue
        entities.extend(
            FrankEnergieEnodeDepartureTime(
                coordinator, device.id, is_vehicle, description
            )
            for device in enode_devices(coordinator, is_vehicle)
            for description in DEPARTURE_TIME_DESCRIPTIONS
        )
    if entities:
        async_add_entities(entities)


class FrankEnergieEnodeDepartureTime(FrankEnergieEnodeChargeSettingsEntity, TimeEntity):
    """Departure time on one weekday, from which Frank plans smart charging.

    Frank Energie stores each weekday as minutes after local midnight
    (``hourMonday`` … ``hourSunday``); 390 means 06:30.
    """

    _attr_icon = "mdi:clock-end"
    entity_description: FrankEnergieDepartureTimeDescription

    def __init__(
        self,
        coordinator: FrankEnergieCoordinator,
        device_id: str,
        is_vehicle: bool,
        description: FrankEnergieDepartureTimeDescription,
    ) -> None:
        """Initialize the departure time of one weekday."""
        super().__init__(coordinator, device_id, is_vehicle, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> time | None:
        """Return the departure time, or None when Frank reports none."""
        settings = self._charge_settings()
        minutes = (
            getattr(settings, self.entity_description.attribute, None)
            if settings
            else None
        )
        if (
            not isinstance(minutes, int)
            or isinstance(minutes, bool)
            or not 0 <= minutes < MINUTES_PER_DAY
        ):
            return None
        return time(minutes // 60, minutes % 60)

    async def async_set_value(self, value: time) -> None:
        """Set the departure time; seconds are dropped."""
        await self._async_update_setting(
            self.entity_description.api_field, value.hour * 60 + value.minute
        )
