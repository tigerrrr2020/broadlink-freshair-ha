"""Bemfa MQTT Bridge for XiaoAi / Mi Home voice control."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_HOMEASSISTANT_STOP,
    EVENT_STATE_CHANGED,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, Event, HomeAssistant, State, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.typing import ConfigType

from .mqtt_client import BemfaMqttClient

_LOGGER = logging.getLogger(__name__)

DOMAIN = "bemfa_bridge"

CONF_UID = "uid"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_USE_TLS = "use_tls"
CONF_PUBLISH_SUFFIX = "publish_suffix"
CONF_DEVICES = "devices"
CONF_TOPIC = "topic"
CONF_ENTITY_ID = "entity_id"
CONF_TYPE = "type"

# Bemfa 003 fan protocol supports 4 discrete speeds (on#1 .. on#4) for XiaoAi / Mi Home.
# Broan Q-touch DC has 5 speeds in HA (20% 低 / 40% 中低 / 60% 中 / 80% 中高 / 100% 高).
# Default mapping covers 低 / 中 / 中高 / 高. If you prefer 低 / 中低 / 中 / 高,
# change this dict to {1: 20, 2: 40, 3: 60, 4: 100} and adjust thresholds in _pct_to_bemfa_speed.
BEMFA_SPEED_TO_PCT = {
    1: 20,   # 低
    2: 60,   # 中
    3: 80,   # 中高
    4: 100,  # 高
}

DEVICE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TOPIC): cv.string,
        vol.Required(CONF_ENTITY_ID): cv.entity_id,
        vol.Optional(CONF_TYPE): vol.In(["fan", "switch"]),
    }
)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_UID): cv.string,
                vol.Optional(CONF_HOST, default="mqtt.bemfa.com"): cv.string,
                vol.Optional(CONF_PORT, default=9501): cv.port,
                vol.Optional(CONF_USE_TLS, default=False): cv.boolean,
                vol.Optional(CONF_PUBLISH_SUFFIX, default="/up"): cv.string,
                vol.Required(CONF_DEVICES): vol.All(cv.ensure_list, [DEVICE_SCHEMA]),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


def _pct_to_bemfa_speed(pct: Any) -> int | None:
    if pct is None:
        return None
    try:
        val = int(round(float(pct)))
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    if val <= 25:
        return 1
    if val <= 65:
        return 2
    if val <= 85:
        return 3
    return 4


def _format_state_payload(dev_type: str, state: State | None) -> str | None:
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    if dev_type == "switch":
        return "on" if state.state == STATE_ON else "off"
    if dev_type == "fan":
        if state.state != STATE_ON:
            return "off"
        spd = _pct_to_bemfa_speed(state.attributes.get("percentage"))
        return f"on#{spd}" if spd is not None else "on"
    return None


class BemfaBridgeManager:
    """Manages bidirectional sync between HA entities and Bemfa MQTT topics."""

    def __init__(
        self,
        hass: HomeAssistant,
        uid: str,
        host: str,
        port: int,
        use_tls: bool,
        publish_suffix: str,
        devices: list[dict[str, Any]],
    ) -> None:
        self.hass = hass
        self._publish_suffix = publish_suffix
        self._topic_map: dict[str, dict[str, str]] = {}
        self._entity_to_topics: dict[str, list[str]] = {}
        self._last_published: dict[str, str] = {}
        self._status_listeners: list[Any] = []
        self._remove_state_listener: Any = None

        for item in devices:
            topic = item[CONF_TOPIC].strip()
            entity_id = item[CONF_ENTITY_ID].strip()
            dev_type = item.get(CONF_TYPE) or entity_id.split(".", 1)[0]
            self._topic_map[topic] = {
                "entity_id": entity_id,
                "type": dev_type,
            }
            self._entity_to_topics.setdefault(entity_id, []).append(topic)

        self.client = BemfaMqttClient(
            uid=uid,
            topics=list(self._topic_map.keys()),
            on_message=self._handle_bemfa_message,
            on_connection_change=self._handle_connection_change,
            host=host,
            port=port,
            use_tls=use_tls,
        )

    @property
    def connected(self) -> bool:
        return self.client.connected

    @property
    def topic_count(self) -> int:
        return len(self._topic_map)

    @property
    def topics(self) -> list[str]:
        return list(self._topic_map.keys())

    def add_status_listener(self, listener: Any) -> None:
        self._status_listeners.append(listener)

    def start(self) -> None:
        if self._remove_state_listener is None:
            self._remove_state_listener = self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._handle_ha_state_changed
            )
        self.client.start()

    async def stop(self) -> None:
        if self._remove_state_listener is not None:
            self._remove_state_listener()
            self._remove_state_listener = None
        await self.client.stop()

    async def _handle_connection_change(self, connected: bool) -> None:
        for listener in self._status_listeners:
            listener()
        if connected:
            # Force initial state sync for all mapped topics
            self._last_published.clear()
            for topic in self._topic_map:
                await self._sync_topic_from_ha(topic, force=True)

    @callback
    def _handle_ha_state_changed(self, event: Event) -> None:
        entity_id: str | None = event.data.get("entity_id")
        if not entity_id or entity_id not in self._entity_to_topics:
            return
        new_state: State | None = event.data.get("new_state")
        for topic in self._entity_to_topics[entity_id]:
            self.hass.async_create_task(
                self._sync_topic_state(topic, new_state, force=False)
            )

    async def _sync_topic_from_ha(self, topic: str, force: bool = False) -> None:
        meta = self._topic_map.get(topic)
        if not meta:
            return
        state = self.hass.states.get(meta["entity_id"])
        await self._sync_topic_state(topic, state, force=force)

    async def _sync_topic_state(
        self, topic: str, state: State | None, force: bool = False
    ) -> None:
        meta = self._topic_map.get(topic)
        if not meta or not self.client.connected:
            return
        payload = _format_state_payload(meta["type"], state)
        if payload is None:
            return
        if not force and self._last_published.get(topic) == payload:
            return
        pub_topic = f"{topic}{self._publish_suffix}"
        if await self.client.publish(pub_topic, payload):
            self._last_published[topic] = payload
            _LOGGER.debug("Synced HA -> Bemfa: %s = %s", pub_topic, payload)

    async def _handle_bemfa_message(self, topic: str, msg: str) -> None:
        meta = self._topic_map.get(topic)
        if not meta:
            return
        entity_id = meta["entity_id"]
        dev_type = meta["type"]
        parts = [p.strip().lower() for p in msg.split("#") if p.strip() != ""]
        if not parts:
            return

        action = parts[0]
        _LOGGER.info("Bemfa -> HA command: topic=%s entity=%s msg=%s", topic, entity_id, msg)

        if dev_type == "switch":
            if action == "on":
                await self.hass.services.async_call(
                    "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=False
                )
            elif action == "off":
                await self.hass.services.async_call(
                    "switch", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=False
                )
            return

        if dev_type == "fan":
            if action == "off":
                await self.hass.services.async_call(
                    "fan", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=False
                )
                return
            if action == "on":
                if len(parts) >= 2:
                    try:
                        spd_num = int(parts[1])
                    except ValueError:
                        spd_num = 0
                    if spd_num > 0:
                        pct = BEMFA_SPEED_TO_PCT.get(min(max(spd_num, 1), 4), 60)
                        await self.hass.services.async_call(
                            "fan",
                            "set_percentage",
                            {ATTR_ENTITY_ID: entity_id, "percentage": pct},
                            blocking=False,
                        )
                        return
                await self.hass.services.async_call(
                    "fan", SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=False
                )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Bemfa MQTT Bridge integration."""
    conf = config.get(DOMAIN)
    if not conf:
        return True

    manager = BemfaBridgeManager(
        hass=hass,
        uid=conf[CONF_UID],
        host=conf[CONF_HOST],
        port=conf[CONF_PORT],
        use_tls=conf[CONF_USE_TLS],
        publish_suffix=conf[CONF_PUBLISH_SUFFIX],
        devices=conf[CONF_DEVICES],
    )
    hass.data[DOMAIN] = {"manager": manager}

    hass.async_create_task(
        async_load_platform(hass, "binary_sensor", DOMAIN, {}, config)
    )

    async def _on_stop(_event: Event) -> None:
        await manager.stop()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _on_stop)

    if hass.state == CoreState.running:
        manager.start()
    else:
        @callback
        def _on_started(_event: Event) -> None:
            manager.start()

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started)

    return True
