"""
Exercise -- Day 47: Protocol Design Principles
================================================

Binary protocol design is one of the few places where a software engineer
at an HFT firm directly controls wire-level latency.  Every byte you add
to a header, every branch you introduce in the parser, every misaligned
field that straddles a cache line -- these choices compound across millions
of messages per second.  This exercise set walks through the core building
blocks: length-prefix framing, structured message headers with versioning,
schema evolution for zero-downtime upgrades, and empirical benchmarking of
binary vs text encodings.

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_47.py
    4. Solutions are at the bottom -- try before peeking!

Stdlib only -- no third-party packages required.

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why do HFT protocols overwhelmingly use length-prefix framing instead
    of delimiter-based framing?

    A) Length-prefix framing compresses the payload automatically
    B) Delimiter framing cannot handle payloads larger than 64 KB
    C) Length-prefix lets the receiver pre-allocate the exact buffer size,
       avoids per-byte scanning, and works with binary data without escaping
    D) Length-prefix framing is required by the TCP specification

Q2: You are designing an internal protocol between co-located strategy and
    gateway processes, both running on x86-64 Linux.  Which endianness
    should the wire format use?

    A) Big-endian, because it is the internet standard
    B) Little-endian, because both endpoints are x86 and no byte-swap is
       needed, saving CPU cycles on every field read/write
    C) Variable endianness negotiated per connection
    D) Endianness does not matter because struct.pack handles it

Q3: A version-2 reader receives a version-1 message that lacks a newly
    added timestamp field.  What is the correct protocol design response?

    A) Reject the message and close the connection
    B) Use the body length to detect the shorter payload and supply a
       default value (e.g., 0) for the missing field
    C) Attempt to read the field anyway; the extra bytes will be zero
    D) Request the sender to upgrade before continuing

Q4: What is the primary performance cost of misaligned fields in a
    binary protocol header on x86-64?

    A) The CPU raises a hardware fault and the OS must emulate the access
    B) The read may cross a cache-line boundary, causing two memory fetches
       instead of one -- measurable at millions of messages per second
    C) Misaligned fields cause TCP checksum errors
    D) The kernel rejects misaligned memory-mapped buffers

Q5: When benchmarking a binary (struct.pack) encoder against a JSON
    encoder for a fixed-schema market data message, which result is
    typical on CPython?

    A) JSON is faster because the C-extension json module is heavily
       optimized
    B) Both are approximately equal for small messages
    C) struct.pack is typically 5-15x faster for encode+decode because it
       performs direct memory copies with no parsing or string conversion
    D) The performance depends entirely on the Python version, not the
       encoding format

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: C -- Length-prefix framing avoids scanning every byte for a delimiter,
    eliminates the need for escape sequences in binary payloads, and lets
    the receiver allocate or select a buffer of exactly the right size
    before reading.  This removes branches from the hot path and enables
    zero-copy techniques.  Delimiters require O(N) scanning with a branch
    per byte, plus escaping overhead for binary data.

Q2: B -- On x86-64, native memory layout is little-endian.  Using
    little-endian on the wire means struct.pack('<...') writes fields
    directly without byte-swapping.  Big-endian (network byte order)
    would require an implicit bswap instruction on every multi-byte
    field.  Since both endpoints are controlled and guaranteed x86, the
    conversion is pure waste.

Q3: B -- The message header carries a body-length (or block-length)
    field.  A version-2 reader checks the length, sees it is shorter
    than expected for v2, and fills the missing timestamp with a
    documented default.  This is backward compatibility: new readers
    handle old messages gracefully.  The complementary case (old reader,
    new message) uses the length to skip unknown trailing bytes -- that
    is forward compatibility.

Q4: B -- x86-64 tolerates misaligned access in hardware, but if a
    4-byte or 8-byte read straddles two 64-byte cache lines, the CPU
    must fetch both lines.  At millions of messages per second the extra
    cache fetches are measurable.  Naturally aligning fields (N-byte
    field at an offset divisible by N) avoids this entirely.

Q5: C -- struct.pack/unpack compiles to a handful of MOV-equivalent
    operations: no tokenizing, no string-to-number conversion, no key
    lookup.  JSON must serialize keys as strings, quote values, parse
    on decode, and allocate Python objects for every field.  For a
    fixed-schema message of 30-40 bytes, struct is typically 5-15x
    faster on CPython in wall-clock benchmarks.
"""

import struct
import json
import time
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Length-Prefix Message Framer
# ============================================================================

def encode_message(payload: bytes) -> bytes:
    """
    Encode a single message using 4-byte big-endian length-prefix framing.

    The wire format is:
        [4 bytes: payload length, big-endian uint32][payload bytes]

    Args:
        payload: Raw bytes to frame.

    Returns:
        A bytes object containing the 4-byte length header followed by the
        payload.

    Example:
        encode_message(b"hello") -> b'\\x00\\x00\\x00\\x05hello'
    """
    # TODO: Pack the length of the payload as a 4-byte big-endian unsigned int.
    # TODO: Return the header concatenated with the payload.
    pass


def decode_stream(stream: bytes):
    """
    Decode a byte stream containing one or more length-prefixed messages.

    Read the 4-byte big-endian length header, then read exactly that many
    bytes of payload.  Repeat until the stream is exhausted.

    Args:
        stream: A bytes object containing concatenated length-prefixed
                messages.

    Returns:
        A list of bytes objects, one per decoded payload.
        If the stream ends with an incomplete header or payload, stop
        decoding and return whatever complete messages were found.
    """
    # TODO: Initialize an offset cursor at 0 and a results list.
    # TODO: While offset < len(stream):
    #       1. Check there are at least 4 bytes left for the header.
    #       2. Unpack the 4-byte big-endian length.
    #       3. Check there are enough bytes left for the payload.
    #       4. Slice out the payload and append to results.
    #       5. Advance offset past the payload.
    # TODO: Return the list of decoded payloads.
    pass


# ============================================================================
# Exercise 2: Protocol Message Builder
# ============================================================================

def build_message(msg_type: int, version: int, seq_no: int,
                  payload: bytes) -> bytes:
    """
    Build a binary protocol message with a structured header.

    Header layout (16 bytes, little-endian throughout):
        Offset  Size   Field
        0       2      magic       -- fixed value 0x4846 ("HF" in ASCII)
        2       1      version     -- protocol version (uint8)
        3       1      msg_type    -- message type identifier (uint8)
        4       4      seq_no      -- sequence number (uint32)
        8       4      timestamp   -- seconds since epoch, uint32,
                                      use int(time.time())
        12      4      body_length -- length of payload in bytes (uint32)

    The complete message is: header (16 bytes) + payload.

    Args:
        msg_type: Integer message type (0-255).
        version:  Protocol version (0-255).
        seq_no:   Sequence number (unsigned 32-bit).
        payload:  Raw bytes for the message body.

    Returns:
        A bytes object of length 16 + len(payload).
    """
    # TODO: Define the magic bytes as 0x4846.
    # TODO: Capture current timestamp with int(time.time()).
    # TODO: Pack the header fields in little-endian order using struct.pack.
    #       Format: '<HBBI II' -- magic(H) version(B) msg_type(B) seq_no(I)
    #                             timestamp(I) body_length(I)
    # TODO: Return header + payload.
    pass


def parse_message(data: bytes):
    """
    Parse a binary protocol message produced by build_message().

    Args:
        data: Raw bytes of at least 16 bytes (header) + body_length.

    Returns:
        A dict with keys:
            'magic', 'version', 'msg_type', 'seq_no', 'timestamp',
            'body_length', 'payload'
        The payload value is a bytes object.

    Raises:
        ValueError: If data is shorter than 16 bytes, or the magic does not
                    match 0x4846, or the body is truncated.
    """
    # TODO: Verify data is at least 16 bytes; raise ValueError otherwise.
    # TODO: Unpack the 16-byte header (little-endian).
    # TODO: Verify magic == 0x4846; raise ValueError on mismatch.
    # TODO: Extract the payload from data[16 : 16 + body_length].
    # TODO: Verify payload length matches body_length; raise ValueError if
    #       truncated.
    # TODO: Return the dict.
    pass


# ============================================================================
# Exercise 3: Schema Versioning Simulator
# ============================================================================

class VersionedCodec:
    """
    Encode and decode order messages across two schema versions.

    Both versions share a common header (little-endian):
        Offset  Size  Field
        0       2     magic         (0x4846)
        2       1     version       (1 or 2)
        3       1     msg_type      (always 1 = NewOrder)
        4       4     body_length   (uint32)

    Header total: 8 bytes.

    V1 body (21 bytes, little-endian):
        Offset  Size  Field
        0       8     symbol      (8-byte ASCII, null-padded)
        8       8     price       (uint64, price in hundredths of a cent)
        16      4     quantity    (uint32)
        20      1     side        (uint8, 1=Buy 2=Sell)

    V2 body (29 bytes, extends V1):
        0-20    same as V1
        21      8     timestamp   (uint64, nanoseconds since epoch)

    Backward compatibility: a V2 reader encountering a V1 message (shorter
    body) fills timestamp with 0.

    Forward compatibility: a V1 reader encountering a V2 message ignores
    trailing bytes beyond offset 21 (uses body_length to skip).

    Implement encode_v1, encode_v2, and decode_any.
    """

    HEADER_FMT = "<HBBI"      # magic(2) + version(1) + msg_type(1) + body_length(4)
    HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 8

    V1_BODY_FMT = "<8sQIB"    # symbol(8) + price(8) + quantity(4) + side(1)
    V1_BODY_SIZE = struct.calcsize(V1_BODY_FMT)  # 21

    V2_BODY_FMT = "<8sQIBQ"   # V1 fields + timestamp(8)
    V2_BODY_SIZE = struct.calcsize(V2_BODY_FMT)  # 29

    MAGIC = 0x4846
    MSG_NEW_ORDER = 1

    def encode_v1(self, symbol: str, price: int, quantity: int, side: int) -> bytes:
        """
        Encode a V1 NewOrder message.

        Args:
            symbol:   Ticker string (max 8 ASCII chars).
            price:    Price in hundredths of a cent (uint64).
            quantity: Order quantity (uint32).
            side:     1 for Buy, 2 for Sell (uint8).

        Returns:
            bytes -- the complete framed message (header + body).
        """
        # TODO: Encode symbol to 8 bytes (ASCII, right-pad with null).
        # TODO: Pack the V1 body.
        # TODO: Pack the header with version=1 and body_length = len(body).
        # TODO: Return header + body.
        pass

    def encode_v2(self, symbol: str, price: int, quantity: int,
                  side: int, timestamp: int) -> bytes:
        """
        Encode a V2 NewOrder message (V1 fields + timestamp).

        Args:
            symbol, price, quantity, side: same as V1.
            timestamp: Nanoseconds since epoch (uint64).

        Returns:
            bytes -- the complete framed message (header + body).
        """
        # TODO: Same as encode_v1 but use V2_BODY_FMT and version=2.
        pass

    def decode_any(self, data: bytes) -> dict:
        """
        Decode a message of any version.

        Returns:
            dict with keys: 'version', 'symbol', 'price', 'quantity',
            'side', 'timestamp'.
            For V1 messages, timestamp defaults to 0.

        Raises:
            ValueError on bad magic or truncated data.
        """
        # TODO: Unpack the header; verify magic.
        # TODO: Unpack V1 fields from the body (always present).
        # TODO: If body_length >= V2_BODY_SIZE, also unpack the timestamp.
        #       Otherwise set timestamp = 0.
        # TODO: Return the dict with stripped symbol string.
        pass


# ============================================================================
# Exercise 4: Protocol Performance Benchmark
# ============================================================================

def benchmark_encoding(iterations: int = 50_000):
    """
    Compare the performance of length-prefix binary encoding (struct) versus
    delimiter-based text encoding (json) for a fixed-schema market data
    message.

    Test message fields:
        symbol    = "AAPL"
        price     = 15023       (hundredths of a cent)
        quantity  = 100
        side      = 1           (Buy)
        timestamp = 1719600000

    Binary encoding (struct):
        Format '<8sQIBQ' -- symbol(8) + price(u64) + quantity(u32)
                            + side(u8) + timestamp(u64)
        Each iteration: struct.pack + struct.unpack (round-trip).

    Text encoding (json):
        json.dumps of a dict with the same fields, then json.loads.

    Args:
        iterations: Number of encode+decode round-trips per method.

    Returns:
        A dict with keys:
            'binary_seconds'  -- wall time for struct round-trips
            'text_seconds'    -- wall time for JSON round-trips
            'binary_msg_size' -- size of one struct-packed message (bytes)
            'text_msg_size'   -- size of one JSON-encoded message (bytes)
            'speedup'         -- text_seconds / binary_seconds
    """
    # TODO: Define the struct format string and the JSON dict.
    # TODO: Time `iterations` of struct.pack + struct.unpack.
    # TODO: Time `iterations` of json.dumps + json.loads.
    # TODO: Compute message sizes and speedup ratio.
    # TODO: Return the results dict.
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================


# -- Solution 1: Length-Prefix Message Framer --------------------------------

def _solution_encode_message(payload: bytes) -> bytes:
    """Length-prefix encode a single message (4-byte BE header)."""
    header = struct.pack("!I", len(payload))
    return header + payload


def _solution_decode_stream(stream: bytes):
    """Decode a stream of 4-byte-length-prefixed messages."""
    messages = []
    offset = 0
    while offset < len(stream):
        # Need at least 4 bytes for the header.
        if offset + 4 > len(stream):
            break
        (length,) = struct.unpack("!I", stream[offset:offset + 4])
        offset += 4
        # Need `length` bytes for the payload.
        if offset + length > len(stream):
            break
        messages.append(stream[offset:offset + length])
        offset += length
    return messages


# -- Solution 2: Protocol Message Builder ------------------------------------

_SOL_HDR_FMT = "<HBBIII"      # magic(2) + version(1) + msg_type(1) + seq_no(4)
                                # + timestamp(4) + body_length(4) = 16 bytes
_SOL_HDR_SIZE = struct.calcsize(_SOL_HDR_FMT)  # 16


def _solution_build_message(msg_type: int, version: int, seq_no: int,
                            payload: bytes) -> bytes:
    """Build a protocol message with a 16-byte LE header."""
    magic = 0x4846
    timestamp = int(time.time())
    header = struct.pack(
        _SOL_HDR_FMT,
        magic,
        version,
        msg_type,
        seq_no,
        timestamp,
        len(payload),
    )
    return header + payload


def _solution_parse_message(data: bytes) -> dict:
    """Parse a protocol message and return a dict of header fields + payload."""
    if len(data) < _SOL_HDR_SIZE:
        raise ValueError(
            f"Data too short for header: {len(data)} < {_SOL_HDR_SIZE}"
        )
    magic, version, msg_type, seq_no, timestamp, body_length = struct.unpack(
        _SOL_HDR_FMT, data[:_SOL_HDR_SIZE]
    )
    if magic != 0x4846:
        raise ValueError(f"Bad magic: 0x{magic:04X}, expected 0x4846")
    payload = data[_SOL_HDR_SIZE:_SOL_HDR_SIZE + body_length]
    if len(payload) < body_length:
        raise ValueError(
            f"Truncated body: expected {body_length}, got {len(payload)}"
        )
    return {
        "magic": magic,
        "version": version,
        "msg_type": msg_type,
        "seq_no": seq_no,
        "timestamp": timestamp,
        "body_length": body_length,
        "payload": payload,
    }


# -- Solution 3: Schema Versioning Simulator ---------------------------------

class _SolutionVersionedCodec:
    """Reference implementation of the versioned order codec."""

    HEADER_FMT = "<HBBI"
    HEADER_SIZE = struct.calcsize(HEADER_FMT)

    V1_BODY_FMT = "<8sQIB"
    V1_BODY_SIZE = struct.calcsize(V1_BODY_FMT)

    V2_BODY_FMT = "<8sQIBQ"
    V2_BODY_SIZE = struct.calcsize(V2_BODY_FMT)

    MAGIC = 0x4846
    MSG_NEW_ORDER = 1

    def encode_v1(self, symbol, price, quantity, side):
        sym = symbol.encode("ascii").ljust(8, b"\x00")[:8]
        body = struct.pack(self.V1_BODY_FMT, sym, price, quantity, side)
        header = struct.pack(
            self.HEADER_FMT,
            self.MAGIC,
            1,                    # version
            self.MSG_NEW_ORDER,
            len(body),
        )
        return header + body

    def encode_v2(self, symbol, price, quantity, side, timestamp):
        sym = symbol.encode("ascii").ljust(8, b"\x00")[:8]
        body = struct.pack(
            self.V2_BODY_FMT, sym, price, quantity, side, timestamp
        )
        header = struct.pack(
            self.HEADER_FMT,
            self.MAGIC,
            2,                    # version
            self.MSG_NEW_ORDER,
            len(body),
        )
        return header + body

    def decode_any(self, data):
        if len(data) < self.HEADER_SIZE:
            raise ValueError("Data too short for header")
        magic, version, msg_type, body_length = struct.unpack(
            self.HEADER_FMT, data[:self.HEADER_SIZE]
        )
        if magic != self.MAGIC:
            raise ValueError(f"Bad magic: 0x{magic:04X}")

        body = data[self.HEADER_SIZE:self.HEADER_SIZE + body_length]
        if len(body) < self.V1_BODY_SIZE:
            raise ValueError("Body too short for V1 fields")

        sym_raw, price, quantity, side = struct.unpack(
            self.V1_BODY_FMT, body[:self.V1_BODY_SIZE]
        )

        timestamp = 0
        if body_length >= self.V2_BODY_SIZE:
            (timestamp,) = struct.unpack_from(
                "<Q", body, self.V1_BODY_SIZE
            )

        return {
            "version": version,
            "symbol": sym_raw.rstrip(b"\x00").decode("ascii"),
            "price": price,
            "quantity": quantity,
            "side": side,
            "timestamp": timestamp,
        }


# -- Solution 4: Protocol Performance Benchmark ------------------------------

def _solution_benchmark_encoding(iterations=50_000):
    """Benchmark struct (binary) vs JSON (text) encode+decode."""

    BINARY_FMT = "<8sQIBQ"
    symbol_bytes = b"AAPL\x00\x00\x00\x00"
    price = 15023
    quantity = 100
    side = 1
    timestamp = 1719600000

    msg_dict = {
        "symbol": "AAPL",
        "price": price,
        "quantity": quantity,
        "side": side,
        "timestamp": timestamp,
    }

    # -- Binary (struct) round-trip --
    start = time.perf_counter()
    for _ in range(iterations):
        encoded = struct.pack(
            BINARY_FMT, symbol_bytes, price, quantity, side, timestamp
        )
        struct.unpack(BINARY_FMT, encoded)
    binary_seconds = time.perf_counter() - start

    # -- Text (JSON) round-trip --
    start = time.perf_counter()
    for _ in range(iterations):
        encoded_json = json.dumps(msg_dict)
        json.loads(encoded_json)
    text_seconds = time.perf_counter() - start

    binary_msg_size = struct.calcsize(BINARY_FMT)
    text_msg_size = len(json.dumps(msg_dict))
    speedup = text_seconds / binary_seconds if binary_seconds > 0 else float("inf")

    return {
        "binary_seconds": binary_seconds,
        "text_seconds": text_seconds,
        "binary_msg_size": binary_msg_size,
        "text_msg_size": text_msg_size,
        "speedup": speedup,
    }


# ============================================================================
# Test Harness
# ============================================================================

def run_tests():
    print("=" * 65)
    print("  Day 47: Protocol Design Principles -- Tests")
    print("=" * 65)

    passed = 0
    failed = 0

    def check(name, condition, detail=""):
        nonlocal passed, failed
        if condition:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            msg = f"  [FAIL] {name}"
            if detail:
                msg += f" -- {detail}"
            print(msg)

    def check_close(name, got, expected, rel_tol=0.01):
        nonlocal passed, failed
        if got is not None and abs(got - expected) <= rel_tol * max(abs(expected), 1):
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name}: expected ~{expected}, got {got}")

    # ------------------------------------------------------------------
    # Exercise 1: Length-Prefix Message Framer
    # ------------------------------------------------------------------
    print("\n--- Exercise 1: Length-Prefix Message Framer ---")

    enc = encode_message
    dec = decode_stream
    # Fall back to solution if not implemented.
    try:
        result = enc(b"test")
        if result is None:
            raise TypeError
    except (TypeError, NotImplementedError):
        enc = _solution_encode_message
        dec = _solution_decode_stream
        print("  (using solution)")

    # Test single message round-trip.
    payload = b"NewOrder:AAPL:100:150.25"
    framed = enc(payload)
    check(
        "Single message size",
        len(framed) == 4 + len(payload),
        f"expected {4 + len(payload)}, got {len(framed)}",
    )
    # Verify header holds correct length.
    (hdr_len,) = struct.unpack("!I", framed[:4])
    check("Header length value", hdr_len == len(payload),
          f"expected {len(payload)}, got {hdr_len}")

    # Test multi-message stream decode.
    messages = [b"hello", b"world", b"\x00\x01\x02\xff", b""]
    stream = b"".join(enc(m) for m in messages)
    decoded = dec(stream)
    check("Multi-message decode count", len(decoded) == len(messages),
          f"expected {len(messages)}, got {len(decoded)}")
    check("Multi-message round-trip", decoded == messages)

    # Test partial stream resilience (truncated payload).
    partial = enc(b"full message") + struct.pack("!I", 100) + b"short"
    decoded_partial = dec(partial)
    check("Partial stream stops cleanly", len(decoded_partial) == 1,
          f"expected 1 complete message, got {len(decoded_partial)}")

    # Test empty payload.
    empty_framed = enc(b"")
    check("Empty payload size", len(empty_framed) == 4)
    decoded_empty = dec(empty_framed)
    check("Empty payload decode", decoded_empty == [b""])

    # ------------------------------------------------------------------
    # Exercise 2: Protocol Message Builder
    # ------------------------------------------------------------------
    print("\n--- Exercise 2: Protocol Message Builder ---")

    build = build_message
    parse = parse_message
    try:
        result = build(1, 1, 1, b"x")
        if result is None:
            raise TypeError
    except (TypeError, NotImplementedError):
        build = _solution_build_message
        parse = _solution_parse_message
        print("  (using solution)")

    # Build and parse a message.
    body = b"AAPL\x00\x00\x00\x00" + struct.pack("<QIB", 15023, 100, 1)
    msg = build(msg_type=1, version=2, seq_no=42, payload=body)
    check("Message total size", len(msg) == 16 + len(body),
          f"expected {16 + len(body)}, got {len(msg)}")

    parsed = parse(msg)
    check("Parsed magic", parsed["magic"] == 0x4846,
          f"expected 0x4846, got 0x{parsed['magic']:04X}")
    check("Parsed version", parsed["version"] == 2)
    check("Parsed msg_type", parsed["msg_type"] == 1)
    check("Parsed seq_no", parsed["seq_no"] == 42)
    check("Parsed body_length", parsed["body_length"] == len(body))
    check("Parsed payload", parsed["payload"] == body)

    # Verify error on bad magic.
    bad_data = bytearray(msg)
    bad_data[0] = 0xFF
    bad_data[1] = 0xFF
    try:
        parse(bytes(bad_data))
        check("Bad magic raises ValueError", False, "no exception raised")
    except ValueError:
        check("Bad magic raises ValueError", True)

    # Verify error on truncated data.
    try:
        parse(b"\x00" * 10)
        check("Short data raises ValueError", False, "no exception raised")
    except ValueError:
        check("Short data raises ValueError", True)

    # ------------------------------------------------------------------
    # Exercise 3: Schema Versioning Simulator
    # ------------------------------------------------------------------
    print("\n--- Exercise 3: Schema Versioning Simulator ---")

    codec = VersionedCodec()
    try:
        result = codec.encode_v1("TEST", 100, 10, 1)
        if result is None:
            raise TypeError
    except (TypeError, NotImplementedError, AttributeError):
        codec = _SolutionVersionedCodec()
        print("  (using solution)")

    # Encode V1 and decode.
    v1_msg = codec.encode_v1("AAPL", 15023, 100, 1)
    v1_decoded = codec.decode_any(v1_msg)
    check("V1 decode symbol", v1_decoded["symbol"] == "AAPL")
    check("V1 decode price", v1_decoded["price"] == 15023)
    check("V1 decode quantity", v1_decoded["quantity"] == 100)
    check("V1 decode side", v1_decoded["side"] == 1)
    check("V1 decode timestamp defaults to 0", v1_decoded["timestamp"] == 0)
    check("V1 decode version", v1_decoded["version"] == 1)

    # Encode V2 and decode.
    ts = 1719600000000000000
    v2_msg = codec.encode_v2("MSFT", 31050, 200, 2, ts)
    v2_decoded = codec.decode_any(v2_msg)
    check("V2 decode symbol", v2_decoded["symbol"] == "MSFT")
    check("V2 decode price", v2_decoded["price"] == 31050)
    check("V2 decode quantity", v2_decoded["quantity"] == 200)
    check("V2 decode side", v2_decoded["side"] == 2)
    check("V2 decode timestamp", v2_decoded["timestamp"] == ts)
    check("V2 decode version", v2_decoded["version"] == 2)

    # Verify V2 message is 8 bytes longer than V1.
    check(
        "V2 wire size = V1 + 8",
        len(v2_msg) == len(v1_msg) + 8,
        f"V1={len(v1_msg)}, V2={len(v2_msg)}, diff={len(v2_msg) - len(v1_msg)}",
    )

    # Forward compat: V1-sized body_length read by a V2 reader.
    check("Backward compat (V2 reader, V1 msg) timestamp=0",
          codec.decode_any(v1_msg)["timestamp"] == 0)

    # Bad magic should raise.
    corrupted = bytearray(v1_msg)
    corrupted[0] = 0x00
    corrupted[1] = 0x00
    try:
        codec.decode_any(bytes(corrupted))
        check("Corrupted magic raises ValueError", False)
    except ValueError:
        check("Corrupted magic raises ValueError", True)

    # ------------------------------------------------------------------
    # Exercise 4: Protocol Performance Benchmark
    # ------------------------------------------------------------------
    print("\n--- Exercise 4: Protocol Performance Benchmark ---")

    bench = benchmark_encoding
    try:
        result = bench(iterations=100)
        if result is None:
            raise TypeError
    except (TypeError, NotImplementedError):
        bench = _solution_benchmark_encoding
        print("  (using solution)")

    # Run a short benchmark for validation (full benchmark below for display).
    quick = bench(iterations=1000)
    check("Benchmark returns binary_seconds",
          "binary_seconds" in quick and quick["binary_seconds"] > 0)
    check("Benchmark returns text_seconds",
          "text_seconds" in quick and quick["text_seconds"] > 0)
    check("Benchmark returns binary_msg_size",
          "binary_msg_size" in quick and quick["binary_msg_size"] > 0)
    check("Benchmark returns text_msg_size",
          "text_msg_size" in quick and quick["text_msg_size"] > 0)
    check("Benchmark speedup > 1 (binary faster than JSON)",
          "speedup" in quick and quick["speedup"] > 1.0,
          f"speedup={quick.get('speedup')}")

    # Full benchmark for display.
    print("\n  Running full benchmark (50,000 iterations)...")
    full = bench(iterations=50_000)
    print(f"    Binary (struct):  {full['binary_seconds']:.4f}s  "
          f"({full['binary_msg_size']} bytes/msg)")
    print(f"    Text   (JSON):    {full['text_seconds']:.4f}s  "
          f"({full['text_msg_size']} bytes/msg)")
    print(f"    Speedup:          {full['speedup']:.1f}x")
    print(f"    Binary is {full['text_msg_size'] / full['binary_msg_size']:.1f}x "
          f"more compact on the wire")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print(f"\n{'=' * 65}")
    print(f"  Results: {passed} passed, {failed} failed")
    print(f"{'=' * 65}")


if __name__ == "__main__":
    run_tests()
