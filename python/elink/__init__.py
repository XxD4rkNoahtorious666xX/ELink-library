"""Python API for the common native E-Link C++ engine."""
from __future__ import annotations
import json
import math
import socket
from time import monotonic, sleep
from . import _native

__all__ = ["ELink"]


def _valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and bool(value.strip()) and "\0" not in value


def _ms(value):
    if not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 4294967:
        raise ValueError("Intervals must be positive and finite (seconds)")
    return max(1, round(value * 1000))


class ELink:
    """E-Link with automatic discovery and native C++ networking."""

    def __init__(self, elinkID: str, network_broadcast_ip: str = "255.255.255.255",
                 connect_port: int = 15000, search_port: int = 15001, *,
                 broadcast_interval: float = 5, heartbeat_interval: float = 5,
                 heartbeat_timeout: float = 15, connect_timeout: float = 2,
                 handshake_timeout: float = 5):
        if not _valid_id(elinkID):
            raise ValueError("Invalid E-Link ID")
        if any(type(p) is not int or not 1 <= p <= 65535 for p in (connect_port, search_port)):
            raise ValueError("Ports must be integers between 1 and 65535")
        socket.inet_pton(socket.AF_INET, network_broadcast_ip)
        self.__id = elinkID
        self.__native = _native.create(
            elinkID, network_broadcast_ip, connect_port, search_port,
            *map(_ms, (broadcast_interval, heartbeat_interval, heartbeat_timeout,
                       connect_timeout, handshake_timeout))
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

    @property
    def dropped_messages(self):
        return _native.dropped(self.__native)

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

    def send(self, elinkID: str, message: dict):
        """True means accepted into the bounded native send queue."""
        if not isinstance(message, dict):
            raise TypeError("message must be a dict")
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return _native.send(self.__native, elinkID, data)

    def receive(self, timeout: float | None = None):
        """Wait for (sender, dict). None on timeout or stop."""
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
            raise ValueError("timeout must be non-negative and finite")
        deadline = None if timeout is None else monotonic() + timeout
        while True:
            result = _native.receive(self.__native)
            if result is not None:
                sender, data = result
                return sender, json.loads(data)
            if not self.running:
                return None
            remaining = 0.01 if deadline is None else min(0.01, deadline - monotonic())
            if remaining <= 0:
                return None
            sleep(remaining)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()
