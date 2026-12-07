"""DataUpdateCoordinator for BroadLink Fresh Air."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BroadLinkApiError, BroadLinkAuthError, BroadLinkFreshAirClient
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class BroadLinkFreshAirCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls BroadLink cloud for Broan fresh air state with optimistic UI support."""

    def __init__(self, hass: HomeAssistant, client: BroadLinkFreshAirClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.client = client
        self.control_lock = asyncio.Lock()
        self._last_control_mono: float = 0.0
        self._unsub_verify: CALLBACK_TYPE | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        poll_start = time.monotonic()
        try:
            fresh = await self.client.async_query_state()
        except BroadLinkAuthError as err:
            raise UpdateFailed(f"BroadLink 登录会话可能已过期，请重新抓包更新 session 文件: {err}") from err
        except (BroadLinkApiError, FileNotFoundError, KeyError, ValueError) as err:
            raise UpdateFailed(f"获取新风状态失败: {err}") from err

        # Do not let a stale poll that started before a user control command overwrite newer optimistic/control state
        if self.data and (self._last_control_mono > poll_start or self.control_lock.locked()):
            return dict(self.data)
        return fresh

    def apply_optimistic(self, **updates: Any) -> dict[str, Any]:
        """Immediately update HA state for instant UI feedback; returns snapshot for rollback."""
        prev = dict(self.data or {})
        merged = dict(prev)
        for k, v in updates.items():
            if v is not None:
                merged[k] = v
        self._last_control_mono = time.monotonic()
        self.async_set_updated_data(merged)
        return prev

    def rollback_state(self, prev: dict[str, Any]) -> None:
        """Restore previous state if a cloud control call fails."""
        self._last_control_mono = time.monotonic()
        self.async_set_updated_data(dict(prev))

    def apply_control_result(self, parsed: dict[str, Any]) -> None:
        """Merge fresh attributes returned by control responses immediately."""
        self._last_control_mono = time.monotonic()
        if not parsed or not parsed.get("raw"):
            return
        merged = dict(self.data or {})
        for k, v in parsed.items():
            if v is not None:
                merged[k] = v
        self.async_set_updated_data(merged)

    def schedule_verify_refresh(self, delay: float = 4.0) -> None:
        """Schedule a debounced follow-up poll to reconcile hardware state & PM2.5 after control."""
        if self._unsub_verify is not None:
            self._unsub_verify()
            self._unsub_verify = None

        @callback
        def _trigger(_now: Any) -> None:
            self._unsub_verify = None
            self.hass.async_create_task(self.async_request_refresh())

        self._unsub_verify = async_call_later(self.hass, delay, _trigger)
