import socket
import struct
import threading
import time
import unittest
from elink import ELink, discover_peers, DiscoveredPeer
from elink import _native


def port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def advertise(id, tcp):
    return struct.pack(">4sBBHH", b"ELNK", 2, 1, len(id), tcp) + id


class TestPassiveDiscovery(unittest.TestCase):
    def test_wire_parser(self):
        self.assertEqual(_native.parse_advertisement(advertise("EKS-æ".encode(), 15000)), ("EKS-æ", 15000))
        for packet in (b"{}", b"ELNK", advertise(b"A",0),
                       advertise(b"\xff",1), advertise(b"A",1)+b"extra",
                       advertise(b"A",1).replace(b"\x02\x01",b"\x01\x01",1)):
            self.assertIsNone(_native.parse_advertisement(packet))

    def test_two_native_nodes_same_host(self):
        udp = port(socket.SOCK_DGRAM)
        tcp1, tcp2 = port(socket.SOCK_STREAM), port(socket.SOCK_STREAM)
        while tcp2 == tcp1:
            tcp2 = port(socket.SOCK_STREAM)
        nodes = [ELink("EKS-Server",network_broadcast_ip="127.255.255.255",
                       search_port=udp,connect_port=tcp1,broadcast_interval=.1),
                 ELink("EKS-Client",network_broadcast_ip="127.255.255.255",
                       search_port=udp,connect_port=tcp2,broadcast_interval=.1)]
        # Make an actual active TCP connection as well; passive scan should
        # observe both nodes while existing network traffic is running.
        nodes[1].add_connection("EKS-Server")
        try:
            for node in nodes: node.start()
            peers = discover_peers(udp, 1.0)
            self.assertIn(DiscoveredPeer("EKS-Server","127.0.0.1",tcp1),peers)
            self.assertIn(DiscoveredPeer("EKS-Client","127.0.0.1",tcp2),peers)
            self.assertTrue(nodes[1].is_connected("EKS-Server"))
            self.assertTrue(nodes[0].is_connected("EKS-Client"))
        finally:
            for node in nodes: node.stop()

    def test_distinct_endpoints_and_invalid_packets(self):
        udp = port(socket.SOCK_DGRAM)
        def send():
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                for _ in range(4):
                    for data in (b"old JSON", advertise(b"same",15000), advertise(b"same",15002),advertise(b"same",0)):
                        s.sendto(data,("127.0.0.1",udp))
                    time.sleep(.04)
        worker=threading.Thread(target=send)
        worker.start()
        try:
            self.assertEqual(discover_peers(udp,.4),
                             [DiscoveredPeer("same","127.0.0.1",15000),DiscoveredPeer("same","127.0.0.1",15002)])
        finally:
            worker.join()

    def test_bad_arguments(self):
        for portnum, duration in ((0, 1), (15001, 0), (15001, float("inf"))):
            with self.assertRaises(ValueError): discover_peers(portnum,duration)

if __name__=="__main__": unittest.main()
