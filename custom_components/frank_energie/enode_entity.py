"""Shared base for editable Enode vehicle and charger charge-settings entities."""

# enode_entity.py
from __future__ import annotations

import logging

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from python_frank_energie.models import ChargeSettings, EnodeCharger, EnodeVehicle

from .const import (
    DATA_ENODE_CHARGERS,
    DATA_ENODE_VEHICLES,
    DOMAIN,
    MANUFACTURER_FRANK_ENERGIE,
)
from .coordinator import FrankEnergieCoordinator
from .device_inventory import inventory_device_identifiers

_LOGGER = logging.getLogger(__name__)


def enode_devices(
    coordinator: FrankEnergieCoordinator, is_vehicle: bool
) -> list[EnodeVehicle] | list[EnodeCharger]:
    """Return the Enode vehicles or chargers currently held by the coordinator."""
    if is_vehicle:
        vehicles = coordinator.data.get(DATA_ENODE_VEHICLES)
        return vehicles.vehicles if vehicles and vehicles.vehicles else []
    chargers = coordinator.data.get(DATA_ENODE_CHARGERS)
    return chargers.chargers if chargers and chargers.chargers else []


def _brand_and_model(
    device: EnodeVehicle | EnodeCharger | None, is_vehicle: bool
) -> tuple[str, str]:
    """Return the display brand and model of an Enode device.

    Vehicle information is a dataclass, charger information a plain dict.
    """
    info = getattr(device, "information", None) if device else None
    if is_vehicle:
        brand = getattr(info, "brand", None) if info else None
        model = getattr(info, "model", None) if info else None
        return brand or MANUFACTURER_FRANK_ENERGIE, model or "Vehicle"
    info = info if isinstance(info, dict) else {}
    return info.get("brand") or MANUFACTURER_FRANK_ENERGIE, info.get(
        "model"
    ) or "Charger"


class FrankEnergieEnodeChargeSettingsEntity(CoordinatorEntity[FrankEnergieCoordinator]):
    """Base class for entities that edit one field of Enode charge settings.

    Writes go through the coordinator's serialized mutation queue, which sends
    the complete settings payload and updates the local cache on success.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: FrankEnergieCoordinator,
        device_id: str,
        is_vehicle: bool,
        key: str,
    ) -> None:
        """Initialize the entity for one Enode vehicle or charger."""
        super().__init__(coordinator)
        self._device_id = device_id
        self._is_vehicle = is_vehicle
        self._attr_unique_id = f"{DOMAIN}_{device_id}_{key}"

        brand, model = _brand_and_model(self._device(), is_vehicle)
        self._attr_device_info = DeviceInfo(
            identifiers=inventory_device_identifiers(
                coordinator.config_entry.entry_id,
                "vehicle" if is_vehicle else "charger",
                device_id,
            ),
            manufacturer=brand,
            model=model,
            name=f"{brand} {model}",
        )

    def _device(self) -> EnodeVehicle | EnodeCharger | None:
        """Return this entity's device from the coordinator data, if present."""
        return next(
            (
                d
                for d in enode_devices(self.coordinator, self._is_vehicle)
                if d.id == self._device_id
            ),
            None,
        )

    def _charge_settings(self) -> ChargeSettings | None:
        """Return the charge settings of this entity's device, if known."""
        device = self._device()
        return device.charge_settings if device else None

    @property
    def available(self) -> bool:
        """Return whether the device and its charge settings are known."""
        return super().available and self._charge_settings() is not None

    async def _async_update_setting(self, field: str, value: object) -> None:
        """Send one changed charge-settings field to Frank Energie.

        Raises:
            HomeAssistantError: If Frank Energie does not accept the update.
        """
        _LOGGER.debug("Setting %s to %s for %s", field, value, self._device_id)
        success = await self.coordinator.async_update_enode_charge_settings(
            self._device_id, self._is_vehicle, {field: value}
        )
        if not success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="charge_settings_update_failed",
                translation_placeholders={"setting": field},
            )
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
