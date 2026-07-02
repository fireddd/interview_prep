"""
Phase 2 Capstone: Virtual Switch
==================================
A VLAN-aware Ethernet switch simulator with MAC learning and forwarding.

Covers:
  - MAC address learning via CAM table with aging
  - Known unicast forwarding, unknown unicast flooding, broadcast flooding
  - Access ports (single VLAN, untagged) and trunk ports (multiple VLANs, tagged)
  - 802.1Q VLAN tagging on trunk egress, untagging on access egress
  - VLAN isolation: frames never cross VLAN boundaries
  - Per-switch frame statistics

Usage:
  python capstone_virtual_switch.py

Interview relevance:
  - "Explain how a switch learns MAC addresses." -> CAMTable.learn / lookup
  - "What happens with an unknown destination?" -> flood to all ports in VLAN
  - "How do VLANs provide isolation?" -> forwarding restricted to matching VLAN
  - "What is the difference between access and trunk ports?" -> SwitchPort modes
  - "What is 802.1Q?" -> 4-byte tag inserted after src MAC (TPID 0x8100 + TCI)
"""

import struct
import time
from collections import defaultdict


# -- Ethernet Frame -----------------------------------------------------------

BROADCAST_MAC = "ff:ff:ff:ff:ff:ff"
TPID_8021Q = 0x8100


class EthernetFrame:
    """Represents an Ethernet frame with optional 802.1Q VLAN tag."""

    def __init__(self, src_mac: str, dst_mac: str, ethertype: int = 0x0800,
                 vlan_id: int | None = None, payload: bytes = b""):
        self.src_mac = src_mac.lower()
        self.dst_mac = dst_mac.lower()
        self.ethertype = ethertype
        self.vlan_id = vlan_id          # None means untagged
        self.payload = payload

    @property
    def is_broadcast(self) -> bool:
        return self.dst_mac == BROADCAST_MAC

    @property
    def is_tagged(self) -> bool:
        return self.vlan_id is not None

    def tagged_copy(self, vlan_id: int) -> "EthernetFrame":
        """Return a copy of this frame with the given VLAN tag."""
        return EthernetFrame(self.src_mac, self.dst_mac, self.ethertype,
                             vlan_id=vlan_id, payload=self.payload)

    def untagged_copy(self) -> "EthernetFrame":
        """Return a copy of this frame with the VLAN tag stripped."""
        return EthernetFrame(self.src_mac, self.dst_mac, self.ethertype,
                             vlan_id=None, payload=self.payload)

    def serialize(self) -> bytes:
        """Serialize to wire format (simplified)."""
        src = bytes.fromhex(self.src_mac.replace(":", ""))
        dst = bytes.fromhex(self.dst_mac.replace(":", ""))
        if self.vlan_id is not None:
            tci = self.vlan_id & 0x0FFF
            header = dst + src + struct.pack("!HH", TPID_8021Q, tci)
        else:
            header = dst + src
        header += struct.pack("!H", self.ethertype)
        return header + self.payload

    def __repr__(self) -> str:
        tag = f" vlan={self.vlan_id}" if self.vlan_id is not None else ""
        return f"Frame({self.src_mac} -> {self.dst_mac}{tag})"


# -- CAM Table ----------------------------------------------------------------

class CAMEntry:
    __slots__ = ("port", "vlan", "timestamp")

    def __init__(self, port: int, vlan: int, timestamp: float):
        self.port = port
        self.vlan = vlan
        self.timestamp = timestamp


class CAMTable:
    """Content Addressable Memory table for MAC address learning.

    Keys are (mac, vlan) tuples so the same MAC on different VLANs maps to
    different ports -- exactly how real switches behave.
    """

    def __init__(self, max_age: float = 300.0):
        self._table: dict[tuple[str, int], CAMEntry] = {}
        self.max_age = max_age

    def learn(self, mac: str, port: int, vlan: int) -> None:
        key = (mac, vlan)
        self._table[key] = CAMEntry(port, vlan, time.monotonic())

    def lookup(self, mac: str, vlan: int) -> int | None:
        entry = self._table.get((mac, vlan))
        if entry is None:
            return None
        if time.monotonic() - entry.timestamp > self.max_age:
            del self._table[(mac, vlan)]
            return None
        return entry.port

    def age_entries(self, max_age: float | None = None) -> int:
        """Remove entries older than max_age seconds. Returns count removed."""
        cutoff = max_age if max_age is not None else self.max_age
        now = time.monotonic()
        stale = [k for k, v in self._table.items()
                 if now - v.timestamp > cutoff]
        for k in stale:
            del self._table[k]
        return len(stale)

    def display(self) -> None:
        print(f"  {'MAC':<20s} {'VLAN':<6s} {'Port':<6s} {'Age (s)':<10s}")
        print(f"  {'-'*20} {'-'*6} {'-'*6} {'-'*10}")
        now = time.monotonic()
        for (mac, vlan), entry in sorted(self._table.items()):
            age = now - entry.timestamp
            print(f"  {mac:<20s} {vlan:<6d} {entry.port:<6d} {age:<10.1f}")

    def __len__(self) -> int:
        return len(self._table)


# -- Switch Port --------------------------------------------------------------

class SwitchPort:
    """Represents a switch port in access or trunk mode."""

    def __init__(self, port_id: int):
        self.port_id = port_id
        self.mode: str = "access"       # "access" or "trunk"
        self.access_vlan: int = 1        # only meaningful in access mode
        self.trunk_allowed: set[int] = set()  # only meaningful in trunk mode

    def __repr__(self) -> str:
        if self.mode == "access":
            return f"Port({self.port_id}, access, vlan={self.access_vlan})"
        return f"Port({self.port_id}, trunk, vlans={sorted(self.trunk_allowed)})"


# -- Virtual Switch -----------------------------------------------------------

class VirtualSwitch:
    """VLAN-aware Ethernet switch simulator."""

    def __init__(self, name: str, num_ports: int, cam_max_age: float = 300.0):
        self.name = name
        self.ports: dict[int, SwitchPort] = {}
        for i in range(1, num_ports + 1):
            self.ports[i] = SwitchPort(i)
        self.cam = CAMTable(max_age=cam_max_age)
        self.stats: dict[str, int] = defaultdict(int)

    # -- Port configuration ---------------------------------------------------

    def configure_access_port(self, port_id: int, vlan_id: int) -> None:
        port = self.ports[port_id]
        port.mode = "access"
        port.access_vlan = vlan_id

    def configure_trunk_port(self, port_id: int, allowed_vlans: set[int]) -> None:
        port = self.ports[port_id]
        port.mode = "trunk"
        port.trunk_allowed = set(allowed_vlans)

    # -- Frame processing -----------------------------------------------------

    def _classify_ingress_vlan(self, port: SwitchPort, frame: EthernetFrame) -> int | None:
        """Determine the VLAN for an incoming frame based on port mode.

        Returns None if the frame should be dropped (e.g. tagged frame on
        access port with mismatched VLAN, or VLAN not allowed on trunk).
        """
        if port.mode == "access":
            # Access ports assign their configured VLAN regardless of tag
            return port.access_vlan
        # Trunk port: frame must be tagged and VLAN must be allowed
        if not frame.is_tagged:
            return None
        if frame.vlan_id not in port.trunk_allowed:
            return None
        return frame.vlan_id

    def process_frame(self, ingress_port_id: int, frame: EthernetFrame) -> list[int]:
        """Process an incoming frame. Returns list of egress port IDs."""
        self.stats["received"] += 1
        port = self.ports[ingress_port_id]
        vlan = self._classify_ingress_vlan(port, frame)
        if vlan is None:
            self.stats["dropped"] += 1
            return []

        # Learn source MAC
        self.cam.learn(frame.src_mac, ingress_port_id, vlan)

        # Forward
        return self._forward_frame(frame, vlan, ingress_port_id)

    def _forward_frame(self, frame: EthernetFrame, vlan: int,
                       ingress_port_id: int) -> list[int]:
        """Forwarding decision: unicast lookup or flood."""
        if frame.is_broadcast:
            return self._flood(vlan, ingress_port_id, "broadcast")

        dst_port = self.cam.lookup(frame.dst_mac, vlan)
        if dst_port is None:
            return self._flood(vlan, ingress_port_id, "unknown-unicast")

        if dst_port == ingress_port_id:
            self.stats["filtered"] += 1
            return []

        self.stats["forwarded"] += 1
        self._egress(dst_port, frame, vlan)
        return [dst_port]

    def _flood(self, vlan: int, ingress_port_id: int, reason: str) -> list[int]:
        """Flood frame to all ports in the VLAN except ingress."""
        egress_ports: list[int] = []
        for pid, port in self.ports.items():
            if pid == ingress_port_id:
                continue
            if port.mode == "access" and port.access_vlan == vlan:
                egress_ports.append(pid)
            elif port.mode == "trunk" and vlan in port.trunk_allowed:
                egress_ports.append(pid)
        self.stats["flooded"] += len(egress_ports)
        if reason == "broadcast":
            self.stats["broadcast"] += 1
        else:
            self.stats["unknown_unicast"] += 1
        return egress_ports

    @staticmethod
    def _egress(port_id: int, frame: EthernetFrame, vlan: int) -> None:
        """Apply egress rewriting (tag/untag). In a real implementation this
        would enqueue the frame on the port's TX ring."""
        # Placeholder -- actual rewriting shown for illustration:
        # Access port -> strip tag; Trunk port -> ensure tag present.
        _ = port_id, frame, vlan

    def display_stats(self) -> None:
        print(f"\n  Switch '{self.name}' statistics:")
        for key in ("received", "forwarded", "flooded", "filtered",
                     "dropped", "broadcast", "unknown_unicast"):
            print(f"    {key:<20s}: {self.stats.get(key, 0)}")
        print(f"    CAM entries        : {len(self.cam)}")


# -- Demo scenarios -----------------------------------------------------------

def demo_basic_switching() -> None:
    """Demo: Basic MAC learning and forwarding."""
    print("\n" + "-" * 60)
    print("  Demo 1: Basic MAC Learning and Forwarding")
    print("-" * 60)

    sw = VirtualSwitch("sw1", num_ports=4)
    # All ports default to access mode, VLAN 1

    # Host A on port 1 sends to unknown Host B
    f1 = EthernetFrame("aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02")
    print(f"\n  [1] {f1}  ingress=port1")
    egress = sw.process_frame(1, f1)
    print(f"      -> flooded to ports {egress}  (dst unknown)")

    # Host B on port 2 replies to Host A (now known)
    f2 = EthernetFrame("aa:bb:cc:00:00:02", "aa:bb:cc:00:00:01")
    print(f"\n  [2] {f2}  ingress=port2")
    egress = sw.process_frame(2, f2)
    print(f"      -> forwarded to ports {egress}  (dst learned)")

    # Host A sends again -- now B is known too
    f3 = EthernetFrame("aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02")
    print(f"\n  [3] {f3}  ingress=port1")
    egress = sw.process_frame(1, f3)
    print(f"      -> forwarded to ports {egress}")

    print("\n  CAM table:")
    sw.cam.display()
    sw.display_stats()


def demo_vlan_isolation() -> None:
    """Demo: VLAN isolation between ports."""
    print("\n" + "-" * 60)
    print("  Demo 2: VLAN Isolation")
    print("-" * 60)

    sw = VirtualSwitch("sw2", num_ports=4)
    sw.configure_access_port(1, vlan_id=10)
    sw.configure_access_port(2, vlan_id=10)
    sw.configure_access_port(3, vlan_id=20)
    sw.configure_access_port(4, vlan_id=20)

    print("\n  Port config:")
    for p in sw.ports.values():
        print(f"    {p}")

    # VLAN 10 traffic: should only reach port 2, never ports 3/4
    f1 = EthernetFrame("aa:00:00:00:10:01", "aa:00:00:00:10:02")
    print(f"\n  [1] {f1}  ingress=port1 (VLAN 10)")
    egress = sw.process_frame(1, f1)
    print(f"      -> flooded to ports {egress}  (only VLAN 10 ports)")

    # VLAN 20 traffic: should only reach port 4, never ports 1/2
    f2 = EthernetFrame("aa:00:00:00:20:01", "aa:00:00:00:20:02")
    print(f"\n  [2] {f2}  ingress=port3 (VLAN 20)")
    egress = sw.process_frame(3, f2)
    print(f"      -> flooded to ports {egress}  (only VLAN 20 ports)")

    # Broadcast on VLAN 10: must NOT leak to VLAN 20
    f3 = EthernetFrame("aa:00:00:00:10:01", BROADCAST_MAC)
    print(f"\n  [3] {f3}  ingress=port1 (broadcast, VLAN 10)")
    egress = sw.process_frame(1, f3)
    print(f"      -> flooded to ports {egress}  (VLAN 10 only)")

    sw.display_stats()


def demo_trunk_port() -> None:
    """Demo: Trunk port carrying multiple VLANs between switches."""
    print("\n" + "-" * 60)
    print("  Demo 3: Trunk Port with 802.1Q Tags")
    print("-" * 60)

    sw = VirtualSwitch("sw3", num_ports=4)
    sw.configure_access_port(1, vlan_id=10)
    sw.configure_access_port(2, vlan_id=20)
    sw.configure_trunk_port(3, allowed_vlans={10, 20})
    sw.configure_access_port(4, vlan_id=10)

    print("\n  Port config:")
    for p in sw.ports.values():
        print(f"    {p}")

    # Frame from access port 1 (VLAN 10) -- should reach port 3 (trunk) and port 4
    f1 = EthernetFrame("aa:00:00:00:10:01", "ff:ff:ff:ff:ff:ff")
    print(f"\n  [1] {f1}  ingress=port1 (VLAN 10, broadcast)")
    egress = sw.process_frame(1, f1)
    print(f"      -> flooded to ports {egress}  (trunk + VLAN 10 access)")

    # Tagged frame arriving on trunk port 3 for VLAN 20
    f2 = EthernetFrame("bb:00:00:00:20:01", "ff:ff:ff:ff:ff:ff", vlan_id=20)
    print(f"\n  [2] {f2}  ingress=port3 (trunk, VLAN 20 tagged)")
    egress = sw.process_frame(3, f2)
    print(f"      -> flooded to ports {egress}  (only VLAN 20 access)")

    # Tagged frame on trunk for a VLAN not allowed -> drop
    f3 = EthernetFrame("cc:00:00:00:30:01", "ff:ff:ff:ff:ff:ff", vlan_id=30)
    print(f"\n  [3] {f3}  ingress=port3 (trunk, VLAN 30 -- not allowed)")
    egress = sw.process_frame(3, f3)
    print(f"      -> dropped, egress={egress}")

    # Untagged frame on trunk -> drop (trunks require tags)
    f4 = EthernetFrame("dd:00:00:00:00:01", "ff:ff:ff:ff:ff:ff")
    print(f"\n  [4] {f4}  ingress=port3 (trunk, untagged)")
    egress = sw.process_frame(3, f4)
    print(f"      -> dropped, egress={egress}")

    sw.display_stats()


def demo_cam_aging() -> None:
    """Demo: CAM table entry aging."""
    print("\n" + "-" * 60)
    print("  Demo 4: CAM Table Aging")
    print("-" * 60)

    # Use a tiny max_age so we can demonstrate aging without sleeping
    sw = VirtualSwitch("sw4", num_ports=4, cam_max_age=0.0)

    f1 = EthernetFrame("aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02")
    sw.process_frame(1, f1)
    print(f"\n  After learning: {len(sw.cam)} CAM entries")
    sw.cam.display()

    # With max_age=0.0 every entry is immediately stale
    removed = sw.cam.age_entries()
    print(f"\n  After aging (max_age=0s): removed {removed} entries")
    print(f"  CAM entries remaining: {len(sw.cam)}")

    # Re-learn with a generous age to show normal state
    sw.cam.max_age = 300.0
    sw.process_frame(1, f1)
    f2 = EthernetFrame("aa:bb:cc:00:00:02", "aa:bb:cc:00:00:01")
    sw.process_frame(2, f2)
    print(f"\n  After re-learning (max_age=300s): {len(sw.cam)} CAM entries")
    sw.cam.display()

    sw.display_stats()


# -- Main ---------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("  PHASE 2 CAPSTONE: VIRTUAL SWITCH")
    print("=" * 60)
    demo_basic_switching()
    demo_vlan_isolation()
    demo_trunk_port()
    demo_cam_aging()
    print("\n" + "=" * 60)
    print("  All demos complete.")
    print("=" * 60)
