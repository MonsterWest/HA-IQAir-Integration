"""Base entity for the IQAir Cloud integration."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import IQAirDataUpdateCoordinator


class IQAirEntity(CoordinatorEntity[IQAirDataUpdateCoordinator]):
    """An entity belonging to one IQAir device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: IQAirDataUpdateCoordinator, unique_suffix: str | None) -> None:
        """Initialize."""
        super().__init__(coordinator)
        device_id = coordinator.device_id
        self._attr_unique_id = device_id if unique_suffix is None else f"{device_id}_{unique_suffix}"
        data = coordinator.data or {}
        serial = str(data.get("serialNumber") or "")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=coordinator.config_entry.title,
            manufacturer="IQAir",
            model=data.get("modelLabel"),
            serial_number=serial.split("_", 1)[-1] or None,
            configuration_url="https://dashboard.iqair.com/personal/devices/" + device_id,
        )
