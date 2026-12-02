"""Fan platform for IQAir Cloud."""
from __future__ import annotations

import math
from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.percentage import (
    percentage_to_ranged_value,
    ranged_value_to_percentage,
)

from .const import DOMAIN, FAN_PRESET_AUTO, FAN_PRESET_MANUAL, POWER_ON, POWER_STANDBY
from .coordinator import IQAirDataUpdateCoordinator
from .entity import IQAirEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the IQAir fan entity."""
    coordinator: IQAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([IQAirFan(coordinator)])


class IQAirFan(IQAirEntity, FanEntity):
    """The purifier: power, fan speed, and Auto (Smart Mode) or Manual."""

    _attr_name = None
    _attr_preset_modes = [FAN_PRESET_AUTO, FAN_PRESET_MANUAL]
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.PRESET_MODE
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: IQAirDataUpdateCoordinator) -> None:
        """Initialize the fan."""
        # The fan keeps the original integration's unique ID (the device ID).
        super().__init__(coordinator, None)

    @property
    def _max_level(self) -> int:
        level = self.coordinator.remote.get("maxSpeedLevel")
        return level if isinstance(level, int) and level > 0 else 1

    @property
    def is_on(self) -> bool | None:
        """Return true if the purifier is on."""
        power = self.coordinator.remote.get("powerMode")
        return None if power is None else power == POWER_ON

    @property
    def speed_count(self) -> int:
        """Return the number of manual speeds."""
        return self._max_level

    @property
    def percentage(self) -> int | None:
        """Return the current speed; in Auto, the speed Smart Mode picked."""
        if self.is_on is False:
            return 0
        remote = self.coordinator.remote
        if remote.get("autoModeEnabled"):
            level = self.coordinator.current.get("fanSpeed")
        else:
            level = remote.get("speedLevel") or self.coordinator.current.get("fanSpeed")
        if not isinstance(level, int) or level <= 0:
            return None
        return ranged_value_to_percentage((1, self._max_level), min(level, self._max_level))

    @property
    def preset_mode(self) -> str | None:
        """Return Auto while Smart Mode is on, Manual at a fixed speed."""
        auto = self.coordinator.remote.get("autoModeEnabled")
        if auto is None:
            return None
        return FAN_PRESET_AUTO if auto else FAN_PRESET_MANUAL

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the speed level as IQAir numbers it."""
        remote = self.coordinator.remote
        return {
            "speed_level": remote.get("speedLevel") or self.coordinator.current.get("fanSpeed"),
            "smart_mode": bool(remote.get("autoModeEnabled")),
        }

    async def _ensure_on(self) -> None:
        if self.is_on is not True:
            await self.coordinator.async_send_command(
                {"command": "setPowerMode", "power": "on"}, {"powerMode": POWER_ON}
            )

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn the purifier on, optionally at a speed or in Auto."""
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        elif percentage is not None:
            await self.async_set_percentage(percentage)
        else:
            await self._ensure_on()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Put the purifier in standby."""
        await self.coordinator.async_send_command(
            {"command": "setPowerMode", "power": "standby"}, {"powerMode": POWER_STANDBY}
        )

    async def async_set_percentage(self, percentage: int) -> None:
        """Set a manual speed (this turns Smart Mode off, as on the purifier)."""
        if percentage == 0:
            await self.async_turn_off()
            return
        level = math.ceil(percentage_to_ranged_value((1, self._max_level), percentage))
        await self._ensure_on()
        await self._set_level(level)

    async def _set_level(self, level: int) -> None:
        """Run at a fixed speed level; the purifier turns Smart Mode off."""
        level = max(1, min(self._max_level, level))
        optimistic: dict[str, Any] = {"speedLevel": level, "autoModeEnabled": False}
        table = self.coordinator.remote.get("manSpeedTable")
        if isinstance(table, list) and 0 < level <= len(table):
            optimistic["speedPercent"] = table[level - 1]
        await self.coordinator.async_send_command(
            {"command": "setFanSpeed", "level": level}, optimistic
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Auto turns Smart Mode on; Manual holds the speed it's running at."""
        if preset_mode not in (FAN_PRESET_AUTO, FAN_PRESET_MANUAL):
            raise ValueError(f"Unknown preset mode: {preset_mode}")
        await self._ensure_on()
        if preset_mode == FAN_PRESET_AUTO:
            await self.coordinator.async_send_command(
                {"command": "setAutoMode", "enabled": True}, {"autoModeEnabled": True}
            )
            return
        if not self.coordinator.remote.get("autoModeEnabled"):
            return  # already Manual
        level = self.coordinator.current.get("fanSpeed")
        if not isinstance(level, int) or level <= 0:
            level = self.coordinator.remote.get("speedLevel")
        if not isinstance(level, int) or level <= 0:
            level = 1
        await self._set_level(level)
