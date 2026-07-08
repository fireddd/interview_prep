"""
Day 44: FIX Protocol - The Language of Electronic Trading

==========================================================
FIX (Financial Information eXchange) Protocol
==========================================================

HISTORY AND ORIGINS
-------------------
FIX was created in 1992 by Fidelity Investments and Salomon Brothers to
facilitate equity trading communication. Before FIX, every broker-dealer
pair negotiated proprietary message formats -- a combinatorial nightmare.
FIX standardized the conversation.

Today, FIX is THE protocol for equity, futures, options, and FX order
flow. Every major exchange (NYSE, NASDAQ, CME, LSE, TSE) speaks FIX.
The FIX Trading Community (fixtrading.org) maintains the standard.

FIX VERSIONS
------------
  Version   Year   Key Changes
  -------   ----   -----------
  4.0       1996   First widely adopted version
  4.1       1998   Added allocations, list orders
  4.2       2001   Most widely deployed version
  4.3       2003   Added cross orders, multileg
  4.4       2004   Enhanced pre-trade, position mgmt
  5.0/FIXT  2006   Separated transport from application layer

FIX 4.2 remains the most common. FIX 5.0 introduced FIXT (FIX Transport)
which decouples session and application layers into independent versions.

MESSAGE STRUCTURE
-----------------
FIX messages are text-based, using tag=value pairs separated by SOH
(Start of Header, ASCII 0x01, \x01).

  +-------+----------+--------+---+---+-------+----------+
  | Tag 8 |  Tag 9   | Tag 35 |...| . | . . . |  Tag 10  |
  | Begin | Body     | Msg    |   |   |       | CheckSum |
  | String| Length   | Type   |   |   |       |          |
  +-------+----------+--------+---+---+-------+----------+

  8=FIX.4.2|9=176|35=D|49=SENDER|56=TARGET|34=12|...|10=128|
           ^SOH delimiter between each tag=value pair

Three mandatory header tags (always in this order):
  Tag 8  = BeginString   (e.g., FIX.4.2)
  Tag 9  = BodyLength    (byte count from tag 35 to delimiter before tag 10)
  Tag 10 = CheckSum      (sum of all bytes mod 256, zero-padded to 3 digits)

KEY TAGS REFERENCE
------------------
  Tag   Name            Description                     Example
  ---   ----            -----------                     -------
  8     BeginString     Protocol version                FIX.4.2
  9     BodyLength      Message body length in bytes    176
  35    MsgType         Message type identifier         D (NewOrderSingle)
  49    SenderCompID    Sender identification           CLIENTFIRM
  56    TargetCompID    Target identification           EXCHANGE
  34    MsgSeqNum       Message sequence number         42
  52    SendingTime     Timestamp (UTC)                 20240115-10:30:00.000
  10    CheckSum        Verification checksum           128
  11    ClOrdID         Client order ID                 ORD-001
  55    Symbol          Instrument ticker               AAPL
  54    Side            Buy/Sell (1=Buy, 2=Sell)        1
  38    OrderQty        Order quantity                  100
  40    OrdType         Order type (1=Mkt, 2=Lmt)      2
  44    Price           Limit price                     150.25
  150   ExecType        Execution report type           0=New
  39    OrdStatus       Order status                    0=New, 2=Filled
  17    ExecID          Execution ID                    EXEC-001
  31    LastPx          Last fill price                 150.25
  32    LastQty         Last fill quantity               100

SESSION LAYER MESSAGES
----------------------
Session messages manage the connection lifecycle:

  MsgType   Name            Purpose
  -------   ----            -------
  A         Logon           Initiate session, exchange credentials
  0         Heartbeat       Keepalive, response to TestRequest
  5         Logout          Graceful session termination
  1         TestRequest     Request heartbeat response (dead conn detect)
  2         ResendRequest   Request retransmission of missed messages
  4         SequenceReset   Reset sequence numbers (gap fill or reset)

  Client                          Server
    |                               |
    |-------- Logon (35=A) -------->|
    |<------- Logon (35=A) ---------|
    |                               |
    |<----- Heartbeat (35=0) -------|
    |------ Heartbeat (35=0) ------>|
    |                               |
    |--- NewOrderSingle (35=D) ---->|
    |<-- ExecutionReport (35=8) ----|
    |                               |
    |------- Logout (35=5) -------->|
    |<------ Logout (35=5) ---------|

APPLICATION LAYER MESSAGES
--------------------------
Application messages carry business content:

  MsgType   Name                  Direction
  -------   ----                  ---------
  D         NewOrderSingle        Client -> Exchange
  8         ExecutionReport       Exchange -> Client
  F         OrderCancelRequest    Client -> Exchange
  9         OrderCancelReject     Exchange -> Client
  G         OrderCancelReplace    Client -> Exchange
  H         OrderStatusRequest    Client -> Exchange

INTERVIEW: Q: Why does FIX use text-based tag=value format instead of binary?
A: Historical reasons -- FIX was designed in 1992 when human readability and
   debuggability were prioritized over raw speed. A developer could telnet to
   a FIX engine and read messages. This is now a liability for HFT -- parsing
   "44=150.25" as text then converting to double is far slower than reading
   8 bytes of IEEE 754 directly. This motivated binary protocols like ITCH,
   OUCH, and SBE.

INTERVIEW: Q: How does FIX handle message loss and ordering?
A: Every message carries a MsgSeqNum (tag 34). Both sides track expected
   sequence numbers. If a gap is detected, the receiver sends ResendRequest
   (35=2) specifying the range. The sender retransmits or sends SequenceReset
   (35=4) with GapFillFlag. This guarantees exactly-once ordered delivery
   at the application layer, independent of TCP.

INTERVIEW: Q: What is the FIX checksum and how is it calculated?
A: Tag 10 = sum of ALL bytes in the message (including SOH delimiters) from
   the start of tag 8 up to and including the SOH before tag 10, modulo 256,
   formatted as a 3-digit zero-padded string. It is NOT a cryptographic hash --
   it only catches transmission errors. Example: if byte sum = 384, checksum
   = 384 % 256 = 128, formatted as "128".

FAST ENCODING
-------------
FIX Adapted for Streaming (FAST) uses delta and run-length encoding to
compress FIX market data feeds. Key techniques:
  - Presence Map: bitmap indicating which fields are present
  - Delta encoding: send only changes from previous message
  - Stop-bit encoding: variable-length integers (like protobuf varint)
  - Template-based: predefined field layouts reduce overhead

FAST reduces bandwidth 50-90% for market data but adds encoding/decoding
latency. Most HFT firms prefer raw binary feeds (ITCH) over FAST.

HFT PERFORMANCE CONSIDERATIONS
-------------------------------
FIX parsing overhead for a typical NewOrderSingle:
  - String scanning for SOH delimiters: ~200ns
  - Tag number parsing (atoi): ~50ns per tag x 15 tags = ~750ns
  - Value parsing (atof for prices): ~100ns per numeric field
  - Total: ~2-5 microseconds per message

Binary protocol (ITCH/SBE) parsing:
  - Direct memory read at known offsets: ~10-50ns total
  - 50-100x faster than FIX parsing

For HFT firms, this difference is critical. Many use FIX for order entry
(where latency is ~microseconds anyway due to network) but binary feeds
for market data (where every nanosecond of processing delay matters).
"""

import time
import struct
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SOH = '\x01'  # FIX field delimiter (Start of Header, ASCII 1)
FIX_VERSION = "FIX.4.2"


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def calculate_checksum(message_str):
    """Calculate FIX checksum: sum of all bytes mod 256, zero-padded to 3 digits."""
    return str(sum(ord(c) for c in message_str) % 256).zfill(3)


def build_fix_message(fields):
    """
    Build a complete FIX message from a list of (tag, value) tuples.
    Automatically prepends BeginString, calculates BodyLength, and appends CheckSum.
    Fields should NOT include tags 8, 9, or 10.
    """
    # Build body (everything between BodyLength and CheckSum)
    body = SOH.join(f"{tag}={value}" for tag, value in fields) + SOH
    body_length = len(body)

    # Construct: BeginString + BodyLength + body
    header = f"8={FIX_VERSION}{SOH}9={body_length}{SOH}"
    partial = header + body

    # Calculate and append checksum
    checksum = calculate_checksum(partial)
    return partial + f"10={checksum}{SOH}"


def parse_fix_message(raw_message):
    """Parse a FIX message string into a dict of tag -> value."""
    result = {}
    # Split by SOH, filter empty strings
    pairs = [p for p in raw_message.split(SOH) if p]
    for pair in pairs:
        if '=' in pair:
            tag, value = pair.split('=', 1)
            result[tag] = value
    return result


# ---------------------------------------------------------------------------
# Demo 1: Parse a FIX message
# ---------------------------------------------------------------------------

def demo_1_parse_fix_message():
    """Parse a sample FIX ExecutionReport message."""
    print("=" * 70)
    print("DEMO 1: Parsing a FIX Message")
    print("=" * 70)

    # Simulated ExecutionReport (35=8) -- SOH shown as |
    raw = (
        f"8=FIX.4.2{SOH}9=178{SOH}35=8{SOH}49=EXCHANGE{SOH}56=CLIENTFIRM{SOH}"
        f"34=42{SOH}52=20240115-10:30:00.123{SOH}17=EXEC-001{SOH}11=ORD-001{SOH}"
        f"150=0{SOH}39=0{SOH}55=AAPL{SOH}54=1{SOH}38=100{SOH}40=2{SOH}"
        f"44=150.25{SOH}10=128{SOH}"
    )

    print(f"\nRaw message (SOH shown as |):")
    print(f"  {raw.replace(SOH, '|')}")

    tags = parse_fix_message(raw)
    print(f"\nParsed {len(tags)} tags:")

    tag_names = {
        '8': 'BeginString', '9': 'BodyLength', '35': 'MsgType',
        '49': 'SenderCompID', '56': 'TargetCompID', '34': 'MsgSeqNum',
        '52': 'SendingTime', '17': 'ExecID', '11': 'ClOrdID',
        '150': 'ExecType', '39': 'OrdStatus', '55': 'Symbol',
        '54': 'Side', '38': 'OrderQty', '40': 'OrdType',
        '44': 'Price', '10': 'CheckSum'
    }

    for tag, value in tags.items():
        name = tag_names.get(tag, 'Unknown')
        print(f"  Tag {tag:>3} ({name:>15}): {value}")

    # Decode meaningful values
    sides = {'1': 'Buy', '2': 'Sell'}
    ord_types = {'1': 'Market', '2': 'Limit'}
    exec_types = {'0': 'New', '1': 'PartialFill', '2': 'Fill', '4': 'Canceled'}
    print(f"\n  Decoded: {sides.get(tags.get('54', ''), '?')} "
          f"{tags.get('38', '?')} {tags.get('55', '?')} "
          f"@ {tags.get('44', '?')} ({ord_types.get(tags.get('40', ''), '?')})")
    print(f"  Status: {exec_types.get(tags.get('150', ''), 'Unknown')}")


# ---------------------------------------------------------------------------
# Demo 2: Build a FIX NewOrderSingle
# ---------------------------------------------------------------------------

def demo_2_build_new_order():
    """Construct a FIX NewOrderSingle (35=D) with proper structure."""
    print("\n" + "=" * 70)
    print("DEMO 2: Building a FIX NewOrderSingle (35=D)")
    print("=" * 70)

    now = datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S.%f")[:-3]

    fields = [
        ('35', 'D'),               # MsgType = NewOrderSingle
        ('49', 'HFTFIRM'),         # SenderCompID
        ('56', 'EXCHANGE'),        # TargetCompID
        ('34', '1'),               # MsgSeqNum
        ('52', now),               # SendingTime
        ('11', 'ORD-20240115-001'),  # ClOrdID
        ('55', 'AAPL'),            # Symbol
        ('54', '1'),               # Side = Buy
        ('38', '500'),             # OrderQty
        ('40', '2'),               # OrdType = Limit
        ('44', '185.50'),          # Price
        ('59', '0'),               # TimeInForce = Day
        ('60', now),               # TransactTime
    ]

    message = build_fix_message(fields)

    print(f"\nMessage fields:")
    for tag, val in fields:
        print(f"  {tag}={val}")

    print(f"\nComplete message (SOH shown as |):")
    display = message.replace(SOH, '|')
    # Wrap long line
    for i in range(0, len(display), 70):
        print(f"  {display[i:i+70]}")

    # Verify structure
    parsed = parse_fix_message(message)
    print(f"\nVerification:")
    print(f"  BeginString (8): {parsed.get('8', 'MISSING')}")
    print(f"  BodyLength  (9): {parsed.get('9', 'MISSING')}")
    print(f"  MsgType    (35): {parsed.get('35', 'MISSING')}")
    print(f"  CheckSum   (10): {parsed.get('10', 'MISSING')}")

    # Verify body length
    body_start = message.index(SOH, message.index("9=")) + 1
    body_end = message.index("10=") - 1  # SOH before tag 10
    actual_body_len = body_end - body_start + 1
    print(f"  Actual body bytes: {actual_body_len}")


# ---------------------------------------------------------------------------
# Demo 3: FIX Checksum Calculation
# ---------------------------------------------------------------------------

def demo_3_checksum_calculation():
    """Demonstrate FIX checksum calculation step by step."""
    print("\n" + "=" * 70)
    print("DEMO 3: FIX Checksum Calculation")
    print("=" * 70)

    # Build a simple message without checksum
    partial = f"8=FIX.4.2{SOH}9=5{SOH}35=0{SOH}"

    print(f"\nMessage before checksum (SOH shown as |):")
    print(f"  {partial.replace(SOH, '|')}")

    byte_sum = 0
    print(f"\nByte-by-byte calculation:")
    print(f"  {'Char':<6} {'ASCII':<8} {'Running Sum'}")
    print(f"  {'-'*6} {'-'*8} {'-'*11}")

    for ch in partial:
        byte_val = ord(ch)
        byte_sum += byte_val
        if ch == SOH:
            display_ch = "SOH"
        else:
            display_ch = ch
        print(f"  {display_ch:<6} {byte_val:<8} {byte_sum}")

    checksum = byte_sum % 256
    print(f"\n  Total byte sum: {byte_sum}")
    print(f"  {byte_sum} mod 256 = {checksum}")
    print(f"  Checksum tag: 10={str(checksum).zfill(3)}")

    # Verify with helper function
    computed = calculate_checksum(partial)
    print(f"  Helper function result: 10={computed}")

    # Show a few more examples
    print(f"\nAdditional checksum examples:")
    examples = [
        f"8=FIX.4.2{SOH}9=5{SOH}35=A{SOH}",
        f"8=FIX.4.2{SOH}9=5{SOH}35=D{SOH}",
        f"8=FIX.4.4{SOH}9=5{SOH}35=8{SOH}",
    ]
    for ex in examples:
        cs = calculate_checksum(ex)
        display = ex.replace(SOH, '|')
        print(f"  {display} -> 10={cs}")


# ---------------------------------------------------------------------------
# Demo 4: FIX Session Layer Simulation
# ---------------------------------------------------------------------------

def demo_4_session_simulation():
    """Simulate a complete FIX session: Logon, Heartbeat, Order, Logout."""
    print("\n" + "=" * 70)
    print("DEMO 4: FIX Session Layer Simulation")
    print("=" * 70)

    client_seq = 0
    server_seq = 0
    session_log = []

    def send(sender, msg_type, extra_fields=None):
        nonlocal client_seq, server_seq
        if sender == "CLIENT":
            client_seq += 1
            seq = client_seq
            sender_id, target_id = "HFTFIRM", "EXCHANGE"
        else:
            server_seq += 1
            seq = server_seq
            sender_id, target_id = "EXCHANGE", "HFTFIRM"

        now = datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S.%f")[:-3]
        fields = [
            ('35', msg_type),
            ('49', sender_id),
            ('56', target_id),
            ('34', str(seq)),
            ('52', now),
        ]
        if extra_fields:
            fields.extend(extra_fields)

        msg = build_fix_message(fields)
        session_log.append((sender, msg_type, seq, msg))
        return msg

    msg_type_names = {
        'A': 'Logon', '0': 'Heartbeat', '5': 'Logout',
        '1': 'TestRequest', 'D': 'NewOrderSingle', '8': 'ExecutionReport'
    }

    print("\n--- Session Lifecycle ---\n")

    # 1. Logon exchange
    send("CLIENT", "A", [('98', '0'), ('108', '30')])  # EncryptMethod=None, HeartBtInt=30
    send("SERVER", "A", [('98', '0'), ('108', '30')])

    # 2. Heartbeat exchange
    send("SERVER", "0")
    send("CLIENT", "0")

    # 3. Client sends order
    send("CLIENT", "D", [
        ('11', 'ORD-001'), ('55', 'AAPL'), ('54', '1'),
        ('38', '100'), ('40', '2'), ('44', '185.50')
    ])

    # 4. Server sends execution report
    send("SERVER", "8", [
        ('17', 'EXEC-001'), ('11', 'ORD-001'), ('150', '0'),
        ('39', '0'), ('55', 'AAPL'), ('54', '1'),
        ('38', '100'), ('44', '185.50')
    ])

    # 5. Logout exchange
    send("CLIENT", "5")
    send("SERVER", "5")

    # Display session log
    for sender, msg_type, seq, msg in session_log:
        name = msg_type_names.get(msg_type, msg_type)
        direction = "-->" if sender == "CLIENT" else "<--"
        print(f"  {direction} [{sender:>8}] Seq={seq:<3} 35={msg_type} ({name})")

    print(f"\n  Total messages: {len(session_log)}")
    print(f"  Client seq: {client_seq}, Server seq: {server_seq}")
    print(f"  Session messages: Logon(2) + Heartbeat(2) = 4")
    print(f"  Application messages: NewOrder(1) + ExecReport(1) = 2")


# ---------------------------------------------------------------------------
# Demo 5: FIX Message Type Reference
# ---------------------------------------------------------------------------

def demo_5_message_catalog():
    """Display comprehensive FIX message type and tag catalogs."""
    print("\n" + "=" * 70)
    print("DEMO 5: FIX Message Type and Tag Catalog")
    print("=" * 70)

    print("\n--- Session-Level Message Types ---")
    print(f"  {'MsgType':<10} {'Name':<25} {'Purpose'}")
    print(f"  {'-'*10} {'-'*25} {'-'*35}")
    session_msgs = [
        ('A', 'Logon', 'Authenticate and start session'),
        ('0', 'Heartbeat', 'Keepalive / TestRequest response'),
        ('1', 'TestRequest', 'Probe for liveness'),
        ('2', 'ResendRequest', 'Request missed messages'),
        ('4', 'SequenceReset', 'Reset/fill sequence gap'),
        ('5', 'Logout', 'Graceful session end'),
        ('3', 'Reject', 'Session-level message rejection'),
    ]
    for code, name, purpose in session_msgs:
        print(f"  35={code:<7} {name:<25} {purpose}")

    print("\n--- Application-Level Message Types ---")
    print(f"  {'MsgType':<10} {'Name':<25} {'Direction'}")
    print(f"  {'-'*10} {'-'*25} {'-'*20}")
    app_msgs = [
        ('D', 'NewOrderSingle', 'Client -> Exchange'),
        ('8', 'ExecutionReport', 'Exchange -> Client'),
        ('F', 'OrderCancelRequest', 'Client -> Exchange'),
        ('9', 'OrderCancelReject', 'Exchange -> Client'),
        ('G', 'OrderCancelReplace', 'Client -> Exchange'),
        ('H', 'OrderStatusRequest', 'Client -> Exchange'),
        ('V', 'MarketDataRequest', 'Client -> Exchange'),
        ('W', 'MarketDataSnapshot', 'Exchange -> Client'),
        ('X', 'MarketDataIncRefresh', 'Exchange -> Client'),
        ('j', 'BusinessMsgReject', 'Exchange -> Client'),
    ]
    for code, name, direction in app_msgs:
        print(f"  35={code:<7} {name:<25} {direction}")

    print("\n--- Critical Tags for Order Flow ---")
    print(f"  {'Tag':<6} {'Name':<20} {'Values / Notes'}")
    print(f"  {'-'*6} {'-'*20} {'-'*35}")
    tags = [
        ('54', 'Side', '1=Buy, 2=Sell, 5=SellShort'),
        ('40', 'OrdType', '1=Market, 2=Limit, 3=Stop, 4=StopLimit'),
        ('59', 'TimeInForce', '0=Day, 1=GTC, 3=IOC, 4=FOK, 6=GTD'),
        ('39', 'OrdStatus', '0=New, 1=Partial, 2=Filled, 4=Canceled'),
        ('150', 'ExecType', '0=New, 1=Partial, 2=Fill, 4=Cancel'),
        ('103', 'OrdRejReason', '0=BrokerOpt, 1=UnknownSym, 2=ExchClosed'),
        ('58', 'Text', 'Free-form reject reason text'),
    ]
    for tag, name, notes in tags:
        print(f"  {tag:<6} {name:<20} {notes}")

    # Parsing performance estimate
    print("\n--- FIX Parsing Performance (estimated) ---")
    sample = build_fix_message([
        ('35', 'D'), ('49', 'SENDER'), ('56', 'TARGET'),
        ('34', '1'), ('52', '20240115-10:30:00.000'),
        ('11', 'ORD-001'), ('55', 'AAPL'), ('54', '1'),
        ('38', '100'), ('40', '2'), ('44', '185.50'),
    ])

    iterations = 50000
    start = time.perf_counter_ns()
    for _ in range(iterations):
        parse_fix_message(sample)
    elapsed_ns = time.perf_counter_ns() - start
    per_msg_ns = elapsed_ns / iterations
    per_msg_us = per_msg_ns / 1000

    print(f"  Message size: {len(sample)} bytes")
    print(f"  Parse {iterations:,} messages: {elapsed_ns/1e6:.1f} ms")
    print(f"  Per message: {per_msg_us:.2f} us ({per_msg_ns:.0f} ns)")
    print(f"  Binary protocol comparison: ~50-100 ns (struct.unpack at offset)")
    print(f"  FIX overhead factor: ~{per_msg_ns/75:.0f}x slower than binary")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("*" * 70)
    print("*  Day 44: FIX Protocol - The Language of Electronic Trading")
    print("*" * 70)

    demo_1_parse_fix_message()
    demo_2_build_new_order()
    demo_3_checksum_calculation()
    demo_4_session_simulation()
    demo_5_message_catalog()

    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
1. FIX uses tag=value|SOH text format -- human-readable but slow to parse.
   Every tag requires string splitting, integer parsing, and type conversion.

2. Three mandatory structural tags: 8=BeginString (always first),
   9=BodyLength (byte count of body), 10=CheckSum (byte sum mod 256, last).

3. Session layer (Logon/Heartbeat/Logout/ResendRequest) guarantees ordered,
   exactly-once delivery via MsgSeqNum. Application layer carries orders
   and executions independently of transport.

4. FIX 4.2 remains the most deployed version. FIX 5.0/FIXT separated
   transport and application versioning for independent evolution.

5. HFT firms use FIX for order entry but prefer binary protocols (ITCH,
   SBE) for market data. FIX parsing costs 2-5 microseconds per message
   vs 50-100 nanoseconds for binary -- a 50x difference that matters
   when you are racing other firms to react to market events.

6. FAST encoding compresses FIX market data 50-90% via delta/stop-bit
   encoding, but adds codec latency. Most HFT firms bypass FAST entirely
   in favor of direct binary feeds from exchanges.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - FIXimate — the interactive FIX dictionary: every message type, tag,
#   component, and enum, searchable (great for decoding tag=value) —
#   https://fiximate.fixtrading.org/
# - FIX Trading Community — Standards: the FIXT session layer vs the
#   application layer, and every published FIX version —
#   https://www.fixtrading.org/standards/
# =============================================================================
