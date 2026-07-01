"""
Exercise Day 43: WebSocket Protocol Internals
=============================================

WebSockets provide full-duplex communication over a single TCP connection.
Unlike HTTP request-response, WebSockets allow both client and server to
send messages at any time after the initial handshake.

This exercise covers the core mechanics that matter for low-latency systems:
- The HTTP Upgrade handshake and key derivation
- Binary frame format parsing and construction
- Control frames (ping/pong) for connection health monitoring
- Message fragmentation for streaming large payloads

In HFT contexts, WebSocket feeds deliver market data with lower overhead
than repeated HTTP polling. Understanding the wire format lets you build
custom parsers that skip generic library overhead and shave microseconds.

Instructions:
1. Work through the quiz questions first to test your knowledge.
2. Implement each exercise function following the docstring specification.
3. Compare your implementations against the solutions.
4. Run this file to see the solutions in action.

Dependencies: Python stdlib only (struct, hashlib, base64, os, time)
"""

import struct
import hashlib
import base64
import os
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# QUIZ SECTION
# ============================================================================

QUIZ = """
Q1: During the WebSocket opening handshake, the client sends an HTTP request
    with which header to initiate the protocol upgrade?

    A) Upgrade: websocket and Connection: Keep-Alive
    B) Upgrade: websocket and Connection: Upgrade
    C) Protocol: websocket and Connection: Upgrade
    D) Upgrade: ws and Connection: Upgrade


Q2: A WebSocket frame's first byte contains two fields. What are they?

    A) Opcode (4 bits) and payload length (4 bits)
    B) FIN bit (1 bit) and opcode (7 bits)
    C) FIN bit (1 bit), RSV bits (3 bits), and opcode (4 bits)
    D) Mask bit (1 bit), RSV bits (3 bits), and opcode (4 bits)


Q3: Which opcode value indicates a binary data frame?

    A) 0x0 (continuation)
    B) 0x1 (text)
    C) 0x2 (binary)
    D) 0x8 (close)


Q4: According to RFC 6455, which direction MUST apply masking to frames?

    A) Server to client only
    B) Client to server only
    C) Both directions
    D) Neither direction; masking is optional


Q5: When a WebSocket endpoint receives a Ping frame, what is the correct
    response according to the protocol?

    A) Send a Pong frame with empty payload
    B) Send a Pong frame with the same Application Data as the Ping
    C) Send a Ping frame back with the same payload
    D) Send a Close frame to acknowledge the health check
"""


# ============================================================================
# QUIZ ANSWERS
# ============================================================================

QUIZ_ANSWERS = """
Q1: B) Upgrade: websocket and Connection: Upgrade

    The client sends an HTTP/1.1 GET request with both "Upgrade: websocket"
    and "Connection: Upgrade" headers. The server responds with 101 Switching
    Protocols if it accepts. The Connection header must be "Upgrade" (not
    Keep-Alive) to signal the protocol switch.


Q2: C) FIN bit (1 bit), RSV bits (3 bits), and opcode (4 bits)

    Byte 0 layout: [FIN][RSV1][RSV2][RSV3][OPCODE x 4]
    The FIN bit indicates whether this is the final fragment. The three RSV
    bits are reserved for extensions (e.g., permessage-deflate uses RSV1).
    The opcode identifies the frame type.


Q3: C) 0x2 (binary)

    Opcode 0x0 is continuation, 0x1 is text (UTF-8), 0x2 is binary.
    Control frames: 0x8 is close, 0x9 is ping, 0xA is pong.
    In HFT feeds, binary frames carry protobuf or flatbuffer-encoded
    market data for minimal serialization overhead.


Q4: B) Client to server only

    RFC 6455 Section 5.3 mandates that all frames from client to server
    MUST be masked. Server-to-client frames MUST NOT be masked. This
    asymmetry exists to prevent cache poisoning attacks on intermediary
    proxies, not for encryption.


Q5: B) Send a Pong frame with the same Application Data as the Ping

    RFC 6455 Section 5.5.3: "A Pong frame sent in response to a Ping
    frame must have identical Application Data as found in the Ping frame
    being replied to." The payload echo allows the sender to match pongs
    to specific pings for latency measurement.
"""


# ============================================================================
# CONSTANTS
# ============================================================================

WEBSOCKET_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-5AB5DC76B97E"

# Opcodes
OPCODE_CONTINUATION = 0x0
OPCODE_TEXT = 0x1
OPCODE_BINARY = 0x2
OPCODE_CLOSE = 0x8
OPCODE_PING = 0x9
OPCODE_PONG = 0xA

OPCODE_NAMES = {
    OPCODE_CONTINUATION: "CONTINUATION",
    OPCODE_TEXT: "TEXT",
    OPCODE_BINARY: "BINARY",
    OPCODE_CLOSE: "CLOSE",
    OPCODE_PING: "PING",
    OPCODE_PONG: "PONG",
}


# ============================================================================
# EXERCISES
# ============================================================================

def exercise_1(client_key: str) -> str:
    """
    WebSocket Key/Accept Calculator

    During the opening handshake, the server must prove it received the
    client's Sec-WebSocket-Key by computing the Sec-WebSocket-Accept value.

    Algorithm (RFC 6455 Section 4.2.2):
    1. Concatenate the client_key with the magic GUID:
       "258EAFA5-E914-47DA-95CA-5AB5DC76B97E"
    2. Compute the SHA-1 hash of the concatenated string.
    3. Base64-encode the 20-byte SHA-1 digest.
    4. Return the base64-encoded string.

    Args:
        client_key: The value of the Sec-WebSocket-Key header (base64 string).

    Returns:
        The computed Sec-WebSocket-Accept value (base64 string).

    Example:
        client_key = "dGhlIHNhbXBsZSBub25jZQ=="
        result = "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="  (from RFC 6455)
    """
    # TODO: Implement the WebSocket accept key derivation
    pass


def exercise_2(data: bytes) -> dict:
    """
    WebSocket Frame Parser

    Parse a raw WebSocket frame from bytes and extract all header fields
    plus the unmasked payload.

    Frame wire format (RFC 6455 Section 5.2):
        Byte 0: [FIN:1][RSV1:1][RSV2:1][RSV3:1][OPCODE:4]
        Byte 1: [MASK:1][PAYLOAD_LEN:7]

        If PAYLOAD_LEN == 126: next 2 bytes are the actual length (uint16 big-endian)
        If PAYLOAD_LEN == 127: next 8 bytes are the actual length (uint64 big-endian)

        If MASK == 1: next 4 bytes are the masking key
        Remaining bytes: payload data (XOR with masking key if masked)

    Args:
        data: Raw bytes of a complete WebSocket frame.

    Returns:
        Dictionary with keys:
            "fin": bool
            "opcode": int
            "masked": bool
            "payload_length": int
            "masking_key": bytes or None
            "payload": bytes (unmasked)
    """
    # TODO: Parse the frame header, extract length, unmask payload
    pass


def exercise_3(opcode: int, payload: bytes, mask: bool = True) -> bytes:
    """
    WebSocket Frame Builder

    Construct a WebSocket frame from components. If masking is requested,
    generate a random 4-byte masking key and apply it to the payload.

    Build the frame according to RFC 6455 Section 5.2:
    1. Set byte 0: FIN=1 (single frame), RSV=000, opcode as given.
    2. Set byte 1: MASK bit, then encode payload length:
       - Length <= 125: store directly in 7-bit field
       - Length <= 65535: set 7-bit field to 126, then 2-byte big-endian length
       - Otherwise: set 7-bit field to 127, then 8-byte big-endian length
    3. If masking: append 4-byte random masking key, then XOR payload.
    4. Append the (possibly masked) payload.

    Args:
        opcode: Frame opcode (e.g., OPCODE_TEXT, OPCODE_BINARY).
        payload: The payload bytes to include.
        mask: Whether to mask the payload (True for client frames).

    Returns:
        The complete frame as bytes.
    """
    # TODO: Build a valid WebSocket frame
    pass


def exercise_4() -> dict:
    """
    Ping/Pong Handler

    Implement a stateful handler that:
    1. Creates ping frames with a timestamp-based payload for latency tracking.
    2. Processes incoming ping frames and generates the correct pong response.
    3. Processes incoming pong frames and calculates round-trip latency.

    Return a dictionary with three callables:
        "create_ping": callable() -> bytes
            Generate a ping frame. The payload should encode the current
            time (as 8-byte double, big-endian) so the pong response can
            be used to measure latency.

        "handle_ping": callable(frame_bytes: bytes) -> bytes
            Parse an incoming ping frame and return a pong frame with the
            same payload (as required by RFC 6455).

        "handle_pong": callable(frame_bytes: bytes) -> float
            Parse an incoming pong frame, extract the timestamp from the
            payload, and return the round-trip time in milliseconds.

    Returns:
        Dict with keys "create_ping", "handle_ping", "handle_pong".
    """
    # TODO: Implement ping/pong handler with latency tracking
    pass


def exercise_5(payload: bytes, max_fragment_size: int,
               opcode: int = OPCODE_TEXT, mask: bool = False) -> list:
    """
    Message Fragmenter

    Split a large message into multiple WebSocket frames using fragmentation.

    Fragmentation rules (RFC 6455 Section 5.4):
    - First fragment: FIN=0, opcode = original opcode (e.g., TEXT or BINARY)
    - Middle fragments: FIN=0, opcode = 0x0 (CONTINUATION)
    - Final fragment: FIN=1, opcode = 0x0 (CONTINUATION)
    - If the message fits in one frame: FIN=1, opcode = original opcode

    Args:
        payload: Full message payload bytes.
        max_fragment_size: Maximum payload size per fragment.
        opcode: Opcode for the message (TEXT or BINARY).
        mask: Whether to mask frames.

    Returns:
        List of frame bytes (each element is a complete WebSocket frame).
    """
    # TODO: Fragment a message into properly formed WebSocket frames
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(client_key: str) -> str:
    """Compute Sec-WebSocket-Accept from Sec-WebSocket-Key."""
    combined = client_key + WEBSOCKET_MAGIC_GUID
    sha1_digest = hashlib.sha1(combined.encode("ascii")).digest()
    accept_value = base64.b64encode(sha1_digest).decode("ascii")
    return accept_value


def _unmask_payload(masking_key: bytes, masked_data: bytes) -> bytes:
    """Apply XOR unmasking to payload data. Used by solutions 2-5."""
    unmasked = bytearray(len(masked_data))
    for i in range(len(masked_data)):
        unmasked[i] = masked_data[i] ^ masking_key[i % 4]
    return bytes(unmasked)


def solution_2(data: bytes) -> dict:
    """Parse a WebSocket frame from raw bytes."""
    offset = 0

    # Byte 0: FIN + RSV + opcode
    byte0 = data[offset]
    offset += 1
    fin = bool(byte0 & 0x80)
    opcode = byte0 & 0x0F

    # Byte 1: MASK + payload length
    byte1 = data[offset]
    offset += 1
    masked = bool(byte1 & 0x80)
    payload_length = byte1 & 0x7F

    # Extended payload length
    if payload_length == 126:
        payload_length = struct.unpack("!H", data[offset:offset + 2])[0]
        offset += 2
    elif payload_length == 127:
        payload_length = struct.unpack("!Q", data[offset:offset + 8])[0]
        offset += 8

    # Masking key
    masking_key = None
    if masked:
        masking_key = data[offset:offset + 4]
        offset += 4

    # Payload
    raw_payload = data[offset:offset + payload_length]
    if masked and masking_key:
        payload = _unmask_payload(masking_key, raw_payload)
    else:
        payload = raw_payload

    return {
        "fin": fin,
        "opcode": opcode,
        "masked": masked,
        "payload_length": payload_length,
        "masking_key": masking_key,
        "payload": payload,
    }


def _build_frame(fin: bool, opcode: int, payload: bytes,
                 mask: bool) -> bytes:
    """Build a WebSocket frame. Shared helper for solutions 3-5."""
    frame = bytearray()

    # Byte 0: FIN + opcode
    byte0 = opcode
    if fin:
        byte0 |= 0x80
    frame.append(byte0)

    # Byte 1: MASK bit + payload length encoding
    length = len(payload)
    if length <= 125:
        byte1 = length
        if mask:
            byte1 |= 0x80
        frame.append(byte1)
    elif length <= 65535:
        byte1 = 126
        if mask:
            byte1 |= 0x80
        frame.append(byte1)
        frame.extend(struct.pack("!H", length))
    else:
        byte1 = 127
        if mask:
            byte1 |= 0x80
        frame.append(byte1)
        frame.extend(struct.pack("!Q", length))

    # Masking key + masked payload
    if mask:
        masking_key = os.urandom(4)
        frame.extend(masking_key)
        frame.extend(_unmask_payload(masking_key, payload))
    else:
        frame.extend(payload)

    return bytes(frame)


def solution_3(opcode: int, payload: bytes, mask: bool = True) -> bytes:
    """Build a single WebSocket frame (FIN=1)."""
    return _build_frame(fin=True, opcode=opcode, payload=payload, mask=mask)


def solution_4() -> dict:
    """Ping/pong handler with latency measurement."""

    def create_ping() -> bytes:
        timestamp = time.monotonic()
        payload = struct.pack("!d", timestamp)
        return _build_frame(fin=True, opcode=OPCODE_PING,
                            payload=payload, mask=False)

    def handle_ping(frame_bytes: bytes) -> bytes:
        parsed = solution_2(frame_bytes)
        if parsed["opcode"] != OPCODE_PING:
            raise ValueError("Expected PING frame, got opcode 0x{:X}".format(
                parsed["opcode"]))
        return _build_frame(fin=True, opcode=OPCODE_PONG,
                            payload=parsed["payload"], mask=False)

    def handle_pong(frame_bytes: bytes) -> float:
        parsed = solution_2(frame_bytes)
        if parsed["opcode"] != OPCODE_PONG:
            raise ValueError("Expected PONG frame, got opcode 0x{:X}".format(
                parsed["opcode"]))
        sent_time = struct.unpack("!d", parsed["payload"])[0]
        rtt_ms = (time.monotonic() - sent_time) * 1000.0
        return rtt_ms

    return {
        "create_ping": create_ping,
        "handle_ping": handle_ping,
        "handle_pong": handle_pong,
    }


def solution_5(payload: bytes, max_fragment_size: int,
               opcode: int = OPCODE_TEXT, mask: bool = False) -> list:
    """Fragment a message into multiple WebSocket frames."""
    if max_fragment_size <= 0:
        raise ValueError("max_fragment_size must be positive")

    total = len(payload)
    if total == 0:
        return [_build_frame(fin=True, opcode=opcode, payload=b"", mask=mask)]

    fragments = []
    offset = 0
    first = True

    while offset < total:
        chunk = payload[offset:offset + max_fragment_size]
        remaining = total - offset - len(chunk)
        is_final = (remaining == 0)

        if first:
            frame_opcode = opcode
            first = False
        else:
            frame_opcode = OPCODE_CONTINUATION

        fragments.append(
            _build_frame(fin=is_final, opcode=frame_opcode,
                         payload=chunk, mask=mask)
        )
        offset += len(chunk)

    return fragments


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("=" * 70)
    print("Day 43: WebSocket Protocol Internals")
    print("=" * 70)

    # --- Solution 1: Key/Accept calculation ---
    print("\n--- Solution 1: WebSocket Key/Accept Calculator ---")
    # RFC 6455 test vector
    test_key = "dGhlIHNhbXBsZSBub25jZQ=="
    expected_accept = "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
    result = solution_1(test_key)
    print("Client key:      {}".format(test_key))
    print("Computed accept:  {}".format(result))
    print("Expected accept:  {}".format(expected_accept))
    print("Match: {}".format(result == expected_accept))

    # Additional key
    random_key = base64.b64encode(os.urandom(16)).decode("ascii")
    print("\nRandom client key: {}".format(random_key))
    print("Computed accept:   {}".format(solution_1(random_key)))

    # --- Solution 2: Frame parser ---
    print("\n--- Solution 2: Frame Parser ---")
    # Build a known frame manually: unmasked text "Hello"
    raw_frame = bytes([0x81, 0x05]) + b"Hello"
    parsed = solution_2(raw_frame)
    print("Unmasked text frame for 'Hello':")
    print("  FIN={}, opcode=0x{:X} ({}), masked={}, length={}, payload={}".format(
        parsed["fin"], parsed["opcode"],
        OPCODE_NAMES.get(parsed["opcode"], "UNKNOWN"),
        parsed["masked"], parsed["payload_length"],
        parsed["payload"]))

    # Build a masked frame manually
    mask_key = b"\x37\xfa\x21\x3d"
    payload_raw = b"Hello"
    masked_payload = _unmask_payload(mask_key, payload_raw)
    raw_masked = bytes([0x81, 0x85]) + mask_key + masked_payload
    parsed2 = solution_2(raw_masked)
    print("\nMasked text frame for 'Hello':")
    print("  FIN={}, opcode=0x{:X}, masked={}, masking_key={}, payload={}".format(
        parsed2["fin"], parsed2["opcode"], parsed2["masked"],
        parsed2["masking_key"].hex(), parsed2["payload"]))

    # --- Solution 3: Frame builder ---
    print("\n--- Solution 3: Frame Builder ---")
    # Build and then parse to verify round-trip
    frame = solution_3(OPCODE_TEXT, b"Market data feed active", mask=False)
    parsed3 = solution_2(frame)
    print("Built unmasked TEXT frame:")
    print("  Frame bytes (hex): {}...".format(frame[:20].hex()))
    print("  Parsed payload: {}".format(parsed3["payload"].decode("utf-8")))

    frame_masked = solution_3(OPCODE_BINARY, b"\x01\x02\x03\x04", mask=True)
    parsed4 = solution_2(frame_masked)
    print("\nBuilt masked BINARY frame:")
    print("  Frame bytes (hex): {}".format(frame_masked.hex()))
    print("  Parsed payload (hex): {}".format(parsed4["payload"].hex()))
    print("  Round-trip match: {}".format(parsed4["payload"] == b"\x01\x02\x03\x04"))

    # Extended length (16-bit)
    big_payload = b"X" * 300
    frame_big = solution_3(OPCODE_TEXT, big_payload, mask=False)
    parsed5 = solution_2(frame_big)
    print("\n16-bit length frame (300 bytes payload):")
    print("  Header bytes (hex): {}".format(frame_big[:4].hex()))
    print("  Parsed length: {}".format(parsed5["payload_length"]))

    # --- Solution 4: Ping/Pong handler ---
    print("\n--- Solution 4: Ping/Pong Handler ---")
    handler = solution_4()

    ping_frame = handler["create_ping"]()
    ping_parsed = solution_2(ping_frame)
    print("Created PING frame:")
    print("  Opcode: 0x{:X} ({})".format(
        ping_parsed["opcode"], OPCODE_NAMES.get(ping_parsed["opcode"])))
    print("  Payload length: {} bytes (timestamp)".format(
        ping_parsed["payload_length"]))

    pong_frame = handler["handle_ping"](ping_frame)
    pong_parsed = solution_2(pong_frame)
    print("\nGenerated PONG response:")
    print("  Opcode: 0x{:X} ({})".format(
        pong_parsed["opcode"], OPCODE_NAMES.get(pong_parsed["opcode"])))
    print("  Payload matches ping: {}".format(
        pong_parsed["payload"] == ping_parsed["payload"]))

    # Simulate latency measurement
    ping2 = handler["create_ping"]()
    time.sleep(0.005)  # 5ms simulated latency
    rtt = handler["handle_pong"](solution_2(ping2)["payload"]
                                  .join([b""])  # no-op, just for clarity
                                  if False else
                                  _build_frame(True, OPCODE_PONG,
                                               solution_2(ping2)["payload"],
                                               False))
    print("\nLatency measurement (5ms simulated):")
    print("  Measured RTT: {:.3f} ms".format(rtt))

    # --- Solution 5: Message fragmenter ---
    print("\n--- Solution 5: Message Fragmenter ---")
    message = b"The quick brown fox jumps over the lazy dog"
    fragments = solution_5(message, max_fragment_size=15)
    print("Original message: '{}' ({} bytes)".format(
        message.decode(), len(message)))
    print("Fragment size: 15 bytes")
    print("Number of fragments: {}".format(len(fragments)))

    reassembled = bytearray()
    for i, frag in enumerate(fragments):
        parsed_frag = solution_2(frag)
        reassembled.extend(parsed_frag["payload"])
        print("  Fragment {}: FIN={}, opcode=0x{:X} ({}), payload='{}'".format(
            i, parsed_frag["fin"], parsed_frag["opcode"],
            OPCODE_NAMES.get(parsed_frag["opcode"], "UNKNOWN"),
            parsed_frag["payload"].decode("utf-8")))

    print("\nReassembled: '{}'".format(reassembled.decode("utf-8")))
    print("Match: {}".format(bytes(reassembled) == message))

    # Single-frame case (no fragmentation needed)
    small = b"Hi"
    small_frags = solution_5(small, max_fragment_size=100)
    small_parsed = solution_2(small_frags[0])
    print("\nSingle-frame case ('Hi', max=100):")
    print("  Fragments: {}, FIN={}, opcode=0x{:X}".format(
        len(small_frags), small_parsed["fin"], small_parsed["opcode"]))

    print("\n" + "=" * 70)
    print("All solutions executed successfully.")
    print("=" * 70)


if __name__ == "__main__":
    main()
