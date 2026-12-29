"""Integration tests for native E-Link v0.3 / wire v2 on IPv4 LAN/loopback."""
import os
import socket
import struct
import time
import unittest
from elink import ELink, JSONLinesDecoder


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(condition, timeout=5):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.015)
    return bool(condition())


def new_link(name, udp_port, **kw):
    config = dict(network_broadcast_ip="127.255.255.255",
                  connect_port=free_port(socket.SOCK_STREAM), search_port=udp_port,
                  broadcast_interval=0.12, connect_timeout=0.7, handshake_timeout=0.8,
                  keepalive_idle=1, keepalive_interval=1, keepalive_count=3)
    config.update(kw)
    return ELink(name, **config)


def hello(name):
    data = name.encode()
    return struct.pack(">4sBBH", b"ELNK", 2, 2, len(data)) + data


def read_exact(sock, n):
    result = bytearray()
    while len(result) < n:
        part = sock.recv(n - len(result))
        if not part:
            raise EOFError("Peer disconnected")
        result.extend(part)
    return bytes(result)


def read_stream(node, wanted, n, timeout=5):
    result = bytearray()
    deadline = time.monotonic() + timeout
    while len(result) < n:
        item = node.receive(timeout=max(0, deadline-time.monotonic()))
        if item is None:
            raise TimeoutError("Stream truncated")
        sender, data = item
        if sender != wanted:
            raise AssertionError(f"Unexpected sender {sender}")
        result.extend(data)
    return bytes(result)


class TestELink(unittest.TestCase):
    def pair(self, both=False, **kwargs):
        udp = free_port(socket.SOCK_DGRAM)
        a = new_link("A", udp, **kwargs)
        b = new_link("B", udp, **kwargs)
        a.add_connection("B")
        if both:
            b.add_connection("A")
        self.addCleanup(a.stop)
        self.addCleanup(b.stop)
        b.start()
        a.start()
        self.assertTrue(wait_for(lambda: a.is_connected("B") and b.is_connected("A")))
        return a,b

    def test_discovery_binary_bidirectional(self):
        a,b = self.pair()
        payload = bytes(range(256))*20+b"\0\r\nELNK"
        self.assertTrue(a.send("B",payload))
        self.assertEqual(read_stream(b,"A",len(payload)),payload)
        self.assertTrue(b.send("A",memoryview(payload[::-1])))
        self.assertEqual(read_stream(a,"B",len(payload)),payload[::-1])
        self.assertEqual(a.get_connections(),["B"])
        self.assertEqual(a.get_wanted_connections(),["B"])
        self.assertFalse(a.send("missing", b"no"))
        with self.assertRaises(TypeError):
            a.send("B", {"not":"bytes"})

    def test_both_want_connection(self):
        a,b = self.pair(both=True)
        time.sleep(0.6)
        self.assertEqual(a.get_connections(),["B"])
        self.assertEqual(b.get_connections(),["A"])
        self.assertTrue(a.send("B",b"first"))
        self.assertEqual(read_stream(b,"A",5),b"first")
        self.assertTrue(b.send("A",b"second"))
        self.assertEqual(read_stream(a,"B",6),b"second")

    def test_large_binary_stream_with_backpressure(self):
        a,b = self.pair(max_send_bytes=16384,max_receive_bytes=8192,max_receive_events=8)
        data=os.urandom(2*1024*1024)+b"\0\xff\x00"
        self.assertFalse(a.send("B",data)) # never partially queues oversized call
        self.assertTrue(a.send("B",data[:8192]))
        pos=8192
        received=bytearray()
        deadline=time.monotonic()+30
        session=a.get_session("B")
        # Deliberately pause app reads to fill receive queue.
        time.sleep(0.25)
        while len(received)<len(data) and time.monotonic()<deadline:
            if pos<len(data):
                chunk=data[pos:pos+8192]
                if a.send("B",chunk,session=session):pos+=len(chunk)
                elif not a.is_connected("B"):self.fail("Lost connection")
            item=b.receive(timeout=0.02)
            if item:
                self.assertEqual(item[0],"A")
                received.extend(item[1])
        self.assertEqual(pos,len(data))
        self.assertEqual(bytes(received),data)

    def test_reconnect_session_events(self):
        a,b=self.pair()
        original=a.get_session("B")
        self.assertIsNotNone(original)
        event=a.receive_event(timeout=1)
        self.assertEqual((event.kind,event.sender,event.session),("connected","B",original))
        b.stop()
        self.assertTrue(wait_for(lambda: not a.is_connected("B")))
        event=a.receive_event(timeout=1)
        self.assertEqual((event.kind,event.session),("disconnected",original))
        b.start()
        self.assertTrue(wait_for(lambda: a.is_connected("B") and b.is_connected("A")))
        current=a.get_session("B")
        self.assertNotEqual(original,current)
        self.assertFalse(a.send("B",b"stale",session=original))
        self.assertTrue(a.send("B",b"new",session=current))
        self.assertEqual(read_stream(b,"A",3),b"new")
        self.assertTrue(a.disconnect("B"))
        self.assertEqual(a.get_wanted_connections(),[])

    def test_json_lines_optional(self):
        a,b=self.pair()
        self.assertTrue(a.send_json("B",{"text":"Bø 🐱"}))
        self.assertTrue(a.send_json("B",{"n":2}))
        decoder=JSONLinesDecoder()
        values=[]
        deadline=time.monotonic()+3
        while len(values)<2 and time.monotonic()<deadline:
            received=b.receive(timeout=0.2)
            if received:values.extend(decoder.feed(received[1]))
        self.assertEqual(values,[{"text":"Bø 🐱"},{"n":2}])
        decoder=JSONLinesDecoder(20)
        self.assertEqual(decoder.feed(b'{"x":'),[])
        self.assertEqual(decoder.feed(b'1}\n{"y":2}\n'),[{"x":1},{"y":2}])
        with self.assertRaises(ValueError):decoder.feed(b"x"*21)

    def test_tcp_heartbeat_without_any_udp_broadcast(self):
        # CI's existing Windows filter uses this name. Wire v2 instead uses
        # native keepalive and sends NO heartbeat bytes into the app stream.
        tcp=free_port(socket.SOCK_STREAM)
        node=new_link("Server",free_port(socket.SOCK_DGRAM),connect_port=tcp)
        self.addCleanup(node.stop)
        node.start()
        with socket.create_connection(("127.0.0.1",tcp),timeout=3) as raw:
            raw.settimeout(2)
            self.assertEqual(read_exact(raw,len(hello("Server"))),hello("Server"))
            h=hello("Raw")
            raw.sendall(h[:3])
            time.sleep(0.03)
            payload=b"raw\x00payload\xff\nELNK"
            # Last handshake bytes and payload intentionally coalesce.
            raw.sendall(h[3:]+payload)
            self.assertTrue(wait_for(lambda: node.is_connected("Raw")))
            self.assertEqual(read_stream(node,"Raw",len(payload)),payload)
            reply=bytes(range(256))
            self.assertTrue(node.send("Raw",reply))
            self.assertEqual(read_exact(raw,len(reply)),reply)
            # No application framing or ping/pong bytes on the native wire.
            raw.settimeout(1.5)
            with self.assertRaises(socket.timeout):
                raw.recv(1)
            self.assertTrue(node.is_connected("Raw"))

    def test_invalid_handshake_and_stop(self):
        tcp=free_port(socket.SOCK_STREAM)
        node=new_link("Server",free_port(socket.SOCK_DGRAM),connect_port=tcp)
        self.addCleanup(node.stop)
        node.start()
        with socket.create_connection(("127.0.0.1",tcp),timeout=2) as raw:
            raw.settimeout(2)
            read_exact(raw,len(hello("Server")))
            raw.sendall(b"ELNK\x01\x02\x00\x03old")
            try:
                self.assertEqual(raw.recv(1),b"")
            except ConnectionResetError:
                pass  # closing with unread invalid handshake bytes may send RST
        with socket.create_connection(("127.0.0.1",tcp),timeout=2) as raw:
            raw.sendall(b"EL")
            node.stop()
            self.assertFalse(node.running)
        self.assertTrue(node.start())


if __name__=="__main__":
    unittest.main()
