"""
IP Router Simulator -- Capstone Project (Phase 3)
Implements: routing table with LPM, ARP cache with aging, TTL handling,
incremental header checksum update, multi-interface forwarding logic.
Designed for Computer Networks study targeting HFT firm interviews.
"""
import socket
import struct
import time
from collections import OrderedDict


def ip_to_int(ip_str: str) -> int:
    return struct.unpack("!I", socket.inet_aton(ip_str))[0]

def int_to_ip(ip_int: int) -> str:
    return socket.inet_ntoa(struct.pack("!I", ip_int & 0xFFFFFFFF))

def prefix_to_mask(prefix_len: int) -> int:
    return (0xFFFFFFFF << (32 - prefix_len)) & 0xFFFFFFFF if prefix_len else 0


class Packet:
    """Minimal IPv4 packet with a 20-byte header (no options)."""

    def __init__(self, src_ip: str, dst_ip: str, ttl: int = 64,
                 protocol: int = 6, payload: bytes = b""):
        self.src_ip, self.dst_ip = src_ip, dst_ip
        self.ttl, self.protocol, self.payload = ttl, protocol, payload
        self.src_mac = self.dst_mac = "00:00:00:00:00:00"
        self.header_bytes: bytearray = self._build_header()

    def _build_header(self) -> bytearray:
        """Build a 20-byte IPv4 header with correct checksum."""
        hdr = bytearray(struct.pack(
            "!BBHHHBBH4s4s",
            0x45, 0x00, 20 + len(self.payload), 0x0000, 0x4000,
            self.ttl, self.protocol, 0x0000,
            socket.inet_aton(self.src_ip), socket.inet_aton(self.dst_ip),
        ))
        struct.pack_into("!H", hdr, 10, self._compute_checksum(hdr))
        return hdr

    @staticmethod
    def _compute_checksum(header: bytearray) -> int:
        if len(header) % 2:
            header = header + b'\x00'
        s = 0
        for i in range(0, len(header), 2):
            s += (header[i] << 8) | header[i + 1]
        while s >> 16:
            s = (s & 0xFFFF) + (s >> 16)
        return ~s & 0xFFFF

    def verify_checksum(self) -> bool:
        return self._compute_checksum(bytearray(self.header_bytes)) == 0

    def decrement_ttl(self) -> bool:
        """Decrement TTL using incremental checksum update (RFC 1141).
        Avoids full recomputation -- critical in HFT forwarding paths."""
        old_ttl = self.header_bytes[8]
        if old_ttl <= 1:
            self.ttl = 0
            return False
        new_ttl = old_ttl - 1
        self.header_bytes[8] = new_ttl
        self.ttl = new_ttl
        # Incremental update: only the TTL byte changed in the 16-bit word
        old_word = (old_ttl << 8) | self.header_bytes[9]
        new_word = (new_ttl << 8) | self.header_bytes[9]
        old_cksum = struct.unpack_from("!H", self.header_bytes, 10)[0]
        # HC' = ~(~HC + ~old_word + new_word)  (ones-complement arithmetic)
        hc = (~old_cksum & 0xFFFF) + (~old_word & 0xFFFF) + new_word
        while hc >> 16:
            hc = (hc & 0xFFFF) + (hc >> 16)
        struct.pack_into("!H", self.header_bytes, 10, ~hc & 0xFFFF)
        return True

    def __repr__(self) -> str:
        return (f"Packet(src={self.src_ip}, dst={self.dst_ip}, "
                f"ttl={self.ttl}, proto={self.protocol})")


class Interface:
    """Represents a router network interface."""

    def __init__(self, name: str, ip_addr: str, prefix_len: int, mac: str):
        self.name, self.ip_addr, self.prefix_len, self.mac = name, ip_addr, prefix_len, mac
        self.ip_int = ip_to_int(ip_addr)
        self.mask_int = prefix_to_mask(prefix_len)
        self.network = self.ip_int & self.mask_int

    def is_on_subnet(self, ip_str: str) -> bool:
        return (ip_to_int(ip_str) & self.mask_int) == self.network

    def __repr__(self) -> str:
        return f"Interface({self.name}, {self.ip_addr}/{self.prefix_len}, mac={self.mac})"


class ARPTable:
    """ARP cache supporting static and dynamic entries with aging."""
    DYNAMIC_TTL = 300  # seconds

    def __init__(self):
        self._table: OrderedDict[str, tuple] = OrderedDict()  # ip -> (mac, is_static, expire)
        self._pending: list[str] = []

    def add_static(self, ip_addr: str, mac: str) -> None:
        self._table[ip_addr] = (mac, True, None)

    def add_dynamic(self, ip_addr: str, mac: str) -> None:
        self._table[ip_addr] = (mac, False, time.time() + self.DYNAMIC_TTL)

    def lookup(self, ip_addr: str) -> str | None:
        entry = self._table.get(ip_addr)
        if entry is None:
            return None
        mac, is_static, expire = entry
        if not is_static and expire is not None and time.time() > expire:
            del self._table[ip_addr]
            return None
        return mac

    def remove(self, ip_addr: str) -> bool:
        if ip_addr in self._table:
            del self._table[ip_addr]
            return True
        return False

    def arp_request(self, ip_addr: str) -> str:
        self._pending.append(ip_addr)
        return f"ARP Request: Who has {ip_addr}? Tell me."

    def arp_reply(self, ip_addr: str, mac: str) -> str:
        self.add_dynamic(ip_addr, mac)
        if ip_addr in self._pending:
            self._pending.remove(ip_addr)
        return f"ARP Reply: {ip_addr} is at {mac}"

    def age_entries(self) -> list[str]:
        """Remove expired dynamic entries. Returns list of purged IPs."""
        now = time.time()
        expired = []
        for ip, (mac, is_static, expire) in list(self._table.items()):
            if not is_static and expire is not None and now > expire:
                expired.append(ip)
                del self._table[ip]
        return expired


class RoutingTable:
    """Routing table with longest-prefix-match lookup."""

    def __init__(self):
        self._routes: list[tuple] = []  # (network_int, prefix_len, next_hop, iface, metric)

    def add_route(self, network: str, prefix_len: int, next_hop: str,
                  interface: str, metric: int = 1) -> None:
        net_int = ip_to_int(network) & prefix_to_mask(prefix_len)
        entry = (net_int, prefix_len, next_hop, interface, metric)
        if entry not in self._routes:
            self._routes.append(entry)
            self._routes.sort(key=lambda r: r[1], reverse=True)  # LPM order

    def delete_route(self, network: str, prefix_len: int) -> bool:
        net_int = ip_to_int(network) & prefix_to_mask(prefix_len)
        before = len(self._routes)
        self._routes = [r for r in self._routes
                        if not (r[0] == net_int and r[1] == prefix_len)]
        return len(self._routes) < before

    def lookup(self, dst_ip: str) -> tuple | None:
        """Longest prefix match. Routes are pre-sorted by prefix_len desc."""
        dst_int = ip_to_int(dst_ip)
        for net_int, plen, nhop, iface, metric in self._routes:
            if (dst_int & prefix_to_mask(plen)) == net_int:
                return (net_int, plen, nhop, iface, metric)
        return None

    def show(self) -> list[str]:
        return [f"  {int_to_ip(n)}/{p} -> nhop={h} iface={i} metric={m}"
                for n, p, h, i, m in self._routes]


class Router:
    """IP router with multi-interface forwarding, ARP, TTL, and checksum."""

    def __init__(self, name: str = "Router"):
        self.name = name
        self.interfaces: dict[str, Interface] = {}
        self.arp_table = ARPTable()
        self.routing_table = RoutingTable()
        self._log: list[str] = []

    def add_interface(self, iface: Interface) -> None:
        self.interfaces[iface.name] = iface
        net_str = int_to_ip(iface.network)
        self.routing_table.add_route(net_str, iface.prefix_len,
                                     "0.0.0.0", iface.name, metric=0)

    def _emit(self, msg: str) -> None:
        self._log.append(msg)

    def flush_log(self) -> list[str]:
        out = list(self._log)
        self._log.clear()
        return out

    def forward_packet(self, pkt: Packet) -> bool:
        """Full forwarding pipeline: checksum validate, route lookup (LPM),
        TTL decrement with incremental checksum, ARP resolve, forward."""
        self._emit(f"\n--- Forwarding {pkt} ---")

        if not pkt.verify_checksum():
            self._emit("[DROP] Invalid header checksum.")
            return False

        # Packet destined for this router?
        for iface in self.interfaces.values():
            if pkt.dst_ip == iface.ip_addr:
                self._emit(f"[LOCAL] Packet destined for this router ({iface.name}).")
                return True

        # Route lookup (LPM)
        route = self.routing_table.lookup(pkt.dst_ip)
        if route is None:
            self._emit(f"[DROP] No route to {pkt.dst_ip}. ICMP Dest Unreachable.")
            return False
        net_int, plen, next_hop, iface_name, metric = route
        egress = self.interfaces.get(iface_name)
        if egress is None:
            self._emit(f"[DROP] Egress interface {iface_name} not found.")
            return False
        self._emit(f"[ROUTE] Matched {int_to_ip(net_int)}/{plen} via "
                   f"{next_hop} on {iface_name} (metric {metric})")

        # Determine actual next-hop IP
        if next_hop == "0.0.0.0":
            resolved_hop = pkt.dst_ip
            self._emit(f"[DIRECT] Directly connected. Next-hop = {resolved_hop}")
        else:
            resolved_hop = next_hop
            self._emit(f"[GATEWAY] Next-hop = {resolved_hop}")

        # TTL decrement with incremental checksum update
        if not pkt.decrement_ttl():
            self._emit("[DROP] TTL expired (was 1). ICMP Time Exceeded.")
            return False
        self._emit(f"[TTL] Decremented to {pkt.ttl}. "
                   f"Checksum valid: {pkt.verify_checksum()}")

        # ARP resolution
        dst_mac = self.arp_table.lookup(resolved_hop)
        if dst_mac is None:
            self._emit(f"[ARP] {self.arp_table.arp_request(resolved_hop)}")
            self._emit(f"[DROP] ARP pending for {resolved_hop}. Packet dropped.")
            return False

        # Rewrite L2 headers and forward
        pkt.src_mac, pkt.dst_mac = egress.mac, dst_mac
        self._emit(f"[FWD] src_mac={pkt.src_mac} dst_mac={pkt.dst_mac} out={egress.name}")
        self._emit(f"[OK] Forwarded to {pkt.dst_ip} via {egress.name}")
        return True


def _print_log(router: Router) -> None:
    for line in router.flush_log():
        print(line)

def _section(title: str) -> None:
    print(f"\n{'=' * 60}\n  {title}\n{'=' * 60}")


if __name__ == "__main__":
    # -- Build router with 3 interfaces on different subnets --
    router = Router(name="HFT-GW-01")
    router.add_interface(Interface("eth0", "10.0.1.1", 24, "aa:bb:cc:00:01:01"))
    router.add_interface(Interface("eth1", "10.0.2.1", 24, "aa:bb:cc:00:02:01"))
    router.add_interface(Interface("eth2", "192.168.1.1", 16, "aa:bb:cc:00:03:01"))

    # Static routes
    router.routing_table.add_route("172.16.0.0", 16, "10.0.2.100", "eth1", 10)
    router.routing_table.add_route("172.16.5.0", 24, "10.0.2.200", "eth1", 5)
    router.routing_table.add_route("0.0.0.0", 0, "192.168.1.254", "eth2", 100)

    _section("Router Configuration: " + router.name)
    print("\nInterfaces:")
    for iface in router.interfaces.values():
        print(f"  {iface}")
    print("\nRouting Table:")
    for line in router.routing_table.show():
        print(line)

    # ARP entries
    router.arp_table.add_static("10.0.1.10", "de:ad:be:ef:01:10")
    router.arp_table.add_static("10.0.2.100", "de:ad:be:ef:02:64")
    router.arp_table.add_static("10.0.2.200", "de:ad:be:ef:02:c8")
    router.arp_table.add_static("192.168.1.254", "de:ad:be:ef:03:fe")
    print("\nARP Table:")
    for ip, (mac, static, _) in router.arp_table._table.items():
        print(f"  {ip} -> {mac} ({'static' if static else 'dynamic'})")

    # Test 1: Forward to directly connected host
    _section("Test 1: Forward to directly connected host (10.0.1.10)")
    router.forward_packet(Packet("10.0.2.50", "10.0.1.10", ttl=64))
    _print_log(router)

    # Test 2: LPM -- more specific /24 wins over /16
    _section("Test 2: LPM -- 172.16.5.50 matches /24 over /16")
    router.forward_packet(Packet("10.0.1.10", "172.16.5.50", ttl=30))
    _print_log(router)

    # Test 3: LPM -- less specific /16 match
    _section("Test 3: LPM -- 172.16.99.1 matches /16 (not /24)")
    router.forward_packet(Packet("10.0.1.10", "172.16.99.1", ttl=30))
    _print_log(router)

    # Test 4: Default route
    _section("Test 4: Default route -- 8.8.8.8 via 0.0.0.0/0")
    router.forward_packet(Packet("10.0.1.10", "8.8.8.8", ttl=128))
    _print_log(router)

    # Test 5: TTL expiry
    _section("Test 5: TTL expiry (ttl=1)")
    router.forward_packet(Packet("10.0.1.10", "172.16.5.50", ttl=1))
    _print_log(router)

    # Test 6: ARP miss
    _section("Test 6: ARP miss (unknown next-hop MAC)")
    router.routing_table.add_route("203.0.113.0", 24, "10.0.2.222", "eth1", 20)
    router.forward_packet(Packet("10.0.1.10", "203.0.113.5", ttl=64))
    _print_log(router)

    # Test 7: ARP reply then retry
    _section("Test 7: ARP reply received, retry forwarding")
    print(f"  {router.arp_table.arp_reply('10.0.2.222', 'de:ad:be:ef:02:de')}")
    router.forward_packet(Packet("10.0.1.10", "203.0.113.5", ttl=64))
    _print_log(router)

    # Test 8: Packet for router itself
    _section("Test 8: Packet addressed to router interface")
    router.forward_packet(Packet("10.0.1.10", "10.0.2.1", ttl=64))
    _print_log(router)

    # Test 9: Incremental checksum integrity over multiple hops
    _section("Test 9: Incremental checksum integrity over 5 hops")
    pkt = Packet("10.0.1.10", "8.8.8.8", ttl=10)
    print(f"  Initial TTL={pkt.ttl}, checksum valid={pkt.verify_checksum()}")
    for hop in range(1, 6):
        ok = pkt.decrement_ttl()
        print(f"  Hop {hop}: TTL={pkt.ttl}, checksum valid={pkt.verify_checksum()}")
        if not ok:
            print(f"  TTL expired at hop {hop}")
            break

    # Test 10: Route deletion
    _section("Test 10: Delete route, observe fallback to broader match")
    print(f"  Deleted 172.16.5.0/24: {router.routing_table.delete_route('172.16.5.0', 24)}")
    router.forward_packet(Packet("10.0.1.10", "172.16.5.50", ttl=30))
    _print_log(router)
    print("  (Now matches /16 route instead of deleted /24)")
