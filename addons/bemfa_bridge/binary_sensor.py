"""Connectivity binary sensor for Bemfa XiaoAi Bridge."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import BemfaBridgeManager, DOMAIN


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the Bemfa Bridge connectivity binary sensor."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    manager: BemfaBridgeManager = data["manager"]
    async_add_entities([BemfaBridgeConnectivitySensor(manager)])


class BemfaBridgeConnectivitySensor(BinarySensorEntity):
    """Indicates whether Bemfa MQTT XiaoAi bridge is online."""

    _attr_name = "巴法小爱桥接状态"
    _attr_unique_id = "bemfa_bridge_mqtt_connectivity"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_should_poll = False
    _attr_icon = "mdi:cloud-check-outline"

    def __init__(self, manager: BemfaBridgeManager) -> None:
        self._manager = manager

    async def async_added_to_hass(self) -> None:
        @callback
        def _handle_update() -> None:
            self.async_write_ha_state()

        self._manager.add_status_listener(_handle_update)

    @property
    def is_on(self) -> bool:
        return self._manager.connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "protocol": "MQTT (mqtt.bemfa.com:9501)",
            "topic_count": self._manager.topic_count,
            "topics": self._manager.topics,
        }
