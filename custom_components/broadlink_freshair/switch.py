"""Switch platform for BroadLink Fresh Air modes (standalone clearly named accessories for Apple HomeKit)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BroadLinkFreshAirCoordinator


@dataclass(frozen=True)
class ModeSwitchSpec:
    key: str
    name: str
    mode_code: str
    icon: str
    is_default: bool = False


MODE_SWITCHES: tuple[ModeSwitchSpec, ...] = (
    ModeSwitchSpec(key="mode_fan", name="新风-新风模式", mode_code="FAN", icon="mdi:fan", is_default=True),
    ModeSwitchSpec(key="mode_smart", name="新风-智能模式", mode_code="SMART", icon="mdi:auto-fix"),
    ModeSwitchSpec(key="mode_sleep", name="新风-睡眠模式", mode_code="QUITE", icon="mdi:weather-night"),
    ModeSwitchSpec(key="mode_cool", name="新风-凉风模式", mode_code="COOL", icon="mdi:snowflake"),
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up standalone mode switches so Apple Home displays clear names for each mode."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    coordinator: BroadLinkFreshAirCoordinator = data["coordinator"]
    async_add_entities(
        BroadLinkFreshAirModeSwitch(coordinator, spec) for spec in MODE_SWITCHES
    )


class BroadLinkFreshAirModeSwitch(CoordinatorEntity[BroadLinkFreshAirCoordinator], SwitchEntity):
    """Mutually-exclusive mode switch for Broan fresh air."""

    _attr_has_entity_name = False

    def __init__(self, coordinator: BroadLinkFreshAirCoordinator, spec: ModeSwitchSpec) -> None:
        super().__init__(coordinator)
        self._spec = spec
        self._attr_name = spec.name
        self._attr_icon = spec.icon
        self._attr_unique_id = f"broadlink_freshair_{spec.key}_{coordinator.client.appliance_id}"

    @property
    def is_on(self) -> bool | None:
        d = self.coordinator.data
        if not d:
            return None
        return bool(d.get("is_on")) and d.get("mode") == self._spec.mode_code

    async def async_turn_on(self, **kwargs: Any) -> None:
        async with self.coordinator.control_lock:
            cur = self.coordinator.data or {}
            was_off = not bool(cur.get("is_on"))
            if not was_off and cur.get("mode") == self._spec.mode_code:
                return

            prev = self.coordinator.apply_optimistic(is_on=True, mode=self._spec.mode_code)
            try:
                final_res: dict[str, Any] = {}
                if was_off:
                    final_res = await self.coordinator.client.async_turn_on()
                if final_res.get("mode") != self._spec.mode_code:
                    final_res = await self.coordinator.client.async_set_mode(self._spec.mode_code)
                self.coordinator.apply_control_result(final_res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(prev)
                raise

    async def async_turn_off(self, **kwargs: Any) -> None:
        async with self.coordinator.control_lock:
            # Ignore turn_off if unit is already off OR this mode switch is not the active mode
            # (prevents HomeKit grouped/room "turn off all" from firing concurrent conflicting requests)
            if not self.is_on:
                return
            if self._spec.is_default:
                prev = self.coordinator.apply_optimistic(is_on=False)
                try:
                    res = await self.coordinator.client.async_turn_off()
                    self.coordinator.apply_control_result(res)
                    self.coordinator.schedule_verify_refresh(4.0)
                except Exception:
                    self.coordinator.rollback_state(prev)
                    raise
            else:
                prev = self.coordinator.apply_optimistic(mode="FAN")
                try:
                    res = await self.coordinator.client.async_set_mode("FAN")
                    self.coordinator.apply_control_result(res)
                    self.coordinator.schedule_verify_refresh(4.0)
                except Exception:
                    self.coordinator.rollback_state(prev)
                    raise
