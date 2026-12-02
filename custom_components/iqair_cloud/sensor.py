"""Sensor platform for IQAir Cloud: the purifier's own readings."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDensity,
    UnitOfRatio,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import IQAirDataUpdateCoordinator
from .entity import IQAirEntity


def _reading(key: str) -> Callable[[dict[str, Any]], Any]:
    """Return a getter for current.<key>.value (or current.<key> if it's a number)."""

    def get(data: dict[str, Any]) -> Any:
        item = (data.get("current") or {}).get(key)
        if isinstance(item, dict):
            item = item.get("value")
        return item if isinstance(item, (int, float)) and not isinstance(item, bool) else None

    return get


def _filter_life(data: dict[str, Any]) -> Any:
    filters = (data.get("remote") or {}).get("filters") or []
    values = [f.get("healthPercent") for f in filters if isinstance(f, dict)]
    values = [v for v in values if isinstance(v, (int, float))]
    return min(values) if values else None


def _wifi(data: dict[str, Any]) -> Any:
    value = (data.get("connectivity") or {}).get("percentage")
    return value if isinstance(value, (int, float)) else None


@dataclass(frozen=True, kw_only=True)
class IQAirSensorEntityDescription(SensorEntityDescription):
    """Describes an IQAir sensor."""

    value_fn: Callable[[dict[str, Any]], Any]


SENSOR_TYPES: tuple[IQAirSensorEntityDescription, ...] = (
    IQAirSensorEntityDescription(
        key="pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("pm25"),
    ),
    IQAirSensorEntityDescription(
        key="co2",
        device_class=SensorDeviceClass.CO2,
        native_unit_of_measurement=UnitOfRatio.PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("co2"),
    ),
    IQAirSensorEntityDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        # The status feed is requested in imperial units.
        native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("temperature"),
    ),
    IQAirSensorEntityDescription(
        key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("humidity"),
    ),
    IQAirSensorEntityDescription(
        key="aqi",
        name="AQI",
        device_class=SensorDeviceClass.AQI,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("aqi"),
    ),
    IQAirSensorEntityDescription(
        key="particle_count",
        name="Particle count",
        icon="mdi:blur",
        native_unit_of_measurement="particles/L",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("pc"),
    ),
    IQAirSensorEntityDescription(
        key="current_fan_speed",
        name="Current fan speed",
        icon="mdi:fan",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_reading("fanSpeed"),
    ),
    IQAirSensorEntityDescription(
        key="filter_life",
        name="Filter life",
        icon="mdi:air-filter",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_filter_life,
    ),
    IQAirSensorEntityDescription(
        key="wifi_signal",
        name="Wi-Fi signal",
        icon="mdi:wifi",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_wifi,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the IQAir sensors."""
    coordinator: IQAirDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(IQAirSensor(coordinator, description) for description in SENSOR_TYPES)


class IQAirSensor(IQAirEntity, SensorEntity):
    """A reading from the purifier's built-in sensors."""

    entity_description: IQAirSensorEntityDescription

    def __init__(
        self,
        coordinator: IQAirDataUpdateCoordinator,
        description: IQAirSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the reading."""
        return self.entity_description.value_fn(self.coordinator.data or {})
