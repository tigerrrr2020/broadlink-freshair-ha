"""Sensor platform for BroadLink Fresh Air (Broan Q-touch DC)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BroadLinkFreshAirCoordinator


@dataclass(frozen=True, kw_only=True)
class FreshAirSensorDescription(SensorEntityDescription):
    """Describes a BroadLink Fresh Air sensor entity."""

    data_key: str


SENSOR_DESCRIPTIONS: tuple[FreshAirSensorDescription, ...] = (
    FreshAirSensorDescription(
        key="pm25",
        data_key="pm25",
        name="客厅新风 PM2.5",
        device_class=SensorDeviceClass.PM25,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        icon="mdi:blur",
    ),
    FreshAirSensorDescription(
        key="indoor_temperature",
        data_key="temperature",
        name="客厅新风 室内温度",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        icon="mdi:home-thermometer-outline",
    ),
    FreshAirSensorDescription(
        key="outdoor_temperature",
        data_key="outdoor_temperature",
        name="客厅新风 室外进风温度",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        icon="mdi:thermometer-lines",
    ),
    FreshAirSensorDescription(
        key="humidity",
        data_key="humidity",
        name="客厅新风 室内湿度",
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        icon="mdi:water-percent",
    ),
    FreshAirSensorDescription(
        key="fault_state",
        data_key="fault_state",
        name="客厅新风 故障状态",
        icon="mdi:alert-circle-check-outline",
    ),
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up BroadLink Fresh Air sensor entities."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    coordinator: BroadLinkFreshAirCoordinator = data["coordinator"]
    async_add_entities(
        BroadLinkFreshAirSensor(coordinator, desc) for desc in SENSOR_DESCRIPTIONS
    )


class BroadLinkFreshAirSensor(CoordinatorEntity[BroadLinkFreshAirCoordinator], SensorEntity):
    """Sensor entity backed by BroadLink Fresh Air coordinator."""

    entity_description: FreshAirSensorDescription
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: BroadLinkFreshAirCoordinator,
        description: FreshAirSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"broadlink_freshair_{description.key}_{coordinator.client.appliance_id}"

    @property
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self.entity_description.data_key)
