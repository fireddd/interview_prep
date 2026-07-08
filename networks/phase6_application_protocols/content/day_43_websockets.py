"""
================================================================================
DAY 43 - WEBSOCKETS: FULL-DUPLEX COMMUNICATION OVER HTTP
================================================================================

Phase 6: Application Protocols | WebSocket Protocol (RFC 6455)

================================================================================
SECTION 1: WEBSOCKET MOTIVATION -- WHY NOT JUST HTTP?
================================================================================

HTTP is request-response: the client speaks, the server answers, then silence.
For real-time data (market data feeds, order status updates), this is painful:

    HTTP Polling (naive):
    +--------+         +--------+
    | Client | GET /px | Server |
    |        |-------->|        |
    |        |<--------|  200   |   price = 100.50
    |        |  sleep  |        |
    |        | GET /px |        |
    |        |-------->|        |
    |        |<--------|  200   |   price = 100.50  (same -- wasted!)
    |        |  sleep  |        |
    |        | GET /px |        |
    |        |-------->|        |
    |        |<--------|  200   |   price = 100.52  (finally changed)
    +--------+         +--------+

    Problems:
    - Wasted bandwidth on repeated headers (~800 bytes per request)
    - Latency = polling interval (miss events between polls)
    - Server load from thousands of clients polling

    WebSocket (full-duplex):
    +--------+  HTTP 101 Upgrade  +--------+
    | Client |===================>| Server |
    |        |<====================|        |   Upgrade confirmed
    |        |                     |        |
    |        |<---- price=100.50 --|        |   Server pushes instantly
    |        |<---- price=100.52 --|        |   No polling needed
    |        |---- buy 10 @ mkt ->|        |   Client sends anytime
    |        |<---- fill confirm --|        |   Server responds instantly
    +--------+                     +--------+

    Single TCP connection, bidirectional, minimal framing overhead (2-14 bytes).

HFT RELEVANCE:
    Every major crypto exchange uses WebSocket for market data:
    - Binance: wss://stream.binance.com:9443/ws/<stream>
    - Coinbase: wss://ws-feed.exchange.coinbase.com
    - FTX (historical): wss://ftx.com/ws/
    - Kraken: wss://ws.kraken.com

    Traditional exchanges (CME, NYSE) use proprietary protocols (FAST, ITCH)
    for lowest latency, but WebSocket is the standard for crypto and many
    retail/institutional APIs.

    Latency comparison for crypto market data:
    +---------------------+-------------------+
    | Method              | Typical Latency   |
    +---------------------+-------------------+
    | REST polling (1s)   | 500ms average     |
    | REST polling (100ms)| 50ms average      |
    | WebSocket push      | 1-10ms            |
    | Colocation + raw TCP| <1ms              |
    +---------------------+-------------------+

INTERVIEW: Q/A
    Q: Why did WebSocket emerge rather than using raw TCP sockets from
       the browser?
    A: Browsers enforce the same-origin policy and cannot open raw TCP
       connections for security reasons. WebSocket piggybacks on HTTP
       (port 80/443) to traverse firewalls and proxies, then upgrades
       to a persistent bidirectional channel. It also gets TLS for free
       via wss:// on port 443.

    Q: How does WebSocket compare to Server-Sent Events (SSE)?
    A: SSE is unidirectional (server -> client only), uses text/event-stream
       over a long-lived HTTP response. WebSocket is bidirectional and
       supports binary data. For market data (read-heavy), SSE can work,
       but WebSocket is preferred when the client also needs to send
       (subscriptions, order placement).

================================================================================
SECTION 2: THE UPGRADE HANDSHAKE (HTTP 101 SWITCHING PROTOCOLS)
================================================================================

WebSocket starts as a normal HTTP request with special headers:

    Client Request:
    +---------------------------------------------------------------+
    | GET /ws/btcusdt@trade HTTP/1.1                                |
    | Host: stream.binance.com                                      |
    | Upgrade: websocket                                            |
    | Connection: Upgrade                                           |
    | Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==                  |
    | Sec-WebSocket-Version: 13                                     |
    | Origin: https://www.binance.com                               |
    +---------------------------------------------------------------+

    Server Response:
    +---------------------------------------------------------------+
    | HTTP/1.1 101 Switching Protocols                              |
    | Upgrade: websocket                                            |
    | Connection: Upgrade                                           |
    | Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=           |
    +---------------------------------------------------------------+

The Sec-WebSocket-Key / Accept handshake prevents cache poisoning:

    1. Client generates a random 16-byte nonce, base64-encodes it
       -> Sec-WebSocket-Key

    2. Server concatenates with the magic GUID:
       key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    3. Server computes SHA-1 hash, base64-encodes the result
       -> Sec-WebSocket-Accept

    4. Client verifies the Accept value matches its own computation

    This does NOT provide authentication or encryption -- it only proves
    the server understands the WebSocket protocol (not a confused HTTP proxy).

    Computation flow:
    +-----------------------+
    | Client nonce (16B)    |
    | base64 encode         |
    +-----------+-----------+
                |
                v
    +-----------------------+     +-------------------------------+
    | Sec-WebSocket-Key     | + = | "258EAFA5-E914-47DA-95CA-..." |
    +-----------+-----------+     +---------------+---------------+
                |                                 |
                +----------------+----------------+
                                 |
                                 v
                    +------------------------+
                    | SHA-1 hash             |
                    | base64 encode          |
                    +------------------------+
                                 |
                                 v
                    +------------------------+
                    | Sec-WebSocket-Accept    |
                    +------------------------+

INTERVIEW: Q/A
    Q: Why does the WebSocket handshake use SHA-1 if SHA-1 is broken?
    A: The SHA-1 here is NOT used for security. It is a simple proof that
       the server parsed the WebSocket-specific header. Actual security
       comes from TLS (wss://). The magic GUID is a fixed string chosen
       to be unlikely to collide with any existing protocol.

    Q: Can a WebSocket connection go through an HTTP proxy?
    A: Yes, via the CONNECT method. The client asks the proxy to tunnel
       to the target, then performs the WebSocket upgrade over the tunnel.
       Some older proxies may not support this, which is why wss:// on
       port 443 is preferred (looks like normal HTTPS to the proxy).

================================================================================
SECTION 3: WEBSOCKET FRAME FORMAT
================================================================================

After the handshake, communication happens via FRAMES, not raw bytes:

     0                   1                   2                   3
     0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
    +-+-+-+-+-------+-+-------------+-------------------------------+
    |F|R|R|R| opcode|M| Payload len |    Extended payload length    |
    |I|S|S|S| (4)   |A|     (7)     |           (16/64)             |
    |N|V|V|V|       |S|             |   (if payload len==126/127)   |
    | |1|2|3|       |K|             |                               |
    +-+-+-+-+-------+-+-------------+ - - - - - - - - - - - - - - -+
    |    Extended payload length continued, if payload len == 127   |
    + - - - - - - - - - - - - - - -+-------------------------------+
    |                               | Masking-key, if MASK set to 1 |
    +-------------------------------+-------------------------------+
    |          Masking-key (continued)       |   Payload Data       |
    +----------------------------------------+                      |
    :                   Payload Data continued ...                   :
    +---------------------------------------------------------------+

    FIN (1 bit):  1 = final fragment, 0 = more fragments follow
    RSV1-3:       Reserved for extensions (permessage-deflate uses RSV1)
    Opcode (4 bits):
        0x0 = Continuation frame
        0x1 = Text frame (UTF-8)
        0x2 = Binary frame
        0x8 = Close
        0x9 = Ping
        0xA = Pong

    MASK (1 bit): 1 = payload is masked (client -> server MUST mask)
    Payload length:
        0-125:   actual length
        126:     following 2 bytes are the actual length (uint16)
        127:     following 8 bytes are the actual length (uint64)

    Masking key (4 bytes, if MASK=1):
        transformed_octet[i] = original_octet[i] XOR masking_key[i % 4]

Frame sizes by payload length:

    +------------------+-------------------+---------------------+
    | Payload Size     | Header Overhead   | Total Frame         |
    +------------------+-------------------+---------------------+
    | 0-125 bytes      | 2 bytes (+ 4 mask)| 6-131 bytes         |
    | 126-65535 bytes  | 4 bytes (+ 4 mask)| 10-65543 bytes      |
    | 65536+ bytes     | 10 bytes (+ 4 mask)| 14+ bytes          |
    +------------------+-------------------+---------------------+

    Compare to HTTP: each request/response carries ~800 bytes of headers.
    A WebSocket text frame with a 20-byte JSON price update costs just
    26 bytes total (2 header + 4 mask + 20 payload). That is 97% less
    overhead than HTTP polling.

HFT RELEVANCE:
    For market data, every byte matters at scale. A typical crypto exchange
    sends 10,000-100,000 messages/second across all streams. At 800 bytes
    overhead per HTTP request vs 6 bytes for WebSocket framing, the
    bandwidth savings are enormous:
        HTTP:      100K msg/s * 800B = 80 MB/s overhead
        WebSocket: 100K msg/s * 6B   = 0.6 MB/s overhead

INTERVIEW: Q/A
    Q: Why must the client mask frames but not the server?
    A: To prevent cache poisoning attacks on intermediary proxies. Without
       masking, an attacker could craft WebSocket payloads that look like
       valid HTTP responses, poisoning proxy caches. The masking XOR is
       trivial to compute (no security benefit) -- it just makes the byte
       stream unpredictable to confused proxies. Server frames are unmasked
       because the attack vector is client -> proxy direction only.

    Q: What is the maximum WebSocket frame size?
    A: Theoretically 2^63 bytes (the 64-bit length field). In practice,
       implementations cap it (e.g., 64KB-1MB) to prevent memory exhaustion.
       For HFT, messages are small (JSON price ticks are typically <1KB).

================================================================================
SECTION 4: CONTROL FRAMES (PING, PONG, CLOSE)
================================================================================

Control frames manage the connection lifecycle:

    Ping/Pong (heartbeat):
    +--------+     Ping (opcode 0x9)     +--------+
    | Client |-------------------------->| Server |
    |        |<--------------------------+        |
    +--------+     Pong (opcode 0xA)     +--------+

    - Either side can send Ping; receiver MUST respond with Pong
    - Pong MUST echo back the Ping's payload data
    - Used to detect dead connections (especially through NAT/firewalls)
    - Typical interval: 30 seconds (Binance uses 3-minute keepalive)

    Close handshake:
    +--------+   Close (opcode 0x8)    +--------+
    | Client |------------------------>| Server |
    |        |    status=1000 (normal) |        |
    |        |<------------------------+        |
    +--------+   Close (opcode 0x8)    +--------+
                 status=1000 (normal)

    Close frame payload: 2-byte status code + optional UTF-8 reason

    Common close codes:
    +------+---------------------------+
    | Code | Meaning                   |
    +------+---------------------------+
    | 1000 | Normal closure            |
    | 1001 | Going away (server shut)  |
    | 1002 | Protocol error            |
    | 1003 | Unsupported data type     |
    | 1006 | Abnormal (no close frame) |
    | 1008 | Policy violation          |
    | 1009 | Message too big           |
    | 1011 | Unexpected server error   |
    +------+---------------------------+

    Control frame rules:
    - MUST NOT be fragmented (FIN must be 1)
    - Payload MUST be 125 bytes or less
    - MAY be injected between fragments of a data message

HFT RELEVANCE:
    Exchange WebSocket connections drop silently (network blips, server
    restarts). Missing a connection drop means missing market data --
    potentially trading on stale prices. HFT systems:
    - Send Ping frames every 5-10 seconds (more aggressive than default)
    - Track Pong response times as latency indicators
    - Maintain hot-standby connections for instant failover
    - Log Pong latency histograms to detect network degradation

INTERVIEW: Q/A
    Q: What happens if a WebSocket peer receives a Ping while sending a
       fragmented message?
    A: Control frames (Ping, Pong, Close) can be interleaved between data
       fragments. The receiver processes the control frame immediately and
       continues assembling the fragmented message. This is explicitly
       allowed by RFC 6455 Section 5.4.

    Q: How do you detect a half-open WebSocket connection?
    A: Send periodic Pings. If no Pong returns within a timeout, consider
       the connection dead. TCP keepalive alone is insufficient because it
       operates at the kernel level with long default intervals (often 2
       hours). Application-level Ping/Pong gives faster detection.

================================================================================
SECTION 5: DATA FRAMES AND FRAGMENTATION
================================================================================

Data frames carry the actual payload:

    Text frame (opcode 0x1): payload MUST be valid UTF-8
    Binary frame (opcode 0x2): arbitrary bytes

    Fragmentation splits a large message across multiple frames:

    Single message, 3 fragments:
    +------------------+------------------+------------------+
    | Frame 1          | Frame 2          | Frame 3          |
    | FIN=0            | FIN=0            | FIN=1            |
    | opcode=0x1 (text)| opcode=0x0 (cont)| opcode=0x0 (cont)|
    | "Hello "         | "Wor"            | "ld!"            |
    +------------------+------------------+------------------+

    Reassembled message: "Hello World!"

    Rules:
    - First fragment: opcode = text (0x1) or binary (0x2), FIN=0
    - Continuation fragments: opcode = 0x0, FIN=0
    - Final fragment: opcode = 0x0, FIN=1
    - Control frames CAN be injected between data fragments
    - Fragments MUST arrive in order (TCP guarantees this)

HFT RELEVANCE:
    Fragmentation is rare in HFT because messages are small. However,
    when subscribing to full L2 order book snapshots (e.g., Binance depth
    stream at startup), the initial snapshot can be 100KB+, which may
    arrive fragmented. Your parser must handle this correctly or you
    miss the initial book state.

================================================================================
SECTION 6: BACKPRESSURE AND FLOW CONTROL
================================================================================

Backpressure occurs when one side produces data faster than the other
side can consume it:

    Fast Producer          Slow Consumer
    +--------+    +---------------------------+    +--------+
    |        |--->| TCP Send Buffer           |--->|        |
    | Server |    | [msg][msg][msg][msg][FULL] |    | Client |
    |        |    +---------------------------+    |  slow  |
    +--------+                                     | parse  |
                                                   +--------+

    When the TCP send buffer fills:
    1. send() blocks (blocking mode) or returns EAGAIN (non-blocking)
    2. The TCP window closes (receiver advertises window=0)
    3. The sender MUST stop or buffer internally

    WebSocket does NOT have its own flow control -- it relies on TCP:

    +-----------------------------------------------------------+
    |  Application Layer      |  WebSocket frames               |
    +-----------------------------------------------------------+
    |  Transport Layer        |  TCP flow control (window size)  |
    +-----------------------------------------------------------+

    Backpressure strategies for HFT WebSocket clients:
    +---------------------------+----------------------------------+
    | Strategy                  | Trade-off                        |
    +---------------------------+----------------------------------+
    | Drop old messages         | Always have latest price, lose   |
    |                           | history (common for L1 data)     |
    +---------------------------+----------------------------------+
    | Ring buffer (fixed size)  | Bounded memory, predictable      |
    |                           | latency, lose oldest data        |
    +---------------------------+----------------------------------+
    | Unbounded queue           | No data loss but OOM risk under  |
    |                           | burst conditions                 |
    +---------------------------+----------------------------------+
    | Conflation                | Merge updates (e.g., keep only   |
    |                           | latest price per symbol)         |
    +---------------------------+----------------------------------+

INTERVIEW: Q/A
    Q: Your WebSocket client is falling behind on market data messages.
       How do you handle this in an HFT system?
    A: Use a conflation strategy: maintain a latest-price map per symbol.
       When a new price arrives, overwrite the old one. The trading logic
       always reads the latest value. This ensures bounded memory and the
       strategy always sees current prices, even if it skips intermediate
       ticks. For order book updates (which are sequential), you CANNOT
       conflate -- you must process in order or request a snapshot reset.

    Q: How does TCP backpressure interact with WebSocket?
    A: WebSocket has no flow control of its own. When the TCP receive
       window fills, the sender's TCP stack stops transmitting. The
       sender's application sees send() blocking or returning EAGAIN.
       The sender must decide to buffer, drop, or slow down. This is
       a transport-layer mechanism -- WebSocket just rides on top.

================================================================================
SECTION 7: WEBSOCKET EXTENSIONS (PERMESSAGE-DEFLATE)
================================================================================

Extensions are negotiated during the handshake:

    Client: Sec-WebSocket-Extensions: permessage-deflate
    Server: Sec-WebSocket-Extensions: permessage-deflate

    permessage-deflate (RFC 7692):
    - Compresses message payloads using the DEFLATE algorithm
    - RSV1 bit is set to 1 on compressed frames
    - Can share compression context across messages (sliding window)
    - Typical compression ratio for JSON market data: 60-80%

    +---------------------------------------------------+
    | Without compression:                              |
    | {"symbol":"BTCUSDT","price":"42150.50","qty":"1"}  |
    | = 52 bytes                                        |
    +---------------------------------------------------+
    | With permessage-deflate:                          |
    | [compressed bytes]                                |
    | ~ 30 bytes (42% savings)                          |
    +---------------------------------------------------+

    Over thousands of messages with similar structure, the sliding window
    context makes compression even more effective (repeated field names
    are nearly free).

HFT CAVEAT:
    Compression adds CPU overhead and latency (deflate/inflate per message).
    Most HFT systems DISABLE permessage-deflate and accept the bandwidth
    cost in exchange for lower, more predictable latency. The CPU cycles
    spent compressing could be spent on trading logic.

    Latency impact:
    +----------------------------+------------------+
    | Mode                       | Per-message cost  |
    +----------------------------+------------------+
    | No compression             | ~0 us             |
    | permessage-deflate         | 5-50 us           |
    | permessage-deflate + ctx   | 2-20 us (amort.)  |
    +----------------------------+------------------+

================================================================================
SECTION 8: WEBSOCKET SECURITY
================================================================================

    wss:// = WebSocket over TLS (analogous to HTTPS)

    +--------+  TLS Handshake  +--------+
    | Client |================>| Server |
    |        |  WS Upgrade     |        |
    |        |================>|        |
    |        |  101 Switch     |        |
    |        |<================|        |
    |        |  Encrypted WS   |        |
    |        |<===============>|        |
    +--------+                 +--------+

    Security considerations:
    1. Origin checking: Server validates the Origin header to prevent
       cross-site WebSocket hijacking (CSWSH)
    2. Authentication: Typically via token in the URL query string or
       first message (HTTP auth headers are NOT available after upgrade)
    3. Rate limiting: Protect against message flooding
    4. Input validation: WebSocket payloads are untrusted input

    Crypto exchange authentication pattern:
    +----------------------------------------------------------+
    | 1. REST API: POST /api/v3/userDataStream                 |
    |    -> returns listenKey                                   |
    | 2. WebSocket: wss://stream.binance.com/ws/<listenKey>    |
    |    -> authenticated stream using the listen key           |
    +----------------------------------------------------------+

INTERVIEW: Q/A
    Q: How do you authenticate a WebSocket connection?
    A: Common approaches: (1) Pass a token in the URL query string
       during the upgrade request (e.g., wss://host/ws?token=xxx).
       (2) Send an authentication message as the first frame after
       connection. (3) Use cookies set during a prior HTTP login.
       Most crypto exchanges use approach (1) with a listen key
       obtained via REST API.

    Q: What is cross-site WebSocket hijacking?
    A: An attacker's webpage initiates a WebSocket connection to a
       target server. The browser includes the user's cookies
       automatically. If the server does not validate the Origin
       header, it accepts the connection, giving the attacker access
       to the user's data stream. Mitigation: always check the Origin
       header against an allowlist.

================================================================================
END OF THEORY -- DEMOS BELOW
================================================================================
"""

import hashlib
import base64
import struct
import os
import time
import collections


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

WEBSOCKET_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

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


def _separator(title):
    """Print a demo section separator."""
    print()
    print("=" * 72)
    print(f"  {title}")
    print("=" * 72)
    print()


# ===========================================================================
# DEMO 1: WebSocket Upgrade Handshake Construction
# ===========================================================================

def demo_1_upgrade_handshake():
    """Construct and validate a WebSocket upgrade handshake."""
    _separator("DEMO 1: WebSocket Upgrade Handshake Construction")

    # Step 1: Generate a random 16-byte nonce (client key)
    nonce = os.urandom(16)
    client_key = base64.b64encode(nonce).decode("ascii")
    print(f"[1] Generated random nonce (16 bytes): {nonce.hex()}")
    print(f"    Base64-encoded Sec-WebSocket-Key:   {client_key}")

    # Step 2: Build the HTTP upgrade request
    request_lines = [
        "GET /ws/btcusdt@trade HTTP/1.1",
        "Host: stream.binance.com:9443",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {client_key}",
        "Sec-WebSocket-Version: 13",
        "Origin: https://www.binance.com",
    ]
    request = "\r\n".join(request_lines) + "\r\n\r\n"

    print(f"\n[2] HTTP Upgrade Request:")
    print("    " + "-" * 60)
    for line in request_lines:
        print(f"    {line}")
    print("    " + "-" * 60)

    # Step 3: Compute the expected server Accept value
    accept_input = client_key + WEBSOCKET_MAGIC_GUID
    sha1_hash = hashlib.sha1(accept_input.encode("ascii")).digest()
    expected_accept = base64.b64encode(sha1_hash).decode("ascii")

    print(f"\n[3] Server-side Accept computation:")
    print(f"    Input:  {client_key} + <MAGIC_GUID>")
    print(f"    SHA-1:  {sha1_hash.hex()}")
    print(f"    Base64: {expected_accept}")

    # Step 4: Build the server response
    response_lines = [
        "HTTP/1.1 101 Switching Protocols",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Accept: {expected_accept}",
    ]

    print(f"\n[4] HTTP Upgrade Response:")
    print("    " + "-" * 60)
    for line in response_lines:
        print(f"    {line}")
    print("    " + "-" * 60)

    # Step 5: Client verification
    verify_input = client_key + WEBSOCKET_MAGIC_GUID
    verify_hash = hashlib.sha1(verify_input.encode("ascii")).digest()
    verify_accept = base64.b64encode(verify_hash).decode("ascii")
    match = verify_accept == expected_accept

    print(f"\n[5] Client verification:")
    print(f"    Computed Accept: {verify_accept}")
    print(f"    Received Accept: {expected_accept}")
    print(f"    Match: {match}")
    print()
    print("    The handshake is complete. The connection is now upgraded")
    print("    from HTTP to WebSocket. All subsequent communication uses")
    print("    WebSocket frames, not HTTP.")

    # Demonstrate with the well-known test vector from RFC 6455
    print(f"\n[RFC 6455 test vector]")
    rfc_key = "dGhlIHNhbXBsZSBub25jZQ=="
    rfc_input = rfc_key + WEBSOCKET_MAGIC_GUID
    rfc_hash = hashlib.sha1(rfc_input.encode("ascii")).digest()
    rfc_accept = base64.b64encode(rfc_hash).decode("ascii")
    print(f"    Key:    {rfc_key}")
    print(f"    Accept: {rfc_accept}")
    print(f"    Expected: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
    print(f"    Match: {rfc_accept == 's3pPLMBiTxaQ9kYGzzhZRbK+xOo='}")


# ===========================================================================
# DEMO 2: WebSocket Frame Parsing
# ===========================================================================

def _build_raw_frame(fin, opcode, mask, payload):
    """Build a raw WebSocket frame for testing purposes."""
    first_byte = (fin << 7) | (opcode & 0x0F)
    mask_bit = 1 if mask else 0
    payload_len = len(payload)

    if payload_len <= 125:
        second_byte = (mask_bit << 7) | payload_len
        header = struct.pack("!BB", first_byte, second_byte)
    elif payload_len <= 65535:
        second_byte = (mask_bit << 7) | 126
        header = struct.pack("!BBH", first_byte, second_byte, payload_len)
    else:
        second_byte = (mask_bit << 7) | 127
        header = struct.pack("!BBQ", first_byte, second_byte, payload_len)

    if mask:
        masking_key = os.urandom(4)
        masked_payload = bytearray(payload)
        for i in range(len(masked_payload)):
            masked_payload[i] ^= masking_key[i % 4]
        return header + masking_key + bytes(masked_payload)
    else:
        return header + payload


def _parse_frame(data):
    """Parse a WebSocket frame from raw bytes. Returns a dict with frame info."""
    if len(data) < 2:
        return None, 0

    first_byte = data[0]
    second_byte = data[1]

    fin = (first_byte >> 7) & 1
    rsv1 = (first_byte >> 6) & 1
    rsv2 = (first_byte >> 5) & 1
    rsv3 = (first_byte >> 4) & 1
    opcode = first_byte & 0x0F

    mask_flag = (second_byte >> 7) & 1
    payload_len = second_byte & 0x7F

    offset = 2

    if payload_len == 126:
        if len(data) < offset + 2:
            return None, 0
        payload_len = struct.unpack("!H", data[offset:offset + 2])[0]
        offset += 2
    elif payload_len == 127:
        if len(data) < offset + 8:
            return None, 0
        payload_len = struct.unpack("!Q", data[offset:offset + 8])[0]
        offset += 8

    masking_key = None
    if mask_flag:
        if len(data) < offset + 4:
            return None, 0
        masking_key = data[offset:offset + 4]
        offset += 4

    if len(data) < offset + payload_len:
        return None, 0

    payload = bytearray(data[offset:offset + payload_len])
    if mask_flag and masking_key:
        for i in range(len(payload)):
            payload[i] ^= masking_key[i % 4]

    total_consumed = offset + payload_len

    return {
        "fin": fin,
        "rsv1": rsv1,
        "rsv2": rsv2,
        "rsv3": rsv3,
        "opcode": opcode,
        "opcode_name": OPCODE_NAMES.get(opcode, f"UNKNOWN(0x{opcode:X})"),
        "masked": bool(mask_flag),
        "payload_length": payload_len,
        "masking_key": masking_key,
        "payload": bytes(payload),
        "header_size": offset,
        "total_size": total_consumed,
    }, total_consumed


def demo_2_frame_parsing():
    """Parse various WebSocket frames and display their structure."""
    _separator("DEMO 2: WebSocket Frame Parsing")

    test_cases = [
        ("Small text (unmasked, server->client)",
         _build_raw_frame(1, OPCODE_TEXT, False,
                          b'{"price":"42150.50"}')),
        ("Small text (masked, client->server)",
         _build_raw_frame(1, OPCODE_TEXT, True,
                          b'{"subscribe":"btcusdt@trade"}')),
        ("Medium payload (300 bytes, 2-byte length)",
         _build_raw_frame(1, OPCODE_BINARY, False, os.urandom(300))),
        ("Large payload (70000 bytes, 8-byte length)",
         _build_raw_frame(1, OPCODE_BINARY, False, os.urandom(70000))),
        ("Ping frame",
         _build_raw_frame(1, OPCODE_PING, False, b"keepalive")),
        ("Close frame (normal closure)",
         _build_raw_frame(1, OPCODE_CLOSE, False,
                          struct.pack("!H", 1000) + b"Normal closure")),
    ]

    for name, raw in test_cases:
        frame, consumed = _parse_frame(raw)
        if frame is None:
            print(f"  [{name}]: PARSE FAILED")
            continue

        print(f"  [{name}]")
        print(f"    Raw bytes (first 20): {raw[:20].hex()}")
        print(f"    FIN={frame['fin']}  opcode=0x{frame['opcode']:X} "
              f"({frame['opcode_name']})  masked={frame['masked']}")
        print(f"    Payload length: {frame['payload_length']}  "
              f"Header size: {frame['header_size']}  "
              f"Total frame: {frame['total_size']} bytes")

        if frame["masked"] and frame["masking_key"]:
            print(f"    Masking key: {frame['masking_key'].hex()}")

        # Show payload preview for small text frames
        if frame["opcode"] in (OPCODE_TEXT, OPCODE_PING) and frame["payload_length"] < 200:
            print(f"    Payload: {frame['payload'].decode('utf-8', errors='replace')}")
        elif frame["opcode"] == OPCODE_CLOSE and frame["payload_length"] >= 2:
            code = struct.unpack("!H", frame["payload"][:2])[0]
            reason = frame["payload"][2:].decode("utf-8", errors="replace")
            print(f"    Close code: {code}  Reason: {reason}")

        overhead_pct = (frame["header_size"] / frame["total_size"]) * 100
        print(f"    Overhead: {overhead_pct:.1f}% header, "
              f"{100 - overhead_pct:.1f}% payload")
        print()


# ===========================================================================
# DEMO 3: WebSocket Frame Construction
# ===========================================================================

def demo_3_frame_construction():
    """Build text and binary WebSocket frames with and without masking."""
    _separator("DEMO 3: WebSocket Frame Construction")

    # --- Text frame (client -> server, masked) ---
    print("[1] Building a masked text frame (client -> server):")
    text_payload = b'{"op":"subscribe","channel":"trades","symbol":"BTC-USD"}'
    masking_key = os.urandom(4)

    first_byte = (1 << 7) | OPCODE_TEXT  # FIN=1, opcode=text
    payload_len = len(text_payload)
    second_byte = (1 << 7) | payload_len  # MASK=1

    header = struct.pack("!BB", first_byte, second_byte)
    masked_payload = bytearray(text_payload)
    for i in range(len(masked_payload)):
        masked_payload[i] ^= masking_key[i % 4]

    frame = header + masking_key + bytes(masked_payload)

    print(f"    Payload ({payload_len} bytes): {text_payload.decode()}")
    print(f"    Masking key: {masking_key.hex()}")
    print(f"    Header: 0x{header.hex()}")
    print(f"    First byte:  0b{first_byte:08b}  "
          f"(FIN=1, opcode=0x{OPCODE_TEXT:X})")
    print(f"    Second byte: 0b{second_byte:08b}  "
          f"(MASK=1, len={payload_len})")
    print(f"    Total frame size: {len(frame)} bytes")
    print(f"    Frame hex (first 30 bytes): {frame[:30].hex()}")

    # Verify by parsing
    parsed, _ = _parse_frame(frame)
    print(f"    Verify parse -> payload: {parsed['payload'].decode()}")

    # --- Binary frame (server -> client, unmasked) ---
    print(f"\n[2] Building an unmasked binary frame (server -> client):")
    # Simulate a binary market data message: symbol(8) + price(8) + qty(8) + ts(8)
    symbol = b"BTCUSDT\x00"
    price = struct.pack("!d", 42150.50)
    quantity = struct.pack("!d", 1.5)
    timestamp = struct.pack("!Q", int(time.time() * 1_000_000))
    binary_payload = symbol + price + quantity + timestamp

    first_byte = (1 << 7) | OPCODE_BINARY
    payload_len = len(binary_payload)
    second_byte = payload_len  # MASK=0

    header = struct.pack("!BB", first_byte, second_byte)
    frame = header + binary_payload

    print(f"    Binary payload ({payload_len} bytes):")
    print(f"      Symbol:    {symbol.rstrip(b'\\x00').decode()}")
    print(f"      Price:     {struct.unpack('!d', price)[0]}")
    print(f"      Quantity:  {struct.unpack('!d', quantity)[0]}")
    print(f"      Timestamp: {struct.unpack('!Q', timestamp)[0]} us")
    print(f"    Header: 0x{header.hex()}")
    print(f"    Total frame size: {len(frame)} bytes")
    print(f"    Overhead: {len(header)} bytes header "
          f"({len(header)/len(frame)*100:.1f}%)")

    # --- Extended length frame (2-byte length) ---
    print(f"\n[3] Building a frame with 2-byte extended length:")
    medium_payload = b"X" * 500  # 500 bytes > 125, needs 2-byte ext len
    first_byte = (1 << 7) | OPCODE_TEXT
    second_byte = 126  # Indicates 2-byte extended length follows
    ext_length = struct.pack("!H", len(medium_payload))
    header = struct.pack("!BB", first_byte, second_byte) + ext_length
    frame = header + medium_payload

    print(f"    Payload: {len(medium_payload)} bytes ('{medium_payload[:20].decode()}...')")
    print(f"    Second byte: 126 (signals 2-byte extended length)")
    print(f"    Extended length: {ext_length.hex()} = {len(medium_payload)}")
    print(f"    Header: {len(header)} bytes  "
          f"(2 base + 2 extended)")
    print(f"    Total frame: {len(frame)} bytes")

    # --- Extended length frame (8-byte length) ---
    print(f"\n[4] Building a frame with 8-byte extended length:")
    large_size = 70000
    first_byte = (1 << 7) | OPCODE_BINARY
    second_byte = 127  # Indicates 8-byte extended length follows
    ext_length = struct.pack("!Q", large_size)
    header = struct.pack("!BB", first_byte, second_byte) + ext_length

    print(f"    Payload would be: {large_size} bytes")
    print(f"    Second byte: 127 (signals 8-byte extended length)")
    print(f"    Extended length: {ext_length.hex()} = {large_size}")
    print(f"    Header size: {len(header)} bytes  "
          f"(2 base + 8 extended)")
    print(f"    (Not allocating {large_size} bytes for demo)")

    # Summary table
    print(f"\n[5] Frame overhead summary:")
    print(f"    {'Payload Size':>15}  {'Header (unmask)':>16}  "
          f"{'Header (masked)':>16}  {'Overhead':>10}")
    print(f"    {'-'*15}  {'-'*16}  {'-'*16}  {'-'*10}")
    for plen in [10, 50, 125, 126, 500, 65535, 65536, 100000]:
        if plen <= 125:
            h_unmask, h_mask = 2, 6
        elif plen <= 65535:
            h_unmask, h_mask = 4, 8
        else:
            h_unmask, h_mask = 10, 14
        overhead = h_mask / (h_mask + plen) * 100
        print(f"    {plen:>15,}  {h_unmask:>16}  {h_mask:>16}  "
              f"{overhead:>9.2f}%")


# ===========================================================================
# DEMO 4: Ping/Pong Heartbeat Simulation
# ===========================================================================

def demo_4_ping_pong_heartbeat():
    """Simulate WebSocket ping/pong heartbeat with latency tracking."""
    _separator("DEMO 4: Ping/Pong Heartbeat Simulation")

    print("  Simulating a WebSocket connection with periodic ping/pong")
    print("  heartbeats, modeling latency variations and timeout detection.")
    print()

    # Simulate network latency (microseconds)
    import random
    random.seed(42)

    class HeartbeatMonitor:
        def __init__(self, timeout_ms=5000):
            self.timeout_ms = timeout_ms
            self.ping_count = 0
            self.pong_count = 0
            self.missed_pongs = 0
            self.latencies_us = []
            self.last_ping_time = None
            self.connection_alive = True

        def send_ping(self, current_time_us):
            self.ping_count += 1
            payload = struct.pack("!QI", current_time_us, self.ping_count)
            frame = _build_raw_frame(1, OPCODE_PING, True, payload)
            self.last_ping_time = current_time_us
            return frame, payload

        def receive_pong(self, payload, receive_time_us):
            sent_time_us, seq = struct.unpack("!QI", payload)
            latency_us = receive_time_us - sent_time_us
            self.pong_count += 1
            self.latencies_us.append(latency_us)
            return latency_us, seq

        def check_timeout(self, current_time_us):
            if self.last_ping_time is None:
                return False
            elapsed_ms = (current_time_us - self.last_ping_time) / 1000
            if elapsed_ms > self.timeout_ms:
                self.missed_pongs += 1
                return True
            return False

        def stats(self):
            if not self.latencies_us:
                return {}
            lats = sorted(self.latencies_us)
            return {
                "count": len(lats),
                "min_us": lats[0],
                "max_us": lats[-1],
                "avg_us": sum(lats) / len(lats),
                "p50_us": lats[len(lats) // 2],
                "p99_us": lats[int(len(lats) * 0.99)],
            }

    monitor = HeartbeatMonitor(timeout_ms=200)

    # Simulate 20 heartbeat rounds
    base_time = 1_000_000_000  # 1 second in microseconds
    ping_interval_us = 100_000  # 100ms between pings

    print(f"  {'Seq':>4}  {'Action':<12}  {'Latency':>12}  {'Status':<20}")
    print(f"  {'-'*4}  {'-'*12}  {'-'*12}  {'-'*20}")

    for i in range(20):
        current_time = base_time + i * ping_interval_us

        # Send ping
        frame, payload = monitor.send_ping(current_time)

        # Simulate network latency (normally 200-800us, occasional spike)
        if i == 12:
            # Simulate a timeout (pong never arrives)
            latency_us = 300_000  # 300ms -- exceeds timeout
            status = "TIMEOUT - conn dead?"
            timed_out = True
        elif i == 15:
            # Simulate recovery
            latency_us = random.randint(200, 500)
            status = "recovered"
            timed_out = False
        else:
            latency_us = random.randint(200, 2000)
            if random.random() < 0.1:
                latency_us = random.randint(5000, 15000)  # Occasional spike
            status = "ok"
            timed_out = False

        if not timed_out:
            pong_time = current_time + latency_us
            rtt, seq = monitor.receive_pong(payload, pong_time)

            # Build pong frame for illustration
            pong_frame = _build_raw_frame(1, OPCODE_PONG, False, payload)

            flag = " <-- SPIKE" if latency_us > 5000 else ""
            print(f"  {i+1:>4}  {'ping->pong':<12}  "
                  f"{latency_us:>9,} us  {status:<20}{flag}")
        else:
            monitor.missed_pongs += 1
            print(f"  {i+1:>4}  {'ping->LOST':<12}  "
                  f"{'N/A':>12}  {status:<20} <-- ALERT")

    # Print statistics
    stats = monitor.stats()
    print(f"\n  Heartbeat Statistics:")
    print(f"    Pings sent:    {monitor.ping_count}")
    print(f"    Pongs received: {monitor.pong_count}")
    print(f"    Timeouts:       {monitor.missed_pongs}")
    print(f"    Min latency:    {stats.get('min_us', 'N/A'):>8,} us")
    print(f"    Max latency:    {stats.get('max_us', 'N/A'):>8,} us")
    print(f"    Avg latency:    {stats.get('avg_us', 0):>8,.0f} us")
    print(f"    P50 latency:    {stats.get('p50_us', 'N/A'):>8,} us")
    print(f"    P99 latency:    {stats.get('p99_us', 'N/A'):>8,} us")

    print(f"\n  HFT Insight: Ping/pong latency histograms reveal network")
    print(f"  degradation before it causes missed trades. A sudden jump")
    print(f"  from P99=500us to P99=5000us signals congestion or routing")
    print(f"  changes. Automated systems should trigger failover to a")
    print(f"  backup connection when latency exceeds thresholds.")


# ===========================================================================
# DEMO 5: Backpressure Detection and Flow Control Simulation
# ===========================================================================

def demo_5_backpressure_simulation():
    """Simulate WebSocket backpressure with producer/consumer and buffer tracking."""
    _separator("DEMO 5: Backpressure Detection and Flow Control")

    import random
    random.seed(99)

    class WebSocketBuffer:
        """Simulates a TCP send buffer with backpressure detection."""
        def __init__(self, capacity_bytes):
            self.capacity = capacity_bytes
            self.used = 0
            self.total_enqueued = 0
            self.total_dequeued = 0
            self.total_dropped = 0
            self.backpressure_events = 0
            self.high_water = int(capacity_bytes * 0.8)
            self.low_water = int(capacity_bytes * 0.3)
            self.in_backpressure = False

        def enqueue(self, size):
            """Try to enqueue data. Returns (accepted_bytes, dropped_bytes)."""
            if self.used + size > self.capacity:
                # Buffer full -- backpressure
                accepted = max(0, self.capacity - self.used)
                dropped = size - accepted
                self.used += accepted
                self.total_enqueued += accepted
                self.total_dropped += dropped
                if not self.in_backpressure:
                    self.backpressure_events += 1
                    self.in_backpressure = True
                return accepted, dropped
            self.used += size
            self.total_enqueued += size
            if self.used >= self.high_water and not self.in_backpressure:
                self.backpressure_events += 1
                self.in_backpressure = True
            return size, 0

        def dequeue(self, size):
            """Consumer reads data from buffer."""
            actual = min(size, self.used)
            self.used -= actual
            self.total_dequeued += actual
            if self.used <= self.low_water:
                self.in_backpressure = False
            return actual

        def utilization(self):
            return self.used / self.capacity * 100

    # --- Scenario 1: Balanced producer/consumer ---
    print("[Scenario 1] Balanced: producer rate ~= consumer rate")
    print()

    buffer = WebSocketBuffer(capacity_bytes=65536)  # 64KB buffer
    msg_size = 200  # typical market data message

    history = []
    for tick in range(50):
        # Producer: 5-8 messages per tick (market data bursts)
        produced = random.randint(5, 8) * msg_size
        accepted, dropped = buffer.enqueue(produced)

        # Consumer: processes 4-9 messages per tick
        consumed = buffer.dequeue(random.randint(4, 9) * msg_size)

        if tick % 10 == 0 or dropped > 0:
            history.append((tick, buffer.used, buffer.utilization(),
                            produced, consumed, dropped))

    print(f"  {'Tick':>5}  {'Buffered':>10}  {'Util%':>7}  "
          f"{'Produced':>10}  {'Consumed':>10}  {'Dropped':>8}")
    print(f"  {'-'*5}  {'-'*10}  {'-'*7}  {'-'*10}  {'-'*10}  {'-'*8}")
    for tick, used, util, prod, cons, drop in history:
        flag = " <-- DROP" if drop > 0 else ""
        print(f"  {tick:>5}  {used:>10,}  {util:>6.1f}%  "
              f"{prod:>10,}  {cons:>10,}  {drop:>8,}{flag}")

    print(f"\n  Summary: {buffer.backpressure_events} backpressure events, "
          f"{buffer.total_dropped:,} bytes dropped")

    # --- Scenario 2: Burst overload (flash crash) ---
    print(f"\n{'='*60}")
    print("[Scenario 2] Burst overload: flash crash generates 10x normal volume")
    print()

    buffer2 = WebSocketBuffer(capacity_bytes=65536)
    phases = {
        "normal":     (0, 15, 5, 8, 5, 8),    # ticks 0-14
        "flash_crash": (15, 30, 40, 80, 5, 8), # ticks 15-29: 10x production
        "recovery":   (30, 50, 5, 8, 5, 8),    # ticks 30-49: back to normal
    }

    history2 = []
    for phase_name, (start, end, pmin, pmax, cmin, cmax) in phases.items():
        for tick in range(start, end):
            produced = random.randint(pmin, pmax) * msg_size
            accepted, dropped = buffer2.enqueue(produced)
            consumed = buffer2.dequeue(random.randint(cmin, cmax) * msg_size)
            history2.append((tick, phase_name, buffer2.used,
                             buffer2.utilization(), produced, consumed, dropped))

    print(f"  {'Tick':>5}  {'Phase':<12}  {'Buffered':>10}  {'Util%':>7}  "
          f"{'Produced':>10}  {'Consumed':>10}  {'Dropped':>8}")
    print(f"  {'-'*5}  {'-'*12}  {'-'*10}  {'-'*7}  "
          f"{'-'*10}  {'-'*10}  {'-'*8}")

    for tick, phase, used, util, prod, cons, drop in history2:
        if tick % 5 == 0 or drop > 0 or tick in (15, 30):
            flag = ""
            if drop > 0:
                flag = " <-- DROP"
            elif util > 80:
                flag = " <-- HIGH"
            print(f"  {tick:>5}  {phase:<12}  {used:>10,}  {util:>6.1f}%  "
                  f"{prod:>10,}  {cons:>10,}  {drop:>8,}{flag}")

    print(f"\n  Summary: {buffer2.backpressure_events} backpressure events, "
          f"{buffer2.total_dropped:,} bytes dropped")

    # --- Scenario 3: Conflation strategy ---
    print(f"\n{'='*60}")
    print("[Scenario 3] Conflation: keep only latest price per symbol")
    print()

    symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT"]
    price_map = {}
    updates_received = 0
    updates_conflated = 0

    for tick in range(100):
        # Producer sends 3-6 updates per tick
        batch_size = random.randint(3, 6)
        for _ in range(batch_size):
            sym = random.choice(symbols)
            price = round(random.uniform(100, 50000), 2)
            if sym in price_map:
                updates_conflated += 1  # Overwrote an unprocessed update
            price_map[sym] = price
            updates_received += 1

        # Consumer reads conflated map every 10 ticks
        if tick % 10 == 9:
            # Process latest prices
            price_map.clear()

    print(f"  Total updates received:  {updates_received}")
    print(f"  Updates conflated (overwritten before read): {updates_conflated}")
    print(f"  Conflation ratio: {updates_conflated/updates_received*100:.1f}%")
    print(f"  Effective updates processed: {updates_received - updates_conflated}")
    print()
    print(f"  Conflation ensures the trading strategy always sees the LATEST")
    print(f"  price, never stale data, regardless of processing speed.")
    print(f"  This is the standard approach for L1 (top-of-book) market data.")
    print(f"  WARNING: L2 (order book depth) updates CANNOT be conflated --")
    print(f"  they must be processed sequentially or the book state is lost.")

    # Buffer utilization visualization
    print(f"\n{'='*60}")
    print("[Buffer utilization visualization]")
    print()
    print(f"  Scenario 2 buffer usage over time:")
    print(f"  0%      25%       50%       75%      100%")
    print(f"  |---------|---------|---------|---------|")
    for tick, phase, used, util, prod, cons, drop in history2:
        if tick % 3 == 0:
            bar_len = int(util / 100 * 40)
            bar = "#" * bar_len + "." * (40 - bar_len)
            marker = "!" if drop > 0 else " "
            print(f"  |{bar}| {util:5.1f}% t={tick:>2} {marker}")
    print(f"  |---------|---------|---------|---------|")
    print(f"           HW=80%                        FULL")


# ===========================================================================
# Key Takeaways
# ===========================================================================

def print_takeaways():
    """Print the key takeaways for interview preparation."""
    print("""
================================================================================
KEY TAKEAWAYS -- WEBSOCKET FOR HFT INTERVIEWS
================================================================================

1. WebSocket provides full-duplex communication over a single TCP connection,
   eliminating HTTP polling overhead. The upgrade handshake uses HTTP 101 with
   Sec-WebSocket-Key/Accept (SHA-1 + magic GUID) to prevent proxy confusion.
   This is NOT a security mechanism -- TLS (wss://) provides actual security.

2. WebSocket frames have minimal overhead: 2-14 bytes header vs ~800 bytes for
   HTTP headers. For HFT market data at 100K msg/s, this reduces overhead from
   80 MB/s (HTTP) to 0.6 MB/s (WebSocket). Client frames MUST be masked (XOR
   with 4-byte key) to prevent cache poisoning attacks on intermediary proxies.

3. Control frames (Ping/Pong/Close) manage connection lifecycle. Ping/Pong
   heartbeats detect dead connections faster than TCP keepalive (which defaults
   to 2 hours). HFT systems send pings every 5-10 seconds and track pong
   latency histograms to detect network degradation before it impacts trading.

4. Backpressure in WebSocket relies entirely on TCP flow control (receive window).
   When a slow consumer fills the TCP buffer, send() blocks or returns EAGAIN.
   HFT strategies for handling backpressure: conflation (keep latest price per
   symbol for L1 data), ring buffers (bounded memory), or snapshot resets
   (request full order book when too far behind on L2 incremental updates).

5. Every major crypto exchange (Binance, Coinbase, Kraken) uses WebSocket for
   real-time market data and order updates. Traditional exchanges (CME, NYSE)
   use proprietary binary protocols (ITCH, FAST) for lowest latency. WebSocket
   adds 1-10ms latency vs sub-millisecond for colocated raw TCP, but is the
   standard for crypto/retail API access.

6. permessage-deflate compresses WebSocket payloads (60-80% savings on JSON),
   but adds 5-50us CPU overhead per message. Most latency-sensitive HFT systems
   disable compression -- the CPU cycles are better spent on trading logic.
   Bandwidth is cheap; latency is not.
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    demos = {
        "1": ("WebSocket upgrade handshake", demo_1_upgrade_handshake),
        "2": ("WebSocket frame parsing", demo_2_frame_parsing),
        "3": ("WebSocket frame construction", demo_3_frame_construction),
        "4": ("Ping/pong heartbeat simulation", demo_4_ping_pong_heartbeat),
        "5": ("Backpressure and flow control", demo_5_backpressure_simulation),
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
        print("Day 43: WebSocket Protocol Demos")
        print("-" * 40)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python day_43_websockets.py [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 6455 — The WebSocket Protocol: the HTTP Upgrade handshake,
#   frame format, masking, and close semantics taught here —
#   https://www.rfc-editor.org/rfc/rfc6455
# - RFC 7692 — Compression Extensions for WebSocket (permessage-deflate):
#   the RSV1 compression this lesson's Section 7 covers —
#   https://www.rfc-editor.org/rfc/rfc7692
# - High Performance Browser Networking (Grigorik): the WebSocket chapter
#   on framing, extensions, and when WebSocket beats HTTP/SSE —
#   https://hpbn.co/websocket/
# =============================================================================
