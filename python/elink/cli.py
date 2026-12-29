"""Minimal raw stream CLI demonstration."""
import argparse
from time import monotonic
from . import ELink


def main():
    parser = argparse.ArgumentParser(description="Test E-Link TCP byte streams")
    parser.add_argument("id")
    parser.add_argument("wanted", nargs="*")
    parser.add_argument("--connect-port", type=int, default=15000)
    parser.add_argument("--search-port", type=int, default=15001)
    parser.add_argument("--broadcast-ip", default="255.255.255.255")
    args = parser.parse_args()
    node = ELink(args.id, network_broadcast_ip=args.broadcast_ip,
                 connect_port=args.connect_port, search_port=args.search_port)
    for target in args.wanted:
        node.add_connection(target)
    try:
        with node:
            print(f"E-Link started: {node.elinkID}")
            next_message = monotonic()
            while node.running:
                event = node.receive_event(timeout=0.2)
                if event:
                    if event.kind == "data":
                        print(f"{event.sender}: {event.data!r}")
                    else:
                        print(f"{event.kind}: {event.sender} (session {event.session})")
                if monotonic() >= next_message:
                    for peer in node.get_connections():
                        node.send(peer, f"Hei fra {node.elinkID}!\n".encode())
                    next_message = monotonic() + 5
    except KeyboardInterrupt:
        pass
