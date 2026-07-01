"""
Exercise Day 1: Layered Models (OSI, TCP/IP, Encapsulation)
============================================================

Computer Networks for HFT -- Phase 1 Fundamentals

Quiz Questions:

    1. Which OSI layer is responsible for end-to-end reliable delivery
       and flow control?
       (a) Network layer
       (b) Transport layer
       (c) Session layer
       (d) Data link layer

    2. In the TCP/IP model, which layer combines the functions of the
       OSI session, presentation, and application layers?
       (a) Internet layer
       (b) Transport layer
       (c) Application layer
       (d) Network access layer

    3. What is the correct order of encapsulation from top to bottom?
       (a) Data -> Segment -> Packet -> Frame -> Bits
       (b) Bits -> Frame -> Packet -> Segment -> Data
       (c) Data -> Packet -> Segment -> Frame -> Bits
       (d) Frame -> Packet -> Segment -> Data -> Bits

    4. What is the PDU (Protocol Data Unit) at the Network layer called?
       (a) Segment
       (b) Frame
       (c) Packet
       (d) Datagram

    5. In an HFT context, which layer's processing latency is most
       critical when using kernel-bypass networking (e.g., DPDK)?
       (a) Application layer only
       (b) Physical layer only
       (c) Data link and network layers (traditionally handled by the OS)
       (d) Presentation layer

    Answers: 1-b, 2-c, 3-a, 4-c, 5-c
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Exercise 1: Map Protocol Names to OSI Layers
# =============================================================================

def exercise_1_map_protocol_to_layer(protocol_name: str) -> int:
    """
    Given a protocol name (case-insensitive), return the OSI layer number (1-7)
    where that protocol operates.

    Supported protocols and their layers:
        Layer 7 (Application):  HTTP, FTP, DNS, SMTP, FIX (Financial Information eXchange)
        Layer 6 (Presentation): TLS, SSL, JPEG, ASCII
        Layer 5 (Session):      NetBIOS, RPC, SIP
        Layer 4 (Transport):    TCP, UDP, SCTP
        Layer 3 (Network):      IP, ICMP, OSPF, BGP, ARP
        Layer 2 (Data Link):    Ethernet, PPP, VLAN (802.1Q)
        Layer 1 (Physical):     RS232, DSL, USB

    Return -1 if the protocol is not recognized.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Build an Encapsulation Chain
# =============================================================================

def exercise_2_encapsulate(payload: bytes) -> dict:
    """
    Simulate encapsulation of application data through the TCP/IP stack.
    Add simplified headers at each layer (represented as byte prefixes).

    Process (top to bottom):
        1. Application layer: payload is used as-is
        2. Transport layer:   prepend a 20-byte TCP header (use b'\\x54' * 20)
        3. Network layer:     prepend a 20-byte IP header  (use b'\\x49' * 20)
        4. Data Link layer:   prepend a 14-byte Ethernet header (use b'\\x45' * 14)
                              and append a 4-byte FCS trailer (use b'\\x46' * 4)

    Return a dict with keys:
        "application_data": bytes  -- the original payload
        "segment": bytes           -- TCP header + payload
        "packet": bytes            -- IP header + segment
        "frame": bytes             -- Ethernet header + packet + FCS
        "total_size": int          -- length of the final frame in bytes
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Calculate Total Overhead
# =============================================================================

def exercise_3_calculate_overhead(payload_size: int) -> dict:
    """
    Calculate the total protocol overhead when sending a payload through
    the standard TCP/IP stack over Ethernet.

    Header sizes:
        - Ethernet header: 14 bytes
        - Ethernet FCS:     4 bytes
        - IP header:       20 bytes (no options)
        - TCP header:      20 bytes (no options)

    Return a dict with:
        "payload_size": int          -- original payload size
        "total_headers": int         -- sum of all header/trailer bytes
        "total_frame_size": int      -- payload + all headers/trailers
        "overhead_percentage": float -- (total_headers / total_frame_size) * 100
                                        rounded to 2 decimal places
        "efficiency_percentage": float -- (payload / total_frame_size) * 100
                                          rounded to 2 decimal places

    This is relevant in HFT: protocol overhead on small messages (e.g., a
    64-byte order) can be a significant fraction of the total data sent.
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Decapsulation
# =============================================================================

def exercise_4_decapsulate(frame: bytes) -> dict:
    """
    Given a raw Ethernet frame (as produced by exercise_2_encapsulate),
    strip headers at each layer to recover the original payload.

    Assume fixed header sizes:
        - Ethernet header: 14 bytes (front)
        - Ethernet FCS:     4 bytes (end)
        - IP header:       20 bytes
        - TCP header:      20 bytes

    Return a dict with:
        "ethernet_header": bytes  -- first 14 bytes
        "fcs": bytes              -- last 4 bytes
        "ip_header": bytes        -- next 20 bytes after ethernet header
        "tcp_header": bytes       -- next 20 bytes after IP header
        "payload": bytes          -- remaining bytes (the application data)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Match Protocols to Layers (Batch)
# =============================================================================

def exercise_5_classify_protocols(protocols: list) -> dict:
    """
    Given a list of protocol name strings, return a dict mapping each
    OSI layer number (1-7) to a sorted list of protocol names that
    belong to that layer.

    Use the same mapping as exercise_1. Ignore unrecognized protocols.

    Example:
        Input:  ["HTTP", "TCP", "Ethernet", "IP", "FTP", "Unknown"]
        Output: {
            2: ["Ethernet"],
            3: ["IP"],
            4: ["TCP"],
            7: ["FTP", "HTTP"]
        }

    Only include layers that have at least one matching protocol.
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_map_protocol_to_layer(protocol_name: str) -> int:
    """Solution for Exercise 1."""
    mapping = {
        # Layer 7 - Application
        "http": 7, "ftp": 7, "dns": 7, "smtp": 7, "fix": 7,
        # Layer 6 - Presentation
        "tls": 6, "ssl": 6, "jpeg": 6, "ascii": 6,
        # Layer 5 - Session
        "netbios": 5, "rpc": 5, "sip": 5,
        # Layer 4 - Transport
        "tcp": 4, "udp": 4, "sctp": 4,
        # Layer 3 - Network
        "ip": 3, "icmp": 3, "ospf": 3, "bgp": 3, "arp": 3,
        # Layer 2 - Data Link
        "ethernet": 2, "ppp": 2, "vlan": 2, "802.1q": 2,
        # Layer 1 - Physical
        "rs232": 1, "dsl": 1, "usb": 1,
    }
    return mapping.get(protocol_name.lower(), -1)


def solution_2_encapsulate(payload: bytes) -> dict:
    """Solution for Exercise 2."""
    tcp_header = b'\x54' * 20
    ip_header = b'\x49' * 20
    eth_header = b'\x45' * 14
    fcs = b'\x46' * 4

    segment = tcp_header + payload
    packet = ip_header + segment
    frame = eth_header + packet + fcs

    return {
        "application_data": payload,
        "segment": segment,
        "packet": packet,
        "frame": frame,
        "total_size": len(frame),
    }


def solution_3_calculate_overhead(payload_size: int) -> dict:
    """Solution for Exercise 3."""
    eth_header = 14
    eth_fcs = 4
    ip_header = 20
    tcp_header = 20

    total_headers = eth_header + eth_fcs + ip_header + tcp_header
    total_frame_size = payload_size + total_headers
    overhead_pct = round((total_headers / total_frame_size) * 100, 2)
    efficiency_pct = round((payload_size / total_frame_size) * 100, 2)

    return {
        "payload_size": payload_size,
        "total_headers": total_headers,
        "total_frame_size": total_frame_size,
        "overhead_percentage": overhead_pct,
        "efficiency_percentage": efficiency_pct,
    }


def solution_4_decapsulate(frame: bytes) -> dict:
    """Solution for Exercise 4."""
    ethernet_header = frame[:14]
    fcs = frame[-4:]
    ip_header = frame[14:34]
    tcp_header = frame[34:54]
    payload = frame[54:-4]

    return {
        "ethernet_header": ethernet_header,
        "fcs": fcs,
        "ip_header": ip_header,
        "tcp_header": tcp_header,
        "payload": payload,
    }


def solution_5_classify_protocols(protocols: list) -> dict:
    """Solution for Exercise 5."""
    result = {}
    for proto in protocols:
        layer = solution_1_map_protocol_to_layer(proto)
        if layer == -1:
            continue
        if layer not in result:
            result[layer] = []
        result[layer].append(proto.upper())
    for layer in result:
        result[layer].sort()
    return result


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 1 Solutions: Layered Models")
    print("=" * 60)

    # Solution 1
    print("\n--- Solution 1: Protocol-to-Layer Mapping ---")
    test_protocols = ["HTTP", "TCP", "Ethernet", "IP", "TLS", "FIX", "UDP"]
    for proto in test_protocols:
        layer = solution_1_map_protocol_to_layer(proto)
        print(f"  {proto:>10s} -> OSI Layer {layer}")

    # Solution 2
    print("\n--- Solution 2: Encapsulation ---")
    payload = b"BUY AAPL 100 @ 150.25"
    result = solution_2_encapsulate(payload)
    print(f"  Payload size:       {len(payload)} bytes")
    print(f"  Segment size:       {len(result['segment'])} bytes")
    print(f"  Packet size:        {len(result['packet'])} bytes")
    print(f"  Frame size:         {result['total_size']} bytes")

    # Solution 3
    print("\n--- Solution 3: Overhead Calculation ---")
    for size in [21, 64, 512, 1460]:
        info = solution_3_calculate_overhead(size)
        print(f"  Payload {size:>4d}B: overhead={info['overhead_percentage']:5.1f}%"
              f"  efficiency={info['efficiency_percentage']:5.1f}%")

    # Solution 4
    print("\n--- Solution 4: Decapsulation ---")
    enc = solution_2_encapsulate(b"SELL TSLA 50 @ 220.00")
    dec = solution_4_decapsulate(enc["frame"])
    print(f"  Recovered payload: {dec['payload']}")
    assert dec["payload"] == b"SELL TSLA 50 @ 220.00", "Decapsulation mismatch!"
    print("  Round-trip verified OK")

    # Solution 5
    print("\n--- Solution 5: Batch Classification ---")
    all_protos = ["HTTP", "TCP", "Ethernet", "IP", "FTP", "UDP", "TLS",
                  "DNS", "ICMP", "FIX", "OSPF", "Unknown"]
    classified = solution_5_classify_protocols(all_protos)
    for layer in sorted(classified.keys()):
        print(f"  Layer {layer}: {classified[layer]}")

    print("\nAll solutions executed successfully.")
