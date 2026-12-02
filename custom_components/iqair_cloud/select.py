"""Select platform for IQAir Cloud."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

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
    # Shown when IQAir's status feed doesn't report this setting and it
    # hasn't been set from Home Assistant yet (the dashboard does the same).
    assumed_default: str | None = None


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
        assumed_default="Medium",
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


class IQAirSelect(IQAirEntity, SelectEntity, RestoreEntity):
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
        # Last known choice, for settings the status feed leaves out
        # (the Atem X doesn't report its display brightness).
        self._last_option: str | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last known choice after a restart."""
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None:
            if state.state in self.entity_description.labels.values():
                self._last_option = state.state

    @property
    def _reported_option(self) -> str | None:
        value = self.coordinator.remote.get(self.entity_description.state_key)
        return self.entity_description.labels.get(value)

    @property
    def current_option(self) -> str | None:
        """Return the current choice: as reported, else as last set, else assumed."""
        if (reported := self._reported_option) is not None:
            self._last_option = reported
            return reported
        return self._last_option or self.entity_description.assumed_default

    @property
    def extra_state_attributes(self) -> dict[str, bool] | None:
        """Say when the choice isn't reported by the purifier."""
        if self.entity_description.assumed_default is None:
            return None
        return {"reported_by_device": self._reported_option is not None}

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
        self._last_option = option
        self.async_write_ha_state()
