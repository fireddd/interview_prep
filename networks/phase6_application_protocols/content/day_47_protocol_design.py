#!/usr/bin/env python3
"""
===============================================================================
DAY 47 - PROTOCOL DESIGN: FRAMING, VERSIONING, AND WIRE-LEVEL OPTIMIZATION
===============================================================================

OVERVIEW
--------
Every networked system speaks a protocol -- a shared agreement on how bytes
on the wire map to meaningful messages. Exchange protocols (FIX, ITCH, OUCH)
are given to you. Internal protocols between your own components are yours
to design. This is where HFT firms gain or lose microseconds.

This module covers the decisions you face when designing a binary protocol
from scratch: framing, versioning, endianness, alignment, heartbeats,
error handling, and message patterns.


=============================================================================
SECTION 1: FRAMING STRATEGIES
=============================================================================

The fundamental problem: TCP is a byte stream, not a message stream.
The receiver must know where one message ends and the next begins.

Three strategies:

1. LENGTH-PREFIX (dominant in HFT)
   +---------+--------------------+
   | Length   | Payload            |
   | (4 bytes)|                    |
   +---------+--------------------+

   - Sender writes length first, then payload.
   - Receiver reads length, then reads exactly that many bytes.
   - No scanning, no escaping, works with binary data.
   - HFT preference: 2-byte length for internal (max 64KB message),
     4-byte for general use.

2. DELIMITER-BASED (FIX protocol uses SOH = 0x01)
   +-----+-----+-----+-----+-----+-----+
   | H   | e   | l   | l   | o   | \n  |
   +-----+-----+-----+-----+-----+-----+

   - Messages end when a delimiter byte/sequence appears.
   - Simple for text protocols (HTTP headers, FIX tag=value).
   - Problem: delimiter can appear in payload -> need escaping.
   - Problem: must scan every byte looking for delimiter.
   - Problem: cannot pre-allocate buffer (unknown length).

3. FIXED-SIZE MESSAGES
   +--------------------+
   | Exactly N bytes    |
   +--------------------+

   - Every message is the same size, padded if needed.
   - Zero framing overhead. Receiver always reads N bytes.
   - Used in exchange feeds (ITCH messages are fixed per type).
   - Downside: wasted bandwidth on padding, inflexible.


Length-Prefix Formats
---------------------
   2-byte big-endian:  max 65,535 bytes   (sufficient for most HFT)
   4-byte big-endian:  max ~4 GB          (general purpose)
   Varint (protobuf):  variable 1-10 bytes (saves space, adds branch)

   HFT verdict: Fixed 2 or 4 byte. Varint adds a conditional loop per
   message -- measurable at nanosecond scale.


=============================================================================
SECTION 2: ENDIANNESS
=============================================================================

   Big-Endian (Network Byte Order):
   Value 0x01020304 stored as: 01 02 03 04
   - Used by TCP/IP headers, most exchange protocols.
   - Functions: htons(), htonl(), ntohs(), ntohl()

   Little-Endian (x86 Native):
   Value 0x01020304 stored as: 04 03 02 01
   - Native on x86/x64 (every HFT server).
   - No conversion needed if both sides are x86.

   HFT internal protocol decision:
   - If both endpoints are always x86 -> use little-endian (zero conversion).
   - If crossing architectures or talking to exchange -> use big-endian.
   - Document the choice in the protocol spec.

   struct module format characters:
     '!'  = network (big-endian)
     '>'  = big-endian (same as !)
     '<'  = little-endian
     '='  = native
     '@'  = native with native alignment


=============================================================================
SECTION 3: BYTE ALIGNMENT AND PADDING
=============================================================================

   Why alignment matters:
   - CPU reads memory in 4-byte or 8-byte aligned chunks.
   - Misaligned access causes extra memory reads (or faults on some CPUs).
   - Cache lines are 64 bytes. Straddling a cache line boundary = 2x reads.

   Protocol header design for alignment:

   POORLY ALIGNED:                    WELL ALIGNED:
   +--------+--------+--------+      +--------+--------+--------+--------+
   | type   | seqno            |      | type   | pad    | seqno            |
   | 1 byte | 4 bytes          |      | 1 byte | 1 byte | 4 bytes          |
   +--------+--------+--------+      +--------+--------+--------+--------+
   seqno starts at offset 1           seqno starts at offset 2 (but still
   (misaligned for 4-byte read)       not ideal -- offset 4 is best)

   OPTIMAL:
   +--------+--------+--------+--------+--------+--------+--------+--------+
   | type   | flags  | pad    | pad    | seqno (4 bytes)                    |
   | 1 byte | 1 byte | 1 byte | 1 byte | 4 bytes                          |
   +--------+--------+--------+--------+--------+--------+--------+--------+
   seqno at offset 4: naturally aligned for 4-byte access.

   Rule: Place N-byte fields at offsets divisible by N.


=============================================================================
SECTION 4: MESSAGE VERSIONING AND COMPATIBILITY
=============================================================================

   Protocol evolution is inevitable. You will add fields.

   Strategy: Version field in header + compatibility rules.

   +--------+--------+--------+--------+--------+----...----+
   | Magic  | Version| MsgType| Length           | Body     |
   | 2 bytes| 1 byte | 1 byte | 4 bytes          |          |
   +--------+--------+--------+--------+--------+----...----+

   Backward Compatibility (new reader, old message):
   - New reader sees old version, handles missing fields with defaults.
   - Reader checks: if version >= 2, read field X; else use default.

   Forward Compatibility (old reader, new message):
   - Old reader uses Length to skip unknown bytes at the end.
   - Old reader ignores fields it does not know about.
   - This is why Length is critical -- it lets old code skip ahead.

   Schema evolution rules:
   1. NEVER remove a required field.
   2. NEVER change a field's offset (append only).
   3. New fields go at the end of the message body.
   4. Include a length so old readers can skip unknown trailing bytes.
   5. Version bump only when semantics change, not just additions.


=============================================================================
SECTION 5: HEARTBEATS, KEEPALIVES, AND ERROR HANDLING
=============================================================================

   Heartbeats:
   - Periodic messages saying "I am alive."
   - If no heartbeat within timeout -> assume connection dead.
   - Typical interval: 1 second for monitoring, 100ms for HFT.
   - Implementation: dedicated message type (e.g., MsgType = 0x00).

   Error Handling:
   - Error codes in response messages (not exceptions over the wire).
   - Common codes: OK=0, INVALID_MSG=1, UNKNOWN_TYPE=2, RATE_LIMIT=3.
   - Retry semantics must be defined: is it safe to retry?

   Idempotency (critical for order entry):
   - If a NewOrderSingle is sent but ACK is lost, client retries.
   - Without idempotency: duplicate order entered. Catastrophic in HFT.
   - Solution: client assigns unique ClOrdID. Server deduplicates.
   - Server maintains a set of recently seen ClOrdIDs.
   - Response includes ClOrdID so client can correlate.


=============================================================================
SECTION 6: MESSAGE PATTERNS
=============================================================================

   1. Request-Response:
      Client sends request, waits for response.
      Simple, but latency = round-trip. Used for order entry.

      Client              Server
        |--- NewOrder ------>|
        |<-- OrderAck -------|

   2. Streaming (Server Push):
      Server sends continuous updates. No per-message request.
      Used for market data feeds. Lower latency, higher throughput.

      Client              Server
        |--- Subscribe ----->|
        |<-- Update 1 ------|
        |<-- Update 2 ------|
        |<-- Update 3 ------|

   3. Pub-Sub:
      Publisher sends to topic. Subscribers receive all messages on topic.
      Decouples producers from consumers. Used for internal distribution.

      Publisher --> [Topic: AAPL] --> Subscriber A
                                 --> Subscriber B

   HFT typically uses:
   - Request-Response for order management (need confirmation).
   - Streaming for market data (need speed, not handshakes).
   - Pub-Sub for internal signal distribution.


=============================================================================
SECTION 7: PROTOCOL NEGOTIATION
=============================================================================

   At connection start, both sides agree on protocol version.

   Handshake flow:
     Client: "I support versions 1, 2, 3"
     Server: "Let's use version 2"
     Client: "OK, switching to version 2"

   Simple approach for internal systems:
     Client sends a handshake message with its version.
     Server responds with the version it will use (min of both).
     All subsequent messages use the negotiated version.


=============================================================================
INTERVIEW QUESTIONS AND ANSWERS
=============================================================================

Q1: Why do HFT firms prefer length-prefix framing over delimiters?
A1: Length-prefix allows the receiver to pre-allocate the exact buffer size,
    avoids scanning every byte for a delimiter, works with binary payloads
    without escaping, and enables zero-copy techniques. The receiver knows
    exactly how many bytes to read, which eliminates branch mispredictions
    in the parsing hot path.

Q2: You are designing an internal protocol between your strategy engine
    and order gateway. Both run on x86 Linux boxes. What endianness do
    you choose and why?
A2: Little-endian. Both endpoints are x86, which is natively little-endian.
    Using network byte order (big-endian) would require htonl/ntohl on
    every field, adding unnecessary CPU cycles. Since we control both
    endpoints, we can document little-endian as the wire format.

Q3: How do you handle protocol versioning without downtime?
A3: Include a version field in the header. New fields are appended to the
    end of the message. The length field allows old readers to skip
    unknown trailing bytes. Deploy the new reader first (it handles both
    old and new formats), then deploy the new writer. This is the
    "expand-then-contract" pattern.

Q4: Why is idempotency critical for order entry protocols?
A4: Network failures can cause lost ACKs. The client cannot distinguish
    "order accepted but ACK lost" from "order never received." Without
    idempotency, retrying sends a duplicate order. With idempotency
    (unique ClOrdID), the server detects the duplicate and returns the
    original response without re-executing.

Q5: What is the cost of misaligned memory access in a protocol parser?
A5: On x86, misaligned access works but may cross cache line boundaries,
    causing two cache reads instead of one. On some architectures (older
    ARM), it causes a hardware fault. In HFT, even the x86 penalty
    matters: an extra cache read is 4-10 nanoseconds, which compounds
    across millions of messages per second.

Q6: When would you use fixed-size messages vs. variable-length?
A6: Fixed-size when all messages of a type have the same fields (e.g.,
    exchange feed messages like ITCH). Variable-length when message
    content varies (e.g., order with optional fields, or text payloads).
    Fixed-size eliminates framing overhead entirely but wastes bandwidth
    on padding.

Q7: How do heartbeats interact with TCP keepalive?
A7: TCP keepalive operates at the OS level with coarse granularity
    (default 2 hours). Application-level heartbeats are much more
    frequent (100ms-1s) and can carry application state (sequence
    numbers, timestamps). HFT systems always implement application-level
    heartbeats and do not rely on TCP keepalive.

===============================================================================
"""

import struct
import binascii
import time
import hashlib


# ---------------------------------------------------------------------------
# DEMO 1: Length-Prefix Framing
# ---------------------------------------------------------------------------

def demo_1_length_prefix_framing():
    """
    Implement length-prefix framing with a 4-byte big-endian length header.
    Simulates encoding multiple messages into a byte stream and decoding them.
    """
    print("=" * 70)
    print("DEMO 1: Length-Prefix Framing (4-byte big-endian header)")
    print("=" * 70)

    def encode_message(payload: bytes) -> bytes:
        """Prepend 4-byte big-endian length header to payload."""
        length = len(payload)
        header = struct.pack("!I", length)  # '!' = network byte order, 'I' = uint32
        return header + payload

    def decode_stream(stream: bytes) -> list:
        """Decode a stream of length-prefixed messages."""
        messages = []
        offset = 0
        while offset < len(stream):
            if offset + 4 > len(stream):
                print(f"  [WARN] Incomplete header at offset {offset}, "
                      f"{len(stream) - offset} bytes remaining")
                break
            length = struct.unpack("!I", stream[offset:offset + 4])[0]
            offset += 4
            if offset + length > len(stream):
                print(f"  [WARN] Incomplete payload at offset {offset}, "
                      f"expected {length} bytes, have {len(stream) - offset}")
                break
            payload = stream[offset:offset + length]
            messages.append(payload)
            offset += length
        return messages

    # Encode several messages
    test_messages = [
        b"NewOrder:AAPL:100:150.25",
        b"Cancel:ORD-001",
        b"Heartbeat",
        b"\x00\x01\x02\x03",  # binary payload -- no escaping needed
    ]

    print("\n--- Encoding Messages ---")
    stream = b""
    for msg in test_messages:
        encoded = encode_message(msg)
        stream += encoded
        print(f"  Payload: {msg!r}")
        print(f"  Header bytes: {encoded[:4].hex()} (length={len(msg)})")
        print(f"  Wire: {encoded.hex()}")
        print()

    print(f"  Total stream: {len(stream)} bytes for {len(test_messages)} messages")

    print("\n--- Decoding Stream ---")
    decoded = decode_stream(stream)
    for i, msg in enumerate(decoded):
        print(f"  Message {i}: {msg!r}")

    # Verify round-trip
    assert decoded == test_messages, "Round-trip failed!"
    print("\n  [OK] Round-trip verification passed.")

    # Show HFT optimization: 2-byte header for small messages
    print("\n--- HFT Optimization: 2-byte length header ---")
    short_msg = b"ACK"
    header_4 = struct.pack("!I", len(short_msg))
    header_2 = struct.pack("!H", len(short_msg))
    print(f"  4-byte header: {header_4.hex()} ({len(header_4)} bytes overhead)")
    print(f"  2-byte header: {header_2.hex()} ({len(header_2)} bytes overhead)")
    print(f"  Savings per message: {len(header_4) - len(header_2)} bytes")
    print(f"  At 10M messages/sec: {(len(header_4) - len(header_2)) * 10_000_000 / 1_000_000:.1f} MB/sec saved")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Delimiter-Based Framing vs. Length-Prefix
# ---------------------------------------------------------------------------

def demo_2_delimiter_vs_length_prefix():
    """
    Compare delimiter-based framing (with escaping) to length-prefix.
    Show the edge cases that make delimiters problematic for binary protocols.
    """
    print("=" * 70)
    print("DEMO 2: Delimiter-Based Framing vs. Length-Prefix")
    print("=" * 70)

    DELIMITER = b"\n"
    ESCAPE = b"\\"

    def delimiter_encode(payload: bytes) -> bytes:
        """Encode payload with escaping: \\ -> \\\\, \\n -> \\n literal escape."""
        result = bytearray()
        for byte in payload:
            if byte == ord(ESCAPE):
                result.extend(b"\\\\")
            elif byte == ord(DELIMITER):
                result.extend(b"\\n")
            else:
                result.append(byte)
        result.extend(DELIMITER)
        return bytes(result)

    def delimiter_decode_stream(stream: bytes) -> list:
        """Decode a stream of delimiter-separated, escaped messages."""
        messages = []
        current = bytearray()
        i = 0
        while i < len(stream):
            if stream[i:i + 1] == ESCAPE and i + 1 < len(stream):
                next_byte = stream[i + 1:i + 2]
                if next_byte == ESCAPE:
                    current.append(ord(ESCAPE))
                elif next_byte == b"n":
                    current.append(ord(b"\n"))
                else:
                    current.append(stream[i])
                    current.append(stream[i + 1])
                i += 2
            elif stream[i:i + 1] == DELIMITER:
                messages.append(bytes(current))
                current = bytearray()
                i += 1
            else:
                current.append(stream[i])
                i += 1
        return messages

    # Test case 1: Simple text messages
    print("\n--- Case 1: Simple text (both work well) ---")
    simple_msgs = [b"BUY AAPL 100", b"SELL MSFT 50", b"CANCEL ORD001"]
    delim_stream = b"".join(delimiter_encode(m) for m in simple_msgs)
    lp_stream = b"".join(struct.pack("!I", len(m)) + m for m in simple_msgs)
    print(f"  Delimiter stream: {len(delim_stream)} bytes")
    print(f"  Length-prefix stream: {len(lp_stream)} bytes")

    decoded_delim = delimiter_decode_stream(delim_stream)
    assert decoded_delim == simple_msgs, "Delimiter decode failed"
    print("  Both decode correctly for simple text.")

    # Test case 2: Payload contains the delimiter
    print("\n--- Case 2: Payload contains delimiter character ---")
    tricky_msg = b"price=150.25\nqty=100"
    print(f"  Original: {tricky_msg!r} ({len(tricky_msg)} bytes)")
    delim_encoded = delimiter_encode(tricky_msg)
    print(f"  Delimiter-encoded: {delim_encoded!r} ({len(delim_encoded)} bytes)")
    lp_encoded = struct.pack("!I", len(tricky_msg)) + tricky_msg
    print(f"  Length-prefix-encoded: {len(lp_encoded)} bytes (no escaping needed)")
    print(f"  Overhead: delimiter={len(delim_encoded) - len(tricky_msg) - 1} escape bytes, "
          f"length-prefix=4 bytes always")

    decoded = delimiter_decode_stream(delim_encoded)
    assert decoded == [tricky_msg], "Delimiter failed on embedded newline"
    print("  Delimiter decode correct (but required escaping).")

    # Test case 3: Binary data -- worst case for delimiters
    print("\n--- Case 3: Binary data (delimiter worst case) ---")
    binary_msg = bytes(range(256))  # Every possible byte value
    delim_encoded = delimiter_encode(binary_msg)
    lp_encoded = struct.pack("!I", len(binary_msg)) + binary_msg
    escape_overhead = len(delim_encoded) - len(binary_msg) - 1
    print(f"  Original: {len(binary_msg)} bytes (all 256 byte values)")
    print(f"  Delimiter-encoded: {len(delim_encoded)} bytes "
          f"(+{escape_overhead} bytes escaping)")
    print(f"  Length-prefix-encoded: {len(lp_encoded)} bytes (+4 bytes always)")
    print(f"  Delimiter overhead: {escape_overhead / len(binary_msg) * 100:.1f}%")
    print(f"  Length-prefix overhead: {4 / len(binary_msg) * 100:.1f}%")

    decoded = delimiter_decode_stream(delim_encoded)
    assert decoded == [binary_msg], "Delimiter failed on binary data"
    print("  Both decode correctly, but delimiter cost is much higher.")

    # Performance comparison (scanning cost)
    print("\n--- Parsing Cost Comparison ---")
    print("  Delimiter: must scan every byte looking for delimiter/escape")
    print("  Length-prefix: read 4 bytes, then jump directly to next message")
    print("  For N bytes of payload:")
    print("    Delimiter: O(N) scan with branch per byte")
    print("    Length-prefix: O(1) header read, then O(1) memcpy")
    print("  HFT verdict: length-prefix wins on latency and predictability.")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Protocol Versioning Simulation
# ---------------------------------------------------------------------------

def demo_3_protocol_versioning():
    """
    Simulate protocol evolution: v1 has 3 fields, v2 adds 2 more fields.
    Show backward and forward compatible reading.
    """
    print("=" * 70)
    print("DEMO 3: Protocol Versioning (Backward/Forward Compatible)")
    print("=" * 70)

    # V1 message: symbol (8 bytes padded) + price (8 bytes double) + qty (4 bytes uint32)
    # Total body: 20 bytes
    V1_FORMAT = "!8sdI"
    V1_SIZE = struct.calcsize(V1_FORMAT)

    # V2 message: V1 fields + side (1 byte) + padding (3 bytes) + timestamp (8 bytes int64)
    # Total body: 32 bytes
    V2_FORMAT = "!8sdIB3xq"
    V2_SIZE = struct.calcsize(V2_FORMAT)

    # Header: version (1 byte) + msg_type (1 byte) + body_length (2 bytes)
    HEADER_FORMAT = "!BBH"
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

    def encode_v1_order(symbol: str, price: float, qty: int) -> bytes:
        """Encode a V1 order message."""
        symbol_bytes = symbol.encode("ascii").ljust(8, b"\x00")
        body = struct.pack(V1_FORMAT, symbol_bytes, price, qty)
        header = struct.pack(HEADER_FORMAT, 1, 0x01, len(body))  # version=1, type=NewOrder
        return header + body

    def encode_v2_order(symbol: str, price: float, qty: int,
                        side: int, timestamp: int) -> bytes:
        """Encode a V2 order message with additional fields."""
        symbol_bytes = symbol.encode("ascii").ljust(8, b"\x00")
        body = struct.pack(V2_FORMAT, symbol_bytes, price, qty, side, timestamp)
        header = struct.pack(HEADER_FORMAT, 2, 0x01, len(body))  # version=2
        return header + body

    def read_order(data: bytes) -> dict:
        """
        Read an order message, handling any version.
        Demonstrates backward AND forward compatibility.
        """
        version, msg_type, body_length = struct.unpack(
            HEADER_FORMAT, data[:HEADER_SIZE]
        )
        body = data[HEADER_SIZE:HEADER_SIZE + body_length]

        # Always read V1 fields (present in all versions)
        symbol_raw, price, qty = struct.unpack(V1_FORMAT, body[:V1_SIZE])
        symbol = symbol_raw.rstrip(b"\x00").decode("ascii")

        result = {
            "version": version,
            "msg_type": msg_type,
            "symbol": symbol,
            "price": price,
            "qty": qty,
            "side": "UNKNOWN",       # default for V1
            "timestamp": 0,          # default for V1
        }

        # If version >= 2, read additional fields
        if version >= 2 and len(body) >= V2_SIZE:
            _, _, _, side, timestamp = struct.unpack(V2_FORMAT, body[:V2_SIZE])
            result["side"] = "BUY" if side == 1 else "SELL"
            result["timestamp"] = timestamp

        # Forward compat: if body_length > what we know, we skip the rest
        extra_bytes = body_length - max(V1_SIZE, V2_SIZE) if version >= 2 else body_length - V1_SIZE
        if extra_bytes > 0:
            result["_unknown_trailing_bytes"] = extra_bytes

        return result

    # Create messages of both versions
    print("\n--- Encoding Messages ---")
    v1_msg = encode_v1_order("AAPL", 150.25, 100)
    v2_msg = encode_v2_order("MSFT", 310.50, 200, 1, 1700000000000)

    print(f"  V1 message: {len(v1_msg)} bytes total "
          f"(header={HEADER_SIZE}, body={V1_SIZE})")
    print(f"    Wire: {v1_msg.hex()}")
    print(f"  V2 message: {len(v2_msg)} bytes total "
          f"(header={HEADER_SIZE}, body={V2_SIZE})")
    print(f"    Wire: {v2_msg.hex()}")

    # Backward compatibility: new reader (knows V2) reads V1 message
    print("\n--- Backward Compatibility: V2 reader reads V1 message ---")
    result = read_order(v1_msg)
    print(f"  Decoded: {result}")
    print(f"  Side defaults to '{result['side']}' (field not in V1)")
    print(f"  Timestamp defaults to {result['timestamp']} (field not in V1)")

    # Normal V2 read
    print("\n--- Normal: V2 reader reads V2 message ---")
    result = read_order(v2_msg)
    print(f"  Decoded: {result}")

    # Forward compatibility simulation: V1 reader encountering V2 message
    print("\n--- Forward Compatibility: V1-aware reader reads V2 message ---")
    print("  V1 reader uses body_length to skip unknown trailing bytes.")
    # A V1-only reader would just read the first V1_SIZE bytes of the body
    version, msg_type, body_length = struct.unpack(
        HEADER_FORMAT, v2_msg[:HEADER_SIZE]
    )
    body = v2_msg[HEADER_SIZE:HEADER_SIZE + body_length]
    symbol_raw, price, qty = struct.unpack(V1_FORMAT, body[:V1_SIZE])
    symbol = symbol_raw.rstrip(b"\x00").decode("ascii")
    skipped = body_length - V1_SIZE
    print(f"  Read V1 fields: symbol={symbol}, price={price}, qty={qty}")
    print(f"  Skipped {skipped} unknown bytes at end of body")
    print(f"  V1 reader continues working without errors!")

    print("\n--- Schema Evolution Rules ---")
    print("  1. Never remove fields, only append new ones")
    print("  2. Never change field offsets")
    print("  3. Always include body_length so old readers can skip")
    print("  4. Deploy new readers before new writers")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Endianness Conversion
# ---------------------------------------------------------------------------

def demo_4_endianness():
    """
    Demonstrate big-endian vs little-endian encoding with struct.
    Show the actual byte differences and conversion costs.
    """
    print("=" * 70)
    print("DEMO 4: Endianness -- Big-Endian vs. Little-Endian")
    print("=" * 70)

    test_values = [
        ("uint16", "H", 0x0102),
        ("uint32", "I", 0x01020304),
        ("uint64", "Q", 0x0102030405060708),
        ("int32 (negative)", "i", -1),
        ("double", "d", 150.25),
    ]

    print("\n--- Byte Layout Comparison ---")
    print(f"  {'Type':<20} {'Value':<25} {'Big-Endian':<25} {'Little-Endian':<25}")
    print("  " + "-" * 93)

    for type_name, fmt, value in test_values:
        be_bytes = struct.pack("!" + fmt, value)
        le_bytes = struct.pack("<" + fmt, value)
        be_hex = " ".join(f"{b:02x}" for b in be_bytes)
        le_hex = " ".join(f"{b:02x}" for b in le_bytes)

        if isinstance(value, float):
            val_str = str(value)
        elif isinstance(value, int) and value < 0:
            val_str = str(value)
        else:
            val_str = f"0x{value:X}"

        print(f"  {type_name:<20} {val_str:<25} {be_hex:<25} {le_hex:<25}")

    # Show that byte order is reversed
    print("\n--- Key Insight ---")
    val = 0x01020304
    be = struct.pack("!I", val)
    le = struct.pack("<I", val)
    print(f"  Value: 0x{val:08X}")
    print(f"  Big-endian bytes:    [{', '.join(f'0x{b:02x}' for b in be)}]")
    print(f"  Little-endian bytes: [{', '.join(f'0x{b:02x}' for b in le)}]")
    print(f"  Reversed: {be == le[::-1]}")

    # Demonstrate conversion functions (htonl / ntohl equivalents)
    print("\n--- Network Byte Order Conversion ---")
    import socket
    original = 0x12345678
    network = socket.htonl(original)
    back = socket.ntohl(network)
    print(f"  Original (host):  0x{original:08X}")
    print(f"  htonl (network):  0x{network:08X}")
    print(f"  ntohl (back):     0x{back:08X}")
    print(f"  On x86, htonl swaps bytes (x86 is little-endian).")

    # HFT decision matrix
    print("\n--- HFT Endianness Decision Matrix ---")
    print("  +-----------------------------+---------------------+")
    print("  | Scenario                    | Recommended         |")
    print("  +-----------------------------+---------------------+")
    print("  | Internal, both x86          | Little-endian       |")
    print("  | Internal, mixed arch        | Big-endian          |")
    print("  | Exchange protocol           | Per spec (usually BE)|")
    print("  | Network headers             | Big-endian (always) |")
    print("  | Shared memory (same host)   | Native (no convert) |")
    print("  +-----------------------------+---------------------+")

    # Benchmark: encoding the same struct in both byte orders
    print("\n--- Encoding Cost (10,000 iterations) ---")
    iterations = 10000
    data = (b"AAPL\x00\x00\x00\x00", 150.25, 100, 1, 1700000000000)
    fmt = "8sdIBq"

    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        struct.pack("!" + fmt, *data)
    be_time = time.perf_counter_ns() - t0

    t0 = time.perf_counter_ns()
    for _ in range(iterations):
        struct.pack("<" + fmt, *data)
    le_time = time.perf_counter_ns() - t0

    print(f"  Big-endian:    {be_time / iterations:.0f} ns/encode")
    print(f"  Little-endian: {le_time / iterations:.0f} ns/encode")
    print(f"  Difference: {abs(be_time - le_time) / iterations:.0f} ns/encode")
    print(f"  (On x86, little-endian may be slightly faster -- no byte swap.)")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: Complete Mini-Protocol Design
# ---------------------------------------------------------------------------

def demo_5_complete_mini_protocol():
    """
    Design a complete binary protocol with:
    - Magic bytes (2 bytes): 0x48 0x46 ("HF")
    - Version (1 byte)
    - Message type (1 byte)
    - Sequence number (4 bytes)
    - Body length (4 bytes)
    - Body (variable)
    - CRC32 checksum (4 bytes) over header + body

    Wire format:
    +-------+-------+--------+--------+--------+----...----+--------+
    | Magic | Magic | Version| MsgType| SeqNo  | BodyLen  | Body   | CRC32  |
    | 0x48  | 0x46  | 1 byte | 1 byte | 4 bytes| 4 bytes  | N bytes| 4 bytes|
    +-------+-------+--------+--------+--------+----------+--------+--------+
    Total header: 12 bytes, trailer: 4 bytes
    """
    print("=" * 70)
    print("DEMO 5: Complete Mini-Protocol (Magic + Version + CRC32)")
    print("=" * 70)

    MAGIC = b"\x48\x46"   # "HF"
    HEADER_FORMAT = "!2sBBI I"  # magic(2) + version(1) + type(1) + seqno(4) + bodylen(4)
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
    CRC_SIZE = 4

    # Message types
    MSG_HEARTBEAT = 0x00
    MSG_NEW_ORDER = 0x01
    MSG_CANCEL = 0x02
    MSG_ACK = 0x03
    MSG_REJECT = 0x04

    MSG_TYPE_NAMES = {
        MSG_HEARTBEAT: "Heartbeat",
        MSG_NEW_ORDER: "NewOrder",
        MSG_CANCEL: "Cancel",
        MSG_ACK: "Ack",
        MSG_REJECT: "Reject",
    }

    # Order body: symbol(8) + price(8) + qty(4) + side(1) + pad(3) + clordid(8)
    ORDER_BODY_FORMAT = "!8sdIB3x8s"
    ORDER_BODY_SIZE = struct.calcsize(ORDER_BODY_FORMAT)

    def compute_crc(data: bytes) -> int:
        """Compute CRC32 checksum."""
        return binascii.crc32(data) & 0xFFFFFFFF

    def encode_message(msg_type: int, seq: int, body: bytes, version: int = 1) -> bytes:
        """Encode a complete protocol message with header and CRC32 trailer."""
        header = struct.pack(HEADER_FORMAT, MAGIC, version, msg_type, seq, len(body))
        payload = header + body
        crc = compute_crc(payload)
        return payload + struct.pack("!I", crc)

    def decode_message(data: bytes) -> dict:
        """Decode a protocol message, verifying magic and CRC32."""
        if len(data) < HEADER_SIZE + CRC_SIZE:
            return {"error": "Message too short"}

        # Parse header
        magic, version, msg_type, seq, body_len = struct.unpack(
            HEADER_FORMAT, data[:HEADER_SIZE]
        )

        # Verify magic
        if magic != MAGIC:
            return {"error": f"Bad magic: {magic.hex()}, expected {MAGIC.hex()}"}

        # Extract body
        body = data[HEADER_SIZE:HEADER_SIZE + body_len]
        if len(body) < body_len:
            return {"error": f"Truncated body: expected {body_len}, got {len(body)}"}

        # Verify CRC
        crc_offset = HEADER_SIZE + body_len
        received_crc = struct.unpack("!I", data[crc_offset:crc_offset + CRC_SIZE])[0]
        computed_crc = compute_crc(data[:crc_offset])
        if received_crc != computed_crc:
            return {
                "error": f"CRC mismatch: received 0x{received_crc:08X}, "
                         f"computed 0x{computed_crc:08X}"
            }

        return {
            "magic": magic.hex(),
            "version": version,
            "msg_type": MSG_TYPE_NAMES.get(msg_type, f"Unknown(0x{msg_type:02X})"),
            "msg_type_raw": msg_type,
            "seq": seq,
            "body_len": body_len,
            "body": body,
            "crc": f"0x{received_crc:08X}",
            "total_wire_bytes": len(data),
        }

    def encode_order(seq: int, symbol: str, price: float, qty: int,
                     side: int, clordid: str) -> bytes:
        """Encode a NewOrder message."""
        symbol_bytes = symbol.encode("ascii").ljust(8, b"\x00")
        clordid_bytes = clordid.encode("ascii").ljust(8, b"\x00")
        body = struct.pack(ORDER_BODY_FORMAT, symbol_bytes, price, qty,
                           side, clordid_bytes)
        return encode_message(MSG_NEW_ORDER, seq, body)

    def decode_order_body(body: bytes) -> dict:
        """Decode the body of a NewOrder message."""
        symbol_raw, price, qty, side, clordid_raw = struct.unpack(
            ORDER_BODY_FORMAT, body[:ORDER_BODY_SIZE]
        )
        return {
            "symbol": symbol_raw.rstrip(b"\x00").decode("ascii"),
            "price": price,
            "qty": qty,
            "side": "BUY" if side == 1 else "SELL",
            "clordid": clordid_raw.rstrip(b"\x00").decode("ascii"),
        }

    # --- Protocol header layout ---
    print(f"\n--- Protocol Header Layout ---")
    print(f"  Header size: {HEADER_SIZE} bytes")
    print(f"  CRC trailer: {CRC_SIZE} bytes")
    print(f"  Order body:  {ORDER_BODY_SIZE} bytes")
    print(f"  Total NewOrder on wire: {HEADER_SIZE + ORDER_BODY_SIZE + CRC_SIZE} bytes")
    print()
    print("  +-------+-------+--------+--------+----------+----------+")
    print("  | Magic | Magic | Version| MsgType| SeqNo    | BodyLen  |")
    print("  | 1     | 1     | 1      | 1      | 4        | 4        |")
    print("  +-------+-------+--------+--------+----------+----------+")
    print("  | Body (variable length)              | CRC32            |")
    print("  | N bytes                              | 4 bytes          |")
    print("  +--------------------------------------+------------------+")

    # --- Encode and decode a heartbeat ---
    print("\n--- Message 1: Heartbeat (empty body) ---")
    hb_msg = encode_message(MSG_HEARTBEAT, seq=0, body=b"")
    print(f"  Wire ({len(hb_msg)} bytes): {hb_msg.hex()}")
    hb_decoded = decode_message(hb_msg)
    print(f"  Decoded: type={hb_decoded['msg_type']}, seq={hb_decoded['seq']}, "
          f"body_len={hb_decoded['body_len']}, crc={hb_decoded['crc']}")

    # --- Encode and decode a NewOrder ---
    print("\n--- Message 2: NewOrder ---")
    order_msg = encode_order(seq=1, symbol="AAPL", price=150.25, qty=100,
                             side=1, clordid="CL00001")
    print(f"  Wire ({len(order_msg)} bytes): {order_msg.hex()}")
    order_decoded = decode_message(order_msg)
    print(f"  Header: type={order_decoded['msg_type']}, seq={order_decoded['seq']}, "
          f"body_len={order_decoded['body_len']}, crc={order_decoded['crc']}")
    order_body = decode_order_body(order_decoded["body"])
    print(f"  Body:   {order_body}")

    # --- CRC corruption detection ---
    print("\n--- CRC Corruption Detection ---")
    corrupted = bytearray(order_msg)
    corrupted[HEADER_SIZE + 2] ^= 0xFF  # flip a byte in the body
    corrupted = bytes(corrupted)
    result = decode_message(corrupted)
    print(f"  Corrupted 1 byte in body.")
    print(f"  Decode result: {result.get('error', 'No error (BUG!)')}")

    # --- Bad magic detection ---
    print("\n--- Bad Magic Detection ---")
    bad_magic = b"\xFF\xFF" + order_msg[2:]
    result = decode_message(bad_magic)
    print(f"  Replaced magic with 0xFFFF.")
    print(f"  Decode result: {result.get('error', 'No error (BUG!)')}")

    # --- Idempotency demonstration ---
    print("\n--- Idempotency via ClOrdID ---")
    seen_clordids = set()
    for attempt in range(3):
        msg = encode_order(seq=attempt + 1, symbol="AAPL", price=150.25, qty=100,
                           side=1, clordid="CL00001")
        decoded = decode_message(msg)
        body = decode_order_body(decoded["body"])
        clordid = body["clordid"]
        if clordid in seen_clordids:
            print(f"  Attempt {attempt + 1}: DUPLICATE detected (ClOrdID={clordid}) "
                  "-> reject/return cached ACK")
        else:
            seen_clordids.add(clordid)
            print(f"  Attempt {attempt + 1}: NEW order accepted (ClOrdID={clordid})")

    # --- Protocol statistics ---
    print("\n--- Protocol Efficiency ---")
    overhead = HEADER_SIZE + CRC_SIZE
    body_size = ORDER_BODY_SIZE
    total = overhead + body_size
    print(f"  Header + CRC overhead: {overhead} bytes")
    print(f"  Order body: {body_size} bytes")
    print(f"  Total wire size: {total} bytes")
    print(f"  Overhead ratio: {overhead / total * 100:.1f}%")
    print(f"  At 1M orders/sec: {total * 1_000_000 / 1_000_000:.1f} MB/sec bandwidth")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  DAY 47: PROTOCOL DESIGN -- FRAMING, VERSIONING, WIRE FORMAT    *")
    print("*" * 70)
    print()

    demo_1_length_prefix_framing()
    demo_2_delimiter_vs_length_prefix()
    demo_3_protocol_versioning()
    demo_4_endianness()
    demo_5_complete_mini_protocol()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
1. LENGTH-PREFIX FRAMING is the default choice for HFT protocols. It
   enables pre-allocated buffers, zero scanning, and works with binary
   data. Use 2-byte headers for internal protocols (max 64KB), 4-byte
   for general use. Avoid varint -- the conditional loop adds latency.

2. ENDIANNESS must be an explicit design decision. For internal x86-only
   systems, little-endian avoids byte-swap overhead. For exchange-facing
   protocols, follow the spec (usually big-endian / network byte order).
   Document the choice. Never assume.

3. VERSIONING with append-only fields and a body-length field enables
   both backward and forward compatibility. Deploy new readers before
   new writers (expand-then-contract). Never remove or reorder fields.

4. BYTE ALIGNMENT matters for parser performance. Place N-byte fields
   at N-byte-aligned offsets. A misaligned 8-byte read can cross a
   cache line boundary, doubling memory access time -- measurable at
   millions of messages per second.

5. CRC32 CHECKSUMS catch corruption from network errors, memory bit
   flips, or buggy serialization. The 4-byte overhead per message is
   trivial compared to the cost of acting on corrupt data (wrong price,
   wrong quantity). Always verify before processing.

6. IDEMPOTENCY via client-assigned IDs (ClOrdID) is non-negotiable for
   order entry. Network failures will cause retries. Without duplicate
   detection, you will enter duplicate orders. The server must maintain
   a deduplication set and return cached responses for known IDs.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Protocol Buffers — Encoding: varints, wire types, field tags, and why
#   the wire format is little-endian — a concrete framing/versioning study —
#   https://protobuf.dev/programming-guides/encoding/
# - FIX Simple Binary Encoding (SBE): length-prefixed framing plus a
#   schema-versioning/extension model built for forward compatibility —
#   https://www.fixtrading.org/standards/sbe/
# - FlatBuffers — Writing a Schema: how to design tables/unions for
#   forward/backward-compatible schema evolution in a zero-copy format —
#   https://flatbuffers.dev/flatbuffers_guide_writing_schema.html
# =============================================================================
