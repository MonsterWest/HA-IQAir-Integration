"""Switch platform for IQAir Cloud."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import IQAirDataUpdateCoordinator
from .entity import IQAirEntity


@dataclass(frozen=True, kw_only=True)
class IQAirSwitchEntityDescription(SwitchEntityDescription):
    """Describes an IQAir switch."""

    state_key: str
    command: str


SWITCH_TYPES: tuple[IQAirSwitchEntityDescription, ...] = (
    IQAirSwitchEntityDescription(
        key="auto_mode",
        name="Smart Mode",
        icon="mdi:fan-auto",
        state_key="autoModeEnabled",
        command="setAutoMode",
    ),
    IQAirSwitchEntityDescription(
        key="control_panel_lock",
        name="Control Panel Lock",
        icon="mdi:lock",
        state_key="isLocksEnabled",
        command="setPanelLock",
        entity_category=EntityCategory.CONFIG,
    ),
    IQAirSwitchEntityDescription(
        key="display_light",
        name="Display Light",
        icon="mdi:lightbulb",
        state_key="lightIndicatorEnabled",
        command="setLight",
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the IQAir switches."""
    coordinator: IQAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(IQAirSwitch(coordinator, description) for description in SWITCH_TYPES)


class IQAirSwitch(IQAirEntity, SwitchEntity):
    """An on/off setting of the purifier."""

    entity_description: IQAirSwitchEntityDescription

    def __init__(
        self,
        coordinator: IQAirDataUpdateCoordinator,
        description: IQAirSwitchEntityDescription,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return true if the setting is on."""
        value = self.coordinator.remote.get(self.entity_description.state_key)
        return None if value is None else bool(value)

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.async_send_command(
            {"command": self.entity_description.command, "enabled": enabled},
            {self.entity_description.state_key: enabled},
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        await self._async_set(False)
