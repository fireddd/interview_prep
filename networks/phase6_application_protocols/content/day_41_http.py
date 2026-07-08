"""
Day 41: HTTP -- HyperText Transfer Protocol
=============================================

Topics Covered:
    1. HTTP/1.0 (connection per request)
    2. HTTP/1.1 (persistent connections, pipelining, chunked transfer, Host)
    3. HTTP/2 (binary framing, multiplexing, HPACK, server push, streams)
    4. HTTP methods, status codes, headers, content negotiation
    5. HFT relevance: REST APIs for risk/position, HTTP/2 admin interfaces

=============================================================================
SECTION 1: HTTP/1.0 -- ONE REQUEST, ONE CONNECTION
=============================================================================

HTTP/1.0 (RFC 1945, 1996) opens a new TCP connection for every single
request/response exchange, then tears it down.

    Client                          Server
      |                               |
      |--- TCP SYN ------------------->|
      |<-- TCP SYN-ACK ---------------|
      |--- TCP ACK ------------------->|     3-way handshake
      |                               |
      |--- GET /price HTTP/1.0 ------->|
      |<-- HTTP/1.0 200 OK -----------|     response + close
      |                               |
      |--- TCP FIN ------------------->|
      |<-- TCP FIN-ACK ---------------|     connection torn down
      |                               |

    Cost per request: 1 RTT (handshake) + 1 RTT (request/response) = 2 RTT
    For 10 resources: 20 RTTs minimum

    [HFT] This is never acceptable for anything latency-sensitive. Even for
    non-critical paths (risk dashboards, position reporting), the overhead
    of repeated handshakes is wasteful. HTTP/1.0 is effectively dead.


=============================================================================
SECTION 2: HTTP/1.1 -- PERSISTENT CONNECTIONS AND PIPELINING
=============================================================================

HTTP/1.1 (RFC 2616, then RFC 7230-7235) introduced critical improvements:

    +-------------------------------+--------------------------------------+
    | Feature                       | Description                          |
    +-------------------------------+--------------------------------------+
    | Persistent connections        | Keep-Alive by default; reuse TCP     |
    |                               | connection across multiple requests  |
    | Pipelining                    | Send multiple requests without       |
    |                               | waiting for each response (rarely    |
    |                               | used due to head-of-line blocking)   |
    | Host header (mandatory)       | Enables virtual hosting -- multiple  |
    |                               | domains on one IP address            |
    | Chunked transfer encoding    | Stream response body in chunks       |
    |                               | without knowing total size upfront   |
    | Content negotiation           | Accept, Accept-Encoding,             |
    |                               | Accept-Language headers              |
    | Cache control                 | ETag, If-Modified-Since,             |
    |                               | Cache-Control headers                |
    +-------------------------------+--------------------------------------+

    Persistent Connection (default in HTTP/1.1):

    Client                          Server
      |                               |
      |--- TCP 3-way handshake ------->|   (once)
      |                               |
      |--- GET /positions ------------>|
      |<-- 200 OK + JSON -------------|   request 1
      |                               |
      |--- GET /risk ----------------->|
      |<-- 200 OK + JSON -------------|   request 2
      |                               |
      |--- GET /pnl ------------------>|
      |<-- 200 OK + JSON -------------|   request 3
      |                               |
      |--- Connection: close --------->|   (when done)
      |--- TCP FIN ------------------->|

    Head-of-Line (HOL) Blocking in HTTP/1.1:

    Even with pipelining, responses MUST be returned in order. If the
    first response is slow, all subsequent responses are blocked:

      Client                          Server
        |--- GET /slow-report --------->|
        |--- GET /fast-price ---------->|   pipelined
        |--- GET /fast-status --------->|   pipelined
        |                               |
        |   (waiting... /slow-report    |
        |    is computing...)           |
        |                               |
        |<-- Response /slow-report ----|   finally!
        |<-- Response /fast-price -----|   was ready long ago
        |<-- Response /fast-status ----|   was ready long ago

    [HFT] HOL blocking is why HTTP/1.1 pipelining failed in practice.
    Browsers open 6-8 parallel TCP connections instead. HFT admin panels
    suffer the same problem when polling multiple endpoints.


=============================================================================
SECTION 3: HTTP/2 -- BINARY FRAMING AND MULTIPLEXING
=============================================================================

HTTP/2 (RFC 7540, 2015) is a binary protocol that fundamentally changes
how requests and responses are transported over a single TCP connection.

    HTTP/1.1 (text)                 HTTP/2 (binary)
    +---------------------+        +---------------------+
    | GET /path HTTP/1.1  |        | HEADERS frame       |
    | Host: example.com   |        |   stream_id=1       |
    | Accept: text/html   |        |   :method=GET       |
    |                     |        |   :path=/path       |
    | (body if POST)      |        |   :authority=ex.com |
    +---------------------+        +---------------------+
                                   | DATA frame          |
                                   |   stream_id=1       |
                                   |   (body payload)    |
                                   +---------------------+

    HTTP/2 Frame Format (9-byte header + payload):

    +-----------------------------------------------+
    |                Length (24 bits)                |
    +---------------+-------------------------------+
    |  Type (8)     |  Flags (8)                    |
    +-+-------------+-------------------------------+
    |R|         Stream Identifier (31 bits)         |
    +-+---------------------------------------------+
    |              Frame Payload (variable)          |
    +-----------------------------------------------+

    Frame Types:
      0x0 = DATA          Carries request/response body
      0x1 = HEADERS       Carries HTTP headers (compressed)
      0x2 = PRIORITY      Stream priority (deprecated in RFC 9113)
      0x3 = RST_STREAM    Aborts a single stream
      0x4 = SETTINGS      Connection-level configuration
      0x5 = PUSH_PROMISE  Server push notification
      0x6 = PING          Keepalive / RTT measurement
      0x7 = GOAWAY        Graceful connection shutdown
      0x8 = WINDOW_UPDATE Flow control adjustment
      0x9 = CONTINUATION  Continuation of HEADERS

    Multiplexing -- the key innovation:

    HTTP/1.1 (6 TCP connections):        HTTP/2 (1 TCP connection):

    TCP#1: [req1]---->[resp1]            Stream 1: [H][D][D]
    TCP#2: [req2]---->[resp2]            Stream 3: [H][D]
    TCP#3: [req3]---->[resp3]            Stream 5: [H][D][D][D]
    TCP#4: [req4]---->[resp4]            Stream 7: [H][D]
    TCP#5: [req5]---->[resp5]            (all interleaved on ONE connection)
    TCP#6: [req6]---->[resp6]

    Streams are interleaved on the wire:

    +---+---+---+---+---+---+---+---+---+---+---+
    |H:1|H:3|D:1|H:5|D:3|D:1|D:5|D:5|H:7|D:7|D:5|
    +---+---+---+---+---+---+---+---+---+---+---+
    time ------------------------------------------------>

    Flow Control:
    - Per-stream and per-connection flow control via WINDOW_UPDATE frames
    - Default window size: 65,535 bytes
    - Receiver advertises how much data it can accept
    - Prevents fast sender from overwhelming slow receiver

    Stream Priorities (original RFC 7540):
    - Weight (1-256) and dependency tree
    - Deprecated in RFC 9113 in favor of Extensible Priorities (RFC 9218)

    [HFT] HTTP/2 is used for admin/monitoring interfaces where multiple
    data streams (positions, risk, PnL, order status) are polled over a
    single connection. Multiplexing eliminates the need for multiple TCP
    connections. However, for latency-critical trading, raw TCP or UDP
    with custom binary protocols is always preferred.


=============================================================================
SECTION 4: HPACK -- HEADER COMPRESSION FOR HTTP/2
=============================================================================

HTTP headers are highly repetitive across requests. HPACK (RFC 7541)
compresses headers using three techniques:

    1. Static Table: 61 pre-defined header name-value pairs
       Index 1:  :authority
       Index 2:  :method GET
       Index 3:  :method POST
       Index 4:  :path /
       Index 5:  :path /index.html
       Index 6:  :scheme http
       Index 7:  :scheme https
       ...
       Index 61: www-authenticate

    2. Dynamic Table: Connection-specific table that grows as new
       headers are encountered. Indexed starting at 62.

       +-------+-------------------+------------------+
       | Index | Header Name       | Header Value     |
       +-------+-------------------+------------------+
       |  62   | x-api-key         | abc123           |
       |  63   | x-request-id      | req-001          |
       |  64   | content-type      | application/json |
       +-------+-------------------+------------------+

    3. Huffman Encoding: Frequently-used ASCII characters get shorter
       bit representations (e.g., 'e' = 5 bits instead of 8).

    Compression example:

    First request headers (uncompressed ~120 bytes):
      :method: GET
      :path: /api/v1/positions
      :scheme: https
      :authority: risk.internal.hft.com
      content-type: application/json
      x-api-key: trading-key-42

    HPACK-encoded (first request ~45 bytes):
      [Static idx 2] :method GET
      [Literal + index] :path /api/v1/positions   -> added to dynamic table
      [Static idx 7] :scheme https
      [Literal + index] :authority risk.internal.. -> added to dynamic table
      [Literal + index] content-type app/json      -> added to dynamic table
      [Literal + index] x-api-key trading-key-42   -> added to dynamic table

    HPACK-encoded (second request ~12 bytes):
      [Static idx 2]  :method GET
      [Dynamic idx 65] :path /api/v1/positions
      [Static idx 7]  :scheme https
      [Dynamic idx 64] :authority risk.internal..
      [Dynamic idx 63] content-type app/json
      [Dynamic idx 62] x-api-key trading-key-42

    Compression ratio: ~120 bytes -> ~12 bytes = 90% reduction


=============================================================================
SECTION 5: HTTP METHODS, STATUS CODES, AND HEADERS
=============================================================================

    HTTP Methods:
    +--------+-------------+------+------------+-----------------------------+
    | Method | Safe?       | Idem | Has Body?  | HFT Usage                  |
    +--------+-------------+------+------------+-----------------------------+
    | GET    | Yes         | Yes  | No (resp)  | Fetch positions, risk data  |
    | POST   | No          | No   | Yes        | Submit orders, reports      |
    | PUT    | No          | Yes  | Yes        | Update order parameters     |
    | DELETE | No          | Yes  | Optional   | Cancel orders               |
    | PATCH  | No          | No   | Yes        | Partial config update       |
    | HEAD   | Yes         | Yes  | No         | Check endpoint availability |
    | OPTIONS| Yes         | Yes  | Optional   | CORS preflight              |
    +--------+-------------+------+------------+-----------------------------+
    Safe = does not modify state.  Idem = idempotent (repeatable safely).

    Status Code Classes:
    +-------+---------------------+----------------------------------------+
    | Range | Class               | Examples                               |
    +-------+---------------------+----------------------------------------+
    | 1xx   | Informational       | 100 Continue, 101 Switching Protocols  |
    | 2xx   | Success             | 200 OK, 201 Created, 204 No Content    |
    | 3xx   | Redirection         | 301 Moved Permanently, 304 Not Mod.    |
    | 4xx   | Client Error        | 400 Bad Request, 401 Unauthorized,     |
    |       |                     | 403 Forbidden, 404 Not Found,          |
    |       |                     | 429 Too Many Requests                  |
    | 5xx   | Server Error        | 500 Internal Error, 502 Bad Gateway,   |
    |       |                     | 503 Service Unavailable, 504 Timeout   |
    +-------+---------------------+----------------------------------------+

    [HFT] Status code 429 (Too Many Requests) is critical for exchange
    rate limiting. Trading systems must handle it gracefully with
    exponential backoff or pre-throttling to avoid breaching limits.

    Content Negotiation:
      Request:   Accept: application/json, text/html;q=0.9
      Request:   Accept-Encoding: gzip, deflate, br
      Response:  Content-Type: application/json; charset=utf-8
      Response:  Content-Encoding: gzip


=============================================================================
SECTION 6: HFT INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: Why don't HFT firms use HTTP for trading?
INTERVIEW: A: HTTP adds multiple layers of overhead: text parsing (HTTP/1.1),
    header processing, content negotiation, and the request/response model
    forces synchronous semantics. Trading requires sub-microsecond latency
    with async event-driven messaging. Custom binary protocols over raw TCP
    or UDP multicast eliminate all HTTP overhead. FIX/FAST, ITCH, and OUCH
    are used instead.

INTERVIEW: Q: Where IS HTTP used in HFT infrastructure?
INTERVIEW: A: Non-latency-critical paths: (1) Risk management dashboards
    polling position and PnL data, (2) Order management system admin UIs,
    (3) Configuration management and deployment APIs, (4) Monitoring and
    alerting endpoints (Prometheus metrics), (5) Post-trade reporting and
    reconciliation. HTTP/2 is preferred for admin panels that poll many
    endpoints simultaneously via multiplexing.

INTERVIEW: Q: Explain HTTP/2 multiplexing and why it matters.
INTERVIEW: A: HTTP/2 multiplexing allows multiple request/response streams
    to be interleaved over a single TCP connection. Each stream has a unique
    ID, and frames from different streams can arrive in any order. This
    eliminates HTTP/1.1 head-of-line blocking at the application layer
    (though TCP-level HOL blocking still exists -- which HTTP/3 with QUIC
    addresses). For HFT admin panels, one connection can simultaneously
    fetch risk, positions, PnL, and order status without blocking.

INTERVIEW: Q: What is HPACK and why was it needed?
INTERVIEW: A: HPACK compresses HTTP/2 headers using a static table (61
    common headers), a dynamic table (connection-specific learned headers),
    and Huffman coding. HTTP/1.1 headers are sent as uncompressed text on
    every request -- often 500-800 bytes of redundant data. HPACK reduces
    repeated headers to 1-2 byte index lookups, achieving 85-95% compression
    on typical API traffic.

INTERVIEW: Q: HTTP/1.1 Keep-Alive vs HTTP/2 -- what is the real difference?
INTERVIEW: A: HTTP/1.1 Keep-Alive reuses the TCP connection but still
    processes requests sequentially (one at a time, or with pipelining that
    requires in-order responses). HTTP/2 achieves true parallelism via
    multiplexed streams -- multiple requests and responses fly concurrently
    on the same connection with no ordering constraint between streams.

INTERVIEW: Q: What is chunked transfer encoding and when is it used?
INTERVIEW: A: Chunked transfer encoding (HTTP/1.1) allows the server to
    begin sending a response before knowing the total Content-Length. The
    body is sent in chunks, each prefixed with its size in hexadecimal,
    terminated by a zero-length chunk. This is essential for streaming
    responses (e.g., real-time log tailing, large report generation).
    HTTP/2 does not use chunked encoding -- DATA frames inherently support
    streaming via the END_STREAM flag.
"""

import struct
import time
import random


# =============================================================================
# DEMO 1: HTTP/1.1 Request/Response Parsing
# =============================================================================

def demo_1_http_request_response_parsing():
    """Parse raw HTTP/1.1 request and response text into structured data."""
    print("=" * 70)
    print("DEMO 1: HTTP/1.1 Request/Response Parsing")
    print("=" * 70)

    # --- Parse a raw HTTP request ---
    raw_request = (
        "GET /api/v1/positions?account=ALGO01 HTTP/1.1\r\n"
        "Host: risk.internal.hft.com\r\n"
        "Accept: application/json\r\n"
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.trading\r\n"
        "Connection: keep-alive\r\n"
        "X-Request-ID: req-20240315-001\r\n"
        "\r\n"
    )

    print("\n--- Raw HTTP/1.1 Request ---")
    print(raw_request.rstrip())

    # Parse request line
    lines = raw_request.split("\r\n")
    request_line = lines[0]
    method, path, version = request_line.split(" ", 2)

    # Parse headers
    headers = {}
    for line in lines[1:]:
        if line == "":
            break
        key, value = line.split(": ", 1)
        headers[key] = value

    print("\n--- Parsed Request ---")
    print(f"  Method:   {method}")
    print(f"  Path:     {path}")
    print(f"  Version:  {version}")
    print(f"  Headers:")
    for k, v in headers.items():
        print(f"    {k}: {v}")

    # --- Parse query parameters ---
    if "?" in path:
        base_path, query_string = path.split("?", 1)
        params = {}
        for param in query_string.split("&"):
            pk, pv = param.split("=", 1)
            params[pk] = pv
        print(f"  Base Path: {base_path}")
        print(f"  Query Params: {params}")

    # --- Parse a raw HTTP response ---
    raw_response = (
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        "Content-Length: 128\r\n"
        "X-Response-Time: 2ms\r\n"
        "Cache-Control: no-cache, no-store\r\n"
        "Connection: keep-alive\r\n"
        "\r\n"
        '{"account":"ALGO01","positions":[{"symbol":"AAPL","qty":1500,'
        '"avg_price":178.42},{"symbol":"MSFT","qty":-500,"avg_price":412.10}]}'
    )

    print("\n--- Raw HTTP/1.1 Response ---")
    print(raw_response)

    # Split headers from body
    header_section, body = raw_response.split("\r\n\r\n", 1)
    resp_lines = header_section.split("\r\n")
    status_line = resp_lines[0]
    _, status_code, reason = status_line.split(" ", 2)

    resp_headers = {}
    for line in resp_lines[1:]:
        key, value = line.split(": ", 1)
        resp_headers[key] = value

    print("\n--- Parsed Response ---")
    print(f"  Status:   {status_code} {reason}")
    print(f"  Headers:")
    for k, v in resp_headers.items():
        print(f"    {k}: {v}")
    print(f"  Body Length: {len(body)} bytes")
    print(f"  Body: {body[:80]}...")

    # --- Demonstrate chunked transfer encoding parsing ---
    print("\n--- Chunked Transfer Encoding Example ---")
    chunked_body = (
        "1a\r\n"
        '{"status":"streaming",...}\r\n'
        "1c\r\n"
        '{"update":"position_change"}\r\n'
        "0\r\n"
        "\r\n"
    )
    print("  Raw chunked body:")
    for line in chunked_body.split("\r\n"):
        if line:
            print(f"    {line}")

    # Parse chunks
    chunks = []
    remaining = chunked_body
    while remaining:
        size_end = remaining.index("\r\n")
        chunk_size = int(remaining[:size_end], 16)
        if chunk_size == 0:
            break
        chunk_data = remaining[size_end + 2:size_end + 2 + chunk_size]
        chunks.append(chunk_data)
        remaining = remaining[size_end + 2 + chunk_size + 2:]

    print("  Decoded chunks:")
    for i, chunk in enumerate(chunks):
        print(f"    Chunk {i+1} ({len(chunk)} bytes): {chunk}")
    print(f"  Reassembled body: {''.join(chunks)}")
    print()


# =============================================================================
# DEMO 2: HTTP/1.1 vs HTTP/2 Connection Model Comparison
# =============================================================================

def demo_2_connection_model_comparison():
    """Visualize the difference between HTTP/1.1 and HTTP/2 connection models."""
    print("=" * 70)
    print("DEMO 2: HTTP/1.1 vs HTTP/2 Connection Model Comparison")
    print("=" * 70)

    endpoints = [
        "/api/positions",
        "/api/risk",
        "/api/pnl",
        "/api/orders",
        "/api/fills",
        "/api/config",
    ]

    # --- HTTP/1.0: One connection per request ---
    print("\n--- HTTP/1.0: New TCP connection per request ---")
    print()
    total_rtt_10 = 0
    for i, ep in enumerate(endpoints):
        rtt_hs = 1  # handshake RTT
        rtt_req = 1  # request/response RTT
        rtt_close = 1  # close RTT
        total_rtt_10 += rtt_hs + rtt_req
        conn = f"TCP#{i+1}"
        print(f"  {conn}: [SYN/ACK 1 RTT] -> GET {ep:<20} [1 RTT] -> [FIN]")
    print(f"\n  Total: {len(endpoints)} TCP connections, "
          f"{total_rtt_10} RTTs minimum (sequential)")
    print(f"  TCP state entries in kernel: {len(endpoints)} "
          f"(each consumes ~280 bytes of kernel memory)")

    # --- HTTP/1.1: Persistent connection ---
    print("\n--- HTTP/1.1: Persistent connection (sequential) ---")
    print()
    print("  TCP#1: [SYN/ACK 1 RTT]")
    for i, ep in enumerate(endpoints):
        print(f"         -> GET {ep:<20} -> [resp] (1 RTT)")
    print("         -> [FIN]")
    total_rtt_11 = 1 + len(endpoints)  # 1 handshake + N requests
    print(f"\n  Total: 1 TCP connection, {total_rtt_11} RTTs minimum")

    # --- HTTP/1.1: Parallel connections (browser-style) ---
    print("\n--- HTTP/1.1: 3 parallel connections (browser-style) ---")
    print()
    conns_per = (len(endpoints) + 2) // 3
    for c in range(3):
        start = c * conns_per
        end = min(start + conns_per, len(endpoints))
        eps = endpoints[start:end]
        print(f"  TCP#{c+1}: [SYN/ACK]", end="")
        for ep in eps:
            print(f" -> GET {ep.split('/')[-1]:<12}", end="")
        print()
    parallel_rtt = 1 + conns_per  # handshake + max requests per connection
    print(f"\n  Total: 3 TCP connections, ~{parallel_rtt} RTTs "
          f"(limited parallelism)")

    # --- HTTP/2: Single multiplexed connection ---
    print("\n--- HTTP/2: Single multiplexed connection ---")
    print()
    print("  TCP#1: [SYN/ACK 1 RTT] + [TLS 1-2 RTT] + [HTTP/2 SETTINGS]")
    print()
    print("  All requests sent concurrently as interleaved frames:")
    print("  +------+------+------+------+------+------+------+------+")
    print("  |", end="")
    stream_id = 1
    frame_display = []
    for ep in endpoints:
        name = ep.split("/")[-1][:6]
        frame_display.append(f"H:{stream_id:<3}")
        frame_display.append(f"D:{stream_id:<3}")
        stream_id += 2  # HTTP/2 client-initiated streams are odd

    # Shuffle to show interleaving
    random.seed(42)
    random.shuffle(frame_display)
    for i, fd in enumerate(frame_display):
        print(f" {fd} |", end="")
        if (i + 1) % 8 == 0 and i + 1 < len(frame_display):
            print()
            print("  |", end="")
    print()
    print("  +------+------+------+------+------+------+------+------+")
    print(f"\n  Total: 1 TCP connection, ~2-3 RTTs (handshake + all concurrent)")
    print(f"  All {len(endpoints)} responses can arrive in parallel!")

    # --- Comparison table ---
    print("\n--- Connection Model Summary ---")
    print()
    print(f"  {'Model':<20} {'TCP Conns':<12} {'RTTs':<10} {'HOL Blocking':<15} "
          f"{'Header Overhead'}")
    print(f"  {'-'*20} {'-'*12} {'-'*10} {'-'*15} {'-'*15}")
    print(f"  {'HTTP/1.0':<20} {len(endpoints):<12} "
          f"{total_rtt_10:<10} {'N/A':<15} {'Full (text)'}")
    print(f"  {'HTTP/1.1 serial':<20} {'1':<12} "
          f"{total_rtt_11:<10} {'Yes':<15} {'Full (text)'}")
    print(f"  {'HTTP/1.1 parallel':<20} {'3-6':<12} "
          f"{'~3-4':<10} {'Per-conn':<15} {'Full (text)'}")
    print(f"  {'HTTP/2':<20} {'1':<12} "
          f"{'~2-3':<10} {'No (app)':<15} {'HPACK compressed'}")
    print()


# =============================================================================
# DEMO 3: HPACK Header Compression Simulation
# =============================================================================

def demo_3_hpack_compression_simulation():
    """Simulate HPACK header compression with static table, dynamic table,
    and Huffman encoding."""
    print("=" * 70)
    print("DEMO 3: HPACK Header Compression Simulation")
    print("=" * 70)

    # Partial HPACK static table (RFC 7541, Appendix A)
    STATIC_TABLE = {
        1:  (":authority", ""),
        2:  (":method", "GET"),
        3:  (":method", "POST"),
        4:  (":path", "/"),
        5:  (":path", "/index.html"),
        6:  (":scheme", "http"),
        7:  (":scheme", "https"),
        8:  (":status", "200"),
        9:  (":status", "204"),
        10: (":status", "206"),
        11: (":status", "304"),
        12: (":status", "400"),
        13: (":status", "404"),
        14: (":status", "500"),
        15: ("accept-charset", ""),
        16: ("accept-encoding", "gzip, deflate"),
        17: ("accept-language", ""),
        18: ("accept-ranges", ""),
        19: ("accept", ""),
        20: ("access-control-allow-origin", ""),
        24: ("cache-control", ""),
        28: ("content-encoding", ""),
        31: ("content-type", ""),
        58: ("user-agent", ""),
    }

    # Reverse lookup for encoding
    static_lookup = {}
    for idx, (name, value) in STATIC_TABLE.items():
        if value:
            static_lookup[(name, value)] = idx
        if name not in static_lookup:
            static_lookup[(name, None)] = idx

    print("\n--- HPACK Static Table (selected entries) ---")
    print(f"  {'Index':<8} {'Name':<30} {'Value'}")
    print(f"  {'-'*8} {'-'*30} {'-'*25}")
    for idx in sorted(STATIC_TABLE.keys()):
        name, value = STATIC_TABLE[idx]
        val_display = value if value else "(empty)"
        print(f"  {idx:<8} {name:<30} {val_display}")

    # Dynamic table (FIFO, newest first)
    dynamic_table = []
    dynamic_table_size = 0
    MAX_DYNAMIC_TABLE_SIZE = 4096

    def encode_headers(headers, request_num):
        """Simulate HPACK encoding of a list of (name, value) header pairs."""
        nonlocal dynamic_table, dynamic_table_size

        encoded_bytes = 0
        raw_bytes = 0
        encoding_log = []

        for name, value in headers:
            raw_size = len(name) + len(value) + 32  # HPACK entry overhead
            raw_bytes += len(name) + len(value) + 4  # ": " + "\r\n"

            # Check static table for exact match
            if (name, value) in static_lookup:
                idx = static_lookup[(name, value)]
                encoded_bytes += 1  # single-byte index reference
                encoding_log.append(
                    f"    [Static idx {idx:>2}] {name}: {value}  "
                    f"-- 1 byte (indexed)")
                continue

            # Check dynamic table for exact match
            found_dynamic = False
            for i, (dname, dvalue) in enumerate(dynamic_table):
                if dname == name and dvalue == value:
                    dyn_idx = 62 + i  # dynamic table starts at 62
                    encoded_bytes += 1
                    encoding_log.append(
                        f"    [Dyn    idx {dyn_idx:>2}] {name}: {value}  "
                        f"-- 1 byte (indexed)")
                    found_dynamic = True
                    break

            if found_dynamic:
                continue

            # Check static table for name match only
            name_idx = static_lookup.get((name, None))
            if name_idx:
                # Name from static table + literal value
                # Huffman-encode the value (simulate ~70% of original)
                huffman_size = max(1, int(len(value) * 0.7))
                encoded_bytes += 1 + 1 + huffman_size  # idx + length + value
                encoding_log.append(
                    f"    [Static idx {name_idx:>2}] {name}: {value}  "
                    f"-- {1 + 1 + huffman_size} bytes (name indexed, "
                    f"value Huffman {len(value)}->{huffman_size})")
            else:
                # Both name and value are literal
                hname = max(1, int(len(name) * 0.7))
                hvalue = max(1, int(len(value) * 0.7))
                encoded_bytes += 1 + 1 + hname + 1 + hvalue
                encoding_log.append(
                    f"    [Literal    ] {name}: {value}  "
                    f"-- {1 + 1 + hname + 1 + hvalue} bytes "
                    f"(Huffman name {len(name)}->{hname}, "
                    f"value {len(value)}->{hvalue})")

            # Add to dynamic table
            entry_size = len(name) + len(value) + 32
            dynamic_table.insert(0, (name, value))
            dynamic_table_size += entry_size

            # Evict oldest entries if table exceeds max size
            while dynamic_table_size > MAX_DYNAMIC_TABLE_SIZE and dynamic_table:
                evicted = dynamic_table.pop()
                dynamic_table_size -= (len(evicted[0]) + len(evicted[1]) + 32)

        return encoded_bytes, raw_bytes, encoding_log

    # Simulate multiple requests
    requests = [
        [
            (":method", "GET"),
            (":path", "/api/v1/positions"),
            (":scheme", "https"),
            (":authority", "risk.internal.hft.com"),
            ("accept", "application/json"),
            ("content-type", "application/json"),
            ("x-api-key", "trading-key-42"),
            ("x-request-id", "req-001"),
        ],
        [
            (":method", "GET"),
            (":path", "/api/v1/risk"),
            (":scheme", "https"),
            (":authority", "risk.internal.hft.com"),
            ("accept", "application/json"),
            ("content-type", "application/json"),
            ("x-api-key", "trading-key-42"),
            ("x-request-id", "req-002"),
        ],
        [
            (":method", "POST"),
            (":path", "/api/v1/positions"),
            (":scheme", "https"),
            (":authority", "risk.internal.hft.com"),
            ("accept", "application/json"),
            ("content-type", "application/json"),
            ("x-api-key", "trading-key-42"),
            ("x-request-id", "req-003"),
        ],
    ]

    total_raw = 0
    total_encoded = 0

    for i, req in enumerate(requests):
        print(f"\n--- Request {i+1} ---")
        encoded, raw, log = encode_headers(req, i + 1)
        total_raw += raw
        total_encoded += encoded

        for entry in log:
            print(entry)

        ratio = (1 - encoded / raw) * 100 if raw > 0 else 0
        print(f"\n    Raw: {raw} bytes | Encoded: {encoded} bytes | "
              f"Compression: {ratio:.1f}%")

    # Dynamic table state
    print(f"\n--- Dynamic Table State (after {len(requests)} requests) ---")
    print(f"  {'Index':<8} {'Name':<25} {'Value':<30} {'Size'}")
    print(f"  {'-'*8} {'-'*25} {'-'*30} {'-'*6}")
    for i, (name, value) in enumerate(dynamic_table):
        entry_size = len(name) + len(value) + 32
        print(f"  {62+i:<8} {name:<25} {value:<30} {entry_size}")
    print(f"\n  Dynamic table size: {dynamic_table_size} / "
          f"{MAX_DYNAMIC_TABLE_SIZE} bytes")
    print(f"  Entries: {len(dynamic_table)}")

    # Overall compression summary
    overall_ratio = (1 - total_encoded / total_raw) * 100 if total_raw > 0 else 0
    print(f"\n--- Overall Compression Summary ---")
    print(f"  Total raw header bytes:     {total_raw}")
    print(f"  Total HPACK-encoded bytes:  {total_encoded}")
    print(f"  Overall compression ratio:  {overall_ratio:.1f}%")
    print(f"  Bytes saved:                {total_raw - total_encoded}")
    print()


# =============================================================================
# DEMO 4: HTTP/2 Multiplexing Simulation
# =============================================================================

def demo_4_multiplexing_simulation():
    """Simulate HTTP/2 multiplexing with interleaved frames from multiple
    streams on a single connection."""
    print("=" * 70)
    print("DEMO 4: HTTP/2 Multiplexing Simulation")
    print("=" * 70)

    # Frame types
    FRAME_HEADERS = 0x1
    FRAME_DATA = 0x0
    FRAME_WINDOW_UPDATE = 0x8

    frame_type_names = {
        0x0: "DATA",
        0x1: "HEADERS",
        0x2: "PRIORITY",
        0x3: "RST_STREAM",
        0x4: "SETTINGS",
        0x5: "PUSH_PROMISE",
        0x6: "PING",
        0x7: "GOAWAY",
        0x8: "WINDOW_UPDATE",
        0x9: "CONTINUATION",
    }

    # Simulate streams (client-initiated = odd stream IDs)
    streams = {
        1: {"path": "/api/positions", "data_frames": 3, "priority": 220},
        3: {"path": "/api/risk",      "data_frames": 2, "priority": 200},
        5: {"path": "/api/pnl",       "data_frames": 4, "priority": 180},
        7: {"path": "/api/orders",    "data_frames": 1, "priority": 128},
    }

    print("\n--- Streams to multiplex ---")
    print(f"  {'Stream ID':<12} {'Path':<22} {'Data Frames':<14} {'Weight'}")
    print(f"  {'-'*12} {'-'*22} {'-'*14} {'-'*8}")
    for sid, info in streams.items():
        print(f"  {sid:<12} {info['path']:<22} {info['data_frames']:<14} "
              f"{info['priority']}")

    # Build all frames that will be sent
    all_frames = []
    for sid, info in streams.items():
        # HEADERS frame (request)
        all_frames.append({
            "stream_id": sid,
            "type": FRAME_HEADERS,
            "length": 32,  # compressed headers
            "flags": 0x04,  # END_HEADERS
            "desc": f"GET {info['path']}",
        })
        # DATA frames (response)
        for d in range(info["data_frames"]):
            is_last = d == info["data_frames"] - 1
            all_frames.append({
                "stream_id": sid,
                "type": FRAME_DATA,
                "length": random.randint(1024, 8192),
                "flags": 0x01 if is_last else 0x00,  # END_STREAM on last
                "desc": f"chunk {d+1}/{info['data_frames']}"
                        + (" [END_STREAM]" if is_last else ""),
            })

    # Simulate interleaving (weighted round-robin based on priority)
    random.seed(123)
    # Group frames by stream, then interleave
    stream_queues = {}
    for f in all_frames:
        sid = f["stream_id"]
        if sid not in stream_queues:
            stream_queues[sid] = []
        stream_queues[sid].append(f)

    interleaved = []
    while any(stream_queues.values()):
        for sid in sorted(stream_queues.keys()):
            if stream_queues[sid]:
                interleaved.append(stream_queues[sid].pop(0))
        # Remove empty queues
        stream_queues = {k: v for k, v in stream_queues.items() if v}

    # Display the HTTP/2 frame sequence
    print("\n--- Interleaved Frame Sequence (single TCP connection) ---")
    print()
    print(f"  {'#':<4} {'Stream':<8} {'Type':<14} {'Length':<8} "
          f"{'Flags':<8} {'Description'}")
    print(f"  {'-'*4} {'-'*8} {'-'*14} {'-'*8} {'-'*8} {'-'*30}")

    total_bytes = 0
    for i, frame in enumerate(interleaved):
        ftype = frame_type_names.get(frame["type"], "UNKNOWN")
        flag_str = f"0x{frame['flags']:02x}"
        total_bytes += frame["length"] + 9  # 9-byte frame header
        print(f"  {i+1:<4} {frame['stream_id']:<8} {ftype:<14} "
              f"{frame['length']:<8} {flag_str:<8} {frame['desc']}")

    # Build the binary frame headers (for demonstration)
    print(f"\n--- HTTP/2 Binary Frame Header Format (9 bytes) ---")
    print()
    sample_frame = interleaved[0]
    length = sample_frame["length"]
    ftype = sample_frame["type"]
    flags = sample_frame["flags"]
    stream_id = sample_frame["stream_id"]

    # Pack the 9-byte frame header
    # Length: 3 bytes, Type: 1 byte, Flags: 1 byte, Stream ID: 4 bytes (R=0)
    header_bytes = struct.pack("!I", length)[1:]  # 3-byte length (trim leading byte)
    header_bytes += struct.pack("!B", ftype)
    header_bytes += struct.pack("!B", flags)
    header_bytes += struct.pack("!I", stream_id & 0x7FFFFFFF)

    print(f"  Frame: Stream {stream_id}, {frame_type_names[ftype]}, "
          f"{length} bytes payload")
    print(f"  Binary header (hex): {header_bytes.hex()}")
    print()
    print(f"  Byte breakdown:")
    print(f"    Bytes 0-2: {header_bytes[0:3].hex():<10} "
          f"Length = {length}")
    print(f"    Byte  3:   {header_bytes[3:4].hex():<10} "
          f"Type = {ftype} ({frame_type_names[ftype]})")
    print(f"    Byte  4:   {header_bytes[4:5].hex():<10} "
          f"Flags = 0x{flags:02x}")
    print(f"    Bytes 5-8: {header_bytes[5:9].hex():<10} "
          f"Stream ID = {stream_id}")

    # Visual timeline
    print(f"\n--- Visual Timeline (S=stream ID, H=HEADERS, D=DATA) ---")
    print()
    timeline = ""
    for frame in interleaved:
        ftype = "H" if frame["type"] == FRAME_HEADERS else "D"
        sid = frame["stream_id"]
        timeline += f"[{ftype}:{sid}]"
    print(f"  {timeline}")
    print(f"  {'time -->':>60}")

    print(f"\n  Total frames: {len(interleaved)}")
    print(f"  Total bytes (frames + headers): {total_bytes}")
    print(f"  Streams completed: {len(streams)}")
    print(f"  TCP connections used: 1")
    print()


# =============================================================================
# DEMO 5: HTTP Status Code Reference and Classification
# =============================================================================

def demo_5_status_code_reference():
    """Comprehensive HTTP status code reference with HFT relevance."""
    print("=" * 70)
    print("DEMO 5: HTTP Status Code Reference and Classification")
    print("=" * 70)

    status_codes = {
        "1xx Informational": [
            (100, "Continue",
             "Server received headers, client should send body. Used with "
             "Expect: 100-continue to avoid sending large bodies unnecessarily."),
            (101, "Switching Protocols",
             "Upgrading to WebSocket or HTTP/2 (h2c). Used when upgrading "
             "an HTTP/1.1 connection."),
        ],
        "2xx Success": [
            (200, "OK",
             "Standard success. Position query returned data. Most common "
             "response in REST APIs."),
            (201, "Created",
             "Resource created. New order accepted. Response should include "
             "Location header with new resource URI."),
            (204, "No Content",
             "Success but no body. DELETE completed. Saves bandwidth when "
             "no response payload is needed."),
        ],
        "3xx Redirection": [
            (301, "Moved Permanently",
             "API version deprecated, use new URL. Clients should update "
             "bookmarks. Search engines transfer ranking."),
            (304, "Not Modified",
             "Cache still valid. ETag/If-None-Match matched. Critical for "
             "reducing bandwidth on polled endpoints."),
            (307, "Temporary Redirect",
             "Must reuse same method for redirect. Unlike 301/302, POST "
             "stays POST. Used for load balancing."),
        ],
        "4xx Client Error": [
            (400, "Bad Request",
             "Malformed request. Invalid order parameters. Parse the error "
             "body for details."),
            (401, "Unauthorized",
             "Authentication required or token expired. Trading API key "
             "invalid or missing."),
            (403, "Forbidden",
             "Authenticated but not authorized. Account lacks permission "
             "for this instrument or operation."),
            (404, "Not Found",
             "Resource does not exist. Order ID not found. Check the "
             "requested path."),
            (408, "Request Timeout",
             "Server timed out waiting for request. Connection was idle "
             "too long. Retry with a new request."),
            (429, "Too Many Requests",
             "[CRITICAL IN HFT] Rate limit exceeded. Exchange throttling "
             "your requests. Check Retry-After header. Implement "
             "pre-throttling to stay under limits."),
        ],
        "5xx Server Error": [
            (500, "Internal Server Error",
             "Server bug. Unexpected exception. Log and alert. Do NOT "
             "blindly retry mutating requests."),
            (502, "Bad Gateway",
             "Upstream server returned invalid response. Load balancer "
             "could not reach backend. Often transient."),
            (503, "Service Unavailable",
             "Server overloaded or in maintenance. Check Retry-After. "
             "Exchange may be in a halt state."),
            (504, "Gateway Timeout",
             "Upstream server did not respond in time. Backend overloaded. "
             "May need circuit breaker."),
        ],
    }

    for category, codes in status_codes.items():
        print(f"\n  {category}")
        print(f"  {'='*65}")
        for code, name, description in codes:
            print(f"\n    {code} {name}")
            # Word-wrap description at ~60 chars
            words = description.split()
            line = "      "
            for word in words:
                if len(line) + len(word) + 1 > 70:
                    print(line)
                    line = "      " + word
                else:
                    line += " " + word if line.strip() else "      " + word
            if line.strip():
                print(line)

    # HFT-specific status code handling strategy
    print(f"\n--- HFT Status Code Handling Strategy ---")
    print()
    strategies = [
        ("2xx", "Process response. Log latency (X-Response-Time header)."),
        ("3xx", "Follow redirect (307/308 preserve method). Update cached URL."),
        ("400", "Log full request + response. Fix client-side bug. Do NOT retry."),
        ("401", "Refresh auth token. Retry once. If still 401, alert ops."),
        ("403", "Alert immediately. Permission issue requires manual fix."),
        ("404", "Log warning. Resource may have been deleted. Check order state."),
        ("429", "BACKOFF. Read Retry-After header. Reduce request rate. "
                "Pre-throttle to 80% of rate limit."),
        ("500", "Log + alert. Retry idempotent requests (GET/PUT/DELETE) "
                "with exponential backoff. Do NOT retry POST."),
        ("502/503", "Retry with backoff. Switch to backup endpoint if available."),
        ("504", "Retry with longer timeout. Consider async polling pattern."),
    ]

    print(f"  {'Code':<10} {'Strategy'}")
    print(f"  {'-'*10} {'-'*58}")
    for code, strategy in strategies:
        print(f"  {code:<10} {strategy}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 41: HTTP -- HYPERTEXT TRANSFER PROTOCOL")
    print("  Application Layer Protocol for Web and API Communication")
    print("=" * 70 + "\n")

    demo_1_http_request_response_parsing()
    demo_2_connection_model_comparison()
    demo_3_hpack_compression_simulation()
    demo_4_multiplexing_simulation()
    demo_5_status_code_reference()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. HTTP/1.0 opens a new TCP connection per request (2+ RTTs each).
       HTTP/1.1 introduced persistent connections (Keep-Alive by default)
       and pipelining, but still suffers from head-of-line blocking.

    2. HTTP/2 is a binary protocol that multiplexes multiple streams over
       a single TCP connection. Frames from different streams interleave
       freely, eliminating application-layer HOL blocking. Each frame
       has a 9-byte header with stream ID, type, flags, and length.

    3. HPACK header compression reduces repeated headers from hundreds
       of bytes to single-byte index references. The static table has
       61 pre-defined entries; the dynamic table learns new headers per
       connection. Typical compression ratios: 85-95% for API traffic.

    4. In HFT, HTTP is used for non-latency-critical paths: risk
       dashboards, position reporting, config management, monitoring
       (Prometheus). Latency-critical trading uses custom binary
       protocols (ITCH, OUCH, FIX/FAST) over raw TCP or UDP multicast.

    5. Status code 429 (Too Many Requests) is critical for exchange
       rate limiting. Trading systems must implement pre-throttling
       to stay under exchange-imposed request rate limits. Never blindly
       retry POST requests on 5xx errors (non-idempotent).

    6. HTTP/2 flow control (WINDOW_UPDATE) and stream priorities allow
       fine-grained bandwidth allocation. For admin interfaces serving
       multiple data streams (positions, risk, PnL), HTTP/2 multiplexing
       replaces the HTTP/1.1 pattern of 6-8 parallel TCP connections.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9110 — HTTP Semantics: methods, status codes, headers, and
#   content negotiation shared by all HTTP versions —
#   https://www.rfc-editor.org/rfc/rfc9110
# - RFC 9112 — HTTP/1.1: persistent connections, pipelining, chunked
#   transfer, and the Host header —
#   https://www.rfc-editor.org/rfc/rfc9112
# - RFC 9113 — HTTP/2: binary framing, streams, multiplexing, and HPACK —
#   https://www.rfc-editor.org/rfc/rfc9113
# - High Performance Browser Networking, ch.12 (Grigorik): HTTP/2
#   multiplexing, flow control, and HPACK explained with diagrams —
#   https://hpbn.co/http2/
# =============================================================================
