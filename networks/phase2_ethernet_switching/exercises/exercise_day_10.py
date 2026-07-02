"""
Exercise Day 10: VLANs and Trunking
====================================

Topics: 802.1Q VLAN tagging, access ports, trunk ports, native VLAN,
        VLAN hopping / double-tagging attacks.

Quiz Questions:

    1. An access port on a VLAN-aware switch:
       a) Carries traffic for multiple VLANs with tags
       b) Carries traffic for a single VLAN and sends/receives untagged frames
       c) Only passes BPDU frames
       d) Requires 802.1Q tags on all incoming frames

    2. On a trunk port, which VLAN's traffic is sent untagged by default?
       a) VLAN 0
       b) VLAN 1 (the native VLAN)
       c) The highest numbered VLAN
       d) No VLAN; all traffic is tagged on a trunk

    3. The 802.1Q VLAN tag adds how many bytes to an Ethernet frame?
       a) 2 bytes
       b) 4 bytes
       c) 8 bytes
       d) 12 bytes

    4. A double-tagging (VLAN hopping) attack exploits:
       a) Weak MAC address authentication
       b) The native VLAN being the same on attacker and trunk ports
       c) Spanning tree misconfiguration
       d) DHCP snooping being disabled

    5. What is the maximum number of VLANs supported by the 12-bit VLAN ID
       field in 802.1Q (including reserved values)?
       a) 1024
       b) 2048
       c) 4094
       d) 4096

    Answers: 1-b, 2-b, 3-b, 4-b, 5-d
"""

import struct
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Build and Parse 802.1Q Tagged Frames
# ============================================================================

def exercise_1_build_tagged_frame(dst_mac: str, src_mac: str,
                                   vlan_id: int, ethertype: int,
                                   payload: bytes,
                                   priority: int = 0,
                                   dei: int = 0) -> bytes:
    """
    Build a complete 802.1Q tagged Ethernet frame (no FCS).

    Frame layout:
        [dst_mac 6B][src_mac 6B][TPID 2B=0x8100][TCI 2B][EtherType 2B][payload]

    TCI = priority(3b) | DEI(1b) | VLAN_ID(12b)

    Pad the frame to at least 60 bytes if needed.

    Returns:
        bytes: The tagged frame
    """
    # TODO: Implement
    pass


def exercise_1_parse_tagged_frame(frame: bytes) -> dict:
    """
    Parse any Ethernet frame (tagged or untagged).

    Returns:
        dict with keys:
            "dst_mac": str "AA:BB:CC:DD:EE:FF"
            "src_mac": str
            "is_tagged": bool
            "vlan_id": int or None
            "priority": int or None
            "dei": int or None
            "ethertype": int (the actual protocol EtherType)
            "payload": bytes
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 2: VLAN-Aware Switch Port
# ============================================================================

class Exercise2SwitchPort:
    """
    Model a single switch port that operates in either 'access' or 'trunk' mode.

    Access mode:
        - Has a single assigned VLAN (pvid).
        - Incoming frames must be untagged; the switch internally associates
          them with pvid.
        - Outgoing frames are sent untagged (tag stripped if present).

    Trunk mode:
        - Has a set of allowed VLANs and a native VLAN.
        - Incoming untagged frames are associated with the native VLAN.
        - Incoming tagged frames are accepted only if the VLAN is allowed.
        - Outgoing frames for the native VLAN are sent untagged.
        - Outgoing frames for other allowed VLANs are sent tagged.

    Methods to implement:
        ingress(frame_bytes) -> (vlan_id, payload_frame) or None
        egress(vlan_id, frame_bytes) -> frame_bytes or None
    """

    def __init__(self, port_id: int, mode: str = "access",
                 pvid: int = 1, allowed_vlans: set = None,
                 native_vlan: int = 1):
        self.port_id = port_id
        self.mode = mode
        self.pvid = pvid
        self.allowed_vlans = allowed_vlans or {1}
        self.native_vlan = native_vlan

    def ingress(self, frame: bytes) -> tuple | None:
        """
        Process an incoming frame.

        Returns:
            (vlan_id, untagged_frame_bytes) on success, or None if frame
            should be dropped (e.g., tagged frame on access port with wrong
            VLAN, or disallowed VLAN on trunk).
        """
        # TODO: Implement
        pass

    def egress(self, vlan_id: int, frame: bytes) -> bytes | None:
        """
        Prepare a frame for output on this port for the given VLAN.

        Returns:
            Frame bytes ready to send (tagged or untagged as appropriate),
            or None if this port should not send traffic for this VLAN.
        """
        # TODO: Implement
        pass


# ============================================================================
# Exercise 3: Frame Forwarding Between Access and Trunk Ports
# ============================================================================

def exercise_3_vlan_switch_forward(ports: dict, cam_table: dict,
                                    ingress_port_id: int,
                                    frame: bytes) -> list:
    """
    Simulate VLAN-aware frame forwarding through a switch.

    Args:
        ports: dict of {port_id: SwitchPort} (use Solution2SwitchPort)
        cam_table: dict of {(vlan_id, mac): port_id}
        ingress_port_id: Port ID where the frame arrived
        frame: Raw frame bytes arriving at the ingress port

    Steps:
        1. Run ingress processing on the ingress port to determine the VLAN.
        2. Extract src_mac from the frame, learn it in cam_table for that VLAN.
        3. Look up (vlan_id, dst_mac) in cam_table.
           - If found and port differs from ingress: unicast forward.
           - If not found or broadcast: flood to all ports in same VLAN
             (except ingress).
        4. Run egress processing on each output port.

    Returns:
        List of (port_id, output_frame_bytes) tuples for each port that
        should transmit.
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 4: Native VLAN Behavior on Trunk Ports
# ============================================================================

def exercise_4_native_vlan_demo() -> dict:
    """
    Demonstrate native VLAN behavior:

    Create two trunk ports:
        - trunk_a: allowed VLANs {10, 20}, native VLAN 10
        - trunk_b: allowed VLANs {10, 20}, native VLAN 10

    Send the following test frames into trunk_a and show what comes out
    of trunk_b:
        1. An untagged frame (should be treated as VLAN 10)
        2. A frame tagged with VLAN 10 (native, so sent untagged on egress)
        3. A frame tagged with VLAN 20 (non-native, sent tagged on egress)
        4. A frame tagged with VLAN 30 (not allowed, should be dropped)

    Returns:
        dict with keys "test_1" through "test_4", each containing:
            "ingress_vlan": int or None (VLAN determined at ingress)
            "egress_frame_hex": str or None (hex of output frame, or None if dropped)
            "egress_tagged": bool or None
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 5: VLAN Hopping / Double-Tagging Attack
# ============================================================================

def exercise_5_double_tagging_attack(attacker_vlan: int,
                                      target_vlan: int,
                                      native_vlan: int) -> dict:
    """
    Demonstrate a double-tagging VLAN hopping attack.

    Attack scenario:
        - Attacker is on an access port assigned to attacker_vlan.
        - The trunk between switches uses native_vlan (untagged).
        - attacker_vlan == native_vlan (this is the vulnerability).
        - Attacker crafts a double-tagged frame:
          [outer_tag: attacker_vlan][inner_tag: target_vlan][payload]

    Simulation steps:
        1. Build the double-tagged frame (outer = attacker_vlan,
           inner = target_vlan).
        2. The first switch strips the outer tag (it matches native VLAN).
        3. The frame enters the trunk with the inner tag (target_vlan) intact.
        4. The second switch forwards based on the inner tag (target_vlan).

    Show each stage of the frame transformation.

    Args:
        attacker_vlan: VLAN the attacker is on (should equal native_vlan)
        target_vlan: VLAN the attacker wants to reach
        native_vlan: Native VLAN on the trunk

    Returns:
        dict with:
            "original_frame_hex": str
            "after_first_switch_hex": str (outer tag stripped)
            "delivered_vlan": int (VLAN the second switch assigns)
            "attack_success": bool (True if delivered_vlan == target_vlan)
            "mitigation": str (explanation of how to prevent this)
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _mac_to_bytes(mac_str: str) -> bytes:
    return bytes(int(b, 16) for b in mac_str.split(":"))


def _bytes_to_mac(mac_bytes: bytes) -> str:
    return ":".join(f"{b:02X}" for b in mac_bytes)


def _is_tagged(frame: bytes) -> bool:
    if len(frame) < 14:
        return False
    tpid = struct.unpack("!H", frame[12:14])[0]
    return tpid == 0x8100


def _strip_tag(frame: bytes) -> tuple:
    """Strip 802.1Q tag, return (vlan_id, priority, dei, untagged_frame)."""
    tci = struct.unpack("!H", frame[14:16])[0]
    vlan_id = tci & 0x0FFF
    priority = (tci >> 13) & 0x07
    dei = (tci >> 12) & 0x01
    untagged = frame[:12] + frame[16:]
    return vlan_id, priority, dei, untagged


def _add_tag(frame: bytes, vlan_id: int, priority: int = 0,
             dei: int = 0) -> bytes:
    tci = ((priority & 0x07) << 13) | ((dei & 0x01) << 12) | (vlan_id & 0x0FFF)
    tag = struct.pack("!HH", 0x8100, tci)
    return frame[:12] + tag + frame[12:]


def solution_1_build_tagged_frame(dst_mac: str, src_mac: str,
                                   vlan_id: int, ethertype: int,
                                   payload: bytes,
                                   priority: int = 0,
                                   dei: int = 0) -> bytes:
    dst = _mac_to_bytes(dst_mac)
    src = _mac_to_bytes(src_mac)
    tci = ((priority & 0x07) << 13) | ((dei & 0x01) << 12) | (vlan_id & 0x0FFF)
    header = dst + src + struct.pack("!HHH", 0x8100, tci, ethertype)
    frame = header + payload
    if len(frame) < 60:
        frame += b"\x00" * (60 - len(frame))
    return frame


def solution_1_parse_tagged_frame(frame: bytes) -> dict:
    dst_mac = _bytes_to_mac(frame[0:6])
    src_mac = _bytes_to_mac(frame[6:12])
    field_at_12 = struct.unpack("!H", frame[12:14])[0]

    if field_at_12 == 0x8100:
        tci = struct.unpack("!H", frame[14:16])[0]
        vlan_id = tci & 0x0FFF
        priority = (tci >> 13) & 0x07
        dei = (tci >> 12) & 0x01
        ethertype = struct.unpack("!H", frame[16:18])[0]
        payload = frame[18:]
        is_tagged = True
    else:
        vlan_id = None
        priority = None
        dei = None
        ethertype = field_at_12
        payload = frame[14:]
        is_tagged = False

    return {
        "dst_mac": dst_mac,
        "src_mac": src_mac,
        "is_tagged": is_tagged,
        "vlan_id": vlan_id,
        "priority": priority,
        "dei": dei,
        "ethertype": ethertype,
        "payload": payload,
    }


class Solution2SwitchPort:
    def __init__(self, port_id: int, mode: str = "access",
                 pvid: int = 1, allowed_vlans: set = None,
                 native_vlan: int = 1):
        self.port_id = port_id
        self.mode = mode
        self.pvid = pvid
        self.allowed_vlans = allowed_vlans or {1}
        self.native_vlan = native_vlan

    def ingress(self, frame: bytes) -> tuple | None:
        tagged = _is_tagged(frame)

        if self.mode == "access":
            if tagged:
                vlan_id, _, _, untagged = _strip_tag(frame)
                if vlan_id != self.pvid:
                    return None  # Wrong VLAN on access port
                return (self.pvid, untagged)
            else:
                return (self.pvid, frame)

        elif self.mode == "trunk":
            if tagged:
                vlan_id, _, _, untagged = _strip_tag(frame)
                if vlan_id not in self.allowed_vlans:
                    return None  # VLAN not allowed
                return (vlan_id, untagged)
            else:
                # Untagged -> native VLAN
                return (self.native_vlan, frame)

        return None

    def egress(self, vlan_id: int, frame: bytes) -> bytes | None:
        if self.mode == "access":
            if vlan_id != self.pvid:
                return None  # This port is not in the frame's VLAN
            # Strip tag if present, send untagged
            if _is_tagged(frame):
                _, _, _, untagged = _strip_tag(frame)
                return untagged
            return frame

        elif self.mode == "trunk":
            if vlan_id not in self.allowed_vlans:
                return None
            # Strip any existing tag first to normalize
            if _is_tagged(frame):
                _, _, _, untagged = _strip_tag(frame)
            else:
                untagged = frame
            if vlan_id == self.native_vlan:
                return untagged  # Send untagged
            else:
                return _add_tag(untagged, vlan_id)  # Send tagged

        return None


def solution_3_vlan_switch_forward(ports: dict, cam_table: dict,
                                    ingress_port_id: int,
                                    frame: bytes) -> list:
    ingress_port = ports[ingress_port_id]
    result = ingress_port.ingress(frame)
    if result is None:
        return []  # Frame dropped at ingress

    vlan_id, clean_frame = result

    # Learn source MAC
    src_mac = _bytes_to_mac(clean_frame[6:12])
    cam_table[(vlan_id, src_mac)] = ingress_port_id

    # Lookup destination MAC
    dst_mac = _bytes_to_mac(clean_frame[0:6])
    dst_key = (vlan_id, dst_mac)
    is_broadcast = dst_mac == "FF:FF:FF:FF:FF:FF"

    output = []
    if not is_broadcast and dst_key in cam_table:
        # Unicast forward
        target_port_id = cam_table[dst_key]
        if target_port_id != ingress_port_id:
            target_port = ports[target_port_id]
            out_frame = target_port.egress(vlan_id, clean_frame)
            if out_frame is not None:
                output.append((target_port_id, out_frame))
    else:
        # Flood to all ports in VLAN except ingress
        for pid, port in ports.items():
            if pid == ingress_port_id:
                continue
            out_frame = port.egress(vlan_id, clean_frame)
            if out_frame is not None:
                output.append((pid, out_frame))

    return output


def solution_4_native_vlan_demo() -> dict:
    trunk_a = Solution2SwitchPort(1, mode="trunk",
                                   allowed_vlans={10, 20}, native_vlan=10)
    trunk_b = Solution2SwitchPort(2, mode="trunk",
                                   allowed_vlans={10, 20}, native_vlan=10)

    dst = "AA:BB:CC:DD:EE:02"
    src = "AA:BB:CC:DD:EE:01"
    payload = b"TestPayload"
    results = {}

    # Test 1: Untagged frame -> should be VLAN 10 (native)
    untagged = _mac_to_bytes(dst) + _mac_to_bytes(src) + \
               struct.pack("!H", 0x0800) + payload
    ing = trunk_a.ingress(untagged)
    if ing:
        vlan, clean = ing
        egr = trunk_b.egress(vlan, clean)
        results["test_1"] = {
            "ingress_vlan": vlan,
            "egress_frame_hex": egr.hex() if egr else None,
            "egress_tagged": _is_tagged(egr) if egr else None,
        }
    else:
        results["test_1"] = {"ingress_vlan": None, "egress_frame_hex": None,
                             "egress_tagged": None}

    # Test 2: Tagged VLAN 10 (native) -> sent untagged on egress
    tagged_10 = _add_tag(untagged, 10)
    ing = trunk_a.ingress(tagged_10)
    if ing:
        vlan, clean = ing
        egr = trunk_b.egress(vlan, clean)
        results["test_2"] = {
            "ingress_vlan": vlan,
            "egress_frame_hex": egr.hex() if egr else None,
            "egress_tagged": _is_tagged(egr) if egr else None,
        }
    else:
        results["test_2"] = {"ingress_vlan": None, "egress_frame_hex": None,
                             "egress_tagged": None}

    # Test 3: Tagged VLAN 20 (non-native) -> sent tagged on egress
    tagged_20 = _add_tag(untagged, 20)
    ing = trunk_a.ingress(tagged_20)
    if ing:
        vlan, clean = ing
        egr = trunk_b.egress(vlan, clean)
        results["test_3"] = {
            "ingress_vlan": vlan,
            "egress_frame_hex": egr.hex() if egr else None,
            "egress_tagged": _is_tagged(egr) if egr else None,
        }
    else:
        results["test_3"] = {"ingress_vlan": None, "egress_frame_hex": None,
                             "egress_tagged": None}

    # Test 4: Tagged VLAN 30 (not allowed) -> dropped
    tagged_30 = _add_tag(untagged, 30)
    ing = trunk_a.ingress(tagged_30)
    if ing:
        vlan, clean = ing
        egr = trunk_b.egress(vlan, clean)
        results["test_4"] = {
            "ingress_vlan": vlan,
            "egress_frame_hex": egr.hex() if egr else None,
            "egress_tagged": _is_tagged(egr) if egr else None,
        }
    else:
        results["test_4"] = {"ingress_vlan": None, "egress_frame_hex": None,
                             "egress_tagged": None}

    return results


def solution_5_double_tagging_attack(attacker_vlan: int,
                                      target_vlan: int,
                                      native_vlan: int) -> dict:
    dst = "AA:BB:CC:DD:EE:02"
    src = "AA:BB:CC:DD:EE:01"
    base_frame = _mac_to_bytes(dst) + _mac_to_bytes(src) + \
                 struct.pack("!H", 0x0800) + b"ATTACK_PAYLOAD"

    # Step 1: Attacker builds double-tagged frame
    # Inner tag = target_vlan, outer tag = attacker_vlan
    inner_tagged = _add_tag(base_frame, target_vlan)
    double_tagged = _add_tag(inner_tagged, attacker_vlan)
    original_hex = double_tagged.hex()

    # Step 2: First switch processes on access port (pvid = attacker_vlan)
    # The switch sees the outer tag matches native VLAN and strips it
    # (or treats the frame as belonging to attacker_vlan and strips the
    # outer tag before trunking).
    # On the trunk, native VLAN frames are sent untagged, so the outer
    # tag is removed, leaving the inner tag visible.
    if attacker_vlan == native_vlan:
        # Strip outer tag
        _, _, _, after_first_switch = _strip_tag(double_tagged)
        after_first_hex = after_first_switch.hex()
    else:
        # Attack fails: outer tag is not stripped by native VLAN handling
        after_first_hex = double_tagged.hex()
        after_first_switch = double_tagged

    # Step 3: Second switch receives frame on trunk
    # It sees the inner tag (target_vlan) and forwards accordingly
    trunk_port = Solution2SwitchPort(1, mode="trunk",
                                      allowed_vlans={native_vlan, target_vlan,
                                                     attacker_vlan},
                                      native_vlan=native_vlan)
    ing = trunk_port.ingress(after_first_switch)
    if ing:
        delivered_vlan = ing[0]
    else:
        delivered_vlan = -1

    attack_success = (delivered_vlan == target_vlan and
                      attacker_vlan == native_vlan)

    mitigation = (
        "1. Set the native VLAN to an unused VLAN (not any user VLAN). "
        "2. Explicitly tag native VLAN traffic on trunks "
        "(vlan dot1q tag native). "
        "3. Put all access ports in non-default VLANs, not VLAN 1. "
        "4. Disable unused ports and assign them to a dead VLAN."
    )

    return {
        "original_frame_hex": original_hex,
        "after_first_switch_hex": after_first_hex,
        "delivered_vlan": delivered_vlan,
        "attack_success": attack_success,
        "mitigation": mitigation,
    }


if __name__ == "__main__":
    print("=== Day 10 Solutions: VLANs and Trunking ===\n")

    # Solution 1
    print("--- Solution 1: Tagged Frames ---")
    tagged = solution_1_build_tagged_frame(
        "FF:FF:FF:FF:FF:FF", "AA:BB:CC:DD:EE:01",
        vlan_id=100, ethertype=0x0800, payload=b"Hello VLAN 100",
        priority=5
    )
    print(f"Tagged frame length: {len(tagged)} bytes")
    parsed = solution_1_parse_tagged_frame(tagged)
    print(f"Parsed: VLAN={parsed['vlan_id']}, PCP={parsed['priority']}, "
          f"EtherType=0x{parsed['ethertype']:04X}")

    # Solution 2
    print("\n--- Solution 2: Switch Ports ---")
    access_port = Solution2SwitchPort(1, mode="access", pvid=10)
    trunk_port = Solution2SwitchPort(2, mode="trunk",
                                      allowed_vlans={10, 20}, native_vlan=10)

    untagged_frame = _mac_to_bytes("FF:FF:FF:FF:FF:FF") + \
                     _mac_to_bytes("AA:BB:CC:DD:EE:01") + \
                     struct.pack("!H", 0x0800) + b"test"

    result = access_port.ingress(untagged_frame)
    print(f"Access ingress (untagged): VLAN={result[0] if result else 'dropped'}")

    result = trunk_port.egress(10, untagged_frame)
    print(f"Trunk egress VLAN 10 (native): tagged={_is_tagged(result)}")

    result = trunk_port.egress(20, untagged_frame)
    print(f"Trunk egress VLAN 20: tagged={_is_tagged(result)}")

    # Solution 3
    print("\n--- Solution 3: VLAN Forwarding ---")
    ports = {
        1: Solution2SwitchPort(1, "access", pvid=10),
        2: Solution2SwitchPort(2, "access", pvid=10),
        3: Solution2SwitchPort(3, "access", pvid=20),
        4: Solution2SwitchPort(4, "trunk", allowed_vlans={10, 20},
                                native_vlan=10),
    }
    cam = {}
    frame = _mac_to_bytes("FF:FF:FF:FF:FF:FF") + \
            _mac_to_bytes("AA:BB:CC:DD:EE:01") + \
            struct.pack("!H", 0x0800) + b"broadcast"
    out = solution_3_vlan_switch_forward(ports, cam, 1, frame)
    print(f"Broadcast from VLAN 10 port 1: output to ports "
          f"{[p for p, _ in out]}")

    # Solution 4
    print("\n--- Solution 4: Native VLAN Behavior ---")
    demo = solution_4_native_vlan_demo()
    for test_name, info in sorted(demo.items()):
        print(f"  {test_name}: ingress_vlan={info['ingress_vlan']}, "
              f"egress_tagged={info['egress_tagged']}")

    # Solution 5
    print("\n--- Solution 5: Double-Tagging Attack ---")
    attack = solution_5_double_tagging_attack(
        attacker_vlan=1, target_vlan=100, native_vlan=1
    )
    print(f"Attack successful: {attack['attack_success']}")
    print(f"Delivered to VLAN: {attack['delivered_vlan']}")
    print(f"Mitigation: {attack['mitigation'][:80]}...")
