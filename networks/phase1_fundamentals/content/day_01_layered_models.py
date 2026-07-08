"""
Day 1: Layered Network Models
==============================

Topics Covered:
    1. OSI 7-Layer Model
    2. TCP/IP 4-Layer Model
    3. Layer mapping between OSI and TCP/IP
    4. Encapsulation and Decapsulation
    5. Protocol Data Units (PDUs) at each layer

=============================================================================
SECTION 1: OSI 7-LAYER MODEL
=============================================================================

The OSI (Open Systems Interconnection) model divides network communication
into 7 abstraction layers. Each layer serves the layer above it and is
served by the layer below it.

    +---+---------------------+------------------+------------------------+
    | # | Layer               | PDU Name         | Key Protocols/Examples |
    +---+---------------------+------------------+------------------------+
    | 7 | Application         | Data             | HTTP, FTP, DNS, SMTP   |
    | 6 | Presentation        | Data             | SSL/TLS, JPEG, ASCII   |
    | 5 | Session             | Data             | NetBIOS, RPC, SOCKS    |
    | 4 | Transport           | Segment/Datagram | TCP, UDP               |
    | 3 | Network             | Packet           | IP, ICMP, ARP          |
    | 2 | Data Link           | Frame            | Ethernet, Wi-Fi, PPP   |
    | 1 | Physical            | Bits             | Cables, Hubs, NIC      |
    +---+---------------------+------------------+------------------------+

Mnemonic (top-down): All People Seem To Need Data Processing
Mnemonic (bottom-up): Please Do Not Throw Sausage Pizza Away


=============================================================================
SECTION 2: TCP/IP 4-LAYER MODEL
=============================================================================

The TCP/IP model is the practical model used in real-world networking.
It collapses OSI layers 5-7 into "Application" and OSI layers 1-2 into
"Network Access" (also called Link).

    +---+---------------------+------------------+------------------------+
    | # | Layer               | PDU Name         | Key Protocols          |
    +---+---------------------+------------------+------------------------+
    | 4 | Application         | Data/Message     | HTTP, DNS, FTP, SSH    |
    | 3 | Transport           | Segment/Datagram | TCP, UDP               |
    | 2 | Internet            | Packet           | IP, ICMP, IGMP        |
    | 1 | Network Access/Link | Frame            | Ethernet, ARP, Wi-Fi  |
    +---+---------------------+------------------+------------------------+


=============================================================================
SECTION 3: SIDE-BY-SIDE COMPARISON
=============================================================================

    OSI Model                    TCP/IP Model
    +---------------------+      +---------------------+
    | 7. Application      |      |                     |
    +---------------------+      |                     |
    | 6. Presentation     | ---> | 4. Application      |
    +---------------------+      |                     |
    | 5. Session          |      |                     |
    +---------------------+      +---------------------+
    | 4. Transport        | ---> | 3. Transport        |
    +---------------------+      +---------------------+
    | 3. Network          | ---> | 2. Internet         |
    +---------------------+      +---------------------+
    | 2. Data Link        |      |                     |
    +---------------------+ ---> | 1. Network Access   |
    | 1. Physical         |      |                     |
    +---------------------+      +---------------------+


=============================================================================
SECTION 4: ENCAPSULATION AND DECAPSULATION
=============================================================================

Encapsulation: As data moves DOWN the stack, each layer adds its own header
(and sometimes trailer). The data from the upper layer becomes the payload
of the current layer.

    Application Data:   [      DATA       ]
                              |
    Transport (TCP):    [ TCP HDR |  DATA  ]        <-- Segment
                              |
    Network (IP):       [ IP HDR | TCP HDR | DATA ] <-- Packet
                              |
    Data Link (Eth):    [ ETH HDR | IP HDR | TCP HDR | DATA | ETH TRAILER ]
                                                            <-- Frame
                              |
    Physical:           101010110110101010...        <-- Bits on the wire

Decapsulation: The reverse process. As data moves UP the stack at the
receiver, each layer strips its header, extracts the payload, and passes
it to the layer above.


=============================================================================
SECTION 5: HFT INTERVIEW Q&A
=============================================================================

Q1: Why does the OSI model have 7 layers but TCP/IP only has 4?
A1: The OSI model is a theoretical reference model designed for completeness.
    TCP/IP was designed pragmatically -- layers 5/6/7 are often inseparable
    in practice (e.g., HTTP handles session, presentation, and application
    concerns). In HFT, you care about TCP/IP because that is what runs on
    the wire. The OSI model is useful as a mental framework for isolating
    where latency is introduced.

Q2: At which layer does latency matter most in HFT?
A2: Every layer contributes latency, but the biggest controllable factors
    are at Layer 1 (physical -- cable length, switch hop count, kernel
    bypass), Layer 2 (NIC offloads, jumbo frames), Layer 3 (routing
    decisions), and Layer 4 (TCP tuning -- Nagle, delayed ACKs,
    congestion control). HFT firms use kernel bypass (DPDK, Solarflare
    OpenOnload) to eliminate Layer 2-4 kernel processing entirely.

Q3: What is the overhead of encapsulation on a typical Ethernet/IP/TCP
    packet?
A3: Ethernet header: 14 bytes + 4 bytes FCS = 18 bytes (plus 8 bytes
    preamble + 12 bytes IFG on the wire = 38 bytes total wire overhead).
    IP header: 20 bytes (no options). TCP header: 20 bytes (no options).
    Total protocol overhead: 58 bytes minimum on the wire for every
    TCP segment. With a 1500-byte MTU, the payload capacity is
    1500 - 20 (IP) - 20 (TCP) = 1460 bytes (MSS).

Q4: What is a PDU and why do the names change at each layer?
A4: PDU = Protocol Data Unit. The name changes because each layer treats
    the data differently. A "segment" at Layer 4 becomes the "payload"
    inside a "packet" at Layer 3. Naming reflects ownership: the transport
    layer owns segments, the network layer owns packets, the data link
    layer owns frames. In HFT, understanding PDU boundaries is critical
    for building custom packet parsers (e.g., parsing market data directly
    from raw frames using kernel bypass).

Q5: How does kernel bypass relate to the layered model?
A5: Kernel bypass (DPDK, OpenOnload, ef_vi) moves Layer 2-4 processing
    from the kernel into userspace. The NIC delivers raw frames directly
    to the application via shared memory, skipping the kernel network
    stack entirely. The application must then handle decapsulation itself.
    This eliminates context switches and reduces latency from microseconds
    to nanoseconds for the network stack portion.

Q6: In a Layer 2 vs Layer 3 switch, which is faster and why?
A6: Layer 2 switches forward based on MAC addresses (simple table lookup)
    and are faster. Layer 3 switches also perform IP routing decisions.
    HFT firms prefer Layer 2 networks within a data center to minimize
    forwarding latency. Cut-through switching (forwarding as soon as the
    destination MAC is read, before the full frame arrives) further
    reduces latency.
"""

import struct
import socket
import binascii


# =============================================================================
# DEMO 1: Layer Mapping Between OSI and TCP/IP
# =============================================================================

def demo_layer_mapping():
    """Show the mapping between OSI 7-layer and TCP/IP 4-layer models."""
    print("=" * 70)
    print("DEMO 1: Layer Mapping -- OSI vs TCP/IP")
    print("=" * 70)

    osi_layers = [
        (7, "Application",  "Data",     ["HTTP", "FTP", "DNS", "SMTP"]),
        (6, "Presentation", "Data",     ["SSL/TLS", "JPEG", "ASCII"]),
        (5, "Session",      "Data",     ["NetBIOS", "RPC", "SOCKS"]),
        (4, "Transport",    "Segment",  ["TCP", "UDP"]),
        (3, "Network",      "Packet",   ["IP", "ICMP", "ARP"]),
        (2, "Data Link",    "Frame",    ["Ethernet", "Wi-Fi", "PPP"]),
        (1, "Physical",     "Bits",     ["Cables", "Fiber", "Radio"]),
    ]

    tcpip_layers = [
        (4, "Application",    "Data/Message", ["HTTP", "DNS", "FTP", "SSH"]),
        (3, "Transport",      "Segment",      ["TCP", "UDP"]),
        (2, "Internet",       "Packet",       ["IP", "ICMP", "IGMP"]),
        (1, "Network Access", "Frame",        ["Ethernet", "ARP", "Wi-Fi"]),
    ]

    # Mapping: which OSI layers correspond to which TCP/IP layer
    osi_to_tcpip = {
        7: 4, 6: 4, 5: 4,  # OSI 5-7 -> TCP/IP Application
        4: 3,               # OSI 4   -> TCP/IP Transport
        3: 2,               # OSI 3   -> TCP/IP Internet
        2: 1, 1: 1,         # OSI 1-2 -> TCP/IP Network Access
    }

    print(f"\n{'OSI Layer':<25} {'PDU':<12} {'TCP/IP Layer':<20} {'TCP/IP PDU'}")
    print("-" * 70)

    for osi_num, osi_name, osi_pdu, osi_protos in osi_layers:
        tcpip_idx = osi_to_tcpip[osi_num]
        tcpip_layer = tcpip_layers[4 - tcpip_idx]  # index into list
        tcpip_name = tcpip_layer[1]
        tcpip_pdu = tcpip_layer[2]
        print(f"L{osi_num} {osi_name:<21} {osi_pdu:<12} "
              f"L{tcpip_idx} {tcpip_name:<15} {tcpip_pdu}")

    print("\n--- Protocol examples at each OSI layer ---")
    for osi_num, osi_name, _, protos in osi_layers:
        print(f"  Layer {osi_num} ({osi_name:>14}): {', '.join(protos)}")
    print()


# =============================================================================
# DEMO 2: Encapsulation -- Building Headers Layer by Layer
# =============================================================================

def demo_encapsulation():
    """Build a packet from the top down, adding headers at each layer."""
    print("=" * 70)
    print("DEMO 2: Encapsulation -- Building Headers Layer by Layer")
    print("=" * 70)

    # Start with application data
    app_data = b"BUY AAPL 100 @ 150.25"
    print(f"\n[Application Layer] Data: {app_data.decode()}")
    print(f"  Size: {len(app_data)} bytes")

    # --- Transport Layer: Add TCP header ---
    # Simplified TCP header (20 bytes, no options)
    src_port = 12345
    dst_port = 80
    seq_num = 1000
    ack_num = 0
    data_offset_flags = (5 << 12) | 0x002  # 5 dwords offset, SYN flag
    window = 65535
    checksum = 0
    urgent_ptr = 0

    tcp_header = struct.pack("!HHIIHHH",
                             src_port, dst_port,
                             seq_num, ack_num,
                             data_offset_flags,
                             window, checksum)
    tcp_header += struct.pack("!H", urgent_ptr)

    tcp_segment = tcp_header + app_data
    print(f"\n[Transport Layer] Added TCP header ({len(tcp_header)} bytes)")
    print(f"  Src Port: {src_port}, Dst Port: {dst_port}")
    print(f"  Seq: {seq_num}, Ack: {ack_num}")
    print(f"  TCP Header (hex): {binascii.hexlify(tcp_header).decode()}")
    print(f"  Segment size: {len(tcp_segment)} bytes")

    # --- Network Layer: Add IP header ---
    # IPv4 header (20 bytes, no options)
    version_ihl = (4 << 4) | 5  # IPv4, 5 dwords (20 bytes)
    dscp_ecn = 0
    total_length = 20 + len(tcp_segment)
    identification = 54321
    flags_offset = 0x4000  # Don't Fragment flag set
    ttl = 64
    protocol = 6  # TCP
    header_checksum = 0
    src_ip = socket.inet_aton("192.168.1.100")
    dst_ip = socket.inet_aton("10.0.0.1")

    ip_header = struct.pack("!BBHHHBBH4s4s",
                            version_ihl, dscp_ecn, total_length,
                            identification, flags_offset,
                            ttl, protocol, header_checksum,
                            src_ip, dst_ip)

    ip_packet = ip_header + tcp_segment
    print(f"\n[Network Layer] Added IP header ({len(ip_header)} bytes)")
    print(f"  Src IP: 192.168.1.100, Dst IP: 10.0.0.1")
    print(f"  TTL: {ttl}, Protocol: {protocol} (TCP)")
    print(f"  Total Length: {total_length}")
    print(f"  IP Header (hex): {binascii.hexlify(ip_header).decode()}")
    print(f"  Packet size: {len(ip_packet)} bytes")

    # --- Data Link Layer: Add Ethernet header + trailer ---
    dst_mac = binascii.unhexlify("ffffffffffff")  # broadcast
    src_mac = binascii.unhexlify("001122334455")
    ethertype = 0x0800  # IPv4

    eth_header = struct.pack("!6s6sH", dst_mac, src_mac, ethertype)

    # FCS (Frame Check Sequence) -- 4 bytes CRC32
    frame_without_fcs = eth_header + ip_packet
    fcs = binascii.crc32(frame_without_fcs) & 0xFFFFFFFF
    eth_trailer = struct.pack("!I", fcs)

    ethernet_frame = frame_without_fcs + eth_trailer
    print(f"\n[Data Link Layer] Added Ethernet header ({len(eth_header)} bytes)"
          f" + FCS trailer ({len(eth_trailer)} bytes)")
    print(f"  Dst MAC: ff:ff:ff:ff:ff:ff (broadcast)")
    print(f"  Src MAC: 00:11:22:33:44:55")
    print(f"  EtherType: 0x{ethertype:04x} (IPv4)")
    print(f"  Frame size: {len(ethernet_frame)} bytes")

    # --- Summary ---
    print(f"\n--- Encapsulation Summary ---")
    print(f"  Application data:   {len(app_data):>4} bytes")
    print(f"  + TCP header:       {len(tcp_header):>4} bytes")
    print(f"  + IP header:        {len(ip_header):>4} bytes")
    print(f"  + Ethernet hdr+FCS: {len(eth_header) + len(eth_trailer):>4} bytes")
    print(f"  = Total frame:      {len(ethernet_frame):>4} bytes")
    print(f"  Protocol overhead:  {len(ethernet_frame) - len(app_data):>4} bytes "
          f"({(len(ethernet_frame) - len(app_data)) / len(ethernet_frame) * 100:.1f}%)")
    print()

    return ethernet_frame, app_data


# =============================================================================
# DEMO 3: PDU Sizes and Overhead at Each Layer
# =============================================================================

def demo_pdu_sizes():
    """Calculate and display PDU sizes and overhead at each layer."""
    print("=" * 70)
    print("DEMO 3: PDU Sizes and Overhead at Each Layer")
    print("=" * 70)

    # Typical header sizes in bytes
    layers = [
        ("Application (HTTP)",  0,  "Data",     "Varies (request/response headers)"),
        ("Transport (TCP)",    20,  "Segment",  "20 bytes min, 60 bytes max (options)"),
        ("Transport (UDP)",     8,  "Datagram", "Always 8 bytes (fixed)"),
        ("Network (IPv4)",     20,  "Packet",   "20 bytes min, 60 bytes max (options)"),
        ("Data Link (Eth)",    18,  "Frame",    "14 hdr + 4 FCS (no VLAN tag)"),
        ("Data Link (802.1Q)", 22,  "Frame",    "14 hdr + 4 VLAN + 4 FCS"),
    ]

    print(f"\n{'Layer':<25} {'Header (B)':<12} {'PDU Name':<12} {'Notes'}")
    print("-" * 70)
    for name, size, pdu, notes in layers:
        print(f"{name:<25} {size:<12} {pdu:<12} {notes}")

    # Calculate effective payload for different MTU sizes
    print("\n--- Effective Payload for Different MTU Sizes ---")
    print(f"{'MTU':<8} {'IP Hdr':<8} {'TCP Hdr':<9} {'MSS (payload)':<15} "
          f"{'Overhead %':<12} {'Eth Frame'}")
    print("-" * 70)

    for mtu in [576, 1500, 9000]:
        ip_hdr = 20
        tcp_hdr = 20
        eth_overhead = 18  # 14 header + 4 FCS
        mss = mtu - ip_hdr - tcp_hdr
        total_frame = mtu + eth_overhead
        overhead = ip_hdr + tcp_hdr + eth_overhead
        overhead_pct = overhead / total_frame * 100
        print(f"{mtu:<8} {ip_hdr:<8} {tcp_hdr:<9} {mss:<15} "
              f"{overhead_pct:<12.1f} {total_frame}")

    # Wire-level overhead (preamble + IFG)
    print("\n--- Wire-Level Overhead (often forgotten) ---")
    print("  Ethernet preamble:      7 bytes")
    print("  Start Frame Delimiter:  1 byte")
    print("  Inter-Frame Gap:       12 bytes")
    print("  Total wire overhead:   20 bytes per frame (on top of Ethernet header)")
    print()
    print("  For a 64-byte minimum Ethernet frame on the wire:")
    print(f"    64 (frame) + 8 (preamble+SFD) + 12 (IFG) = 84 bytes")
    print(f"    Payload (after IP+TCP headers): 64 - 18 - 20 - 20 = 6 bytes")
    print(f"    Overhead: {(84 - 6) / 84 * 100:.1f}% -- terrible efficiency for small payloads")
    print()
    print("  For a 1518-byte Ethernet frame (1500 MTU) on the wire:")
    payload_1500 = 1500 - 20 - 20
    wire_1500 = 1518 + 20
    print(f"    1518 (frame) + 8 (preamble+SFD) + 12 (IFG) = {wire_1500} bytes")
    print(f"    Payload (after IP+TCP headers): {payload_1500} bytes")
    print(f"    Overhead: {(wire_1500 - payload_1500) / wire_1500 * 100:.1f}%")

    # HFT note
    print("\n  [HFT Note] Jumbo frames (MTU=9000) reduce overhead per byte of")
    print("  payload, but increase serialization delay. For latency-sensitive")
    print("  small messages, standard 1500-byte MTU is typically preferred.")
    print()


# =============================================================================
# DEMO 4: Real Protocol Examples at Each Layer
# =============================================================================

def demo_protocol_examples():
    """Show real protocols and their layer assignments with HFT relevance."""
    print("=" * 70)
    print("DEMO 4: Real Protocol Examples at Each Layer")
    print("=" * 70)

    protocol_table = {
        "Application (L7)": [
            ("HTTP/1.1",     "Web requests, REST APIs for order management"),
            ("FIX",          "Financial Information eXchange -- standard trading protocol"),
            ("FAST",         "FIX Adapted for Streaming -- compressed market data"),
            ("ITCH",         "Nasdaq direct market data feed (binary, very fast)"),
            ("OUCH",         "Nasdaq order entry protocol (binary)"),
            ("DNS",          "Domain name resolution"),
            ("SSH",          "Secure remote administration"),
        ],
        "Transport (L4)": [
            ("TCP",          "Reliable, ordered delivery -- used for order entry"),
            ("UDP",          "Unreliable, fast -- used for multicast market data"),
            ("UDP Multicast","Market data distribution to many receivers at once"),
        ],
        "Network (L3)": [
            ("IPv4",         "Most common addressing scheme in trading networks"),
            ("IPv6",         "Increasingly used, larger address space"),
            ("ICMP",         "Ping, traceroute -- used for latency measurement"),
            ("IGMP",         "Multicast group management (joining market data feeds)"),
        ],
        "Data Link (L2)": [
            ("Ethernet",     "Dominant LAN technology in data centers"),
            ("ARP",          "Maps IP addresses to MAC addresses"),
            ("VLAN (802.1Q)","Network segmentation in trading infrastructure"),
        ],
        "Physical (L1)": [
            ("Cat6/Cat6a",   "Copper cabling, up to 10 Gbps"),
            ("Single-mode fiber", "Long-distance, low-latency interconnects"),
            ("Microwave",    "Line-of-sight links between exchanges (lower latency than fiber)"),
            ("Laser/FSO",    "Free-space optics for ultra-low latency"),
        ],
    }

    for layer, protocols in protocol_table.items():
        print(f"\n  {layer}:")
        for proto, desc in protocols:
            print(f"    {proto:<22} {desc}")

    # HFT-specific protocol stack
    print("\n--- Typical HFT Protocol Stack ---")
    print("""
    +--------------------------------------------------+
    | Application: ITCH/OUCH/FIX/Custom binary proto   |
    +--------------------------------------------------+
    | Transport:   TCP (orders) / UDP multicast (data)  |
    +--------------------------------------------------+
    | Network:     IPv4 (usually, for simplicity)       |
    +--------------------------------------------------+
    | Data Link:   Ethernet (often kernel-bypassed)     |
    +--------------------------------------------------+
    | Physical:    Fiber / Microwave / Copper            |
    +--------------------------------------------------+

    With kernel bypass (DPDK/OpenOnload), layers 2-4 are handled
    in userspace, collapsing the stack for minimal latency.
    """)


# =============================================================================
# DEMO 5: Decapsulation -- Stripping Headers
# =============================================================================

def demo_decapsulation(frame=None):
    """Parse a raw Ethernet frame back into its component layers."""
    print("=" * 70)
    print("DEMO 5: Decapsulation -- Stripping Headers")
    print("=" * 70)

    if frame is None:
        # Build a sample frame if none provided
        app_data = b"SELL TSLA 50 @ 245.00"
        tcp_hdr = struct.pack("!HHIIHHH", 8080, 443, 2000, 1000,
                              (5 << 12) | 0x010, 32768, 0)
        tcp_hdr += struct.pack("!H", 0)  # urgent pointer
        ip_payload = tcp_hdr + app_data
        ip_hdr = struct.pack("!BBHHHBBH4s4s",
                             0x45, 0, 20 + len(ip_payload),
                             12345, 0x4000, 128, 6, 0,
                             socket.inet_aton("10.1.1.50"),
                             socket.inet_aton("10.2.2.100"))
        eth_payload = ip_hdr + ip_payload
        eth_hdr = struct.pack("!6s6sH",
                              binascii.unhexlify("aabbccddeeff"),
                              binascii.unhexlify("112233445566"),
                              0x0800)
        frame_body = eth_hdr + eth_payload
        fcs = struct.pack("!I", binascii.crc32(frame_body) & 0xFFFFFFFF)
        frame = frame_body + fcs

    print(f"\nRaw frame: {len(frame)} bytes")
    print(f"Hex dump (first 64 bytes): {binascii.hexlify(frame[:64]).decode()}")

    offset = 0

    # --- Layer 2: Parse Ethernet header ---
    print(f"\n--- Layer 2: Ethernet Frame ---")
    dst_mac = frame[offset:offset+6]
    src_mac = frame[offset+6:offset+12]
    ethertype = struct.unpack("!H", frame[offset+12:offset+14])[0]
    offset += 14

    dst_mac_str = ":".join(f"{b:02x}" for b in dst_mac)
    src_mac_str = ":".join(f"{b:02x}" for b in src_mac)
    print(f"  Dst MAC:    {dst_mac_str}")
    print(f"  Src MAC:    {src_mac_str}")
    print(f"  EtherType:  0x{ethertype:04x}", end="")
    ethertype_names = {0x0800: "IPv4", 0x0806: "ARP", 0x86DD: "IPv6"}
    print(f" ({ethertype_names.get(ethertype, 'Unknown')})")

    if ethertype != 0x0800:
        print("  (Not IPv4 -- stopping decapsulation)")
        return

    # --- Layer 3: Parse IP header ---
    print(f"\n--- Layer 3: IP Packet ---")
    ip_start = offset
    version_ihl = frame[offset]
    version = (version_ihl >> 4) & 0xF
    ihl = (version_ihl & 0xF) * 4  # header length in bytes

    dscp_ecn = frame[offset+1]
    total_len = struct.unpack("!H", frame[offset+2:offset+4])[0]
    ident = struct.unpack("!H", frame[offset+4:offset+6])[0]
    flags_frag = struct.unpack("!H", frame[offset+6:offset+8])[0]
    ttl = frame[offset+8]
    protocol = frame[offset+9]
    hdr_cksum = struct.unpack("!H", frame[offset+10:offset+12])[0]
    src_ip = socket.inet_ntoa(frame[offset+12:offset+16])
    dst_ip = socket.inet_ntoa(frame[offset+16:offset+20])

    flags = (flags_frag >> 13) & 0x7
    frag_offset = flags_frag & 0x1FFF

    print(f"  Version:    {version}")
    print(f"  IHL:        {ihl} bytes")
    print(f"  Total Len:  {total_len}")
    print(f"  TTL:        {ttl}")
    print(f"  Protocol:   {protocol} ({'TCP' if protocol == 6 else 'UDP' if protocol == 17 else 'Other'})")
    print(f"  Src IP:     {src_ip}")
    print(f"  Dst IP:     {dst_ip}")
    print(f"  Flags:      DF={'Yes' if flags & 0x2 else 'No'}, "
          f"MF={'Yes' if flags & 0x1 else 'No'}")

    offset = ip_start + ihl

    if protocol != 6:
        print("  (Not TCP -- stopping at Layer 3)")
        return

    # --- Layer 4: Parse TCP header ---
    print(f"\n--- Layer 4: TCP Segment ---")
    src_port = struct.unpack("!H", frame[offset:offset+2])[0]
    dst_port = struct.unpack("!H", frame[offset+2:offset+4])[0]
    seq = struct.unpack("!I", frame[offset+4:offset+8])[0]
    ack = struct.unpack("!I", frame[offset+8:offset+12])[0]
    data_off_flags = struct.unpack("!H", frame[offset+12:offset+14])[0]
    tcp_hdr_len = ((data_off_flags >> 12) & 0xF) * 4
    tcp_flags = data_off_flags & 0x3F

    flag_names = []
    if tcp_flags & 0x01: flag_names.append("FIN")
    if tcp_flags & 0x02: flag_names.append("SYN")
    if tcp_flags & 0x04: flag_names.append("RST")
    if tcp_flags & 0x08: flag_names.append("PSH")
    if tcp_flags & 0x10: flag_names.append("ACK")
    if tcp_flags & 0x20: flag_names.append("URG")

    window = struct.unpack("!H", frame[offset+14:offset+16])[0]

    print(f"  Src Port:   {src_port}")
    print(f"  Dst Port:   {dst_port}")
    print(f"  Seq Num:    {seq}")
    print(f"  Ack Num:    {ack}")
    print(f"  Header Len: {tcp_hdr_len} bytes")
    print(f"  Flags:      {', '.join(flag_names) if flag_names else 'None'}")
    print(f"  Window:     {window}")

    offset += tcp_hdr_len

    # --- Application Data ---
    # Exclude the 4-byte FCS at the end of the frame
    fcs_size = 4
    app_payload = frame[offset:len(frame) - fcs_size]

    print(f"\n--- Application Layer ---")
    print(f"  Payload size: {len(app_payload)} bytes")
    try:
        decoded = app_payload.decode("utf-8", errors="replace")
        print(f"  Payload:      {decoded}")
    except Exception:
        print(f"  Payload (hex): {binascii.hexlify(app_payload).decode()}")

    # Verify FCS
    stored_fcs = struct.unpack("!I", frame[-4:])[0]
    computed_fcs = binascii.crc32(frame[:-4]) & 0xFFFFFFFF
    print(f"\n--- Frame Integrity ---")
    print(f"  Stored FCS:   0x{stored_fcs:08x}")
    print(f"  Computed FCS: 0x{computed_fcs:08x}")
    print(f"  Match:        {'Yes' if stored_fcs == computed_fcs else 'No'}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 1: LAYERED NETWORK MODELS (OSI & TCP/IP)")
    print("=" * 70 + "\n")

    demo_layer_mapping()
    frame, _ = demo_encapsulation()
    demo_pdu_sizes()
    demo_protocol_examples()
    demo_decapsulation(frame)

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. OSI is a 7-layer theoretical model; TCP/IP is a 4-layer practical
       model. Know both, but TCP/IP is what actually runs on networks.

    2. Encapsulation adds headers (and sometimes trailers) as data moves
       down the stack. Each layer's PDU becomes the payload of the layer
       below. Decapsulation reverses this at the receiver.

    3. PDU names reflect ownership: Data (App), Segment (Transport),
       Packet (Network), Frame (Data Link), Bits (Physical).

    4. Protocol overhead is significant for small payloads. A minimal
       TCP/IP/Ethernet frame carries 58 bytes of overhead (or 78 bytes
       on the wire including preamble and IFG). This matters enormously
       in HFT where messages are often small.

    5. HFT firms use kernel bypass to collapse layers 2-4 into userspace,
       eliminating kernel overhead. Understanding the layered model is
       essential for knowing what the bypass code must handle.

    6. Wire-level overhead (preamble, SFD, IFG) is invisible to software
       but affects actual bandwidth calculations and serialization delay.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1122 — Requirements for Internet Hosts: the canonical definition
#   of the four-layer TCP/IP model (Link, Internet, Transport, Application)
#   and how the layers interact — https://www.rfc-editor.org/rfc/rfc1122
# - ITU-T X.200 (ISO/IEC 7498-1) — the OSI Basic Reference Model: the
#   authoritative source for the 7 layers and their service definitions —
#   https://www.itu.int/rec/T-REC-X.200
# =============================================================================
