"""BroadLink Fresh Air (Broan Q-touch DC) custom integration."""
from __future__ import annotations

import logging
import os
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import discovery
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import BroadLinkFreshAirClient
from .const import DOMAIN, PLATFORMS, SESSION_FILENAME
from .coordinator import BroadLinkFreshAirCoordinator, BroadLinkHeatersCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up BroadLink Fresh Air (and optional per-room floor heating) from configuration.yaml."""
    if DOMAIN not in config:
        return True

    conf: dict[str, Any] = config.get(DOMAIN) or {}
    session_file = conf.get("session_file") or hass.config.path(SESSION_FILENAME)
    if not os.path.exists(session_file):
        _LOGGER.error("BroadLink Fresh Air session file not found: %s", session_file)
        return False

    include_heaters = bool(conf.get("include_heaters", False))

    http_session = async_get_clientsession(hass)
    client = BroadLinkFreshAirClient(http_session, session_file, hass.async_add_executor_job)
    await client._async_load_config()
    coordinator = BroadLinkFreshAirCoordinator(hass, client)

    # First refresh (tolerate temporary cloud hiccup on boot so entities still register)
    try:
        await coordinator.async_refresh()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Initial BroadLink Fresh Air refresh failed: %s", err)

    heaters_coordinator: BroadLinkHeatersCoordinator | None = None
    if include_heaters:
        heaters_coordinator = BroadLinkHeatersCoordinator(hass, client)
        try:
            await heaters_coordinator.async_refresh()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Initial BroadLink Heaters discovery failed: %s", err)

    hass.data[DOMAIN] = {
        "client": client,
        "coordinator": coordinator,
        "heaters_coordinator": heaters_coordinator,
    }

    platforms = list(PLATFORMS)
    if include_heaters:
        platforms.append("climate")

    for platform in platforms:
        hass.async_create_task(
            discovery.async_load_platform(hass, platform, DOMAIN, {}, config)
        )

    return True
