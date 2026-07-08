"""
================================================================================
DAY 46 - BINARY SERIALIZATION: SBE, FLATBUFFERS, AND ZERO-COPY ENCODING
================================================================================

Phase 6: Application Protocols | Binary Encoding for Ultra-Low Latency

================================================================================
SECTION 1: WHY BINARY ENCODING MATTERS
================================================================================

Text-based protocols dominate general networking (HTTP, JSON, XML), but in HFT,
every nanosecond of serialization/deserialization is latency you cannot afford.

Consider a simple order message in different formats:

    JSON (human-readable, ~120 bytes):
    {"orderId":12345,"symbol":"AAPL","side":"BUY","qty":100,"price":150.25}

    FIX tag-value (financial standard, ~80 bytes):
    8=FIX.4.4|35=D|11=12345|55=AAPL|54=1|38=100|44=150.25|

    SBE binary (fixed schema, ~32 bytes):
    +----+----+----+----+----+----+----+----+----+----+----+...
    | header (8B)       | orderId   | sym   | side| qty | px  |
    +----+----+----+----+----+----+----+----+----+----+----+...

The cost of text-based formats:

    1. PARSING OVERHEAD
       - JSON: tokenize -> parse -> build object tree -> type convert
       - FIX: scan for delimiter -> extract tag -> lookup tag -> convert value
       - SBE: read directly from buffer at known offset (ZERO parsing)

    2. SIZE OVERHEAD
       - "12345" as ASCII = 5 bytes.  As uint32 = 4 bytes (always).
       - "150.25" as ASCII = 6 bytes. As int64 mantissa+exp = 8 bytes (fixed).
       - Tags, delimiters, braces, quotes all waste bandwidth.

    3. ALLOCATION OVERHEAD
       - JSON/FIX: malloc for strings, containers, parse trees
       - SBE: zero allocation -- read fields in-place from the buffer

    Latency comparison (approximate, single message):
    +-------------------+----------------+------------------+
    | Format            | Encode + Decode| Wire Size        |
    +-------------------+----------------+------------------+
    | JSON              | ~2000 ns       | ~120 bytes       |
    | FIX tag-value     | ~800 ns        | ~80 bytes        |
    | Protocol Buffers  | ~300 ns        | ~30 bytes        |
    | SBE (zero-copy)   | ~20-50 ns      | ~32 bytes        |
    | FlatBuffers       | ~30-80 ns      | ~40 bytes        |
    +-------------------+----------------+------------------+

================================================================================
SECTION 2: SIMPLE BINARY ENCODING (SBE)
================================================================================

SBE was created by Real Logic for the FIX community. It is the official binary
encoding for FIX (FIX/SBE) and is used by CME Group, London Metal Exchange
(LME), Eurex, MOEX, and many other major exchanges.

Design principles:
    - Schema-driven: message layout defined in XML schema at compile time
    - Fixed-size fields: every field has a known offset from message start
    - Zero-copy: read fields directly from the network buffer
    - No self-description: unlike Protobuf, the message carries no metadata
    - Streaming access: fields are read in schema order (cache-friendly)

SBE Message Layout:
    +--------------------------------------------------+
    |              Message Header (8 bytes)             |
    +----------+------------+-----------+---------------+
    | blockLen | templateId | schemaId  |   version     |
    | (uint16) |  (uint16)  | (uint16)  |   (uint16)    |
    +----------+------------+-----------+---------------+
    |              Fixed-Size Fields Block              |
    |  (size = blockLength bytes, no gaps)              |
    +--------------------------------------------------+
    |           Repeating Groups (if any)               |
    +--------------------------------------------------+
    |         Variable-Length Data (if any)              |
    +--------------------------------------------------+

    Header fields explained:
    - blockLength: size of the fixed fields block (excluding header)
    - templateId:  identifies which message type (e.g., NewOrder=1, Cancel=2)
    - schemaId:    identifies which schema package
    - version:     schema version for evolution

Field Encoding:
    +------------------+-------+----------------------------+
    | Type             | Bytes | Range                      |
    +------------------+-------+----------------------------+
    | uint8            | 1     | 0 to 255                   |
    | uint16           | 2     | 0 to 65,535                |
    | uint32           | 4     | 0 to 4,294,967,295         |
    | uint64           | 8     | 0 to 18.4 quintillion      |
    | int8             | 1     | -128 to 127                |
    | int16            | 2     | -32,768 to 32,767          |
    | int32            | 4     | -2.1B to 2.1B              |
    | int64            | 8     | full 64-bit signed range   |
    | float            | 4     | IEEE 754 single            |
    | double           | 8     | IEEE 754 double            |
    | char[N]          | N     | fixed-length ASCII string  |
    +------------------+-------+----------------------------+

    Composite types: group multiple primitives (e.g., Decimal = mantissa + exp).
    Enums: encoded as uint8 or uint16 with named constants.
    Sets (bitsets): encoded as uint8/16/32/64, each bit is a named flag.
    Var-length data: preceded by a uint16/uint32 length prefix.

    Example fixed-field layout for a NewOrder message:
    Offset  Size  Field        Type
    -------+-----+------------+--------
    0       8     header       composite
    8       8     orderId      uint64
    16      8     symbol       char[8]
    24      1     side         enum(uint8)   BUY=1, SELL=2
    25      4     quantity     uint32
    29      8     price        int64 (mantissa, exponent=-2 implied)
    37      --    [end of fixed block, blockLength=29]

    Zero-copy access: to read the price, just go to buffer[29:37].
    No scanning. No parsing. Just a pointer dereference + endian conversion.

================================================================================
SECTION 3: FLATBUFFERS
================================================================================

FlatBuffers (Google, 2014) is a zero-copy serialization library. Unlike SBE,
it supports hierarchical data (nested objects, vectors) and schema evolution
without breaking backward compatibility.

Key concept: the vtable.

    FlatBuffer Wire Format:
    +----------------------------------------------+
    | Root Table Offset (4 bytes, int32)           |
    +----------------------------------------------+
    |                  vtable                       |
    | +---------+---------+---------+---------+    |
    | | vtab_sz | obj_sz  | field0  | field1  |... |
    | | (uint16)| (uint16)| offset  | offset  |    |
    | +---------+---------+---------+---------+    |
    +----------------------------------------------+
    |               Object Data                    |
    | +---------+---------+---------+---------+    |
    | | vtab_off| field0  | field1  | field2  |... |
    | | (int32) | (data)  | (data)  | (data)  |    |
    | +---------+---------+---------+---------+    |
    +----------------------------------------------+

    How vtable works:
    1. Each object has a vtable that maps field indices to byte offsets.
    2. To read field N, look up vtable[N] to get the offset from the object.
    3. If vtable[N] == 0, the field is absent (use default value).
    4. This enables schema evolution: new fields get new vtable entries;
       old readers simply do not look them up.

    Compared to SBE:
    +-------------------+---------------------------+------------------------+
    | Property          | SBE                       | FlatBuffers            |
    +-------------------+---------------------------+------------------------+
    | Zero-copy         | Yes                       | Yes                    |
    | Nested objects    | Limited (groups)          | Full support           |
    | Schema evolution  | Version-based             | vtable-based           |
    | Field access      | Direct offset             | vtable lookup + offset |
    | Overhead          | Minimal (fixed layout)    | vtable per object      |
    | HFT suitability   | Excellent (exchanges)     | Good (internal use)    |
    +-------------------+---------------------------+------------------------+

================================================================================
SECTION 4: CAP'N PROTO AND PROTOCOL BUFFERS
================================================================================

Cap'n Proto (Kenton Varda, ex-Protobuf author):
    - Wire format IS the in-memory format. Zero encoding/decoding step.
    - Pointer-based: objects reference each other via offsets.
    - No packing by default (trades size for speed).
    - Like FlatBuffers but with an RPC system built in.

Protocol Buffers (Google):
    - Uses varint encoding: small integers take fewer bytes.
    - NOT zero-copy: requires full deserialization into generated objects.
    - Excellent for general use, but the deserialization step costs ~200-500ns.
    - In HFT, that extra deserialization is unacceptable for hot-path messages.

    Protobuf varint encoding:
    Value 150 = 10010110 00000001 (2 bytes as varint)
    +--------+--------+
    |1 0010110|0 0000001|
    +--------+--------+
     ^               ^
     MSB=1: more     MSB=0: last byte
     bytes follow

    Each byte uses 7 bits for data and 1 bit (MSB) as continuation flag.
    Small values (0-127) fit in 1 byte. Large values expand.

    Why Protobuf is NOT zero-copy:
    Wire bytes -> Deserialize -> In-memory object -> Access fields
                  ^^^^^^^^^^^^
                  This step allocates memory and copies data.

    Why SBE/FlatBuffers ARE zero-copy:
    Wire bytes -> Access fields directly at known offsets
                  (no intermediate object, no allocation)

================================================================================
SECTION 5: INTERVIEW QUESTIONS AND ANSWERS
================================================================================

Q1: Why do HFT systems prefer SBE over JSON or even Protocol Buffers?
A1: SBE offers zero-copy field access at known offsets with no deserialization.
    JSON requires tokenizing, parsing, and memory allocation (~2000 ns).
    Protobuf requires full deserialization into objects (~300 ns).
    SBE reads fields directly from the buffer (~20-50 ns). In HFT, those
    extra hundreds of nanoseconds per message are unacceptable when you are
    processing millions of market data updates per second.

Q2: What does "zero-copy" mean in the context of serialization?
A2: Zero-copy means you can read field values directly from the received
    network buffer without copying data into a separate in-memory object.
    The wire format IS the access format. You just compute an offset and
    read the bytes. No malloc, no memcpy, no object construction.

Q3: How does SBE handle schema evolution?
A3: SBE uses a version field in the message header. New fields are appended
    after existing ones (blockLength grows). Old readers use their known
    blockLength to skip unknown trailing fields. New readers check the
    version to know which fields are present. Fields are never removed or
    reordered -- only appended.

Q4: What is a FlatBuffers vtable and why is it needed?
A4: A vtable is a small table mapping field indices to byte offsets within
    an object. It enables schema evolution: if a new field is added, old
    readers simply do not have that vtable entry and ignore it. If a field
    is absent, its vtable entry is 0 and the reader uses a default value.
    The vtable adds a small indirection cost vs. SBE's direct offsets.

Q5: Compare SBE, FlatBuffers, Cap'n Proto, and Protobuf for HFT use.
A5: SBE: best for exchange-level hot-path messages. Fixed layout, zero-copy,
    minimal overhead. Used by CME, LME, Eurex.
    FlatBuffers: zero-copy with richer type support (nested objects). Good
    for internal HFT systems that need more flexibility.
    Cap'n Proto: wire=memory format, true zero-copy, built-in RPC. Less
    common in exchanges but elegant for internal communication.
    Protobuf: requires deserialization (NOT zero-copy). Fine for config,
    logging, and non-latency-critical paths. Not for the hot path.

Q6: What is the overhead of FIX tag-value encoding?
A6: FIX tag-value uses ASCII text with "TAG=VALUE|" format. Overhead comes
    from: (1) tag numbers as ASCII strings, (2) values as ASCII strings
    requiring atoi/atof conversion, (3) delimiter scanning to find fields,
    (4) variable-length fields requiring sequential scan (no random access).
    SBE eliminates all of these by using binary encoding with fixed offsets.

Q7: How does Protobuf's varint encoding work?
A7: Each byte uses 7 bits for data and the MSB as a continuation flag.
    MSB=1 means more bytes follow; MSB=0 means this is the last byte.
    Value 300 = 0b100101100 is encoded as: [10101100, 00000010] (2 bytes).
    Small values are compact (1 byte for 0-127), but decoding requires
    per-byte branching, which is slower than fixed-width reads.

================================================================================
"""

import struct
import time
import sys


# ---------------------------------------------------------------------------
# Constants and Schemas
# ---------------------------------------------------------------------------

# SBE message template IDs
TEMPLATE_NEW_ORDER = 1
TEMPLATE_CANCEL_ORDER = 2

# SBE schema info
SCHEMA_ID = 100
SCHEMA_VERSION_V1 = 1
SCHEMA_VERSION_V2 = 2

# SBE enums
SIDE_BUY = 1
SIDE_SELL = 2
SIDE_NAMES = {SIDE_BUY: "BUY", SIDE_SELL: "SELL"}

# SBE header format: blockLength(u16) + templateId(u16) + schemaId(u16) + version(u16)
SBE_HEADER_FORMAT = "<HHHH"
SBE_HEADER_SIZE = struct.calcsize(SBE_HEADER_FORMAT)  # 8 bytes


# ---------------------------------------------------------------------------
# Demo 1: SBE Message Encoding
# ---------------------------------------------------------------------------

def demo_1_sbe_encoding():
    """Encode a NewOrder message in SBE format with fixed-size fields."""
    print("=" * 70)
    print("DEMO 1: SBE MESSAGE ENCODING")
    print("=" * 70)

    # Define the fixed-field block layout for NewOrder:
    #   orderId   uint64   8 bytes   offset 0
    #   symbol    char[8]  8 bytes   offset 8
    #   side      uint8    1 byte    offset 16
    #   quantity  uint32   4 bytes   offset 17
    #   price     int64    8 bytes   offset 21  (mantissa, exponent=-2 implied)
    # Total block length = 29 bytes

    BODY_FORMAT = "<Q8sBIq"  # uint64 + 8-char + uint8 + uint32 + int64
    BLOCK_LENGTH = struct.calcsize(BODY_FORMAT)

    # Order parameters
    order_id = 1234567890
    symbol = b"AAPL    "  # padded to 8 bytes
    side = SIDE_BUY
    quantity = 500
    price_mantissa = 15025  # represents 150.25 with implied exponent -2

    # Encode header
    header = struct.pack(SBE_HEADER_FORMAT,
                         BLOCK_LENGTH,          # blockLength
                         TEMPLATE_NEW_ORDER,    # templateId
                         SCHEMA_ID,             # schemaId
                         SCHEMA_VERSION_V1)     # version

    # Encode body (fixed fields)
    body = struct.pack(BODY_FORMAT,
                       order_id,
                       symbol,
                       side,
                       quantity,
                       price_mantissa)

    message = header + body
    total_size = len(message)

    print(f"\nMessage type: NewOrder (templateId={TEMPLATE_NEW_ORDER})")
    print(f"Schema: id={SCHEMA_ID}, version={SCHEMA_VERSION_V1}")
    print(f"\nField layout:")
    print(f"  {'Field':<12} {'Type':<10} {'Size':>4}  {'Offset':>6}  Value")
    print(f"  {'-'*12} {'-'*10} {'-'*4}  {'-'*6}  {'-'*20}")
    print(f"  {'orderId':<12} {'uint64':<10} {8:>4}  {0:>6}  {order_id}")
    print(f"  {'symbol':<12} {'char[8]':<10} {8:>4}  {8:>6}  {symbol.decode().strip()}")
    print(f"  {'side':<12} {'uint8':<10} {1:>4}  {16:>6}  {SIDE_NAMES[side]}")
    print(f"  {'quantity':<12} {'uint32':<10} {4:>4}  {17:>6}  {quantity}")
    print(f"  {'price':<12} {'int64':<10} {8:>4}  {21:>6}  {price_mantissa} (x10^-2 = {price_mantissa / 100:.2f})")

    print(f"\nHeader size:  {SBE_HEADER_SIZE} bytes")
    print(f"Block length: {BLOCK_LENGTH} bytes")
    print(f"Total size:   {total_size} bytes")

    # Show raw bytes
    print(f"\nRaw bytes (hex):")
    print(f"  Header:  {header.hex()}")
    print(f"  Body:    {body.hex()}")
    print(f"  Full:    {message.hex()}")

    # Compare with equivalent JSON
    import json
    json_msg = json.dumps({
        "orderId": order_id,
        "symbol": "AAPL",
        "side": "BUY",
        "quantity": quantity,
        "price": 150.25
    })
    fix_msg = f"8=FIX.4.4|35=D|11={order_id}|55=AAPL|54={side}|38={quantity}|44=150.25|"

    print(f"\nSize comparison:")
    print(f"  SBE binary:    {total_size:>4} bytes")
    print(f"  FIX tag-value: {len(fix_msg):>4} bytes  ({len(fix_msg)/total_size:.1f}x larger)")
    print(f"  JSON:          {len(json_msg):>4} bytes  ({len(json_msg)/total_size:.1f}x larger)")
    print(f"\n  [HFT] Smaller messages = less bandwidth, faster transmission,")
    print(f"  fewer cache misses, and lower NIC processing time.")
    print()

    return message


# ---------------------------------------------------------------------------
# Demo 2: SBE Message Decoding (Zero-Copy Style)
# ---------------------------------------------------------------------------

def demo_2_sbe_decoding():
    """Decode an SBE message by reading directly from buffer at known offsets."""
    print("=" * 70)
    print("DEMO 2: SBE MESSAGE DECODING (ZERO-COPY STYLE)")
    print("=" * 70)

    # First, encode a message to decode
    BODY_FORMAT = "<Q8sBIq"
    BLOCK_LENGTH = struct.calcsize(BODY_FORMAT)

    order_id = 9876543210
    symbol = b"MSFT    "
    side = SIDE_SELL
    quantity = 1000
    price_mantissa = 31550  # 315.50

    header = struct.pack(SBE_HEADER_FORMAT, BLOCK_LENGTH, TEMPLATE_NEW_ORDER,
                         SCHEMA_ID, SCHEMA_VERSION_V1)
    body = struct.pack(BODY_FORMAT, order_id, symbol, side, quantity, price_mantissa)
    buffer = bytearray(header + body)

    print(f"\nReceived buffer: {len(buffer)} bytes")
    print(f"Raw hex: {buffer.hex()}")

    # Step 1: Decode header (always at offset 0)
    print(f"\n--- Step 1: Decode Header (offset 0, size {SBE_HEADER_SIZE}) ---")
    block_len, template_id, schema_id, version = struct.unpack_from(
        SBE_HEADER_FORMAT, buffer, 0)
    print(f"  blockLength = {block_len}")
    print(f"  templateId  = {template_id} ({'NewOrder' if template_id == 1 else 'Unknown'})")
    print(f"  schemaId    = {schema_id}")
    print(f"  version     = {version}")

    # Step 2: Zero-copy field access at known offsets from body start
    body_offset = SBE_HEADER_SIZE
    print(f"\n--- Step 2: Zero-Copy Field Access (body starts at offset {body_offset}) ---")

    # Read orderId at body+0
    oid = struct.unpack_from("<Q", buffer, body_offset + 0)[0]
    print(f"  buffer[{body_offset}+0 : +8]  orderId  = {oid}")

    # Read symbol at body+8
    sym = struct.unpack_from("8s", buffer, body_offset + 8)[0].decode().strip()
    print(f"  buffer[{body_offset}+8 : +8]  symbol   = {sym}")

    # Read side at body+16
    sd = struct.unpack_from("<B", buffer, body_offset + 16)[0]
    print(f"  buffer[{body_offset}+16: +1]  side     = {SIDE_NAMES.get(sd, sd)}")

    # Read quantity at body+17
    qty = struct.unpack_from("<I", buffer, body_offset + 17)[0]
    print(f"  buffer[{body_offset}+17: +4]  quantity = {qty}")

    # Read price at body+21
    px = struct.unpack_from("<q", buffer, body_offset + 21)[0]
    print(f"  buffer[{body_offset}+21: +8]  price    = {px} (= {px / 100:.2f})")

    # Demonstrate the zero-copy advantage
    print(f"\n--- Zero-Copy Advantage ---")
    print(f"  To read price, we simply computed:")
    print(f"    offset = header_size({SBE_HEADER_SIZE}) + field_offset(21) = {SBE_HEADER_SIZE + 21}")
    print(f"    value  = *(int64*)(buffer + {SBE_HEADER_SIZE + 21})")
    print(f"  No tokenization. No string parsing. No memory allocation.")
    print(f"  In C/C++, this is literally a pointer cast + dereference.")
    print(f"  In Python, struct.unpack_from reads directly from the buffer.")

    # Timing: random access vs sequential
    print(f"\n--- Random Access Timing (100,000 reads) ---")
    iterations = 100_000

    start = time.perf_counter_ns()
    for _ in range(iterations):
        struct.unpack_from("<q", buffer, body_offset + 21)[0]
    elapsed_ns = time.perf_counter_ns() - start
    print(f"  Direct offset read (price): {elapsed_ns / iterations:.0f} ns/read")
    print(f"  [HFT] In C, this would be ~1-2 ns per field access.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: FlatBuffers-Style Encoding Simulation
# ---------------------------------------------------------------------------

def demo_3_flatbuffers_vtable():
    """Simulate FlatBuffers vtable-based encoding and field access."""
    print("=" * 70)
    print("DEMO 3: FLATBUFFERS-STYLE VTABLE ENCODING")
    print("=" * 70)

    # FlatBuffers layout (simplified):
    #   1. Build the data (object) region with field values
    #   2. Build a vtable mapping field index -> offset within object
    #   3. Object stores a signed offset to its vtable
    #   4. Reader: object -> vtable -> field offset -> read value

    # Define fields for an Order object
    fields = {
        0: ("orderId", "<Q", 8),    # field_index: (name, format, size)
        1: ("symbol",  "8s",  8),
        2: ("side",    "<B",  1),
        3: ("quantity","<I",  4),
        4: ("price",   "<q",  8),
    }

    # Values to encode
    values = {
        0: 5555555,
        1: b"GOOG    ",
        2: SIDE_BUY,
        3: 250,
        4: 28975,  # 289.75
    }

    # --- Build data region ---
    data_region = bytearray()
    field_offsets = {}  # field_index -> offset within data region

    for idx in sorted(fields.keys()):
        name, fmt, size = fields[idx]
        field_offsets[idx] = len(data_region)
        data_region += struct.pack(fmt, values[idx])

    data_size = len(data_region)

    # --- Build vtable ---
    # vtable format: vtable_size(u16) + object_size(u16) + N x field_offset(u16)
    num_fields = len(fields)
    vtable_size = 4 + num_fields * 2  # 2 header shorts + N field offsets
    # Object size includes the vtable-offset field (4 bytes) + data
    object_inline_size = 4 + data_size

    vtable = struct.pack("<HH", vtable_size, object_inline_size)
    for idx in range(num_fields):
        # Offset is relative to object start, after the vtable-offset (4 bytes)
        vtable += struct.pack("<H", 4 + field_offsets[idx])

    # --- Assemble buffer ---
    # Layout: [vtable] [vtable_offset (soffset32)] [data_region]
    vtable_start = 0
    object_start = len(vtable)

    # vtable_offset is a signed offset FROM the object TO its vtable
    vtable_soffset = object_start - vtable_start  # positive: vtable is before object

    full_buffer = bytearray()
    full_buffer += vtable
    full_buffer += struct.pack("<i", vtable_soffset)  # soffset32 to vtable
    full_buffer += data_region

    print(f"\nFlatBuffers-style buffer layout:")
    print(f"  vtable at offset 0, size {vtable_size} bytes")
    print(f"  object at offset {object_start}, size {object_inline_size} bytes")
    print(f"  total buffer: {len(full_buffer)} bytes")
    print(f"\n  vtable hex: {vtable.hex()}")
    print(f"  object hex: {full_buffer[object_start:].hex()}")

    # --- vtable dump ---
    print(f"\n  vtable contents:")
    vt_size = struct.unpack_from("<H", full_buffer, 0)[0]
    obj_size = struct.unpack_from("<H", full_buffer, 2)[0]
    print(f"    vtable_size  = {vt_size}")
    print(f"    object_size  = {obj_size}")
    for i in range(num_fields):
        off = struct.unpack_from("<H", full_buffer, 4 + i * 2)[0]
        name = fields[i][0]
        print(f"    field[{i}] ({name:>8}) -> object offset {off}")

    # --- Read fields using vtable ---
    print(f"\n  Reading fields via vtable lookup:")
    for i in range(num_fields):
        name, fmt, size = fields[i]
        # 1. Read vtable offset from object
        vt_off = struct.unpack_from("<i", full_buffer, object_start)[0]
        vt_addr = object_start - vt_off
        # 2. Read field offset from vtable
        field_off = struct.unpack_from("<H", full_buffer, vt_addr + 4 + i * 2)[0]
        if field_off == 0:
            print(f"    {name}: <absent, use default>")
            continue
        # 3. Read value at object_start + field_off
        val = struct.unpack_from(fmt, full_buffer, object_start + field_off)[0]
        if isinstance(val, bytes):
            val = val.decode().strip()
        elif name == "side":
            val = SIDE_NAMES.get(val, val)
        elif name == "price":
            val = f"{val} (= {val / 100:.2f})"
        print(f"    {name}: {val}")

    print(f"\n  FlatBuffers vs SBE tradeoff:")
    print(f"    SBE: field offset is compile-time constant (fastest)")
    print(f"    FlatBuffers: field offset requires vtable lookup (one extra")
    print(f"    indirection) but enables schema evolution -- a missing field")
    print(f"    simply has vtable entry = 0, reader uses default value.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Encoding Format Comparison Benchmark
# ---------------------------------------------------------------------------

def demo_4_encoding_benchmark():
    """Benchmark JSON vs FIX tag-value vs SBE-style binary encoding."""
    print("=" * 70)
    print("DEMO 4: ENCODING FORMAT BENCHMARK (100K ITERATIONS)")
    print("=" * 70)

    import json

    iterations = 100_000

    order_id = 1234567890
    symbol = "AAPL"
    side = 1
    quantity = 500
    price = 150.25

    # --- JSON encode + decode ---
    print(f"\n--- JSON ---")
    start = time.perf_counter_ns()
    for _ in range(iterations):
        msg = json.dumps({"orderId": order_id, "symbol": symbol,
                          "side": "BUY", "quantity": quantity, "price": price})
    json_encode_ns = (time.perf_counter_ns() - start) / iterations

    start = time.perf_counter_ns()
    for _ in range(iterations):
        obj = json.loads(msg)
        _ = obj["price"]
    json_decode_ns = (time.perf_counter_ns() - start) / iterations

    json_size = len(msg.encode())
    print(f"  Encode: {json_encode_ns:>8.0f} ns/msg")
    print(f"  Decode: {json_decode_ns:>8.0f} ns/msg")
    print(f"  Total:  {json_encode_ns + json_decode_ns:>8.0f} ns/msg")
    print(f"  Size:   {json_size} bytes")

    # --- FIX tag-value encode + decode ---
    print(f"\n--- FIX Tag-Value ---")
    SOH = "|"

    start = time.perf_counter_ns()
    for _ in range(iterations):
        fix = f"35=D{SOH}11={order_id}{SOH}55={symbol}{SOH}54={side}{SOH}38={quantity}{SOH}44={price}{SOH}"
    fix_encode_ns = (time.perf_counter_ns() - start) / iterations

    start = time.perf_counter_ns()
    for _ in range(iterations):
        parsed = {}
        for token in fix.split(SOH):
            if "=" in token:
                tag, val = token.split("=", 1)
                parsed[tag] = val
        _ = float(parsed.get("44", "0"))
    fix_decode_ns = (time.perf_counter_ns() - start) / iterations

    fix_size = len(fix.encode())
    print(f"  Encode: {fix_encode_ns:>8.0f} ns/msg")
    print(f"  Decode: {fix_decode_ns:>8.0f} ns/msg")
    print(f"  Total:  {fix_encode_ns + fix_decode_ns:>8.0f} ns/msg")
    print(f"  Size:   {fix_size} bytes")

    # --- SBE-style binary encode + decode ---
    print(f"\n--- SBE-Style Binary ---")
    SBE_FMT = "<HHHH Q8s B I q"  # header + body
    sym_bytes = symbol.encode().ljust(8, b" ")

    start = time.perf_counter_ns()
    for _ in range(iterations):
        buf = struct.pack(SBE_FMT, 29, 1, 100, 1,
                          order_id, sym_bytes, side, quantity, 15025)
    sbe_encode_ns = (time.perf_counter_ns() - start) / iterations

    start = time.perf_counter_ns()
    for _ in range(iterations):
        px = struct.unpack_from("<q", buf, 29)[0]
    sbe_decode_ns = (time.perf_counter_ns() - start) / iterations

    sbe_size = len(buf)
    print(f"  Encode: {sbe_encode_ns:>8.0f} ns/msg")
    print(f"  Decode: {sbe_decode_ns:>8.0f} ns/msg  (single field read)")
    print(f"  Total:  {sbe_encode_ns + sbe_decode_ns:>8.0f} ns/msg")
    print(f"  Size:   {sbe_size} bytes")

    # --- Summary ---
    json_total = json_encode_ns + json_decode_ns
    fix_total = fix_encode_ns + fix_decode_ns
    sbe_total = sbe_encode_ns + sbe_decode_ns

    print(f"\n--- Summary ---")
    print(f"  +-------------------+----------+----------+----------+-------+")
    print(f"  | Format            | Encode   | Decode   | Total    | Size  |")
    print(f"  +-------------------+----------+----------+----------+-------+")
    print(f"  | JSON              | {json_encode_ns:>6.0f} ns | {json_decode_ns:>6.0f} ns | {json_total:>6.0f} ns | {json_size:>3} B |")
    print(f"  | FIX tag-value     | {fix_encode_ns:>6.0f} ns | {fix_decode_ns:>6.0f} ns | {fix_total:>6.0f} ns | {fix_size:>3} B |")
    print(f"  | SBE binary        | {sbe_encode_ns:>6.0f} ns | {sbe_decode_ns:>6.0f} ns | {sbe_total:>6.0f} ns | {sbe_size:>3} B |")
    print(f"  +-------------------+----------+----------+----------+-------+")

    if sbe_total > 0:
        print(f"\n  JSON is {json_total / sbe_total:.1f}x slower than SBE")
        print(f"  FIX  is {fix_total / sbe_total:.1f}x slower than SBE")
    print(f"\n  [HFT] On the hot path, these differences compound:")
    print(f"  At 10M messages/sec, saving 1000 ns/msg = 10 seconds of CPU per second.")
    print(f"  Binary encoding is not optional -- it is a hard requirement.")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Schema Evolution Simulation
# ---------------------------------------------------------------------------

def demo_5_schema_evolution():
    """Simulate schema evolution: v1 reader handles v2 messages and vice versa."""
    print("=" * 70)
    print("DEMO 5: SCHEMA EVOLUTION (V1 <-> V2 COMPATIBILITY)")
    print("=" * 70)

    # V1 schema: orderId(u64) + symbol(char[8]) + side(u8)
    # blockLength = 17
    V1_BODY_FORMAT = "<Q8sB"
    V1_BLOCK_LENGTH = struct.calcsize(V1_BODY_FORMAT)  # 17

    # V2 schema: orderId(u64) + symbol(char[8]) + side(u8) + quantity(u32) + price(i64)
    # blockLength = 29
    V2_BODY_FORMAT = "<Q8sBIq"
    V2_BLOCK_LENGTH = struct.calcsize(V2_BODY_FORMAT)  # 29

    print(f"\n  V1 schema: orderId + symbol + side")
    print(f"    blockLength = {V1_BLOCK_LENGTH} bytes")
    print(f"  V2 schema: orderId + symbol + side + quantity + price")
    print(f"    blockLength = {V2_BLOCK_LENGTH} bytes")

    # Encode a V1 message
    v1_header = struct.pack(SBE_HEADER_FORMAT, V1_BLOCK_LENGTH,
                            TEMPLATE_NEW_ORDER, SCHEMA_ID, SCHEMA_VERSION_V1)
    v1_body = struct.pack(V1_BODY_FORMAT, 111, b"TSLA    ", SIDE_BUY)
    v1_message = bytearray(v1_header + v1_body)

    # Encode a V2 message
    v2_header = struct.pack(SBE_HEADER_FORMAT, V2_BLOCK_LENGTH,
                            TEMPLATE_NEW_ORDER, SCHEMA_ID, SCHEMA_VERSION_V2)
    v2_body = struct.pack(V2_BODY_FORMAT, 222, b"NVDA    ", SIDE_SELL, 750, 95050)
    v2_message = bytearray(v2_header + v2_body)

    def read_message(buf, reader_version):
        """Read a message, handling version differences gracefully."""
        # Always read header first
        block_len, tmpl_id, sch_id, msg_version = struct.unpack_from(
            SBE_HEADER_FORMAT, buf, 0)
        body_off = SBE_HEADER_SIZE

        result = {"_version": msg_version, "_blockLength": block_len}

        # Fields common to all versions (V1 fields)
        result["orderId"] = struct.unpack_from("<Q", buf, body_off + 0)[0]
        sym = struct.unpack_from("8s", buf, body_off + 8)[0]
        result["symbol"] = sym.decode().strip()
        result["side"] = SIDE_NAMES.get(
            struct.unpack_from("<B", buf, body_off + 16)[0], "UNKNOWN")

        # V2 fields: only read if message has them AND reader knows about them
        if reader_version >= 2 and block_len >= V2_BLOCK_LENGTH:
            result["quantity"] = struct.unpack_from("<I", buf, body_off + 17)[0]
            px = struct.unpack_from("<q", buf, body_off + 21)[0]
            result["price"] = f"{px / 100:.2f}"
        elif reader_version >= 2:
            # Reader knows V2 fields but message is V1 -- use defaults
            result["quantity"] = 0
            result["price"] = "0.00 (default)"

        return result

    # Scenario 1: V1 reader reads V1 message
    print(f"\n--- Scenario 1: V1 Reader reads V1 Message ---")
    r = read_message(v1_message, reader_version=1)
    print(f"  orderId = {r['orderId']}")
    print(f"  symbol  = {r['symbol']}")
    print(f"  side    = {r['side']}")
    print(f"  Result: OK (exact match)")

    # Scenario 2: V1 reader reads V2 message (forward compatibility)
    print(f"\n--- Scenario 2: V1 Reader reads V2 Message (forward compat) ---")
    r = read_message(v2_message, reader_version=1)
    print(f"  orderId = {r['orderId']}")
    print(f"  symbol  = {r['symbol']}")
    print(f"  side    = {r['side']}")
    print(f"  Result: OK -- V1 reader only reads its known fields.")
    print(f"  The extra bytes (quantity, price) are ignored because the V1")
    print(f"  reader uses its own blockLength to determine what to read.")

    # Scenario 3: V2 reader reads V2 message
    print(f"\n--- Scenario 3: V2 Reader reads V2 Message ---")
    r = read_message(v2_message, reader_version=2)
    print(f"  orderId  = {r['orderId']}")
    print(f"  symbol   = {r['symbol']}")
    print(f"  side     = {r['side']}")
    print(f"  quantity = {r['quantity']}")
    print(f"  price    = {r['price']}")
    print(f"  Result: OK (exact match)")

    # Scenario 4: V2 reader reads V1 message (backward compatibility)
    print(f"\n--- Scenario 4: V2 Reader reads V1 Message (backward compat) ---")
    r = read_message(v1_message, reader_version=2)
    print(f"  orderId  = {r['orderId']}")
    print(f"  symbol   = {r['symbol']}")
    print(f"  side     = {r['side']}")
    print(f"  quantity = {r['quantity']}")
    print(f"  price    = {r['price']}")
    print(f"  Result: OK -- V2 reader detects shorter blockLength and uses")
    print(f"  default values for missing fields.")

    print(f"\n--- Schema Evolution Rules (SBE) ---")
    print(f"  1. New fields MUST be appended after existing fields")
    print(f"  2. Existing fields MUST NOT be removed or reordered")
    print(f"  3. blockLength grows as fields are added")
    print(f"  4. Old readers skip unknown trailing bytes")
    print(f"  5. New readers use defaults for fields absent in old messages")
    print(f"  6. The version field in the header signals which fields exist")
    print(f"\n  [HFT] Schema evolution must be handled without downtime.")
    print(f"  SBE's approach means old and new software can coexist during")
    print(f"  rolling deployments -- critical for 24/5 exchange operations.")
    print()


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
1. BINARY ENCODING ELIMINATES TEXT PARSING: SBE and FlatBuffers use fixed
   binary layouts, removing the need for tokenization, delimiter scanning,
   and string-to-number conversion that JSON and FIX tag-value require.
   In HFT, this cuts serialization latency from microseconds to nanoseconds.

2. ZERO-COPY MEANS NO DESERIALIZATION: With SBE and FlatBuffers, you read
   field values directly from the network receive buffer at computed offsets.
   No intermediate object construction, no memory allocation, no memcpy.
   In C/C++, reading a field is literally *(uint64_t*)(buf + offset).

3. SBE IS THE EXCHANGE STANDARD: CME, LME, Eurex, and MOEX use FIX/SBE
   for market data and order entry. Its fixed-layout, schema-driven design
   delivers the lowest possible encoding overhead. Every field has a
   compile-time-known offset -- no vtable indirection needed.

4. FLATBUFFERS TRADES SLIGHT OVERHEAD FOR FLEXIBILITY: The vtable adds one
   indirection per field access but enables richer schema evolution (fields
   can be absent, nested objects supported). Suitable for internal HFT
   systems where flexibility matters more than absolute minimum latency.

5. PROTOBUF IS NOT ZERO-COPY: Protocol Buffers require full deserialization
   into generated objects before field access. Varint encoding adds per-byte
   branching. Fine for logging, config, and control plane -- but never on
   the hot path of a latency-sensitive trading system.

6. SCHEMA EVOLUTION WITHOUT DOWNTIME: SBE appends new fields and uses the
   header version/blockLength to maintain backward and forward compatibility.
   FlatBuffers uses vtable entries (0 = absent). Both allow rolling upgrades
   in production -- essential for systems that cannot afford restarts.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demos = {
        "1": ("SBE message encoding", demo_1_sbe_encoding),
        "2": ("SBE message decoding (zero-copy)", demo_2_sbe_decoding),
        "3": ("FlatBuffers vtable simulation", demo_3_flatbuffers_vtable),
        "4": ("Encoding format benchmark", demo_4_encoding_benchmark),
        "5": ("Schema evolution simulation", demo_5_schema_evolution),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 46: SBE, FlatBuffers, and Zero-Copy Binary Encoding")
        print("-" * 55)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python day_46_sbe_flatbuffers.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - FIX Simple Binary Encoding (SBE) standard: the message schema,
#   message header, and fixed-layout, zero-copy wire encoding —
#   https://www.fixtrading.org/standards/sbe/
# - real-logic / aeron-io SBE: the reference codec generator, with a
#   wiki on schema versioning and low-latency usage —
#   https://github.com/aeron-io/simple-binary-encoding
# - FlatBuffers Internals: the exact wire layout — vtables, zero-copy field
#   access, and how offsets enable forward/backward-compatible evolution —
#   https://flatbuffers.dev/flatbuffers_internals.html
# =============================================================================
