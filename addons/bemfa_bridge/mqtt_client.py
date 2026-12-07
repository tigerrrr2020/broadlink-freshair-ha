"""Zero-dependency pure-asyncio MQTT 3.1.1 client tailored for Bemfa Cloud (port 9501/9503)."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging
import ssl
import struct
import time

_LOGGER = logging.getLogger(__name__)

PKT_CONNECT = 1
PKT_CONNACK = 2
PKT_PUBLISH = 3
PKT_PUBACK = 4
PKT_SUBSCRIBE = 8
PKT_SUBACK = 9
PKT_PINGREQ = 12
PKT_PINGRESP = 13
PKT_DISCONNECT = 14


def _encode_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def _encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        out.append(byte)
        if length == 0:
            break
    return bytes(out)


async def _read_remaining_length(reader: asyncio.StreamReader) -> int:
    multiplier = 1
    value = 0
    for _ in range(4):
        b = (await reader.readexactly(1))[0]
        value += (b & 0x7F) * multiplier
        if (b & 0x80) == 0:
            return value
        multiplier *= 128
    raise ValueError("Malformed MQTT remaining length")


class BemfaMqttClient:
    """Lightweight asyncio MQTT 3.1.1 client for Bemfa MQTT Cloud."""

    def __init__(
        self,
        uid: str,
        topics: list[str],
        on_message: Callable[[str, str], Awaitable[None]],
        on_connection_change: Callable[[bool], Awaitable[None]] | None = None,
        host: str = "mqtt.bemfa.com",
        port: int = 9501,
        use_tls: bool = False,
        keepalive: int = 60,
    ) -> None:
        self._uid = uid
        self._topics = list(topics)
        self._on_message = on_message
        self._on_connection_change = on_connection_change
        self._host = host
        self._port = port
        self._use_tls = use_tls
        self._keepalive = keepalive

        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._write_lock = asyncio.Lock()
        self._pkt_id = 0
        self._running = False
        self._connected = False
        self._runner_task: asyncio.Task[None] | None = None
        self._last_rx_mono = 0.0

    @property
    def connected(self) -> bool:
        return self._connected

    def _next_pkt_id(self) -> int:
        self._pkt_id = (self._pkt_id % 65535) + 1
        return self._pkt_id

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._runner_task = asyncio.create_task(self._run_forever(), name="bemfa_mqtt_runner")

    async def stop(self) -> None:
        self._running = False
        await self._close_transport(send_disconnect=True)
        if self._runner_task:
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass
            self._runner_task = None
        await self._set_connected(False)

    async def publish(self, topic: str, payload: str) -> bool:
        """Publish QoS 0 message (safe when disconnected — returns False)."""
        if not self._connected or self._writer is None:
            return False
        var_header = _encode_str(topic)
        body = var_header + payload.encode("utf-8")
        packet = bytes([PKT_PUBLISH << 4]) + _encode_remaining_length(len(body)) + body
        try:
            async with self._write_lock:
                if self._writer is None:
                    return False
                self._writer.write(packet)
                await asyncio.wait_for(self._writer.drain(), timeout=10.0)
            return True
        except Exception as err:
            _LOGGER.warning("Bemfa MQTT publish failed (%s): %s", topic, err)
            return False

    async def _set_connected(self, state: bool) -> None:
        if self._connected == state:
            return
        self._connected = state
        if self._on_connection_change:
            try:
                await self._on_connection_change(state)
            except Exception as err:
                _LOGGER.error("Bemfa connection callback error: %s", err)

    async def _close_transport(self, send_disconnect: bool = False) -> None:
        writer = self._writer
        self._writer = None
        self._reader = None
        if writer is not None:
            try:
                if send_disconnect and not writer.is_closing():
                    writer.write(bytes([PKT_DISCONNECT << 4, 0]))
                    await asyncio.wait_for(writer.drain(), timeout=2.0)
            except Exception:
                pass
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
            except Exception:
                pass

    async def _send_raw(self, packet: bytes) -> None:
        async with self._write_lock:
            if self._writer is None:
                raise ConnectionError("MQTT transport closed")
            self._writer.write(packet)
            await asyncio.wait_for(self._writer.drain(), timeout=10.0)

    async def _connect_once(self) -> None:
        ssl_ctx = ssl.create_default_context() if self._use_tls else None
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self._host, self._port, ssl=ssl_ctx),
            timeout=15.0,
        )
        self._reader = reader
        self._writer = writer

        # MQTT 3.1.1 CONNECT (Clean Session = 1, client_id = uid)
        var_header = (
            _encode_str("MQTT")
            + bytes([4, 0x02])
            + struct.pack("!H", self._keepalive)
        )
        payload = _encode_str(self._uid)
        body = var_header + payload
        connect_pkt = bytes([PKT_CONNECT << 4]) + _encode_remaining_length(len(body)) + body
        await self._send_raw(connect_pkt)

        # Expect CONNACK
        header = (await asyncio.wait_for(reader.readexactly(1), timeout=15.0))[0]
        rem_len = await asyncio.wait_for(_read_remaining_length(reader), timeout=15.0)
        resp = await asyncio.wait_for(reader.readexactly(rem_len), timeout=15.0)
        if (header >> 4) != PKT_CONNACK or rem_len < 2 or resp[1] != 0:
            rc = resp[1] if len(resp) >= 2 else -1
            raise ConnectionError(f"Bemfa MQTT CONNACK rejected (rc={rc})")

        self._last_rx_mono = time.monotonic()

        # Subscribe to all configured topics (QoS 1)
        if self._topics:
            pkt_id = self._next_pkt_id()
            sub_body = bytearray(struct.pack("!H", pkt_id))
            for topic in self._topics:
                sub_body.extend(_encode_str(topic))
                sub_body.append(1)  # QoS 1
            sub_pkt = (
                bytes([(PKT_SUBSCRIBE << 4) | 0x02])
                + _encode_remaining_length(len(sub_body))
                + bytes(sub_body)
            )
            await self._send_raw(sub_pkt)

        _LOGGER.info(
            "Connected to Bemfa MQTT (%s:%d), subscribed %d topics",
            self._host,
            self._port,
            len(self._topics),
        )
        await self._set_connected(True)

    async def _ping_loop(self) -> None:
        interval = max(15, self._keepalive // 2 - 5)
        while self._running and self._connected:
            await asyncio.sleep(interval)
            if not self._running or not self._connected:
                break
            if time.monotonic() - self._last_rx_mono > self._keepalive + 15:
                raise TimeoutError("Bemfa MQTT keepalive timeout")
            await self._send_raw(bytes([PKT_PINGREQ << 4, 0]))

    async def _read_loop(self) -> None:
        assert self._reader is not None
        reader = self._reader
        while self._running:
            header = (await reader.readexactly(1))[0]
            rem_len = await _read_remaining_length(reader)
            body = await reader.readexactly(rem_len) if rem_len > 0 else b""
            self._last_rx_mono = time.monotonic()

            pkt_type = header >> 4
            if pkt_type == PKT_PUBLISH:
                qos = (header >> 1) & 0x03
                if len(body) < 2:
                    continue
                tlen = struct.unpack("!H", body[:2])[0]
                topic = body[2 : 2 + tlen].decode("utf-8", errors="replace")
                offset = 2 + tlen
                if qos > 0:
                    if len(body) < offset + 2:
                        continue
                    pkt_id = struct.unpack("!H", body[offset : offset + 2])[0]
                    offset += 2
                    if qos == 1:
                        await self._send_raw(
                            bytes([PKT_PUBACK << 4, 2]) + struct.pack("!H", pkt_id)
                        )
                msg = body[offset:].decode("utf-8", errors="replace").strip()
                asyncio.create_task(self._dispatch_message(topic, msg))
            elif pkt_type in (PKT_SUBACK, PKT_PINGRESP, PKT_PUBACK):
                continue

    async def _dispatch_message(self, topic: str, msg: str) -> None:
        try:
            await self._on_message(topic, msg)
        except Exception as err:
            _LOGGER.error("Error handling Bemfa message (%s -> %s): %s", topic, msg, err)

    async def _run_forever(self) -> None:
        backoff = 2.0
        while self._running:
            ping_task: asyncio.Task[None] | None = None
            read_task: asyncio.Task[None] | None = None
            try:
                await self._connect_once()
                backoff = 2.0
                ping_task = asyncio.create_task(self._ping_loop(), name="bemfa_mqtt_ping")
                read_task = asyncio.create_task(self._read_loop(), name="bemfa_mqtt_read")
                done, pending = await asyncio.wait(
                    {ping_task, read_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    exc = task.exception()
                    if exc is not None:
                        raise exc
            except asyncio.CancelledError:
                for task in (ping_task, read_task):
                    if task and not task.done():
                        task.cancel()
                raise
            except Exception as err:
                _LOGGER.warning("Bemfa MQTT connection interrupted: %s (retry in %.0fs)", err, backoff)
            finally:
                for task in (ping_task, read_task):
                    if task and not task.done():
                        task.cancel()
                await self._close_transport(send_disconnect=False)
                await self._set_connected(False)

            if self._running:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)
