"""Select platform for BroadLink Fresh Air operating mode (for Morandi UI inline mode pills)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODE_TO_PRESET, PRESET_MODES, PRESET_TO_MODE
from .coordinator import BroadLinkFreshAirCoordinator


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up BroadLink Fresh Air mode select entity."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    coordinator: BroadLinkFreshAirCoordinator = data["coordinator"]
    async_add_entities([BroadLinkFreshAirModeSelect(coordinator)])


class BroadLinkFreshAirModeSelect(CoordinatorEntity[BroadLinkFreshAirCoordinator], SelectEntity):
    """Select entity for switching Broan fresh air mode (新风 / 智能 / 睡眠 / 凉风)."""

    _attr_options = PRESET_MODES
    _attr_icon = "mdi:tune-variant"
    _attr_has_entity_name = False

    def __init__(self, coordinator: BroadLinkFreshAirCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = f"{coordinator.client.appliance_name} 模式"
        self._attr_unique_id = f"broadlink_freshair_mode_{coordinator.client.appliance_id}"

    @property
    def current_option(self) -> str | None:
        if not self.coordinator.data:
            return None
        mode = self.coordinator.data.get("mode")
        return MODE_TO_PRESET.get(str(mode)) if mode else None

    async def async_select_option(self, option: str) -> None:
        mode_code = PRESET_TO_MODE.get(option)
        if not mode_code:
            raise ValueError(f"Unsupported fresh air mode: {option}")
        async with self.coordinator.control_lock:
            cur = self.coordinator.data or {}
            was_off = not bool(cur.get("is_on"))
            if not was_off and cur.get("mode") == mode_code:
                return

            prev = self.coordinator.apply_optimistic(is_on=True, mode=mode_code)
            try:
                final_res: dict[str, Any] = {}
                if was_off:
                    final_res = await self.coordinator.client.async_turn_on()
                if final_res.get("mode") != mode_code:
                    final_res = await self.coordinator.client.async_set_mode(mode_code)
                self.coordinator.apply_control_result(final_res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(prev)
                raise
