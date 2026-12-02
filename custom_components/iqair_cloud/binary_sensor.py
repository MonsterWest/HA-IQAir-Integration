"""Binary sensor platform for IQAir Cloud."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import IQAirDataUpdateCoordinator
from .entity import IQAirEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the IQAir binary sensors."""
    coordinator: IQAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([IQAirConnected(coordinator), IQAirControlSignIn(coordinator)])


class IQAirConnected(IQAirEntity, BinarySensorEntity):
    """Whether the purifier is connected to IQAir's cloud."""

    _attr_name = "Cloud connection"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: IQAirDataUpdateCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "cloud_connection")

    @property
    def is_on(self) -> bool | None:
        """Return true if IQAir reports the purifier as connected."""
        value = (self.coordinator.data or {}).get("isConnected")
        return None if value is None else bool(value)


class IQAirControlSignIn(IQAirEntity, BinarySensorEntity):
    """On when controls can't work because the dashboard sign-in is missing or expired."""

    _attr_name = "Control sign-in"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:account-key"

    def __init__(self, coordinator: IQAirDataUpdateCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "control_sign_in")

    @property
    def available(self) -> bool:
        """Follow the status feed, but stay up to report an expired sign-in.

        When IQAir can't be reached every entity goes unavailable together, so
        the device reads as offline (Disconnected Devices counts a device only
        when all of its entities are unavailable).
        """
        return super().available or self.coordinator.session_problem

    @property
    def is_on(self) -> bool:
        """Return true when the sign-in cookie is missing or expired."""
        return self.coordinator.session_problem

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the sign-in state."""
        return {"sign_in_state": self.coordinator.session_state_label}
