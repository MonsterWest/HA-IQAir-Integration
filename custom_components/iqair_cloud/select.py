"""Select platform for IQAir Cloud."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AUTO_MODE_PROFILE_COMMAND,
    AUTO_MODE_PROFILES,
    DOMAIN,
    LIGHT_LEVEL_COMMAND,
    LIGHT_LEVELS,
)
from .coordinator import IQAirDataUpdateCoordinator
from .entity import IQAirEntity


@dataclass(frozen=True, kw_only=True)
class IQAirSelectEntityDescription(SelectEntityDescription):
    """Describes an IQAir select."""

    state_key: str
    labels: dict[int, str]
    command: str
    command_field: str
    command_values: dict[int, str]


SELECT_TYPES: tuple[IQAirSelectEntityDescription, ...] = (
    IQAirSelectEntityDescription(
        key="auto_mode_profile",
        name="Smart Mode Profile",
        icon="mdi:tune",
        state_key="autoModeProfile",
        labels=AUTO_MODE_PROFILES,
        command="setAutoModeProfile",
        command_field="profile",
        command_values=AUTO_MODE_PROFILE_COMMAND,
        options=list(AUTO_MODE_PROFILES.values()),
    ),
    IQAirSelectEntityDescription(
        key="light_level",
        name="Display Brightness",
        icon="mdi:brightness-6",
        state_key="lightLevel",
        labels=LIGHT_LEVELS,
        command="setLightLevel",
        command_field="level",
        command_values=LIGHT_LEVEL_COMMAND,
        options=list(LIGHT_LEVELS.values()),
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the IQAir selects."""
    coordinator: IQAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(IQAirSelect(coordinator, description) for description in SELECT_TYPES)


class IQAirSelect(IQAirEntity, SelectEntity):
    """A multiple-choice setting of the purifier."""

    entity_description: IQAirSelectEntityDescription

    def __init__(
        self,
        coordinator: IQAirDataUpdateCoordinator,
        description: IQAirSelectEntityDescription,
    ) -> None:
        """Initialize the select."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def current_option(self) -> str | None:
        """Return the current choice."""
        value = self.coordinator.remote.get(self.entity_description.state_key)
        return self.entity_description.labels.get(value)

    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        desc = self.entity_description
        value_id = next((k for k, v in desc.labels.items() if v == option), None)
        if value_id is None:
            raise ValueError(f"Unknown option: {option}")
        optimistic: dict[str, Any] = {desc.state_key: value_id}
        if desc.key == "light_level" and not self.coordinator.remote.get("lightIndicatorEnabled"):
            # The dashboard only offers brightness while the display light is on.
            await self.coordinator.async_send_command(
                {"command": "setLight", "enabled": True}, {"lightIndicatorEnabled": True}
            )
        await self.coordinator.async_send_command(
            {"command": desc.command, desc.command_field: desc.command_values[value_id]},
            optimistic,
        )
