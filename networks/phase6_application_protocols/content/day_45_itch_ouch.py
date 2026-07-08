"""
Day 45: NASDAQ ITCH & OUCH Protocols
======================================

Topics Covered:
    1. NASDAQ ITCH Protocol (Market Data Feed)
    2. ITCH Message Types and Binary Format
    3. NASDAQ OUCH Protocol (Order Entry)
    4. SoupBinTCP Framing Layer
    5. MoldUDP64 Multicast Delivery
    6. ITCH/OUCH vs FIX Protocol Comparison

=============================================================================
SECTION 1: NASDAQ ITCH PROTOCOL -- MARKET DATA FEED
=============================================================================

ITCH is the NASDAQ TotalView-ITCH protocol, a pure binary, one-way broadcast
feed that disseminates the full depth of book for every security listed on
NASDAQ. Unlike FIX (text-based, bidirectional), ITCH is designed for raw
speed: zero parsing ambiguity, fixed-length fields, and no delimiters.

Why HFT firms care: ITCH is the fastest way to receive NASDAQ market data.
Every HFT firm with a NASDAQ strategy consumes the ITCH feed directly
rather than using a normalized vendor feed. The difference in parse time
between ITCH and FIX can be 100-500 nanoseconds per message -- multiplied
across millions of messages per second, this is the difference between
profit and loss.

Architecture:

    NASDAQ Matching Engine
           |
           v
    +------------------+
    | ITCH Feed        |  One-way broadcast (UDP multicast via MoldUDP64)
    | (Market Data)    |  No request/response -- pure push
    +------------------+
           |
     +-----+-----+-----+-----+
     |     |     |     |     |
     v     v     v     v     v
    HFT1  HFT2  HFT3  MM1  MM2    (All receive identical stream)

Key properties of ITCH:
    - Binary protocol (no text parsing, no delimiters)
    - One-way broadcast (exchange -> participants)
    - Every message starts with 1-byte message type
    - Fixed-length messages (length determined by type)
    - No request/response semantics
    - Full depth of book (every order add, modify, cancel, execute)
    - Delivered via MoldUDP64 multicast or SoupBinTCP (TCP replay)


=============================================================================
SECTION 2: ITCH MESSAGE FORMAT
=============================================================================

Every ITCH message begins with a single byte identifying the message type.
The remaining fields are fixed-length, packed binary with big-endian byte
order. There are no field delimiters, no tag-value pairs, no XML/JSON.

Generic ITCH message layout:

    +------+----------------------------------------------+
    | Type | Payload (fixed-length binary fields)         |
    | 1B   | varies by type (but fixed for each type)     |
    +------+----------------------------------------------+

Common ITCH 5.0 message types and their sizes:

    +------+----------------------------+-------+---------------------------+
    | Type | Name                       | Bytes | Description               |
    +------+----------------------------+-------+---------------------------+
    |  S   | System Event               |  12   | Market open/close signals |
    |  R   | Stock Directory            |  39   | Stock metadata            |
    |  A   | Add Order (no MPID)        |  36   | New visible order         |
    |  F   | Add Order (with MPID)      |  40   | New attributed order      |
    |  E   | Order Executed             |  31   | Shares executed           |
    |  C   | Order Executed w/ Price    |  36   | Execution at diff price   |
    |  X   | Order Cancel               |  23   | Partial cancel            |
    |  D   | Order Delete               |  19   | Full order removal        |
    |  U   | Order Replace              |  35   | Modify existing order     |
    |  P   | Trade (Non-Cross)          |  44   | Trade report              |
    |  Q   | Cross Trade                |  40   | Opening/closing cross     |
    |  H   | Stock Trading Action       |  25   | Halt/resume trading       |
    +------+----------------------------+-------+---------------------------+

Add Order (type 'A') -- 36 bytes total:

    +------+--------+-----------+------+------+--------+-------+-------+
    | Type | Stock  | Timestamp | Ref  | Side | Shares | Stock | Price |
    | 1B   | Locate | 6B        | Num  | 1B   | 4B     | 8B    | 4B    |
    |      | 2B     |           | 8B   |      |        |       |       |
    +------+--------+-----------+------+------+--------+-------+-------+
      'A'   uint16   6-byte      uint64 'B'    uint32  8-char  uint32
                     nanosec     order         shares  alpha   price*4
                     since       ref                          (fixed
                     midnight    number                        point)

    Price encoding: price is in fixed-point format with 4 decimal places.
    A price of 1500000 means $150.0000. This avoids floating-point entirely.

Trade message (type 'P') -- 44 bytes total:

    +------+--------+-----------+------+------+--------+-------+-------+------+
    | Type | Stock  | Timestamp | Ref  | Side | Shares | Stock | Price | Match|
    | 1B   | Locate | 6B        | Num  | 1B   | 4B     | 8B    | 4B    | Num  |
    |      | 2B     |           | 8B   |      |        |       |       | 8B   |
    +------+--------+-----------+------+------+--------+-------+-------+------+

HFT relevance: Because every field is at a known byte offset, an ITCH
parser can extract any field with a single memory read -- no scanning for
delimiters, no string-to-integer conversion. A well-optimized ITCH parser
on modern hardware can process a message in under 20 nanoseconds.


=============================================================================
SECTION 3: NASDAQ OUCH PROTOCOL -- ORDER ENTRY
=============================================================================

OUCH is the NASDAQ order entry protocol. Where ITCH is one-way (exchange
to participant), OUCH is bidirectional: the participant sends orders to
the exchange, and the exchange sends back acknowledgements, fills, and
cancellations.

OUCH is also binary, for the same reason as ITCH: minimal parse time.
It rides on top of SoupBinTCP, which provides framing and session
management over a TCP connection.

    Participant                          NASDAQ
    +----------+                     +----------+
    |          |  -- Enter Order --> |          |
    |  OUCH    |  <-- Accepted ---  | Matching |
    |  Client  |  <-- Executed ---  | Engine   |
    |          |  -- Cancel Ord --> |          |
    |          |  <-- Canceled ---  |          |
    +----------+                     +----------+
         |                                |
         +---- SoupBinTCP (TCP) ----------+

OUCH message types (Inbound -- participant to exchange):

    +------+--------------------+-------+------------------------------+
    | Type | Name               | Bytes | Description                  |
    +------+--------------------+-------+------------------------------+
    |  O   | Enter Order        |  49   | Submit a new order           |
    |  U   | Replace Order      |  47   | Modify price/qty of order    |
    |  X   | Cancel Order       |  10   | Request cancellation         |
    +------+--------------------+-------+------------------------------+

OUCH message types (Outbound -- exchange to participant):

    +------+--------------------+-------+------------------------------+
    | Type | Name               | Bytes | Description                  |
    +------+--------------------+-------+------------------------------+
    |  A   | Accepted           |  66   | Order acknowledged           |
    |  U   | Replaced           |  52   | Replacement confirmed        |
    |  C   | Canceled           |  28   | Cancellation confirmed       |
    |  E   | Executed           |  40   | Partial/full fill            |
    |  J   | Rejected           |  24   | Order rejected               |
    +------+--------------------+-------+------------------------------+

Enter Order (type 'O') key fields:

    +------+---------+------+--------+-------+-------+---------+------+
    | Type | Order   | Side | Shares | Stock | Price | Time In | Firm |
    | 1B   | Token   | 1B   | 4B     | 8B    | 4B    | Force   | 4B   |
    |      | 14B     |      |        |       |       | 4B      |      |
    +------+---------+------+--------+-------+-------+---------+------+


=============================================================================
SECTION 4: SoupBinTCP FRAMING
=============================================================================

SoupBinTCP is the session-layer framing protocol used to carry OUCH (and
other NASDAQ protocols) over TCP. It solves TCP's stream-oriented nature
by adding message boundaries.

Frame format:

    +------------------+------------------+----------------------------+
    | Packet Length     | Packet Type      | Payload                    |
    | 2 bytes (big-    | 1 byte           | (Packet Length - 1) bytes  |
    | endian uint16)   |                  |                            |
    +------------------+------------------+----------------------------+

    Packet Length = number of bytes AFTER the length field itself
                  = 1 (packet type) + payload length

SoupBinTCP packet types:

    +------+--------------------+------------------------------------------+
    | Type | Name               | Description                              |
    +------+--------------------+------------------------------------------+
    |  +   | Debug              | Debug/text message                       |
    |  A   | Login Accepted     | Server accepts login                     |
    |  J   | Login Rejected     | Server rejects login (reason code)       |
    |  S   | Sequenced Data     | Application message (OUCH msg inside)    |
    |  H   | Server Heartbeat   | Server is alive (empty payload)          |
    |  Z   | End of Session     | Server closing connection                |
    |  L   | Login Request      | Client login attempt                     |
    |  U   | Unsequenced Data   | Client-to-server data (OUCH order inside)|
    |  R   | Client Heartbeat   | Client is alive (empty payload)          |
    |  O   | Logout Request     | Client wants to disconnect               |
    +------+--------------------+------------------------------------------+

Login Request payload:

    +------------+-----------+----------------------------+
    | Username   | Password  | Requested Session /        |
    | 6 bytes    | 10 bytes  | Requested Sequence Number  |
    | alpha      | alpha     | 10B + 20B                  |
    +------------+-----------+----------------------------+

HFT relevance: SoupBinTCP's 2-byte length prefix means zero scanning
overhead to find message boundaries. The receiver reads 2 bytes, knows
the exact message length, reads that many bytes, and immediately begins
parsing the OUCH payload. No scanning for newlines or delimiters.


=============================================================================
SECTION 5: MoldUDP64 MULTICAST DELIVERY
=============================================================================

MoldUDP64 is the transport protocol for delivering ITCH messages via UDP
multicast. It provides sequencing and session management on top of raw
UDP, enabling receivers to detect gaps and request retransmissions.

MoldUDP64 packet format:

    +------------+------------------+---------+--------+--------+-----+
    | Session    | Sequence         | Message | Msg 1  | Msg 2  | ... |
    | 10 bytes   | Number           | Count   | (len+  | (len+  |     |
    | alpha      | 8 bytes (uint64) | 2B      |  data) |  data) |     |
    +------------+------------------+---------+--------+--------+-----+

    Each message within the packet:
    +-------------------+---------------------------+
    | Message Length     | Message Data (ITCH msg)   |
    | 2 bytes (uint16)  | (Message Length) bytes     |
    +-------------------+---------------------------+

Key fields:
    - Session (10 bytes): Identifies the trading session/day
    - Sequence Number (8 bytes): Sequence of first message in this packet
    - Message Count (2 bytes): Number of messages in this packet
    - Each message is length-prefixed (2-byte length + data)

Gap detection: If a receiver's expected sequence number does not match the
packet's sequence number, it knows messages were lost. It can then request
retransmission via a separate TCP-based rewind/recovery service.

    Sequence: 1001         Sequence: 1004
    Count: 3               Count: 2
    +----+----+----+       +----+----+
    |1001|1002|1003|       |1004|1005|     <-- Gap! Missing nothing here
    +----+----+----+       +----+----+     but if next is 1008, msgs
                                           1006-1007 are missing.

HFT relevance: MoldUDP64 multicast means all participants receive data
simultaneously (within network propagation delays). There is no per-client
TCP connection overhead. Gap detection is critical -- if you miss an Add
Order message, your book is wrong until you recover.


=============================================================================
SECTION 6: ITCH/OUCH vs FIX -- BINARY vs TEXT
=============================================================================

FIX (Financial Information eXchange) is the industry standard for trading
communications. It is text-based with tag=value pairs separated by SOH
(0x01) delimiters. ITCH and OUCH are NASDAQ-specific binary alternatives.

Comparison:

    +------------------+-------------------+---------------------------+
    | Property         | ITCH/OUCH         | FIX                       |
    +------------------+-------------------+---------------------------+
    | Encoding         | Binary            | Text (ASCII tag=value)    |
    | Parsing          | Direct offset     | Scan for delimiters       |
    | Message size     | 19-50 bytes       | 100-500+ bytes            |
    | Parse latency    | ~20 ns            | ~200-500 ns               |
    | Flexibility      | Fixed schema      | Extensible (custom tags)  |
    | Readability      | Needs decoder     | Human-readable (mostly)   |
    | Adoption         | NASDAQ only       | Industry-wide standard    |
    | Direction        | ITCH=one-way      | Bidirectional             |
    |                  | OUCH=bidirectional |                           |
    | Field types      | Fixed-point int   | Strings (need atoi/atof)  |
    | Versioning       | Major versions    | Tag-based, backward-compat|
    +------------------+-------------------+---------------------------+

FIX example (New Order Single):

    8=FIX.4.2|9=130|35=D|49=SENDER|56=TARGET|34=5|52=20240101-12:00:00|
    11=ORD001|55=AAPL|54=1|38=100|40=2|44=150.25|59=0|10=128|

    That is ~130 bytes, requires scanning for '|' (SOH), string-to-int
    for every numeric field, and string comparison for every tag.

ITCH equivalent (Add Order 'A'):
    36 bytes, direct struct.unpack(), zero string conversion.

FIX example parsing pseudocode:
    for each byte in message:
        if byte == SOH:
            split tag=value
            convert tag string to int
            switch on tag:
                convert value string to appropriate type

ITCH parsing pseudocode:
    type = buffer[0]
    timestamp = read_6_bytes(buffer, 5)
    shares = read_4_bytes(buffer, 20)
    price = read_4_bytes(buffer, 32)
    # Done. No scanning, no conversion.

HFT bottom line: Every nanosecond of parse time is a nanosecond of
additional latency before your strategy can react. ITCH/OUCH exist
because FIX is too slow for the most latency-sensitive applications.
Real HFT firms use ITCH for market data and OUCH (or similar binary
protocols like BOE on CBOE) for order entry. FIX is relegated to
back-office, compliance, and slower trading strategies.


=============================================================================
SECTION 7: HFT INTERVIEW Q&A
=============================================================================

Q1: Why does NASDAQ use a separate protocol for market data (ITCH) vs
    order entry (OUCH) instead of one bidirectional protocol?
A1: Separation of concerns. Market data is one-to-many (multicast) while
    order entry is one-to-one (TCP). ITCH can be optimized for broadcast
    (UDP multicast via MoldUDP64) while OUCH can be optimized for reliable
    delivery (TCP via SoupBinTCP). This also means market data consumers
    who do not trade need not establish a TCP session.

Q2: How does an ITCH consumer build a limit order book?
A2: Process messages sequentially: 'A'/'F' (Add Order) inserts into the
    book at the given price level. 'E'/'C' (Execute) reduces shares at
    that level. 'X' (Cancel) reduces shares. 'D' (Delete) removes the
    order entirely. 'U' (Replace) is a delete + add. The book must be
    rebuilt in strict sequence order -- any gap means the book is invalid.

Q3: What happens if a MoldUDP64 packet is lost?
A3: The receiver detects a gap via the sequence number. It must request
    retransmission from the TCP-based rewind server. During the gap, the
    book state is uncertain. HFT firms use redundant feeds (Feed A and
    Feed B from NASDAQ) and arbitrate between them to minimize gap impact.

Q4: Why is fixed-point pricing used instead of floating-point?
A4: Floating-point (IEEE 754) cannot exactly represent many decimal
    values (e.g., 0.1 becomes 0.10000000000000001). Financial prices
    must be exact. ITCH uses a 4-decimal fixed-point integer: the price
    $150.2500 is stored as the integer 1502500. No rounding errors, no
    floating-point comparison issues, and integer comparison is faster
    than floating-point comparison.

Q5: What is the advantage of SoupBinTCP over raw TCP for OUCH?
A5: TCP is a byte stream -- it has no concept of message boundaries. Two
    OUCH messages might arrive in a single TCP segment, or one message
    might be split across two segments. SoupBinTCP's 2-byte length prefix
    solves this cleanly. It also provides session management (login,
    heartbeat, sequence numbers) that would otherwise need to be built
    into OUCH itself.

Q6: How would you optimize an ITCH parser for lowest latency?
A6: (1) Use a single memcpy or direct pointer cast instead of
    struct.unpack() -- avoid function call overhead. (2) Branch on the
    message type byte first, then use compile-time-known offsets. (3) Use
    SIMD instructions for multi-byte field extraction. (4) Pre-allocate
    all data structures (no malloc in the hot path). (5) Pin the parser
    thread to a dedicated CPU core. (6) Use huge pages to reduce TLB
    misses. In C/C++, an optimized ITCH parser processes a message in
    10-20 nanoseconds.

Q7: Compare MoldUDP64 multicast delivery with TCP-based market data.
A7: Multicast: one packet from exchange reaches all subscribers
    simultaneously. O(1) for the exchange regardless of subscriber count.
    TCP: exchange must send a separate copy to each subscriber -- O(N)
    work. Multicast has lower and more deterministic latency for the
    first byte, but no built-in reliability (hence MoldUDP64's sequence
    numbers for gap detection). TCP has built-in reliability but higher
    latency and unfair delivery (some TCP connections may be faster).
"""

import struct
import time


# =============================================================================
# DEMO 1: Parse ITCH Add Order Message
# =============================================================================

def demo_1_parse_itch_add_order():
    """Parse a simulated ITCH 5.0 Add Order (type 'A') message from raw bytes."""
    print("=" * 70)
    print("DEMO 1: Parse ITCH Add Order Message (Type 'A')")
    print("=" * 70)

    # ITCH Add Order (type A) -- 36 bytes total
    # Layout:
    #   Byte 0:     Message Type       (1 byte,  char)
    #   Byte 1-2:   Stock Locate       (2 bytes, uint16)
    #   Byte 3-4:   Tracking Number    (2 bytes, uint16)
    #   Byte 5-10:  Timestamp          (6 bytes, uint48 -- nanoseconds since midnight)
    #   Byte 11-18: Order Ref Number   (8 bytes, uint64)
    #   Byte 19:    Buy/Sell Indicator  (1 byte,  char -- 'B' or 'S')
    #   Byte 20-23: Shares             (4 bytes, uint32)
    #   Byte 24-31: Stock              (8 bytes, alpha -- right-padded with spaces)
    #   Byte 32-35: Price              (4 bytes, uint32 -- 4 decimal fixed-point)

    # Build a sample Add Order message
    msg_type = b'A'
    stock_locate = struct.pack('!H', 1234)
    tracking_num = struct.pack('!H', 0)
    # Timestamp: 10:30:15.123456789 = 10*3600 + 30*60 + 15 = 37815 seconds
    # = 37815 * 1_000_000_000 + 123_456_789 nanoseconds
    ts_nanos = 37815 * 1_000_000_000 + 123_456_789
    # Pack as 6 bytes (big-endian): we use a uint64 then take last 6 bytes
    ts_packed = struct.pack('!Q', ts_nanos)[2:]  # drop first 2 bytes of 8
    order_ref = struct.pack('!Q', 7890123456)
    side = b'B'
    shares = struct.pack('!I', 500)
    stock = b'AAPL    '  # 8 bytes, right-padded with spaces
    price = struct.pack('!I', 1502500)  # $150.2500 (4 decimal places)

    raw_msg = (msg_type + stock_locate + tracking_num + ts_packed +
               order_ref + side + shares + stock + price)

    print(f"\nRaw message ({len(raw_msg)} bytes):")
    print(f"  Hex: {raw_msg.hex()}")

    # Parse the message
    print("\n--- Parsing ITCH Add Order ---")

    parsed_type = chr(raw_msg[0])
    parsed_locate = struct.unpack('!H', raw_msg[1:3])[0]
    parsed_tracking = struct.unpack('!H', raw_msg[3:5])[0]

    # Timestamp: 6 bytes -> pad to 8 bytes then unpack as uint64
    ts_bytes = b'\x00\x00' + raw_msg[5:11]
    parsed_ts = struct.unpack('!Q', ts_bytes)[0]
    ts_seconds = parsed_ts / 1_000_000_000
    ts_hours = int(ts_seconds // 3600)
    ts_minutes = int((ts_seconds % 3600) // 60)
    ts_secs = ts_seconds % 60

    parsed_ref = struct.unpack('!Q', raw_msg[11:19])[0]
    parsed_side = chr(raw_msg[19])
    parsed_shares = struct.unpack('!I', raw_msg[20:24])[0]
    parsed_stock = raw_msg[24:32].decode('ascii').strip()
    parsed_price_raw = struct.unpack('!I', raw_msg[32:36])[0]
    parsed_price = parsed_price_raw / 10000.0

    print(f"  Message Type:    {parsed_type} (Add Order)")
    print(f"  Stock Locate:    {parsed_locate}")
    print(f"  Tracking Number: {parsed_tracking}")
    print(f"  Timestamp:       {parsed_ts} ns = {ts_hours:02d}:{ts_minutes:02d}:{ts_secs:012.9f}")
    print(f"  Order Ref:       {parsed_ref}")
    print(f"  Side:            {parsed_side} ({'Buy' if parsed_side == 'B' else 'Sell'})")
    print(f"  Shares:          {parsed_shares}")
    print(f"  Stock:           '{parsed_stock}'")
    print(f"  Price (raw):     {parsed_price_raw} (fixed-point, 4 decimals)")
    print(f"  Price (dollar):  ${parsed_price:.4f}")

    # Show why fixed-point matters
    print("\n--- Why Fixed-Point Pricing Matters ---")
    float_price = 150.25
    fixed_price = 1502500
    print(f"  Floating-point $150.25:  {float_price!r} (exact in this case)")
    print(f"  Floating-point $0.10:    {0.1!r} (NOT exact in IEEE 754)")
    print(f"  Fixed-point 1502500:     always exact integer comparison")
    print(f"  No atof() needed:        struct.unpack -> integer -> done")
    print()


# =============================================================================
# DEMO 2: Parse ITCH Trade Message
# =============================================================================

def demo_2_parse_itch_trade():
    """Parse a simulated ITCH 5.0 Trade (type 'P') message from raw bytes."""
    print("=" * 70)
    print("DEMO 2: Parse ITCH Trade Message (Type 'P')")
    print("=" * 70)

    # ITCH Trade (type P) -- 44 bytes total
    # Layout:
    #   Byte 0:     Message Type       (1 byte,  char)
    #   Byte 1-2:   Stock Locate       (2 bytes, uint16)
    #   Byte 3-4:   Tracking Number    (2 bytes, uint16)
    #   Byte 5-10:  Timestamp          (6 bytes, uint48)
    #   Byte 11-18: Order Ref Number   (8 bytes, uint64)
    #   Byte 19:    Buy/Sell Indicator  (1 byte,  char)
    #   Byte 20-23: Shares             (4 bytes, uint32)
    #   Byte 24-31: Stock              (8 bytes, alpha)
    #   Byte 32-35: Price              (4 bytes, uint32 -- fixed-point)
    #   Byte 36-43: Match Number       (8 bytes, uint64)

    # Build a sample Trade message
    msg_type = b'P'
    stock_locate = struct.pack('!H', 5678)
    tracking_num = struct.pack('!H', 1)
    ts_nanos = 34200 * 1_000_000_000 + 500_000_000  # 09:30:00.500000000
    ts_packed = struct.pack('!Q', ts_nanos)[2:]
    order_ref = struct.pack('!Q', 1111222233)
    side = b'S'
    shares = struct.pack('!I', 200)
    stock = b'MSFT    '
    price = struct.pack('!I', 4151250)   # $415.1250
    match_num = struct.pack('!Q', 9999888877)

    raw_msg = (msg_type + stock_locate + tracking_num + ts_packed +
               order_ref + side + shares + stock + price + match_num)

    print(f"\nRaw message ({len(raw_msg)} bytes):")
    print(f"  Hex: {raw_msg.hex()}")

    # Parse the message
    print("\n--- Parsing ITCH Trade ---")

    parsed_type = chr(raw_msg[0])
    parsed_locate = struct.unpack('!H', raw_msg[1:3])[0]
    parsed_tracking = struct.unpack('!H', raw_msg[3:5])[0]

    ts_bytes = b'\x00\x00' + raw_msg[5:11]
    parsed_ts = struct.unpack('!Q', ts_bytes)[0]
    ts_seconds = parsed_ts / 1_000_000_000
    ts_hours = int(ts_seconds // 3600)
    ts_minutes = int((ts_seconds % 3600) // 60)
    ts_secs = ts_seconds % 60

    parsed_ref = struct.unpack('!Q', raw_msg[11:19])[0]
    parsed_side = chr(raw_msg[19])
    parsed_shares = struct.unpack('!I', raw_msg[20:24])[0]
    parsed_stock = raw_msg[24:32].decode('ascii').strip()
    parsed_price_raw = struct.unpack('!I', raw_msg[32:36])[0]
    parsed_price = parsed_price_raw / 10000.0
    parsed_match = struct.unpack('!Q', raw_msg[36:44])[0]

    print(f"  Message Type:    {parsed_type} (Trade)")
    print(f"  Stock Locate:    {parsed_locate}")
    print(f"  Tracking Number: {parsed_tracking}")
    print(f"  Timestamp:       {ts_hours:02d}:{ts_minutes:02d}:{ts_secs:012.9f}")
    print(f"  Order Ref:       {parsed_ref}")
    print(f"  Side:            {parsed_side} ({'Buy' if parsed_side == 'B' else 'Sell'})")
    print(f"  Shares:          {parsed_shares}")
    print(f"  Stock:           '{parsed_stock}'")
    print(f"  Price:           ${parsed_price:.4f} (raw: {parsed_price_raw})")
    print(f"  Match Number:    {parsed_match}")

    # Demonstrate processing a stream of mixed message types
    print("\n--- Processing a Stream of Mixed ITCH Messages ---")

    # Message type -> expected size (ITCH 5.0)
    msg_sizes = {
        ord('S'): 12, ord('R'): 39, ord('A'): 36, ord('F'): 40,
        ord('E'): 31, ord('C'): 36, ord('X'): 23, ord('D'): 19,
        ord('U'): 35, ord('P'): 44, ord('Q'): 40, ord('H'): 25,
    }

    # Simulate a short stream: System Event + Add Order + Trade + Delete
    def make_system_event():
        body = b'S'
        body += struct.pack('!H', 0)     # stock locate
        body += struct.pack('!H', 0)     # tracking
        body += struct.pack('!Q', 34200_000_000_000)[2:]  # timestamp
        body += b'O'                     # event code: Start of Messages
        return body

    def make_delete_order():
        body = b'D'
        body += struct.pack('!H', 1234)  # stock locate
        body += struct.pack('!H', 0)     # tracking
        body += struct.pack('!Q', 34201_000_000_000)[2:]  # timestamp
        body += struct.pack('!Q', 7890123456)  # order ref
        return body

    stream = make_system_event() + raw_msg[:36]  # reuse Add Order from demo 1
    # Build a fresh Add Order for the stream
    add_order_msg = b'A'
    add_order_msg += struct.pack('!H', 1234)
    add_order_msg += struct.pack('!H', 0)
    add_order_msg += struct.pack('!Q', 34200_100_000_000)[2:]
    add_order_msg += struct.pack('!Q', 7890123456)
    add_order_msg += b'B'
    add_order_msg += struct.pack('!I', 500)
    add_order_msg += b'AAPL    '
    add_order_msg += struct.pack('!I', 1502500)

    stream = make_system_event() + add_order_msg + raw_msg + make_delete_order()

    offset = 0
    msg_count = 0
    while offset < len(stream):
        mtype = stream[offset]
        size = msg_sizes.get(mtype)
        if size is None:
            print(f"  Unknown message type: 0x{mtype:02x} at offset {offset}")
            break
        type_char = chr(mtype)
        type_names = {
            'S': 'System Event', 'R': 'Stock Directory', 'A': 'Add Order',
            'F': 'Add Order+MPID', 'E': 'Order Executed', 'C': 'Exec w/Price',
            'X': 'Order Cancel', 'D': 'Order Delete', 'U': 'Order Replace',
            'P': 'Trade', 'Q': 'Cross Trade', 'H': 'Trading Action',
        }
        name = type_names.get(type_char, 'Unknown')
        print(f"  [{msg_count}] Type={type_char} ({name}), Size={size}, Offset={offset}")
        offset += size
        msg_count += 1

    print(f"\n  Processed {msg_count} messages, {offset} bytes total")
    print()


# =============================================================================
# DEMO 3: Build OUCH Enter Order Message
# =============================================================================

def demo_3_build_ouch_enter_order():
    """Build a simulated OUCH Enter Order (type 'O') and parse the Accepted reply."""
    print("=" * 70)
    print("DEMO 3: Build OUCH Enter Order and Parse Response")
    print("=" * 70)

    # OUCH Enter Order (type O) -- simplified layout (49 bytes)
    # Fields:
    #   Byte 0:     Message Type     (1 byte, char 'O')
    #   Byte 1-14:  Order Token      (14 bytes, alpha, right-padded spaces)
    #   Byte 15:    Buy/Sell         (1 byte, char 'B' or 'S')
    #   Byte 16-19: Shares           (4 bytes, uint32)
    #   Byte 20-27: Stock            (8 bytes, alpha)
    #   Byte 28-31: Price            (4 bytes, uint32 -- 4 decimal fixed-point)
    #   Byte 32-35: Time in Force    (4 bytes, uint32 -- seconds, 0=IOC, 99999=DAY)
    #   Byte 36-39: Firm             (4 bytes, alpha)
    #   Byte 40:    Display          (1 byte, char -- 'Y' visible, 'N' hidden)
    #   Byte 41-44: Capacity         (1 byte + 3 pad)
    #   Byte 45-48: Intermarket Sweep (1 byte + 3 pad)

    print("\n--- Building OUCH Enter Order ---")

    order_token = b'MYORD00000001'  # 14 bytes total after padding
    order_token = order_token.ljust(14)

    msg = bytearray()
    msg.append(ord('O'))                                # Message Type
    msg.extend(order_token)                             # Order Token (14B)
    msg.append(ord('B'))                                # Buy/Sell
    msg.extend(struct.pack('!I', 1000))                 # Shares
    msg.extend(b'TSLA    ')                             # Stock (8B)
    msg.extend(struct.pack('!I', 2451000))              # Price: $245.1000
    msg.extend(struct.pack('!I', 99999))                # TIF: DAY
    msg.extend(b'HFTX')                                 # Firm
    msg.append(ord('Y'))                                # Display: visible
    msg.extend(b'\x00\x00\x00')                         # Pad (capacity area)
    msg.extend(b'N\x00\x00\x00')                        # ISE eligible: No + pad

    raw_order = bytes(msg)
    print(f"  Order Token:   '{order_token.decode().strip()}'")
    print(f"  Side:          Buy")
    print(f"  Shares:        1000")
    print(f"  Stock:         TSLA")
    print(f"  Price:         $245.1000 (raw: 2451000)")
    print(f"  Time in Force: DAY (99999)")
    print(f"  Firm:          HFTX")
    print(f"  Display:       Y (visible)")
    print(f"  Message size:  {len(raw_order)} bytes")
    print(f"  Hex:           {raw_order.hex()}")

    # Simulate parsing the order back
    print("\n--- Verifying: Parse the built message ---")
    p_type = chr(raw_order[0])
    p_token = raw_order[1:15].decode('ascii').strip()
    p_side = chr(raw_order[15])
    p_shares = struct.unpack('!I', raw_order[16:20])[0]
    p_stock = raw_order[20:28].decode('ascii').strip()
    p_price = struct.unpack('!I', raw_order[28:32])[0] / 10000.0
    p_tif = struct.unpack('!I', raw_order[32:36])[0]
    p_firm = raw_order[36:40].decode('ascii')

    print(f"  Type:  {p_type}  Token: {p_token}  Side: {p_side}")
    print(f"  {p_shares} shares of {p_stock} @ ${p_price:.4f}")
    print(f"  TIF: {'DAY' if p_tif == 99999 else 'IOC' if p_tif == 0 else p_tif}  Firm: {p_firm}")

    # Simulate an Accepted response from exchange
    print("\n--- Simulating OUCH Accepted Response (Type 'A') ---")

    # Accepted (type A) -- simplified 66 bytes
    ts_nanos = 34200 * 1_000_000_000 + 100_000_000  # 09:30:00.100
    accepted = bytearray()
    accepted.append(ord('A'))                            # Type
    accepted.extend(struct.pack('!Q', ts_nanos)[2:])     # Timestamp (6B)
    accepted.extend(order_token)                         # Order Token (14B)
    accepted.append(ord('B'))                            # Side
    accepted.extend(struct.pack('!I', 1000))             # Shares
    accepted.extend(b'TSLA    ')                         # Stock (8B)
    accepted.extend(struct.pack('!I', 2451000))          # Price
    accepted.extend(struct.pack('!I', 99999))            # TIF
    accepted.extend(b'HFTX')                             # Firm
    accepted.append(ord('Y'))                            # Display
    accepted.extend(struct.pack('!Q', 55667788))         # Order Ref Num (8B)
    # Pad to 66 bytes
    while len(accepted) < 66:
        accepted.append(0)

    accepted_bytes = bytes(accepted)

    a_type = chr(accepted_bytes[0])
    a_ts = b'\x00\x00' + accepted_bytes[1:7]
    a_ts_val = struct.unpack('!Q', a_ts)[0]
    a_token = accepted_bytes[7:21].decode('ascii').strip()
    a_side = chr(accepted_bytes[21])
    a_shares = struct.unpack('!I', accepted_bytes[22:26])[0]
    a_stock = accepted_bytes[26:34].decode('ascii').strip()
    a_price = struct.unpack('!I', accepted_bytes[34:38])[0] / 10000.0

    latency_ns = a_ts_val - (34200 * 1_000_000_000)  # time since market open

    print(f"  Type:      {a_type} (Accepted)")
    print(f"  Token:     {a_token}")
    print(f"  Side:      {a_side}  Shares: {a_shares}  Stock: {a_stock}")
    print(f"  Price:     ${a_price:.4f}")
    print(f"  Timestamp: {a_ts_val} ns since midnight")
    print(f"  Time since open: {latency_ns / 1_000_000:.3f} ms")
    print(f"  Message size: {len(accepted_bytes)} bytes")

    print("\n  [HFT Note] The round-trip time from Enter Order to Accepted")
    print("  is one key latency metric. Sub-microsecond is the target for")
    print("  co-located participants. OUCH's binary format means the")
    print("  exchange can parse and acknowledge orders in nanoseconds.")
    print()


# =============================================================================
# DEMO 4: SoupBinTCP Framing
# =============================================================================

def demo_4_soupbintcp_framing():
    """Demonstrate SoupBinTCP framing: length-prefix wrapping, login, heartbeat."""
    print("=" * 70)
    print("DEMO 4: SoupBinTCP Framing Layer")
    print("=" * 70)

    def frame_soupbin(packet_type, payload=b''):
        """Wrap a payload in a SoupBinTCP frame.

        Frame: [2-byte big-endian length][1-byte packet type][payload]
        Length = 1 (packet type byte) + len(payload)
        """
        length = 1 + len(payload)
        return struct.pack('!H', length) + bytes([packet_type]) + payload

    def parse_soupbin(data):
        """Parse one SoupBinTCP frame from a byte buffer.

        Returns (packet_type, payload, bytes_consumed).
        """
        if len(data) < 2:
            return None, None, 0
        length = struct.unpack('!H', data[0:2])[0]
        if len(data) < 2 + length:
            return None, None, 0
        packet_type = chr(data[2])
        payload = data[3:2 + length]
        return packet_type, payload, 2 + length

    # --- Login Request ---
    print("\n--- SoupBinTCP Login Request ---")
    username = b'HFTBOT'        # 6 bytes
    password = b'SECRETPASS'    # 10 bytes
    session = b'          '     # 10 bytes (blank = any session)
    seq_num = b'00000000000000000001'  # 20 bytes (sequence number to start from)

    login_payload = username + password + session + seq_num
    login_frame = frame_soupbin(ord('L'), login_payload)

    print(f"  Username:      '{username.decode()}'")
    print(f"  Password:      '{password.decode()}'")
    print(f"  Session:       '{session.decode().strip() or '(any)' }'")
    print(f"  Seq Number:    '{seq_num.decode()}'")
    print(f"  Payload size:  {len(login_payload)} bytes")
    print(f"  Frame size:    {len(login_frame)} bytes (2 length + 1 type + {len(login_payload)} payload)")
    print(f"  Frame hex:     {login_frame.hex()}")

    ptype, ppayload, consumed = parse_soupbin(login_frame)
    print(f"  Parsed type:   '{ptype}' (Login Request)")
    print(f"  Parsed payload size: {len(ppayload)} bytes")

    # --- Login Accepted ---
    print("\n--- SoupBinTCP Login Accepted ---")
    accept_session = b'SESS202401'   # 10 bytes
    accept_seq = b'00000000000000000001'  # 20 bytes
    accept_payload = accept_session + accept_seq
    accept_frame = frame_soupbin(ord('A'), accept_payload)

    print(f"  Session:       '{accept_session.decode()}'")
    print(f"  Seq Number:    '{accept_seq.decode()}'")
    print(f"  Frame size:    {len(accept_frame)} bytes")

    ptype, ppayload, consumed = parse_soupbin(accept_frame)
    print(f"  Parsed type:   '{ptype}' (Login Accepted)")

    # --- Server Heartbeat ---
    print("\n--- SoupBinTCP Heartbeat (Server) ---")
    heartbeat_frame = frame_soupbin(ord('H'))
    print(f"  Frame size:    {len(heartbeat_frame)} bytes (minimal: 2 length + 1 type)")
    print(f"  Frame hex:     {heartbeat_frame.hex()}")
    print(f"  Length field:  {struct.unpack('!H', heartbeat_frame[0:2])[0]} (just the type byte)")

    ptype, ppayload, consumed = parse_soupbin(heartbeat_frame)
    print(f"  Parsed type:   '{ptype}' (Server Heartbeat)")
    print(f"  Payload:       {len(ppayload)} bytes (empty)")

    # --- Sequenced Data (OUCH message inside) ---
    print("\n--- SoupBinTCP Sequenced Data (carrying OUCH message) ---")

    # Build a small OUCH Enter Order to wrap
    ouch_order = bytearray()
    ouch_order.append(ord('O'))
    ouch_order.extend(b'TESTORDER00001')   # 14-byte token
    ouch_order.append(ord('B'))
    ouch_order.extend(struct.pack('!I', 100))
    ouch_order.extend(b'NVDA    ')
    ouch_order.extend(struct.pack('!I', 8750000))  # $875.0000
    ouch_order.extend(struct.pack('!I', 99999))
    ouch_order.extend(b'FIRM')
    ouch_order.append(ord('Y'))
    ouch_order.extend(b'\x00' * 7)   # padding

    seq_frame = frame_soupbin(ord('S'), bytes(ouch_order))
    print(f"  OUCH msg size: {len(ouch_order)} bytes")
    print(f"  Frame size:    {len(seq_frame)} bytes")
    print(f"  Length field:  {struct.unpack('!H', seq_frame[0:2])[0]}")

    ptype, ppayload, consumed = parse_soupbin(seq_frame)
    print(f"  Parsed type:   '{ptype}' (Sequenced Data)")
    print(f"  Inner OUCH type: '{chr(ppayload[0])}' (Enter Order)")
    inner_stock = ppayload[20:28].decode('ascii').strip()
    inner_shares = struct.unpack('!I', ppayload[16:20])[0]
    inner_price = struct.unpack('!I', ppayload[28:32])[0] / 10000.0
    print(f"  Inner order:   Buy {inner_shares} {inner_stock} @ ${inner_price:.4f}")

    # --- Parse a stream of concatenated SoupBinTCP frames ---
    print("\n--- Parsing a Stream of SoupBinTCP Frames ---")

    client_heartbeat = frame_soupbin(ord('R'))
    end_of_session = frame_soupbin(ord('Z'))

    stream = login_frame + accept_frame + heartbeat_frame + seq_frame + client_heartbeat + end_of_session

    print(f"  Stream size: {len(stream)} bytes")
    offset = 0
    frame_count = 0
    type_names = {
        'L': 'Login Request', 'A': 'Login Accepted', 'J': 'Login Rejected',
        'S': 'Sequenced Data', 'H': 'Server Heartbeat', 'Z': 'End of Session',
        'U': 'Unsequenced Data', 'R': 'Client Heartbeat', 'O': 'Logout Request',
        '+': 'Debug',
    }

    while offset < len(stream):
        ptype, ppayload, consumed = parse_soupbin(stream[offset:])
        if consumed == 0:
            print(f"  Incomplete frame at offset {offset}")
            break
        name = type_names.get(ptype, 'Unknown')
        payload_info = f", payload={len(ppayload)}B" if ppayload else ""
        print(f"  Frame {frame_count}: type='{ptype}' ({name}){payload_info}, "
              f"frame_size={consumed}B")
        offset += consumed
        frame_count += 1

    print(f"\n  Total: {frame_count} frames, {offset} bytes consumed")
    print(f"\n  [HFT Note] SoupBinTCP's simplicity is deliberate. The 2-byte")
    print(f"  length prefix means the receiver always knows how many bytes to")
    print(f"  read next -- no scanning, no state machine, no ambiguity.")
    print(f"  Heartbeat frames are 3 bytes total, adding near-zero overhead.")
    print()


# =============================================================================
# DEMO 5: ITCH vs FIX Performance Comparison
# =============================================================================

def demo_5_itch_vs_fix_benchmark():
    """Benchmark parsing speed: ITCH binary vs FIX text for 100k messages."""
    print("=" * 70)
    print("DEMO 5: ITCH vs FIX Parsing Performance Comparison")
    print("=" * 70)

    num_messages = 100_000

    # --- Build ITCH Add Order messages ---
    print(f"\n--- Building {num_messages:,} messages for each protocol ---")

    itch_messages = []
    for i in range(num_messages):
        msg = bytearray(36)
        msg[0] = ord('A')                                       # type
        struct.pack_into('!H', msg, 1, 1234)                    # stock locate
        struct.pack_into('!H', msg, 3, 0)                       # tracking
        ts = 34200_000_000_000 + i * 1000
        ts_bytes = struct.pack('!Q', ts)[2:]
        msg[5:11] = ts_bytes                                     # timestamp
        struct.pack_into('!Q', msg, 11, 1000000 + i)             # order ref
        msg[19] = ord('B') if i % 2 == 0 else ord('S')          # side
        struct.pack_into('!I', msg, 20, 100 + (i % 900))        # shares
        msg[24:32] = b'AAPL    '                                 # stock
        struct.pack_into('!I', msg, 32, 1500000 + (i % 10000))  # price
        itch_messages.append(bytes(msg))

    # --- Build FIX New Order Single messages ---
    fix_messages = []
    for i in range(num_messages):
        side = '1' if i % 2 == 0 else '2'
        shares = 100 + (i % 900)
        price_raw = 1500000 + (i % 10000)
        price = price_raw / 10000.0
        fix_msg = (
            f"8=FIX.4.2\x019=999\x0135=D\x0149=SENDER\x0156=TARGET\x01"
            f"34={i+1}\x0152=20240115-09:30:00.{i%1000:03d}\x01"
            f"11=ORD{i:06d}\x0155=AAPL\x0154={side}\x01"
            f"38={shares}\x0140=2\x0144={price:.4f}\x0159=0\x0110=128\x01"
        )
        fix_messages.append(fix_msg)

    print(f"  ITCH message size: {len(itch_messages[0])} bytes (fixed)")
    print(f"  FIX message size:  ~{len(fix_messages[0])} bytes (variable)")
    print(f"  Size ratio:        FIX is {len(fix_messages[0]) / len(itch_messages[0]):.1f}x larger")

    # --- Benchmark ITCH parsing ---
    print(f"\n--- Parsing {num_messages:,} ITCH Add Order messages ---")

    start = time.perf_counter_ns()
    for msg in itch_messages:
        # Direct binary unpack -- this is all an ITCH parser does
        _ = msg[0]                                          # type
        _ = struct.unpack_from('!H', msg, 1)[0]             # stock locate
        _ = struct.unpack_from('!Q', b'\x00\x00' + msg[5:11], 0)[0]  # timestamp
        _ = struct.unpack_from('!Q', msg, 11)[0]             # order ref
        _ = msg[19]                                          # side
        _ = struct.unpack_from('!I', msg, 20)[0]             # shares
        _ = msg[24:32]                                       # stock
        _ = struct.unpack_from('!I', msg, 32)[0]             # price
    itch_elapsed_ns = time.perf_counter_ns() - start

    itch_per_msg_ns = itch_elapsed_ns / num_messages
    print(f"  Total time:    {itch_elapsed_ns / 1_000_000:.2f} ms")
    print(f"  Per message:   {itch_per_msg_ns:.0f} ns")
    print(f"  Throughput:    {num_messages / (itch_elapsed_ns / 1_000_000_000):,.0f} msgs/sec")

    # --- Benchmark FIX parsing ---
    print(f"\n--- Parsing {num_messages:,} FIX New Order Single messages ---")

    start = time.perf_counter_ns()
    for msg in fix_messages:
        # FIX parsing: split on delimiter, iterate tag=value pairs
        fields = {}
        for field in msg.split('\x01'):
            if '=' in field:
                tag, value = field.split('=', 1)
                fields[tag] = value
        # Extract key fields (string -> typed conversion)
        _ = fields.get('35')             # msg type (string comparison)
        _ = fields.get('55')             # symbol
        _ = int(fields.get('54', '0'))   # side (string to int)
        _ = int(fields.get('38', '0'))   # shares (string to int)
        _ = float(fields.get('44', '0')) # price (string to float!)
        _ = fields.get('52')             # timestamp
    fix_elapsed_ns = time.perf_counter_ns() - start

    fix_per_msg_ns = fix_elapsed_ns / num_messages
    print(f"  Total time:    {fix_elapsed_ns / 1_000_000:.2f} ms")
    print(f"  Per message:   {fix_per_msg_ns:.0f} ns")
    print(f"  Throughput:    {num_messages / (fix_elapsed_ns / 1_000_000_000):,.0f} msgs/sec")

    # --- Comparison ---
    speedup = fix_elapsed_ns / itch_elapsed_ns if itch_elapsed_ns > 0 else 0
    savings_ns = fix_per_msg_ns - itch_per_msg_ns

    print(f"\n--- Comparison ---")
    print(f"  ITCH parse time:  {itch_per_msg_ns:>8.0f} ns/msg")
    print(f"  FIX parse time:   {fix_per_msg_ns:>8.0f} ns/msg")
    print(f"  Speedup:          {speedup:.1f}x faster (ITCH over FIX)")
    print(f"  Savings per msg:  {savings_ns:.0f} ns")
    print(f"  Over 1M messages: {savings_ns * 1_000_000 / 1_000_000:.0f} ms saved")

    print(f"\n--- Why the Difference Matters ---")
    print(f"  ITCH: struct.unpack at known offsets -> direct integer values")
    print(f"  FIX:  scan for SOH -> split '=' -> string comparison on tag")
    print(f"        -> atoi/atof for numeric fields -> dictionary lookup")
    print(f"")
    print(f"  In C/C++ the gap is even larger:")
    print(f"    ITCH: pointer cast + byte swap = ~10-20 ns per message")
    print(f"    FIX:  even optimized parsers = ~200-500 ns per message")
    print(f"")
    print(f"  [HFT Note] At 10 million messages/second (peak NASDAQ rate),")
    print(f"  a {savings_ns:.0f} ns difference per message means falling")
    print(f"  {savings_ns * 10_000_000 / 1_000_000:.0f} ms behind per second.")
    print(f"  That is an eternity in HFT. This is why every serious HFT")
    print(f"  firm uses native ITCH parsing, never FIX, for market data.")
    print()


# =============================================================================
# MAIN
# =============================================================================

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <cstdint>
#include <cstring>
#include <arpa/inet.h>  // ntohs, ntohl
#include <endian.h>     // be64toh (Linux) or OSSwapBigToHostInt64 (macOS)

// --- Packed struct for zero-copy ITCH parsing ---
// Replaces Python's struct.unpack_from with direct memory overlay.
// __attribute__((packed)) removes padding so layout matches wire format.

struct __attribute__((packed)) ITCHAddOrder {
    char     msg_type;         // 'A' = Add Order
    uint16_t stock_locate;     // big-endian on wire
    uint16_t tracking_number;
    uint8_t  timestamp[6];     // 6-byte nanosecond timestamp
    uint64_t order_ref;        // big-endian
    char     side;             // 'B' = buy, 'S' = sell
    uint32_t shares;           // big-endian
    char     stock[8];         // space-padded ASCII
    uint32_t price;            // big-endian, 4 decimal places
};

// Parse ITCH Add Order from raw buffer -- zero copy.
inline void parse_add_order(const char* buf, size_t len) {
    // Overlay struct directly on buffer -- no memcpy, no allocation.
    auto* msg = reinterpret_cast<const ITCHAddOrder*>(buf);

    // Convert big-endian fields to host byte order.
    uint32_t shares = ntohl(msg->shares);   // network-to-host 32-bit
    uint32_t price  = ntohl(msg->price);    // replaces struct.unpack('>I')
    uint64_t ref    = be64toh(msg->order_ref);
    uint16_t locate = ntohs(msg->stock_locate);

    // Price is fixed-point: divide by 10000 for display.
    // double price_f = price / 10000.0;

    // Stock symbol: 8 bytes, space-padded, no null terminator.
    // Use memcmp or fixed-length comparison -- no strlen.
}

// KEY: packed structs + ntohs/ntohl = zero-copy parsing.
// Python struct.unpack copies data; C casts a pointer (zero cost).
// HFT: parse millions of messages/sec at ~50-100 ns each.
"""

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 45: NASDAQ ITCH & OUCH PROTOCOLS")
    print("=" * 70 + "\n")

    demo_1_parse_itch_add_order()
    demo_2_parse_itch_trade()
    demo_3_build_ouch_enter_order()
    demo_4_soupbintcp_framing()
    demo_5_itch_vs_fix_benchmark()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. ITCH is NASDAQ's binary, one-way market data protocol. Every message
       starts with a 1-byte type and uses fixed-length binary fields. There
       are no delimiters, no tag-value pairs, no string conversions. This
       makes parsing a simple struct.unpack at known offsets.

    2. OUCH is NASDAQ's binary, bidirectional order entry protocol. It uses
       the same fixed-field binary philosophy as ITCH. Combined with ITCH,
       it forms the complete lowest-latency path for trading on NASDAQ.

    3. SoupBinTCP frames messages with a 2-byte big-endian length prefix,
       solving TCP's stream-boundary problem with zero scanning overhead.
       It adds session management (login, heartbeat, sequencing) with
       minimal framing cost (3 bytes for a heartbeat).

    4. MoldUDP64 delivers ITCH over UDP multicast, providing simultaneous
       delivery to all subscribers. Its sequence numbering enables gap
       detection, which is critical for maintaining an accurate order book.

    5. ITCH/OUCH vs FIX: binary protocols are 5-20x faster to parse than
       text-based FIX. The speed difference comes from direct offset access
       vs delimiter scanning, and integer fields vs string-to-number
       conversion. Every HFT firm uses native exchange protocols.

    6. Fixed-point pricing (integer with implied decimals) eliminates
       floating-point representation errors and comparison ambiguity.
       Price $150.2500 is stored as integer 1502500 -- exact, fast to
       compare, and trivial to unpack from binary.
    """)
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Nasdaq TotalView-ITCH 5.0 spec (PDF): every binary market-data
#   message type and its fixed-length field layout —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHSpecification.pdf
# - Nasdaq OUCH 5.0 spec (PDF): the binary order-entry protocol
#   (enter/replace/cancel, executions) this lesson covers —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/TradingProducts/OUCH5.0.pdf
# - Nasdaq SoupBinTCP spec (PDF): the reliable, sequenced session/framing
#   layer that carries OUCH and ITCH over TCP —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/soupbintcp.pdf
# - Nasdaq MoldUDP64 spec (PDF): the sequenced multicast delivery layer
#   used to broadcast ITCH —
#   https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/moldudp64.pdf
# =============================================================================
