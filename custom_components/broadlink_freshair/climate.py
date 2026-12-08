"""Climate platform for BroadLink per-room floor heating (HEATER) thermostats."""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, HEATER_MAX_TEMP, HEATER_MIN_TEMP
from .coordinator import BroadLinkHeatersCoordinator


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up BroadLink per-room floor heating climate entities."""
    data = hass.data.get(DOMAIN)
    if not data:
        return
    coordinator: BroadLinkHeatersCoordinator | None = data.get("heaters_coordinator")
    if coordinator is None or not coordinator.data:
        return

    entities = [
        BroadLinkHeaterClimate(coordinator, appliance_id)
        for appliance_id in coordinator.data
    ]
    if entities:
        async_add_entities(entities)


class BroadLinkHeaterClimate(
    CoordinatorEntity[BroadLinkHeatersCoordinator], ClimateEntity
):
    """BroadLink per-room floor heating (HEATER) climate entity."""

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_target_temperature_step = 1.0
    _attr_icon = "mdi:heating-coil"
    _attr_has_entity_name = False
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(
        self, coordinator: BroadLinkHeatersCoordinator, appliance_id: str
    ) -> None:
        super().__init__(coordinator)
        self._appliance_id = appliance_id
        info = (coordinator.data or {}).get(appliance_id, {})
        self._attr_name = info.get("name") or f"地暖 {appliance_id[-4:]}"
        self._attr_unique_id = f"broadlink_heater_{appliance_id}"
        self._attr_min_temp = float(info.get("min_temp", HEATER_MIN_TEMP))
        self._attr_max_temp = float(info.get("max_temp", HEATER_MAX_TEMP))

    @property
    def _heater(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self._appliance_id, {})

    @property
    def _appliance_ref(self) -> dict[str, Any]:
        return self._heater.get("appliance") or {
            "applianceId": self._appliance_id,
            "additionalApplianceDetails": {},
        }

    @property
    def available(self) -> bool:
        return super().available and bool(self._heater.get("reachable", False))

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.HEAT if self._heater.get("is_on") else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        if not self._heater.get("is_on"):
            return HVACAction.OFF
        cur = self.current_temperature
        tgt = self.target_temperature
        if cur is not None and tgt is not None and tgt > cur:
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def current_temperature(self) -> float | None:
        val = self._heater.get("temperature")
        return float(val) if val is not None else None

    @property
    def target_temperature(self) -> float | None:
        val = self._heater.get("target_temperature")
        return float(val) if val is not None else None

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        want_on = hvac_mode != HVACMode.OFF
        lock = self.coordinator.get_control_lock(self._appliance_id)
        async with lock:
            if bool(self._heater.get("is_on")) == want_on:
                return
            prev = self.coordinator.apply_optimistic(
                self._appliance_id, is_on=want_on
            )
            try:
                if want_on:
                    res = await self.coordinator.client.async_heater_turn_on(
                        self._appliance_ref
                    )
                else:
                    res = await self.coordinator.client.async_heater_turn_off(
                        self._appliance_ref
                    )
                self.coordinator.apply_control_result(self._appliance_id, res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(self._appliance_id, prev)
                raise

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temp_raw = kwargs.get(ATTR_TEMPERATURE)
        req_mode = kwargs.get("hvac_mode")
        if temp_raw is None and req_mode is None:
            return

        target_int: int | None = None
        if temp_raw is not None:
            target_int = int(round(float(temp_raw)))
            target_int = max(int(self.min_temp), min(int(self.max_temp), target_int))

        lock = self.coordinator.get_control_lock(self._appliance_id)
        async with lock:
            cur_on = bool(self._heater.get("is_on"))
            cur_tgt = self._heater.get("target_temperature")
            want_on = cur_on if req_mode is None else (req_mode != HVACMode.OFF)

            if want_on == cur_on and (
                target_int is None or (cur_tgt is not None and int(round(float(cur_tgt))) == target_int)
            ):
                return

            opt: dict[str, Any] = {}
            if req_mode is not None:
                opt["is_on"] = want_on
            if target_int is not None:
                opt["target_temperature"] = float(target_int)
            prev = self.coordinator.apply_optimistic(self._appliance_id, **opt)

            try:
                final_res: dict[str, Any] = {}
                if req_mode is not None and want_on != cur_on:
                    if want_on:
                        final_res = await self.coordinator.client.async_heater_turn_on(
                            self._appliance_ref
                        )
                    else:
                        final_res = await self.coordinator.client.async_heater_turn_off(
                            self._appliance_ref
                        )
                if target_int is not None:
                    final_res = await self.coordinator.client.async_heater_set_temperature(
                        self._appliance_ref, target_int
                    )
                self.coordinator.apply_control_result(self._appliance_id, final_res)
                self.coordinator.schedule_verify_refresh(4.0)
            except Exception:
                self.coordinator.rollback_state(self._appliance_id, prev)
                raise
