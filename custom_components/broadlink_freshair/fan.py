"""Fan platform for BroadLink Fresh Air (Broan Q-touch DC)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.percentage import (
    ordered_list_item_to_percentage,
    percentage_to_ordered_list_item,
)

from .const import (
    DOMAIN,
    MODE_TO_PRESET,
    ORDERED_SPEEDS,
    SPEED_LABELS,
)
from .coordinator import BroadLinkFreshAirCoordinator


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the BroadLink Fresh Air fan entity."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    coordinator: BroadLinkFreshAirCoordinator = data["coordinator"]
    async_add_entities([BroadLinkFreshAirFan(coordinator)])


class BroadLinkFreshAirFan(CoordinatorEntity[BroadLinkFreshAirCoordinator], FanEntity):
    """Broan fresh air fan entity (On/Off + 5 speeds, defaults to 新风 on plain turn_on; modes exposed via named switches for clear HomeKit titles)."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = len(ORDERED_SPEEDS)
    _attr_icon = "mdi:air-filter"
    _attr_has_entity_name = False
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, coordinator: BroadLinkFreshAirCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = coordinator.client.appliance_name
        self._attr_unique_id = f"broadlink_freshair_fan_{coordinator.client.appliance_id}"

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get("is_on")

    @property
    def percentage(self) -> int | None:
        if not self.coordinator.data:
            return None
        if not self.coordinator.data.get("is_on"):
            return 0
        spd = self.coordinator.data.get("fan_speed")
        if spd in ORDERED_SPEEDS:
            return ordered_list_item_to_percentage(ORDERED_SPEEDS, spd)
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data or {}
        spd = d.get("fan_speed")
        mode = d.get("mode")
        return {
            "speed_level": SPEED_LABELS.get(spd, str(spd)) if spd is not None else None,
            "mode_label": MODE_TO_PRESET.get(str(mode)) if mode else None,
            "raw_mode": mode,
            "raw_fan_speed": spd,
            "pm25": d.get("pm25"),
            "indoor_temperature": d.get("temperature"),
            "outdoor_temperature": d.get("outdoor_temperature"),
            "humidity": d.get("humidity"),
            "fault_state": d.get("fault_state"),
        }

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        async with self.coordinator.control_lock:
            cur = self.coordinator.data or {}
            was_off = not bool(cur.get("is_on"))
            target_speed = (
                percentage_to_ordered_list_item(ORDERED_SPEEDS, percentage)
                if percentage is not None and percentage > 0
                else None
            )
            if not was_off and (target_speed is None or cur.get("fan_speed") == target_speed):
                return

            opt: dict[str, Any] = {"is_on": True}
            if was_off:
                opt["mode"] = "FAN"
            if target_speed is not None:
                opt["fan_speed"] = target_speed
            prev = self.coordinator.apply_optimistic(**opt)

            try:
                final_res: dict[str, Any] = {}
                if was_off:
                    final_res = await self.coordinator.client.async_turn_on()
                    if final_res.get("mode") and final_res.get("mode") != "FAN":
                        final_res = await self.coordinator.client.async_set_mode("FAN")
                if target_speed is not None and final_res.get("fan_speed") != target_speed:
                    final_res = await self.coordinator.client.async_set_fan_speed(target_speed)
                self.coordinator.apply_control_result(final_res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(prev)
                raise

    async def async_turn_off(self, **kwargs: Any) -> None:
        async with self.coordinator.control_lock:
            if not self.is_on:
                return
            prev = self.coordinator.apply_optimistic(is_on=False)
            try:
                res = await self.coordinator.client.async_turn_off()
                self.coordinator.apply_control_result(res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(prev)
                raise

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        async with self.coordinator.control_lock:
            cur = self.coordinator.data or {}
            was_off = not bool(cur.get("is_on"))
            target_code = percentage_to_ordered_list_item(ORDERED_SPEEDS, percentage)
            if not was_off and cur.get("fan_speed") == target_code:
                return

            prev = self.coordinator.apply_optimistic(is_on=True, fan_speed=target_code)
            try:
                final_res: dict[str, Any] = {}
                if was_off:
                    final_res = await self.coordinator.client.async_turn_on()
                if final_res.get("fan_speed") != target_code:
                    final_res = await self.coordinator.client.async_set_fan_speed(target_code)
                self.coordinator.apply_control_result(final_res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(prev)
                raise
