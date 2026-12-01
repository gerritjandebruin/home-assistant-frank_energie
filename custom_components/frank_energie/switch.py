"""Switch platform for Frank Energie: solar charging of Enode devices."""

# switch.py
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import FrankEnergieCoordinator
from .enode_entity import FrankEnergieEnodeChargeSettingsEntity, enode_devices


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up solar-charging switches for every Enode vehicle and charger."""
    runtime_data = config_entry.runtime_data
    entities: list[FrankEnergieEnodeSolarChargingSwitch] = []
    for coordinator, is_vehicle in (
        (runtime_data.vehicle_coordinator, True),
        (runtime_data.charger_coordinator, False),
    ):
        if not coordinator.api.is_authenticated:
            continue
        entities.extend(
            FrankEnergieEnodeSolarChargingSwitch(coordinator, device.id, is_vehicle)
            for device in enode_devices(coordinator, is_vehicle)
        )
    if entities:
        async_add_entities(entities)


class FrankEnergieEnodeSolarChargingSwitch(
    FrankEnergieEnodeChargeSettingsEntity, SwitchEntity
):
    """Switch for Frank Energie's solar charging of an Enode device."""

    _attr_icon = "mdi:solar-power-variant"
    _attr_translation_key = "solar_charging"

    def __init__(
        self,
        coordinator: FrankEnergieCoordinator,
        device_id: str,
        is_vehicle: bool,
    ) -> None:
        """Initialize the solar-charging switch."""
        super().__init__(coordinator, device_id, is_vehicle, "solar_charging")

    @property
    def is_on(self) -> bool | None:
        """Return whether solar charging is enabled."""
        settings = self._charge_settings()
        value = settings.is_solar_charging_enabled if settings else None
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable solar charging."""
        await self._async_update_setting("isSolarChargingEnabled", True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable solar charging."""
        await self._async_update_setting("isSolarChargingEnabled", False)
