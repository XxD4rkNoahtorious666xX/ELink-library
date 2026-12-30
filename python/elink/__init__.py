"""E-Link 0.3: ID-based peer discovery and unframed TCP byte streams."""
from __future__ import annotations

import math
import socket
from time import monotonic, sleep
from typing import NamedTuple
from . import _native

__all__ = ["ELink", "StreamEvent", "JSONLinesDecoder", "DiscoveredPeer", "discover_peers"]


class StreamEvent(NamedTuple):
    kind: str
    sender: str
    session: int
    data: bytes


def _valid_id(value):
    if not isinstance(value, str) or not 0 < len(value) <= 128 or not any(ord(c) > 32 for c in value) or "\0" in value:
        return False
    try:
        return len(value.encode("utf-8")) <= 512
    except UnicodeError:
        return False


def _ms(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 4294967:
        raise ValueError("Intervals must be positive and finite (seconds)")
    return max(1, round(value * 1000))


def _int(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return value


class DiscoveredPeer(NamedTuple):
    elink_id: str
    ip: str
    connect_port: int


def discover_peers(search_port: int = 15001, duration: float = 6.0):
    """Passively discover wire-v2 E-Link advertisements.

    Opens a shared UDP receive socket only; no ID is announced and no TCP
    connection is opened. Blocks for duration seconds. Distinct endpoints
    are retained even when several devices advertise the same ID.
    """
    _int(search_port, 1, 65535, "search_port")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Duration must be positive and finite")
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        receiver.bind(("0.0.0.0", search_port))
        deadline = monotonic() + duration
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            receiver.settimeout(remaining)
            try:
                data, (ip, _) = receiver.recvfrom(65535)
            except socket.timeout:
                break
            decoded = _native.parse_advertisement(data)
            if decoded is not None:
                elink_id, port = decoded
                found.add(DiscoveredPeer(elink_id, ip, port))
    return sorted(found, key=lambda p: (p.elink_id.casefold(), p.ip, p.connect_port))


class ELink:
    """One E-Link node, with a background native TCP/discovery worker."""

    def __init__(self, elinkID: str, network_broadcast_ip: str = "255.255.255.255",
                 connect_port: int = 15000, search_port: int = 15001, *,
                 broadcast_interval: float = 5, connect_timeout: float = 2,
                 handshake_timeout: float = 5, keepalive_idle: int = 5,
                 keepalive_interval: int = 5, keepalive_count: int = 3,
                 max_connections: int = 64, max_send_bytes: int = 1024 * 1024,
                 max_receive_bytes: int = 4 * 1024 * 1024,
                 max_receive_events: int = 2048):
        if not _valid_id(elinkID):
            raise ValueError("Invalid E-Link ID")
        _int(connect_port, 1, 65535, "connect_port")
        _int(search_port, 1, 65535, "search_port")
        socket.inet_pton(socket.AF_INET, network_broadcast_ip)
        _int(keepalive_idle, 1, 3600, "keepalive_idle")
        _int(keepalive_interval, 1, 3600, "keepalive_interval")
        _int(keepalive_count, 1, 100, "keepalive_count")
        _int(max_connections, 1, 65535, "max_connections")
        _int(max_send_bytes, 1, 2**31 - 1, "max_send_bytes")
        _int(max_receive_bytes, 1, 2**31 - 1, "max_receive_bytes")
        _int(max_receive_events, 3, 2**31 - 1, "max_receive_events")
        self.__id = elinkID
        self.__native = _native.create(
            elinkID, network_broadcast_ip, connect_port, search_port,
            _ms(broadcast_interval), _ms(connect_timeout), _ms(handshake_timeout),
            keepalive_idle, keepalive_interval, keepalive_count, max_connections,
            max_send_bytes, max_receive_bytes, max_receive_events,
        )

    @property
    def elinkID(self):
        return self.__id

    @property
    def running(self):
        return _native.running(self.__native)

    @property
    def last_error(self):
        return _native.last_error(self.__native)

    def start(self):
        return _native.start(self.__native)

    def stop(self):
        _native.stop(self.__native)

    def add_connection(self, elinkID: str):
        if not _valid_id(elinkID) or elinkID == self.elinkID:
            raise ValueError("Invalid remote E-Link ID")
        _native.add_connection(self.__native, elinkID)

    def disconnect(self, elinkID: str):
        return _native.disconnect(self.__native, elinkID)

    def is_connected(self, elinkID: str):
        return _native.is_connected(self.__native, elinkID)

    def get_connections(self):
        return _native.connections(self.__native)

    def get_wanted_connections(self):
        return _native.wanted_connections(self.__native)

    def get_session(self, elinkID: str) -> int | None:
        """Local session identifier; changes whenever the peer reconnects."""
        return _native.session(self.__native, elinkID)

    def send(self, elinkID: str, data: bytes | bytearray | memoryview, *,
             session: int | None = None) -> bool:
        """Queue all bytes or none. True is NOT a delivery receipt."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("data must be bytes, bytearray or memoryview; encode text or use send_json")
        if session is not None:
            _int(session, 1, 2**64 - 1, "session")
        payload = data if isinstance(data, bytes) else bytes(data)
        return _native.send(self.__native, elinkID, payload, 0 if session is None else session)

    def send_json(self, elinkID: str, value, *, session: int | None = None) -> bool:
        """Optional application-level UTF-8 JSON Lines (one LF per value)."""
        import json
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
        return self.send(elinkID, payload, session=session)

    def _wait(self, method, timeout):
        if timeout is not None and (not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout < 0):
            raise ValueError("timeout must be non-negative and finite")
        deadline = None if timeout is None else monotonic() + timeout
        while True:
            result = method(self.__native)
            if result is not None:
                return result
            if not self.running:
                return None
            remaining = 0.01 if deadline is None else min(0.01, deadline - monotonic())
            if remaining <= 0:
                return None
            sleep(remaining)

    def receive(self, timeout: float | None = None) -> tuple[str, bytes] | None:
        """Return arbitrary stream chunk; None on timeout/stop. Skips events."""
        return self._wait(_native.receive, timeout)

    def receive_event(self, timeout: float | None = None) -> StreamEvent | None:
        """Read connected/data/disconnected events from the same receive queue."""
        result = self._wait(_native.receive_event, timeout)
        return None if result is None else StreamEvent(*result)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()


class JSONLinesDecoder:
    """Optional per-stream parser. Use one instance per peer session."""
    def __init__(self, max_line_bytes: int = 1024 * 1024):
        self.max_line_bytes = _int(max_line_bytes, 1, 2**31 - 1, "max_line_bytes")
        self._buffer = bytearray()

    def reset(self):
        self._buffer.clear()

    def feed(self, data: bytes):
        import json
        values = []
        # Parse incrementally; a TCP chunk may contain partial or several lines.
        parts = data.split(b"\n")
        for index, part in enumerate(parts):
            if len(self._buffer) + len(part) > self.max_line_bytes:
                self.reset()
                raise ValueError("JSON line exceeds maximum length")
            self._buffer.extend(part)
            if index != len(parts) - 1:
                raw = bytes(self._buffer)
                self.reset()
                values.append(json.loads(raw.decode("utf-8")))
        return values
