"""
Day 46 Exercise: SBE (Simple Binary Encoding) and FlatBuffers

Simple Binary Encoding (SBE) is a binary serialization format designed for
ultra-low-latency financial messaging. Unlike JSON or Protobuf, SBE uses a
fixed-size layout with zero-copy access -- fields sit at deterministic byte
offsets so the decoder never allocates or copies memory to read a value.

FlatBuffers (by Google) shares the zero-copy philosophy but adds support for
variable-length data and schema evolution via vtables.

Key concepts covered:
  - SBE message header layout (block_length, template_id, schema_id, version)
  - Fixed-size field encoding with struct.pack / struct.unpack
  - Natural alignment and padding for cache-friendly access
  - Schema versioning and forward/backward compatibility
  - Performance comparison: binary encoding vs text-based JSON

Instructions:
  1. Work through the quiz questions first (answers are below).
  2. Implement each exercise function following the TODO in its docstring.
  3. Compare your solutions with the reference implementations at the bottom.
  4. Run the file to see all solutions execute.

Stdlib only -- no third-party packages required.
"""

import struct
import json
import time

# ---------------------------------------------------------------------------
# QUIZ
# ---------------------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ_QUESTIONS = """
Q1: What is the standard size of an SBE message header?
    A) 4 bytes
    B) 8 bytes
    C) 16 bytes
    D) Variable -- depends on schema

Q2: What does "zero-copy deserialization" mean in the context of SBE?
    A) The message is compressed so no bytes are copied over the network
    B) Fields are read directly from the receive buffer at known offsets
       without allocating new objects or copying bytes
    C) The encoder writes directly to the NIC's ring buffer
    D) The decoder uses memory-mapped files instead of heap allocation

Q3: How does SBE handle schema evolution when a new field is added?
    A) Old decoders ignore trailing bytes beyond their known block_length;
       new decoders use a default value when the block is shorter than expected
    B) A version negotiation handshake is required before any message is sent
    C) SBE does not support schema evolution at all
    D) Fields are stored as key-value pairs so unknown keys are skipped

Q4: For a simple 32-byte market data message, which encoding approach
    typically achieves the lowest encode/decode latency?
    A) JSON with string keys
    B) Protocol Buffers with varint encoding
    C) SBE with fixed-size struct packing
    D) MessagePack with binary format

Q5: In SBE, which of the following is NOT a valid field encoding type?
    A) uint64 (fixed 8-byte unsigned integer)
    B) char[8] (fixed-length character array)
    C) string (variable-length UTF-8 with length prefix)
    D) uint8 (fixed 1-byte unsigned integer)
"""

# ---------------------------------------------------------------------------
# QUIZ ANSWERS
# ---------------------------------------------------------------------------

QUIZ_ANSWERS = """
Q1: B) 8 bytes
    The standard SBE header contains four uint16 fields:
    block_length (2) + template_id (2) + schema_id (2) + version (2) = 8 bytes.

Q2: B) Fields are read directly from the receive buffer at known offsets
    Zero-copy means the decoder overlays a struct on the raw buffer and reads
    field values in-place. No intermediate objects are created, no bytes are
    memcpy'd -- the buffer IS the message.

Q3: A) Old decoders ignore trailing bytes; new decoders use defaults
    SBE achieves forward compatibility by having old decoders stop reading at
    their known block_length, ignoring any new fields appended after it.
    New decoders reading an old (shorter) message supply default values for
    the missing fields. The header's version field aids this decision.

Q4: C) SBE with fixed-size struct packing
    struct.pack/unpack compiles to a handful of MOV instructions with no
    branching, no allocation, and no parsing. JSON must tokenize, parse,
    and convert strings. Protobuf uses varints requiring per-byte branch
    logic. For fixed-schema messages SBE is the clear winner.

Q5: C) string (variable-length UTF-8 with length prefix)
    SBE's core block uses only fixed-size types. Variable-length data like
    strings must be placed in a "var data" section after the fixed block.
    Within the fixed block you would use char arrays (e.g., char[8]) instead.
"""

# ---------------------------------------------------------------------------
# EXERCISES
# ---------------------------------------------------------------------------


def exercise_1():
    """
    SBE Encoder

    Encode a market data message into a fixed-size binary buffer.

    Message schema:
        Header (8 bytes):
            block_length : uint16  -- size of the message body in bytes
            template_id  : uint16  -- message template identifier
            schema_id    : uint16  -- schema identifier
            version      : uint16  -- schema version

        Body (29 bytes):
            symbol    : 8-byte ASCII string (padded with null bytes)
            price     : uint64 (price in hundredths of a cent)
            quantity  : uint32
            side      : uint8 (1 = Buy, 2 = Sell)
            timestamp : uint64 (nanoseconds since epoch)

    Use little-endian byte order throughout.

    TODO:
        Write a function encode_market_data(symbol, price, quantity, side,
        timestamp, template_id=1, schema_id=1, version=1) that returns
        a bytes object of exactly 37 bytes (8 header + 29 body).
    """
    pass


def exercise_2():
    """
    SBE Decoder

    Decode a binary buffer produced by the encoder back into a Python dict.

    TODO:
        Write a function decode_market_data(buffer) that:
        1. Reads the 8-byte header to extract block_length, template_id,
           schema_id, and version.
        2. Reads body fields at their fixed offsets within the body.
        3. Returns a dict with keys:
           'block_length', 'template_id', 'schema_id', 'version',
           'symbol', 'price', 'quantity', 'side', 'timestamp'
        The symbol should be returned as a stripped ASCII string (no null bytes).
    """
    pass


def exercise_3():
    """
    Schema Versioning Handler

    Demonstrate SBE-style schema evolution.

    Version 1 body (21 bytes):
        symbol    : 8s
        price     : uint64 (Q)
        quantity  : uint32 (I)
        side      : uint8  (B)

    Version 2 body (29 bytes, extends v1):
        symbol    : 8s
        price     : uint64
        quantity  : uint32
        side      : uint8
        timestamp : uint64  (new field, default = 0)

    TODO:
        1. Write encode_v1(symbol, price, quantity, side) that encodes a v1
           message (header version=1, block_length=21).
        2. Write encode_v2(symbol, price, quantity, side, timestamp) that
           encodes a v2 message (header version=2, block_length=29).
        3. Write decode_any(buffer) that reads the header, determines the
           version, and returns a dict with all v2 fields. If the message
           is v1, set timestamp to 0 (the default).
    """
    pass


def exercise_4():
    """
    Encoding Benchmark

    Compare the performance of SBE-style binary encoding (struct.pack/unpack)
    versus JSON (json.dumps/json.loads) for a market data message.

    TODO:
        Write a function benchmark(iterations=100000) that:
        1. Defines a sample message: symbol='AAPL', price=15023,
           quantity=100, side=1, timestamp=1234567890.
        2. Times `iterations` rounds of encode+decode using struct.pack
           and struct.unpack (SBE-style).
        3. Times `iterations` rounds of encode+decode using json.dumps
           and json.loads.
        4. Returns a dict with keys:
           'sbe_seconds', 'json_seconds', 'speedup_ratio'
           where speedup_ratio = json_seconds / sbe_seconds.
    """
    pass


def exercise_5():
    """
    Field Alignment Calculator

    In real SBE implementations, fields are naturally aligned: each field's
    byte offset must be a multiple of its own size.  This avoids unaligned
    memory accesses which can cause cache-line splits and performance penalties.

    Given a list of field descriptors:
        [(name, type_str, size_bytes), ...]

    e.g. [('order_id', 'uint64', 8),
           ('price', 'uint32', 4),
           ('side', 'uint8', 1),
           ('quantity', 'uint32', 4)]

    TODO:
        Write a function calculate_layout(fields) that returns a list of
        dicts, one per field, each containing:
            'name'   : field name
            'offset' : starting byte offset (naturally aligned)
            'size'   : field size in bytes
            'padding': padding bytes inserted before this field

        Also return the total message size (including any trailing padding
        to align the overall struct to the largest field's alignment).

        Return format: (field_list, total_size)
    """
    pass


# ---------------------------------------------------------------------------
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ---------------------------------------------------------------------------


def solution_1():
    """SBE Encoder -- reference implementation."""

    HEADER_FORMAT = "<HHHH"  # 4 x uint16, little-endian
    BODY_FORMAT = "<8sQIBQ"  # symbol(8) + price(u64) + qty(u32) + side(u8) + ts(u64)
    BODY_SIZE = struct.calcsize(BODY_FORMAT)  # 29 bytes

    def encode_market_data(symbol, price, quantity, side, timestamp,
                           template_id=1, schema_id=1, version=1):
        symbol_bytes = symbol.encode("ascii").ljust(8, b"\x00")[:8]

        header = struct.pack(HEADER_FORMAT,
                             BODY_SIZE,   # block_length
                             template_id,
                             schema_id,
                             version)

        body = struct.pack(BODY_FORMAT,
                           symbol_bytes,
                           price,
                           quantity,
                           side,
                           timestamp)

        return header + body

    # -- demo --
    msg = encode_market_data(
        symbol="AAPL",
        price=15023,        # $150.23 in hundredths of a cent
        quantity=100,
        side=1,             # Buy
        timestamp=1719600000000000000,
    )
    print(f"[Solution 1] Encoded message: {len(msg)} bytes")
    print(f"  Hex: {msg.hex()}")
    print(f"  Header: {msg[:8].hex()}  Body: {msg[8:].hex()}")
    return msg


def solution_2():
    """SBE Decoder -- reference implementation."""

    HEADER_FORMAT = "<HHHH"
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
    BODY_FORMAT = "<8sQIBQ"

    def decode_market_data(buffer):
        block_length, template_id, schema_id, version = struct.unpack_from(
            HEADER_FORMAT, buffer, 0
        )

        symbol_raw, price, quantity, side, timestamp = struct.unpack_from(
            BODY_FORMAT, buffer, HEADER_SIZE
        )

        return {
            "block_length": block_length,
            "template_id": template_id,
            "schema_id": schema_id,
            "version": version,
            "symbol": symbol_raw.rstrip(b"\x00").decode("ascii"),
            "price": price,
            "quantity": quantity,
            "side": side,
            "timestamp": timestamp,
        }

    # -- demo (uses output from solution_1) --
    msg = solution_1()
    decoded = decode_market_data(msg)
    print(f"\n[Solution 2] Decoded message:")
    for key, value in decoded.items():
        print(f"  {key:15s}: {value}")
    return decoded


def solution_3():
    """Schema Versioning Handler -- reference implementation."""

    HEADER_FORMAT = "<HHHH"
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

    V1_BODY_FORMAT = "<8sQIB"
    V1_BODY_SIZE = struct.calcsize(V1_BODY_FORMAT)  # 21 bytes

    V2_BODY_FORMAT = "<8sQIBQ"
    V2_BODY_SIZE = struct.calcsize(V2_BODY_FORMAT)  # 29 bytes

    def encode_v1(symbol, price, quantity, side):
        sym = symbol.encode("ascii").ljust(8, b"\x00")[:8]
        header = struct.pack(HEADER_FORMAT, V1_BODY_SIZE, 1, 1, 1)
        body = struct.pack(V1_BODY_FORMAT, sym, price, quantity, side)
        return header + body

    def encode_v2(symbol, price, quantity, side, timestamp):
        sym = symbol.encode("ascii").ljust(8, b"\x00")[:8]
        header = struct.pack(HEADER_FORMAT, V2_BODY_SIZE, 1, 1, 2)
        body = struct.pack(V2_BODY_FORMAT, sym, price, quantity, side, timestamp)
        return header + body

    def decode_any(buffer):
        block_length, template_id, schema_id, version = struct.unpack_from(
            HEADER_FORMAT, buffer, 0
        )

        # Always decode the v1 fields (present in both versions).
        symbol_raw, price, quantity, side = struct.unpack_from(
            V1_BODY_FORMAT, buffer, HEADER_SIZE
        )

        # If the block is large enough for v2, read the timestamp.
        timestamp = 0  # default for v1 messages
        if block_length >= V2_BODY_SIZE:
            # Timestamp starts right after the v1 fields.
            v1_end = HEADER_SIZE + V1_BODY_SIZE
            (timestamp,) = struct.unpack_from("<Q", buffer, v1_end)

        return {
            "version": version,
            "symbol": symbol_raw.rstrip(b"\x00").decode("ascii"),
            "price": price,
            "quantity": quantity,
            "side": side,
            "timestamp": timestamp,
        }

    # -- demo --
    msg_v1 = encode_v1("MSFT", 42000, 50, 2)
    msg_v2 = encode_v2("MSFT", 42000, 50, 2, 1719600000000000000)

    dec_v1 = decode_any(msg_v1)
    dec_v2 = decode_any(msg_v2)

    print(f"\n[Solution 3] Schema versioning:")
    print(f"  v1 message ({len(msg_v1)} bytes) -> {dec_v1}")
    print(f"  v2 message ({len(msg_v2)} bytes) -> {dec_v2}")
    print(f"  v1 timestamp defaults to: {dec_v1['timestamp']}")
    return dec_v1, dec_v2


def solution_4():
    """Encoding Benchmark -- reference implementation."""

    BODY_FORMAT = "<8sQIBQ"

    def benchmark(iterations=100_000):
        symbol = b"AAPL\x00\x00\x00\x00"
        price = 15023
        quantity = 100
        side = 1
        timestamp = 1234567890

        msg_dict = {
            "symbol": "AAPL",
            "price": price,
            "quantity": quantity,
            "side": side,
            "timestamp": timestamp,
        }

        # -- SBE-style (struct) --
        start = time.perf_counter()
        for _ in range(iterations):
            encoded = struct.pack(BODY_FORMAT, symbol, price, quantity,
                                  side, timestamp)
            struct.unpack(BODY_FORMAT, encoded)
        sbe_seconds = time.perf_counter() - start

        # -- JSON --
        start = time.perf_counter()
        for _ in range(iterations):
            encoded = json.dumps(msg_dict)
            json.loads(encoded)
        json_seconds = time.perf_counter() - start

        speedup = json_seconds / sbe_seconds

        print(f"\n[Solution 4] Encoding benchmark ({iterations} iterations):")
        print(f"  SBE (struct):  {sbe_seconds:.4f}s")
        print(f"  JSON:          {json_seconds:.4f}s")
        print(f"  Speedup ratio: {speedup:.1f}x")
        print(f"  SBE message size: {struct.calcsize(BODY_FORMAT)} bytes")
        print(f"  JSON message size: {len(json.dumps(msg_dict))} bytes")

        return {
            "sbe_seconds": sbe_seconds,
            "json_seconds": json_seconds,
            "speedup_ratio": speedup,
        }

    return benchmark()


def solution_5():
    """Field Alignment Calculator -- reference implementation."""

    def calculate_layout(fields):
        layout = []
        current_offset = 0
        max_alignment = 1

        for name, type_str, size in fields:
            alignment = size
            if alignment > max_alignment:
                max_alignment = alignment

            # Calculate padding needed for natural alignment.
            remainder = current_offset % alignment
            padding = (alignment - remainder) % alignment

            layout.append({
                "name": name,
                "offset": current_offset + padding,
                "size": size,
                "padding": padding,
            })

            current_offset += padding + size

        # Trailing padding so the struct size is a multiple of max alignment.
        trailing_remainder = current_offset % max_alignment
        trailing_padding = (max_alignment - trailing_remainder) % max_alignment
        total_size = current_offset + trailing_padding

        return layout, total_size

    # -- demo --
    fields = [
        ("order_id",  "uint64", 8),
        ("price",     "uint32", 4),
        ("side",      "uint8",  1),
        ("quantity",  "uint32", 4),
        ("flags",     "uint8",  1),
        ("timestamp", "uint64", 8),
    ]

    layout, total_size = calculate_layout(fields)

    print(f"\n[Solution 5] Field alignment layout:")
    print(f"  {'Field':<12s} {'Offset':>6s} {'Size':>4s} {'Padding':>7s}")
    print(f"  {'-'*12} {'-'*6} {'-'*4} {'-'*7}")
    for entry in layout:
        print(f"  {entry['name']:<12s} {entry['offset']:>6d} {entry['size']:>4d} "
              f"{entry['padding']:>7d}")
    print(f"  {'':12s} {'-'*6}")
    print(f"  {'Total':<12s} {total_size:>6d}")

    # Show why alignment matters.
    naive_size = sum(f[2] for f in fields)
    print(f"\n  Naive packed size (no alignment):  {naive_size} bytes")
    print(f"  Aligned size (with padding):       {total_size} bytes")
    print(f"  Overhead:                          {total_size - naive_size} bytes")
    print(f"  Benefit: avoids unaligned loads and cache-line splits")

    return layout, total_size


# ---------------------------------------------------------------------------
# EDGE CASE TESTS
# ---------------------------------------------------------------------------


def test_edge_cases():
    """Test edge cases for SBE encoding/decoding."""
    print("\n--- Edge Case Tests ---\n")
    passed = 0
    total = 0

    # Re-use the same struct formats as the solutions
    HEADER_FORMAT = "<HHHH"
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # 8
    BODY_FORMAT = "<8sQIBQ"
    BODY_SIZE = struct.calcsize(BODY_FORMAT)  # 29

    def encode(symbol, price, quantity, side, timestamp,
               template_id=1, schema_id=1, version=1):
        sym = symbol.encode("ascii").ljust(8, b"\x00")[:8]
        header = struct.pack(HEADER_FORMAT, BODY_SIZE, template_id,
                             schema_id, version)
        body = struct.pack(BODY_FORMAT, sym, price, quantity, side, timestamp)
        return header + body

    def decode(buf):
        bl, tid, sid, ver = struct.unpack_from(HEADER_FORMAT, buf, 0)
        sym_raw, price, qty, side, ts = struct.unpack_from(
            BODY_FORMAT, buf, HEADER_SIZE)
        return {
            "block_length": bl, "template_id": tid, "schema_id": sid,
            "version": ver,
            "symbol": sym_raw.rstrip(b"\x00").decode("ascii"),
            "price": price, "quantity": qty, "side": side, "timestamp": ts,
        }

    # Test 1: Minimum valid message (all fields zero)
    total += 1
    msg = encode("\x00", 0, 0, 0, 0)
    result = decode(msg)
    if (result["price"] == 0 and result["quantity"] == 0 and
            result["side"] == 0 and result["timestamp"] == 0):
        print("  PASS: Minimum message (all zeros) encodes/decodes correctly")
        passed += 1
    else:
        print(f"  FAIL: Minimum message: {result}")

    # Test 2: Maximum field values (uint64, uint32, uint8 max)
    total += 1
    max_u64 = 0xFFFFFFFFFFFFFFFF
    max_u32 = 0xFFFFFFFF
    max_u8 = 0xFF
    msg = encode("ZZZZZZZZ", max_u64, max_u32, max_u8, max_u64)
    result = decode(msg)
    if (result["price"] == max_u64 and result["quantity"] == max_u32 and
            result["side"] == max_u8 and result["timestamp"] == max_u64 and
            result["symbol"] == "ZZZZZZZZ"):
        print(f"  PASS: Maximum values (price={result['price']}, "
              f"qty={result['quantity']}, side={result['side']})")
        passed += 1
    else:
        print(f"  FAIL: Max values: {result}")

    # Test 3: Truncated buffer (header only, no body)
    total += 1
    header_only = struct.pack(HEADER_FORMAT, BODY_SIZE, 1, 1, 1)
    try:
        decode(header_only)
        print("  FAIL: Truncated buffer (header only) should raise struct.error")
    except struct.error:
        print("  PASS: Truncated buffer (header only) raises struct.error")
        passed += 1

    # Test 4: Empty buffer
    total += 1
    try:
        decode(b"")
        print("  FAIL: Empty buffer should raise struct.error")
    except struct.error:
        print("  PASS: Empty buffer raises struct.error")
        passed += 1

    # Test 5: Partial header (3 bytes, need 8)
    total += 1
    try:
        decode(b"\x00\x01\x02")
        print("  FAIL: 3-byte buffer should raise struct.error")
    except struct.error:
        print("  PASS: Partial header (3 bytes) raises struct.error")
        passed += 1

    # Test 6: Extra trailing bytes after valid message
    total += 1
    msg = encode("AAPL", 15023, 100, 1, 1234567890)
    msg_with_extra = msg + b"\xff" * 100
    result = decode(msg_with_extra)
    if result["symbol"] == "AAPL" and result["price"] == 15023:
        print("  PASS: Extra trailing bytes ignored by decoder")
        passed += 1
    else:
        print(f"  FAIL: Extra bytes affected decode: {result}")

    # Test 7: Max uint16 values in header fields
    total += 1
    max_u16 = 0xFFFF
    msg = encode("TEST", 100, 50, 1, 0, template_id=max_u16,
                 schema_id=max_u16, version=max_u16)
    result = decode(msg)
    if (result["template_id"] == max_u16 and result["schema_id"] == max_u16
            and result["version"] == max_u16):
        print(f"  PASS: Max uint16 header fields (template={result['template_id']}, "
              f"schema={result['schema_id']}, version={result['version']})")
        passed += 1
    else:
        print(f"  FAIL: Max header fields: {result}")

    # Test 8: Symbol with embedded null bytes (rstrip only strips trailing)
    total += 1
    sym_bytes = b"AB\x00CD\x00\x00\x00"
    header = struct.pack(HEADER_FORMAT, BODY_SIZE, 1, 1, 1)
    body = struct.pack(BODY_FORMAT, sym_bytes, 100, 10, 1, 0)
    result = decode(header + body)
    # rstrip(b"\x00") strips trailing nulls -> b"AB\x00CD" -> "AB\x00CD"
    if "\x00" in result["symbol"] and result["symbol"].startswith("AB"):
        print(f"  PASS: Embedded nulls preserved (trailing stripped): "
              f"repr={repr(result['symbol'])}")
        passed += 1
    else:
        print(f"  FAIL: Symbol with embedded nulls: repr={repr(result['symbol'])}")

    # Test 9: Schema v1 decoded with v2-aware decoder (forward compatibility)
    total += 1
    V1_FORMAT = "<8sQIB"
    V1_SIZE = struct.calcsize(V1_FORMAT)
    V2_FORMAT = "<8sQIBQ"
    V2_SIZE = struct.calcsize(V2_FORMAT)

    def decode_any(buf):
        bl, tid, sid, ver = struct.unpack_from(HEADER_FORMAT, buf, 0)
        sym_raw, price, qty, side = struct.unpack_from(V1_FORMAT, buf,
                                                        HEADER_SIZE)
        timestamp = 0
        if bl >= V2_SIZE:
            v1_end = HEADER_SIZE + V1_SIZE
            (timestamp,) = struct.unpack_from("<Q", buf, v1_end)
        return {"version": ver,
                "symbol": sym_raw.rstrip(b"\x00").decode("ascii"),
                "price": price, "quantity": qty, "side": side,
                "timestamp": timestamp}

    sym = b"GOOG\x00\x00\x00\x00"
    v1_header = struct.pack(HEADER_FORMAT, V1_SIZE, 1, 1, 1)
    v1_body = struct.pack(V1_FORMAT, sym, 50000, 25, 2)
    result = decode_any(v1_header + v1_body)
    if result["timestamp"] == 0 and result["symbol"] == "GOOG":
        print("  PASS: v1 message decoded with default timestamp=0 (forward compat)")
        passed += 1
    else:
        print(f"  FAIL: v1 forward compat: {result}")

    # Test 10: Alignment calculator with empty field list
    total += 1

    def calculate_layout(fields):
        layout = []
        current_offset = 0
        max_alignment = 1
        for name, type_str, size in fields:
            alignment = size
            if alignment > max_alignment:
                max_alignment = alignment
            remainder = current_offset % alignment
            padding = (alignment - remainder) % alignment
            layout.append({"name": name, "offset": current_offset + padding,
                           "size": size, "padding": padding})
            current_offset += padding + size
        trailing = current_offset % max_alignment
        trailing_pad = (max_alignment - trailing) % max_alignment
        return layout, current_offset + trailing_pad

    layout, total_size = calculate_layout([])
    if layout == [] and total_size == 0:
        print("  PASS: Empty field list produces zero-size layout")
        passed += 1
    else:
        print(f"  FAIL: Empty fields: layout={layout}, size={total_size}")

    # Test 11: Single uint8 field (no alignment padding needed)
    total += 1
    layout, total_size = calculate_layout([("flag", "uint8", 1)])
    if total_size == 1 and layout[0]["padding"] == 0:
        print(f"  PASS: Single uint8 field: size={total_size}, no padding")
        passed += 1
    else:
        print(f"  FAIL: Single uint8: size={total_size}, layout={layout}")

    print(f"\n  Edge case results: {passed}/{total} passed")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 65)
    print("  Day 46: SBE and FlatBuffers")
    print("=" * 65)

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    test_edge_cases()

    print("\n" + "=" * 65)
    print("  All solutions executed successfully.")
    print("=" * 65)
