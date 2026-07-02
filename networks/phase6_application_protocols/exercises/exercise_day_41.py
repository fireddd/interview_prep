"""
Exercise Day 41: HTTP/1.1 and HTTP/2
=====================================

HTTP is the backbone of web-based APIs and increasingly of internal service
communication in trading infrastructure. Understanding the protocol at the
wire level matters for HFT systems where REST or gRPC endpoints sit on the
critical path for order management, risk checks, and position queries.

HTTP/1.1 introduced persistent connections and chunked transfer encoding,
but suffers from head-of-line blocking at the application layer. HTTP/2
addresses this with binary framing, multiplexed streams, header compression
(HPACK), and server push -- enabling multiple concurrent request/response
exchanges over a single TCP connection.

This exercise covers:
- Parsing raw HTTP/1.1 requests into structured components
- Building well-formed HTTP/1.1 responses from parts
- Implementing the HPACK static table for HTTP/2 header compression
- Modeling the HTTP/2 stream state machine and its transitions
- Quantifying connection efficiency gains of HTTP/2 over HTTP/1.1

All exercises use Python stdlib only. No third-party libraries.

Instructions:
1. Complete each exercise function (exercise_1 through exercise_5).
2. Check your work against the corresponding solution functions.
3. Run this file to execute all solutions and verify output.
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ SECTION
# =============================================================================
#
# Q1: In HTTP/1.1, what mechanism allows multiple requests to be sent over
#     a single TCP connection without closing it after each response?
#   A) Chunked transfer encoding
#   B) Persistent connections (Connection: keep-alive)
#   C) Pipelining with multiplexing
#   D) Content negotiation
#
# Q2: HTTP/2 multiplexing solves a fundamental limitation of HTTP/1.1.
#     What is that limitation?
#   A) HTTP/1.1 cannot compress headers
#   B) HTTP/1.1 suffers from head-of-line blocking -- a slow response
#      blocks all subsequent responses on the same connection
#   C) HTTP/1.1 does not support TLS encryption
#   D) HTTP/1.1 cannot handle binary payloads
#
# Q3: HPACK is the header compression scheme used in HTTP/2. Which of
#     the following best describes how it achieves compression?
#   A) It uses gzip to compress all headers as a single block
#   B) It uses a static table of common headers, a dynamic table built
#      during the connection, and Huffman encoding for values
#   C) It removes all duplicate headers from requests
#   D) It replaces header names with fixed 4-byte hash codes
#
# Q4: An HTTP response with status code 503 indicates:
#   A) The request was successful and the resource was created
#   B) The client sent a malformed request
#   C) The server is currently unable to handle the request (service unavailable)
#   D) The requested resource has been permanently moved
#
# Q5: Which of the following is NOT a feature introduced by HTTP/2?
#   A) Binary framing layer
#   B) Stream prioritization
#   C) End-to-end encryption requirement (mandatory TLS)
#   D) Server push
#


# =============================================================================
# QUIZ ANSWERS
# =============================================================================
#
# Q1: B) Persistent connections (Connection: keep-alive)
#   HTTP/1.1 defaults to persistent connections, allowing the client to
#   reuse the same TCP connection for multiple request/response pairs.
#   This eliminates the cost of repeated TCP handshakes. In HTTP/1.0,
#   each request required a new connection unless explicitly negotiated.
#
# Q2: B) HTTP/1.1 suffers from head-of-line blocking
#   Even with pipelining, HTTP/1.1 requires responses to be sent in the
#   same order as requests. A slow response blocks all subsequent ones.
#   HTTP/2 multiplexes independent streams over one connection, so a
#   slow stream does not block others at the application layer.
#
# Q3: B) Static table + dynamic table + Huffman encoding
#   HPACK maintains a static table (61 pre-defined header field entries)
#   and a per-connection dynamic table that accumulates headers seen
#   during the session. Integer indices replace full header strings,
#   and Huffman coding further compresses literal values.
#
# Q4: C) Service unavailable
#   503 means the server is temporarily unable to handle the request,
#   typically due to overload or maintenance. In trading systems, a 503
#   from a risk service is a critical signal -- the order gateway must
#   decide whether to reject the order or queue it for retry.
#
# Q5: C) End-to-end encryption requirement (mandatory TLS)
#   HTTP/2 does not mandate TLS at the protocol level (h2c exists for
#   cleartext). However, all major browsers require TLS for HTTP/2.
#   Binary framing, stream prioritization, and server push are all
#   genuine HTTP/2 features.
#


# =============================================================================
# EXERCISES
# =============================================================================

def exercise_1(raw_request: str) -> dict:
    """
    Exercise 1: HTTP/1.1 Request Parser

    Given a raw HTTP request string, parse it into its components.

    The raw request follows standard HTTP/1.1 format:
        METHOD PATH HTTP/VERSION\r\n
        Header-Name: Header-Value\r\n
        ...
        \r\n
        optional body

    TODO:
      - Split the request into head (headers section) and body using
        the blank line separator '\r\n\r\n'.
      - Parse the request line (first line) to extract method, path, version.
      - Parse each subsequent header line into a dict (header names should
        be stored as-is, values stripped of leading/trailing whitespace).
      - Return a dict with keys: 'method', 'path', 'version', 'headers', 'body'.
      - If there is no body, 'body' should be an empty string.

    HFT context: Order management systems often parse HTTP requests at
    the gateway layer. Fast parsing of the request line and headers is
    critical for routing decisions before the full body is even read.
    """
    pass


def exercise_2(status_code: int, headers: dict, body: str) -> str:
    """
    Exercise 2: HTTP/1.1 Response Builder

    Given a status code, headers dict, and body string, build a properly
    formatted HTTP/1.1 response string.

    TODO:
      - Map the status code to its reason phrase. Support at least:
        200 OK, 201 Created, 204 No Content, 301 Moved Permanently,
        400 Bad Request, 401 Unauthorized, 403 Forbidden, 404 Not Found,
        500 Internal Server Error, 503 Service Unavailable.
      - Build the status line: "HTTP/1.1 {code} {reason}\r\n"
      - Automatically add a Content-Length header based on the body length
        in bytes (UTF-8 encoded). Do NOT add Content-Length if body is empty
        and status is 204.
      - Append each header as "Name: Value\r\n".
      - Append the blank line separator and body.
      - Return the complete response string.

    HFT context: Internal microservices in trading platforms often build
    HTTP responses for health checks, position queries, and risk reports.
    Correct Content-Length prevents connection hangs and parsing errors.
    """
    pass


def exercise_3(index: int) -> tuple:
    """
    Exercise 3: HPACK Static Table Lookup

    Implement the first 20 entries of the HPACK static table (RFC 7541,
    Appendix A) and return the entry at the given 1-based index.

    The HPACK static table maps integer indices to (name, value) pairs.
    Index 1 is (':authority', ''), index 2 is (':method', 'GET'), etc.

    TODO:
      - Define the first 20 entries of the HPACK static table as a list
        of (name, value) tuples. Entries with no predefined value use ''.
      - Given a 1-based index, return the (name, value) tuple.
      - Raise IndexError if the index is out of range (< 1 or > table size).

    Reference (first 20 entries):
      1  :authority         (empty)
      2  :method            GET
      3  :method            POST
      4  :path              /
      5  :path              /index.html
      6  :scheme            http
      7  :scheme            https
      8  :status            200
      9  :status            204
      10 :status            206
      11 :status            304
      12 :status            400
      13 :status            404
      14 :status            500
      15 accept-charset     (empty)
      16 accept-encoding    gzip, deflate
      17 accept-language    (empty)
      18 accept-ranges      (empty)
      19 accept             (empty)
      20 access-control-allow-origin (empty)

    HFT context: HPACK compression reduces header overhead on every
    request. In a system making thousands of API calls per second to
    downstream services, even small per-request savings compound into
    meaningful bandwidth and latency reductions.
    """
    pass


def exercise_4(current_state: str, event: str) -> str:
    """
    Exercise 4: HTTP/2 Stream State Machine

    Implement the HTTP/2 stream state machine as defined in RFC 7540,
    Section 5.1. Given a current state and an event (frame type + flags),
    return the next state.

    States:
      'idle', 'open', 'reserved_local', 'reserved_remote',
      'half_closed_local', 'half_closed_remote', 'closed'

    Events (simplified):
      'send_headers'         - sending a HEADERS frame (without END_STREAM)
      'recv_headers'         - receiving a HEADERS frame (without END_STREAM)
      'send_headers_es'      - sending HEADERS with END_STREAM flag
      'recv_headers_es'      - receiving HEADERS with END_STREAM flag
      'send_end_stream'      - sending a DATA/HEADERS frame with END_STREAM
      'recv_end_stream'      - receiving a DATA/HEADERS frame with END_STREAM
      'send_rst_stream'      - sending RST_STREAM
      'recv_rst_stream'      - receiving RST_STREAM
      'send_push_promise'    - sending PUSH_PROMISE
      'recv_push_promise'    - receiving PUSH_PROMISE

    TODO:
      - Define the transition table mapping (state, event) -> next_state.
      - Key transitions:
          idle + send_headers           -> open
          idle + recv_headers           -> open
          idle + send_headers_es        -> half_closed_local
          idle + recv_headers_es        -> half_closed_remote
          idle + send_push_promise      -> reserved_local
          idle + recv_push_promise      -> reserved_remote
          open + send_end_stream        -> half_closed_local
          open + recv_end_stream        -> half_closed_remote
          open + send_rst_stream        -> closed
          open + recv_rst_stream        -> closed
          half_closed_local + recv_end_stream  -> closed
          half_closed_local + send_rst_stream  -> closed
          half_closed_local + recv_rst_stream  -> closed
          half_closed_remote + send_end_stream -> closed
          half_closed_remote + send_rst_stream -> closed
          half_closed_remote + recv_rst_stream -> closed
          reserved_local + send_headers        -> half_closed_remote
          reserved_local + send_rst_stream     -> closed
          reserved_remote + recv_headers       -> half_closed_local
          reserved_remote + recv_rst_stream    -> closed
      - Raise ValueError for invalid (state, event) combinations.
      - Return the new state string.

    HFT context: Understanding stream states is critical when debugging
    HTTP/2-based APIs under load. A stream stuck in half_closed state
    or unexpected RST_STREAM frames can indicate backpressure or errors
    in downstream risk/execution services.
    """
    pass


def exercise_5(num_requests: int, avg_rtt_ms: float,
               max_connections_h1: int = 6) -> dict:
    """
    Exercise 5: Connection Efficiency Calculator

    Compare the total time to complete a batch of HTTP requests under
    HTTP/1.1 (sequential over limited connections) vs HTTP/2 (multiplexed
    over a single connection).

    Assumptions:
      - Each request takes exactly 1 RTT to complete (send + receive).
      - HTTP/1.1: The browser/client opens up to max_connections_h1
        parallel connections. Requests are distributed evenly across
        connections and processed sequentially within each connection.
        Include one RTT for TCP handshake per connection.
      - HTTP/2: A single connection is used. All requests are multiplexed
        and sent concurrently in a single RTT (after the initial connection
        setup). Include one RTT for TCP handshake + one RTT for TLS/ALPN
        negotiation.

    TODO:
      - Calculate HTTP/1.1 total time:
          requests_per_conn = ceil(num_requests / max_connections_h1)
          h1_time = (1 + requests_per_conn) * avg_rtt_ms
          (1 RTT for handshake + requests_per_conn RTTs for requests)
      - Calculate HTTP/2 total time:
          h2_time = (2 + 1) * avg_rtt_ms
          (1 RTT TCP handshake + 1 RTT TLS + 1 RTT for all multiplexed requests)
      - Calculate speedup factor: h1_time / h2_time
      - Return dict with keys:
          'num_requests', 'avg_rtt_ms', 'max_connections_h1',
          'h1_total_ms', 'h2_total_ms', 'speedup_factor' (rounded to 2 decimals)

    HFT context: When a trading system needs to fan out 50 risk queries
    across microservices, HTTP/2 multiplexing can collapse what would be
    multiple sequential round trips into a single RTT. At 1ms RTT within
    a data center, this is the difference between 10ms and 3ms total.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(raw_request: str) -> dict:
    """Solution for Exercise 1: HTTP/1.1 Request Parser."""
    # Split head and body on the blank line
    if '\r\n\r\n' in raw_request:
        head, body = raw_request.split('\r\n\r\n', 1)
    else:
        head = raw_request
        body = ''

    lines = head.split('\r\n')

    # Parse request line
    request_line = lines[0]
    parts = request_line.split(' ', 2)
    if len(parts) != 3:
        raise ValueError(f"Malformed request line: {request_line!r}")
    method, path, version = parts

    # Parse headers
    headers = {}
    for line in lines[1:]:
        if ':' not in line:
            continue
        name, value = line.split(':', 1)
        headers[name.strip()] = value.strip()

    return {
        'method': method,
        'path': path,
        'version': version,
        'headers': headers,
        'body': body,
    }


def solution_2(status_code: int, headers: dict, body: str) -> str:
    """Solution for Exercise 2: HTTP/1.1 Response Builder."""
    reason_phrases = {
        200: 'OK',
        201: 'Created',
        204: 'No Content',
        301: 'Moved Permanently',
        400: 'Bad Request',
        401: 'Unauthorized',
        403: 'Forbidden',
        404: 'Not Found',
        500: 'Internal Server Error',
        503: 'Service Unavailable',
    }

    reason = reason_phrases.get(status_code, 'Unknown')
    response = f'HTTP/1.1 {status_code} {reason}\r\n'

    # Add Content-Length unless 204 with empty body
    body_bytes = body.encode('utf-8')
    if not (status_code == 204 and len(body_bytes) == 0):
        headers = dict(headers)  # copy to avoid mutating input
        headers['Content-Length'] = str(len(body_bytes))

    for name, value in headers.items():
        response += f'{name}: {value}\r\n'

    response += '\r\n'
    response += body

    return response


def solution_3(index: int) -> tuple:
    """Solution for Exercise 3: HPACK Static Table Lookup."""
    # HPACK static table, first 20 entries (RFC 7541, Appendix A)
    # Index is 1-based in the spec.
    static_table = [
        (':authority', ''),
        (':method', 'GET'),
        (':method', 'POST'),
        (':path', '/'),
        (':path', '/index.html'),
        (':scheme', 'http'),
        (':scheme', 'https'),
        (':status', '200'),
        (':status', '204'),
        (':status', '206'),
        (':status', '304'),
        (':status', '400'),
        (':status', '404'),
        (':status', '500'),
        ('accept-charset', ''),
        ('accept-encoding', 'gzip, deflate'),
        ('accept-language', ''),
        ('accept-ranges', ''),
        ('accept', ''),
        ('access-control-allow-origin', ''),
    ]

    if index < 1 or index > len(static_table):
        raise IndexError(
            f"HPACK static table index {index} out of range "
            f"(valid: 1-{len(static_table)})"
        )

    return static_table[index - 1]


def solution_4(current_state: str, event: str) -> str:
    """Solution for Exercise 4: HTTP/2 Stream State Machine."""
    transitions = {
        # From idle
        ('idle', 'send_headers'):       'open',
        ('idle', 'recv_headers'):       'open',
        ('idle', 'send_headers_es'):    'half_closed_local',
        ('idle', 'recv_headers_es'):    'half_closed_remote',
        ('idle', 'send_push_promise'):  'reserved_local',
        ('idle', 'recv_push_promise'):  'reserved_remote',

        # From open
        ('open', 'send_end_stream'):    'half_closed_local',
        ('open', 'recv_end_stream'):    'half_closed_remote',
        ('open', 'send_rst_stream'):    'closed',
        ('open', 'recv_rst_stream'):    'closed',

        # From half_closed_local (we sent END_STREAM, waiting for remote)
        ('half_closed_local', 'recv_end_stream'):   'closed',
        ('half_closed_local', 'send_rst_stream'):   'closed',
        ('half_closed_local', 'recv_rst_stream'):   'closed',

        # From half_closed_remote (remote sent END_STREAM, we can still send)
        ('half_closed_remote', 'send_end_stream'):  'closed',
        ('half_closed_remote', 'send_rst_stream'):  'closed',
        ('half_closed_remote', 'recv_rst_stream'):  'closed',

        # From reserved_local (we sent PUSH_PROMISE)
        ('reserved_local', 'send_headers'):     'half_closed_remote',
        ('reserved_local', 'send_rst_stream'):  'closed',

        # From reserved_remote (we received PUSH_PROMISE)
        ('reserved_remote', 'recv_headers'):    'half_closed_local',
        ('reserved_remote', 'recv_rst_stream'): 'closed',
    }

    key = (current_state, event)
    if key not in transitions:
        raise ValueError(
            f"Invalid transition: state={current_state!r}, event={event!r}"
        )

    return transitions[key]


def solution_5(num_requests: int, avg_rtt_ms: float,
               max_connections_h1: int = 6) -> dict:
    """Solution for Exercise 5: Connection Efficiency Calculator."""
    import math

    # HTTP/1.1: distribute requests across connections
    requests_per_conn = math.ceil(num_requests / max_connections_h1)
    # 1 RTT for TCP handshake + N RTTs for sequential requests on slowest conn
    h1_total_ms = (1 + requests_per_conn) * avg_rtt_ms

    # HTTP/2: single connection, all requests multiplexed
    # 1 RTT TCP handshake + 1 RTT TLS/ALPN + 1 RTT for all requests in parallel
    h2_total_ms = 3 * avg_rtt_ms

    speedup = round(h1_total_ms / h2_total_ms, 2)

    return {
        'num_requests': num_requests,
        'avg_rtt_ms': avg_rtt_ms,
        'max_connections_h1': max_connections_h1,
        'h1_total_ms': h1_total_ms,
        'h2_total_ms': h2_total_ms,
        'speedup_factor': speedup,
    }


# =============================================================================
# MAIN
# =============================================================================

if __name__ == '__main__':
    print("=" * 65)
    print("Day 41: HTTP/1.1 and HTTP/2 - Solution Outputs")
    print("=" * 65)

    # Solution 1: Parse HTTP request
    print("\n--- Solution 1: HTTP Request Parser ---")
    raw = (
        "GET /api/v1/orders?symbol=AAPL HTTP/1.1\r\n"
        "Host: trading.internal:8080\r\n"
        "Accept: application/json\r\n"
        "Authorization: Bearer tok_abc123\r\n"
        "X-Request-ID: req-00042\r\n"
        "\r\n"
    )
    parsed = solution_1(raw)
    print(f"  Method  : {parsed['method']}")
    print(f"  Path    : {parsed['path']}")
    print(f"  Version : {parsed['version']}")
    print(f"  Headers : {len(parsed['headers'])} entries")
    for name, value in parsed['headers'].items():
        print(f"    {name}: {value}")
    print(f"  Body    : {parsed['body']!r}")

    raw_post = (
        "POST /api/v1/orders HTTP/1.1\r\n"
        "Host: trading.internal:8080\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: 52\r\n"
        "\r\n"
        '{"symbol": "AAPL", "side": "buy", "qty": 100, "px": 150.25}'
    )
    parsed_post = solution_1(raw_post)
    print(f"\n  POST request body: {parsed_post['body']}")

    # Solution 2: Build HTTP response
    print("\n--- Solution 2: HTTP Response Builder ---")
    resp = solution_2(
        200,
        {'Content-Type': 'application/json', 'X-Latency-Us': '42'},
        '{"status": "filled", "order_id": "ord-99"}',
    )
    print("  Response:")
    for line in resp.split('\r\n'):
        print(f"    {line}")

    resp_204 = solution_2(204, {}, '')
    print("  204 No Content response:")
    for line in resp_204.split('\r\n'):
        print(f"    {line}")

    # Solution 3: HPACK static table
    print("\n--- Solution 3: HPACK Static Table Lookup ---")
    test_indices = [1, 2, 3, 4, 7, 8, 14, 16, 20]
    print(f"  {'Index':>5s}  {'Name':<35s}  {'Value':<20s}")
    print(f"  {'-----':>5s}  {'----':<35s}  {'-----':<20s}")
    for idx in test_indices:
        name, value = solution_3(idx)
        display_val = value if value else '(empty)'
        print(f"  {idx:>5d}  {name:<35s}  {display_val:<20s}")

    print("\n  Out-of-range test:")
    for bad_idx in [0, 21, -1]:
        try:
            solution_3(bad_idx)
            print(f"    Index {bad_idx}: ERROR - should have raised IndexError")
        except IndexError as e:
            print(f"    Index {bad_idx}: IndexError raised correctly")

    # Solution 4: HTTP/2 stream state machine
    print("\n--- Solution 4: HTTP/2 Stream State Machine ---")
    # Walk through a typical request/response lifecycle
    scenarios = [
        ("Full request/response cycle", [
            ('idle', 'send_headers'),
            ('open', 'send_end_stream'),
            ('half_closed_local', 'recv_end_stream'),
        ]),
        ("Server push lifecycle", [
            ('idle', 'recv_push_promise'),
            ('reserved_remote', 'recv_headers'),
            ('half_closed_local', 'recv_end_stream'),
        ]),
        ("RST_STREAM from open", [
            ('idle', 'send_headers'),
            ('open', 'recv_rst_stream'),
        ]),
    ]

    for scenario_name, transitions in scenarios:
        print(f"\n  Scenario: {scenario_name}")
        for state, event in transitions:
            new_state = solution_4(state, event)
            print(f"    {state:<25s} + {event:<22s} -> {new_state}")

    print("\n  Invalid transition test:")
    try:
        solution_4('closed', 'send_headers')
        print("    ERROR - should have raised ValueError")
    except ValueError:
        print("    closed + send_headers: ValueError raised correctly")

    # Solution 5: Connection efficiency
    print("\n--- Solution 5: Connection Efficiency Calculator ---")
    test_cases = [
        (6, 50.0, 6),
        (24, 50.0, 6),
        (50, 10.0, 6),
        (100, 1.0, 6),
        (12, 100.0, 6),
    ]

    print(f"  {'Reqs':>5s}  {'RTT':>6s}  {'Conns':>5s}  "
          f"{'H1 (ms)':>9s}  {'H2 (ms)':>9s}  {'Speedup':>8s}")
    print(f"  {'-----':>5s}  {'------':>6s}  {'-----':>5s}  "
          f"{'---------':>9s}  {'---------':>9s}  {'--------':>8s}")

    for reqs, rtt, conns in test_cases:
        result = solution_5(reqs, rtt, conns)
        print(f"  {result['num_requests']:>5d}  "
              f"{result['avg_rtt_ms']:>6.1f}  "
              f"{result['max_connections_h1']:>5d}  "
              f"{result['h1_total_ms']:>9.1f}  "
              f"{result['h2_total_ms']:>9.1f}  "
              f"{result['speedup_factor']:>7.2f}x")

    print("\n" + "=" * 65)
    print("All solutions executed successfully.")
    print("=" * 65)
