"""Async API client for BroadLink DuerOS houseproxy fresh air control."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

_TRANSIENT_DUEROS_ERRORS = (
    "TargetConnectivityUnstableError",
    "TargetBridgeConnectivityUnstableError",
    "TargetHardwareMalfunctionError",
    "DriverInternalError",
    "DependentServiceUnavailableError",
)
_MIN_CALL_INTERVAL = 0.25
_MAX_ATTEMPTS = 2
_RETRY_DELAY = 0.65


class BroadLinkAuthError(Exception):
    """Raised when BroadLink session appears expired or unauthorized."""


class BroadLinkApiError(Exception):
    """Raised when BroadLink cloud returns an error."""


class BroadLinkFreshAirClient:
    """Client for BroadLink houseproxy DuerOS ConnectedHome endpoint."""

    def __init__(self, session: aiohttp.ClientSession, config_path: str, executor=None) -> None:
        self._http = session
        self._config_path = config_path
        self._executor = executor
        self._cached_mtime: float = 0.0
        self._cfg: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self._last_call_mono: float = 0.0

    def _load_config(self) -> dict[str, Any]:
        """Load session & appliance JSON, auto-reloading when file changes on disk."""
        st = os.stat(self._config_path)
        if self._cfg is None or st.st_mtime != self._cached_mtime:
            with open(self._config_path, "r", encoding="utf-8") as fh:
                self._cfg = json.load(fh)
            self._cached_mtime = st.st_mtime
            _LOGGER.info("Loaded BroadLink fresh air session config from %s", self._config_path)
        return self._cfg

    async def _async_load_config(self) -> dict[str, Any]:
        if self._executor is not None:
            return await self._executor(self._load_config)
        return self._load_config()

    @property
    def appliance_id(self) -> str:
        cfg = self._load_config()
        return cfg["appliance"]["applianceId"]

    @property
    def appliance_name(self) -> str:
        cfg = self._load_config()
        return cfg["appliance"].get("friendlyName") or "客厅新风"

    async def _post(self, namespace: str, name: str, extra_payload: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = await self._async_load_config()
        sess = cfg["session"]
        app = cfg["appliance"]

        payload: dict[str, Any] = {
            "cookie": sess["cookie"],
            "appliance": {
                "additionalApplianceDetails": app["additionalApplianceDetails"],
                "applianceId": app["applianceId"],
            },
            "applianceId": app["applianceId"],
        }
        if extra_payload:
            payload.update(extra_payload)

        headers = {
            **sess["headers"],
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
        }

        async with self._lock:
            last_err: Exception | None = None
            for attempt in range(1, _MAX_ATTEMPTS + 1):
                elapsed = time.monotonic() - self._last_call_mono
                if elapsed < _MIN_CALL_INTERVAL:
                    await asyncio.sleep(_MIN_CALL_INTERVAL - elapsed)

                body = {
                    "header": {
                        "messageId": f"ha_{int(time.time() * 1000)}_{attempt}",
                        "name": name,
                        "namespace": namespace,
                        "payloadVersion": "1",
                    },
                    "payload": payload,
                }

                try:
                    async with self._http.post(
                        sess["url"],
                        json=body,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=12),
                    ) as resp:
                        text = await resp.text()
                        self._last_call_mono = time.monotonic()
                        if resp.status in (401, 403):
                            raise BroadLinkAuthError(f"HTTP {resp.status}: session expired or unauthorized")
                        if resp.status >= 500:
                            last_err = BroadLinkApiError(f"HTTP {resp.status}: {text[:200]}")
                            if attempt < _MAX_ATTEMPTS:
                                _LOGGER.debug("BroadLink transient HTTP %s on %s, retrying...", resp.status, name)
                                await asyncio.sleep(_RETRY_DELAY)
                                continue
                            raise last_err
                        if resp.status != 200:
                            raise BroadLinkApiError(f"HTTP {resp.status}: {text[:200]}")
                        data = json.loads(text)
                except (aiohttp.ClientError, TimeoutError) as err:
                    self._last_call_mono = time.monotonic()
                    last_err = BroadLinkApiError(f"Network error calling BroadLink cloud: {err}")
                    if attempt < _MAX_ATTEMPTS:
                        _LOGGER.debug("BroadLink network error on %s (%s), retrying...", name, err)
                        await asyncio.sleep(_RETRY_DELAY)
                        continue
                    raise last_err from err
                except json.JSONDecodeError as err:
                    self._last_call_mono = time.monotonic()
                    raise BroadLinkApiError(f"Invalid JSON response: {err}") from err

                # Check BroadLink outer status error (e.g. -1001 / -2000 / session expired)
                if isinstance(data, dict) and "status" in data and data.get("status") not in (0, None):
                    msg = str(data.get("msg") or data.get("status"))
                    if "session" in msg.lower() or "login" in msg.lower() or "token" in msg.lower() or data.get("status") in (-1001, -1004, -30001):
                        raise BroadLinkAuthError(f"BroadLink auth error ({data.get('status')}): {msg}")
                    raise BroadLinkApiError(f"BroadLink status error ({data.get('status')}): {msg}")

                resp_header = data.get("header", {})
                resp_name = str(resp_header.get("name") or "")
                if "Error" in resp_name or "Expired" in resp_name:
                    if "Expired" in resp_name or "Auth" in resp_name or "InvalidAccessToken" in resp_name:
                        raise BroadLinkAuthError(f"BroadLink DuerOS auth error: {resp_name}")
                    if resp_name in _TRANSIENT_DUEROS_ERRORS and attempt < _MAX_ATTEMPTS:
                        _LOGGER.debug("BroadLink transient %s on %s, retrying after %.2fs...", resp_name, name, _RETRY_DELAY)
                        await asyncio.sleep(_RETRY_DELAY)
                        continue
                    raise BroadLinkApiError(f"BroadLink DuerOS error: {resp_name}")

                return data

            raise last_err or BroadLinkApiError(f"BroadLink request failed: {name}")

    @staticmethod
    def parse_attributes(data: dict[str, Any]) -> dict[str, Any]:
        """Parse DuerOS attributes list into normalized state dict."""
        attrs_list = data.get("payload", {}).get("attributes") or []
        raw: dict[str, Any] = {}
        for item in attrs_list:
            name = item.get("name")
            if name is not None:
                raw[name] = item.get("value")

        turn_on = raw.get("turnOnState")
        return {
            "is_on": str(turn_on).upper() == "ON" if turn_on is not None else None,
            "mode": raw.get("mode"),
            "fan_speed": int(raw["fanSpeed"]) if raw.get("fanSpeed") is not None else None,
            "pm25": raw.get("pm25"),
            "temperature": raw.get("temperature"),
            "outdoor_temperature": raw.get("envtemp1"),
            "humidity": raw.get("humidity"),
            "fault_state": raw.get("faultState"),
            "raw": raw,
        }

    async def async_query_state(self) -> dict[str, Any]:
        data = await self._post("DuerOS.ConnectedHome.Query", "ReportStateRequest")
        parsed = self.parse_attributes(data)
        if parsed["is_on"] is None and not parsed["raw"]:
            raise BroadLinkApiError("Empty attributes returned from ReportStateRequest")
        return parsed

    async def async_turn_on(self) -> dict[str, Any]:
        data = await self._post("DuerOS.ConnectedHome.Control", "TurnOnRequest")
        return self.parse_attributes(data)

    async def async_turn_off(self) -> dict[str, Any]:
        data = await self._post("DuerOS.ConnectedHome.Control", "TurnOffRequest")
        return self.parse_attributes(data)

    async def async_set_mode(self, mode_code: str) -> dict[str, Any]:
        data = await self._post(
            "DuerOS.ConnectedHome.Control",
            "SetModeRequest",
            {"mode": {"deviceType": "AIR_CONDITION", "value": mode_code}},
        )
        return self.parse_attributes(data)

    async def async_set_fan_speed(self, speed_code: int) -> dict[str, Any]:
        data = await self._post(
            "DuerOS.ConnectedHome.Control",
            "SetFanSpeedRequest",
            {"fanSpeed": {"value": int(speed_code)}},
        )
        return self.parse_attributes(data)
