"""
Exercise Day 33: UDP Fundamentals
=================================

UDP (User Datagram Protocol) is the workhorse of latency-sensitive systems.
In HFT, UDP is preferred over TCP for market data feeds because it eliminates
connection overhead, head-of-line blocking, and retransmission delays. Every
microsecond matters, and UDP's minimal 8-byte header keeps wire overhead low.

This exercise covers:
- Parsing the UDP header (8 bytes: src port, dst port, length, checksum)
- Computing the UDP checksum using the pseudo-header approach
- Constructing complete UDP datagrams from components
- Quantifying UDP overhead vs payload size
- Comparing UDP and TCP characteristics for protocol selection

All exercises use Python's struct module for binary parsing, mirroring
the kind of low-level work done in feed handlers and network appliances.

Instructions:
1. Complete each exercise function (exercise_1 through exercise_5).
2. Check your work against the corresponding solution functions.
3. Run this file to execute all solutions and verify output.
"""

import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================
#
# Q1: How many bytes make up a UDP header?
#   A) 4
#   B) 8
#   C) 20
#   D) 12
#
# Q2: Which field in the UDP header indicates the total size of the
#     UDP header plus payload?
#   A) Source Port
#   B) Destination Port
#   C) Length
#   D) Checksum
#
# Q3: The UDP checksum computation includes a pseudo-header containing
#     fields from which layer?
#   A) Data link layer (Ethernet)
#   B) Network layer (IP)
#   C) Transport layer (UDP only)
#   D) Application layer
#
# Q4: In an HFT market data feed, UDP is preferred over TCP primarily
#     because:
#   A) UDP guarantees delivery of every packet
#   B) UDP provides built-in flow control
#   C) UDP avoids retransmission delays and head-of-line blocking
#   D) UDP headers are encrypted by default
#
# Q5: What is the maximum payload size of a single UDP datagram
#     (theoretical limit based on the Length field)?
#   A) 1472 bytes
#   B) 8192 bytes
#   C) 65527 bytes
#   D) 65535 bytes
#


# =============================================================================
# QUIZ ANSWERS
# =============================================================================
#
# Q1: B) 8
#   The UDP header is exactly 8 bytes: 2 bytes each for source port,
#   destination port, length, and checksum.
#
# Q2: C) Length
#   The Length field specifies the total number of bytes in the UDP header
#   plus the data payload. Minimum value is 8 (header only, no payload).
#
# Q3: B) Network layer (IP)
#   The pseudo-header includes the source IP, destination IP, protocol
#   number, and UDP length drawn from the IP layer. This cross-layer
#   check guards against misdelivered packets.
#
# Q4: C) UDP avoids retransmission delays and head-of-line blocking
#   TCP retransmits lost segments and stalls in-order delivery behind
#   gaps. For market data, stale retransmitted quotes are worthless;
#   the next update supersedes them. UDP lets the application decide
#   what to do about loss.
#
# Q5: C) 65527 bytes
#   The Length field is 16 bits, so max value is 65535. Subtract the
#   8-byte UDP header and the maximum payload is 65527 bytes. Note
#   that option D (65535) is the max Length field value, not the max
#   payload.
#


# =============================================================================
# EXERCISES
# =============================================================================

def exercise_1(udp_header_bytes: bytes) -> dict:
    """
    Exercise 1: Parse a UDP Header

    Given exactly 8 bytes representing a UDP header, extract:
      - src_port:  source port number (2 bytes, big-endian unsigned short)
      - dst_port:  destination port number (2 bytes)
      - length:    total length of UDP header + payload (2 bytes)
      - checksum:  checksum value (2 bytes)

    TODO:
      Use struct.unpack with the appropriate format string to decode
      the four 16-bit big-endian unsigned integers from udp_header_bytes.
      Return a dict with keys: 'src_port', 'dst_port', 'length', 'checksum'.

    HFT context: Feed handlers must parse millions of UDP headers per
    second. struct.unpack compiles to a single C call, making it far
    faster than manual byte slicing.
    """
    pass


def exercise_2(src_ip: str, dst_ip: str, src_port: int, dst_port: int,
               payload: bytes) -> int:
    """
    Exercise 2: Calculate UDP Checksum

    Compute the UDP checksum as defined in RFC 768. The checksum covers:
      1. A pseudo-header: src IP (4B) + dst IP (4B) + zero byte + protocol
         number 17 (1B) + UDP length (2B)
      2. The UDP header: src port (2B) + dst port (2B) + length (2B) +
         zero checksum placeholder (2B)
      3. The payload data (padded with a zero byte if odd length)

    TODO:
      - Build the pseudo-header using socket.inet_aton for IP conversion.
      - Build the UDP header with checksum set to 0.
      - Concatenate pseudo-header + UDP header + payload.
      - Pad to even length if needed.
      - Sum all 16-bit words, fold carries, take one's complement.
      - Return the final checksum as an integer.
    """
    pass


def exercise_3(src_ip: str, dst_ip: str, src_port: int, dst_port: int,
               payload: bytes) -> bytes:
    """
    Exercise 3: Build a Complete UDP Datagram

    Construct a full UDP datagram (header + payload) ready for
    encapsulation in an IP packet.

    TODO:
      - Calculate the UDP length (header size + payload size).
      - Compute the checksum using the logic from exercise 2.
      - Pack the 8-byte UDP header with struct.pack.
      - Append the payload.
      - Return the complete datagram as bytes.

    HFT context: Some ultra-low-latency systems bypass the kernel
    networking stack entirely (kernel bypass / DPDK). Building raw
    datagrams is required when constructing packets in userspace.
    """
    pass


def exercise_4() -> list:
    """
    Exercise 4: Measure UDP Overhead Ratios

    For each payload size in [1, 10, 50, 100, 500, 1000, 1400] bytes,
    calculate the overhead ratio introduced by the 8-byte UDP header.

    TODO:
      - For each payload size, compute:
          overhead_pct = (udp_header_size / total_datagram_size) * 100
        where total_datagram_size = udp_header_size + payload_size.
      - Return a list of dicts, each with keys:
          'payload_size', 'total_size', 'overhead_pct' (rounded to 2 decimals)

    HFT context: Market data messages are typically small (50-200 bytes).
    Understanding overhead helps justify protocol choices. At 50 bytes
    of payload, UDP adds ~14% overhead vs TCP's ~29% (20-byte header
    without options), a meaningful difference at millions of messages
    per second.
    """
    pass


def exercise_5() -> dict:
    """
    Exercise 5: Compare UDP and TCP Characteristics

    Return a dictionary that maps protocol features to a sub-dict
    describing UDP and TCP behavior for that feature.

    TODO:
      - Create and return a dict with the following keys, each mapping
        to {'udp': ..., 'tcp': ...}:
          'connection_setup'  - describe handshake behavior
          'header_size'       - size in bytes
          'ordering'          - whether order is guaranteed
          'reliability'       - delivery guarantee behavior
          'flow_control'      - whether built-in flow control exists
          'latency_profile'   - relative latency characteristics
          'hft_use_case'      - typical HFT application

    HFT context: Protocol selection is a first-order design decision.
    Market data feeds use UDP multicast; order entry uses TCP for
    guaranteed delivery. Understanding the tradeoffs is essential.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(udp_header_bytes: bytes) -> dict:
    """Solution for Exercise 1: Parse a UDP Header."""
    if len(udp_header_bytes) != 8:
        raise ValueError(f"UDP header must be exactly 8 bytes, got {len(udp_header_bytes)}")

    src_port, dst_port, length, checksum = struct.unpack('!HHHH', udp_header_bytes)

    return {
        'src_port': src_port,
        'dst_port': dst_port,
        'length': length,
        'checksum': checksum,
    }


def _compute_checksum(data: bytes) -> int:
    """
    Compute a one's complement checksum over the given data.
    Pads with a zero byte if the data length is odd.
    """
    if len(data) % 2 == 1:
        data += b'\x00'

    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        total += word

    # Fold 32-bit sum into 16 bits
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)

    checksum = ~total & 0xFFFF
    return checksum


def solution_2(src_ip: str, dst_ip: str, src_port: int, dst_port: int,
               payload: bytes) -> int:
    """Solution for Exercise 2: Calculate UDP Checksum."""
    udp_length = 8 + len(payload)

    # Pseudo-header: src_ip(4) + dst_ip(4) + zero(1) + protocol(1) + udp_length(2)
    pseudo_header = struct.pack(
        '!4s4sBBH',
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
        0,              # zero byte
        17,             # protocol number for UDP
        udp_length,
    )

    # UDP header with checksum field set to zero
    udp_header = struct.pack(
        '!HHHH',
        src_port,
        dst_port,
        udp_length,
        0,              # checksum placeholder
    )

    data = pseudo_header + udp_header + payload
    return _compute_checksum(data)


def solution_3(src_ip: str, dst_ip: str, src_port: int, dst_port: int,
               payload: bytes) -> bytes:
    """Solution for Exercise 3: Build a Complete UDP Datagram."""
    udp_length = 8 + len(payload)

    checksum = solution_2(src_ip, dst_ip, src_port, dst_port, payload)

    udp_header = struct.pack(
        '!HHHH',
        src_port,
        dst_port,
        udp_length,
        checksum,
    )

    return udp_header + payload


def solution_4() -> list:
    """Solution for Exercise 4: Measure UDP Overhead Ratios."""
    udp_header_size = 8
    payload_sizes = [1, 10, 50, 100, 500, 1000, 1400]
    results = []

    for payload_size in payload_sizes:
        total_size = udp_header_size + payload_size
        overhead_pct = round((udp_header_size / total_size) * 100, 2)
        results.append({
            'payload_size': payload_size,
            'total_size': total_size,
            'overhead_pct': overhead_pct,
        })

    return results


def solution_5() -> dict:
    """Solution for Exercise 5: Compare UDP and TCP Characteristics."""
    return {
        'connection_setup': {
            'udp': 'Connectionless; no handshake required',
            'tcp': 'Connection-oriented; requires 3-way handshake (SYN, SYN-ACK, ACK)',
        },
        'header_size': {
            'udp': '8 bytes (fixed)',
            'tcp': '20 bytes minimum, up to 60 bytes with options',
        },
        'ordering': {
            'udp': 'No ordering guarantee; packets may arrive out of order',
            'tcp': 'Strict in-order delivery via sequence numbers',
        },
        'reliability': {
            'udp': 'Best-effort delivery; no retransmission of lost packets',
            'tcp': 'Reliable delivery with acknowledgments and retransmissions',
        },
        'flow_control': {
            'udp': 'None; application must handle rate limiting',
            'tcp': 'Built-in sliding window flow control and congestion avoidance',
        },
        'latency_profile': {
            'udp': 'Minimal latency; no connection setup or retransmission delay',
            'tcp': 'Higher latency due to handshake, ACK waits, and retransmissions',
        },
        'hft_use_case': {
            'udp': 'Market data feeds (multicast), discovery protocols, heartbeats',
            'tcp': 'Order entry/execution, position updates, risk checks',
        },
    }


# =============================================================================
# MAIN
# =============================================================================

if __name__ == '__main__':
    print("=" * 65)
    print("Day 33: UDP Fundamentals - Solution Outputs")
    print("=" * 65)

    # Solution 1
    print("\n--- Solution 1: Parse UDP Header ---")
    sample_header = struct.pack('!HHHH', 12345, 80, 26, 0xABCD)
    parsed = solution_1(sample_header)
    print(f"  {sample_header.hex()} -> {parsed}")

    # Solution 2
    print("\n--- Solution 2: Calculate UDP Checksum ---")
    chk = solution_2('192.168.1.10', '192.168.1.20', 5000, 8080, b'Hello, UDP!')
    print(f"  192.168.1.10:5000 -> 192.168.1.20:8080  checksum=0x{chk:04X}")

    # Solution 3
    print("\n--- Solution 3: Build UDP Datagram ---")
    datagram = solution_3('10.0.0.1', '10.0.0.2', 4000, 5000, b'PRICE:AAPL:150.25')
    p = solution_1(datagram[:8])
    print(f"  {len(datagram)} bytes | header={datagram[:8].hex()} | payload={datagram[8:]!r}")
    print(f"  Parsed: src={p['src_port']} dst={p['dst_port']} len={p['length']} chk=0x{p['checksum']:04X}")

    # Solution 4
    print("\n--- Solution 4: UDP Overhead Ratios ---")
    print(f"  {'Payload':>8s}  {'Total':>6s}  {'Overhead':>9s}")
    for entry in solution_4():
        print(f"  {entry['payload_size']:>8d}  {entry['total_size']:>6d}  {entry['overhead_pct']:>8.2f}%")

    # Solution 5
    print("\n--- Solution 5: UDP vs TCP Comparison ---")
    for feature, vals in solution_5().items():
        print(f"  {feature}: UDP={vals['udp']} | TCP={vals['tcp']}")

    print("\n" + "=" * 65)
    print("All solutions executed successfully.")
    print("=" * 65)
