"""
Exercise Day 45: ITCH and OUCH Protocols
=========================================

ITCH is a direct data feed protocol used by NASDAQ to disseminate market data.
It is a binary protocol optimized for low-latency delivery of order book updates,
trade reports, and system events. Messages are compact, fixed-format, and identified
by a single-byte message type character.

OUCH is the corresponding order entry protocol -- traders send OUCH messages to
submit, replace, and cancel orders. Like ITCH, it uses fixed-width binary fields.

Both protocols ride on top of SoupBinTCP, a simple session-layer framing protocol
that prefixes each message with a 2-byte big-endian length header and a 1-byte
packet type indicator.

Key concepts tested here:
- Binary message parsing and construction with the struct module
- SoupBinTCP framing and deframing
- Order book reconstruction from an ITCH message stream
- Message type distribution analysis

All exercises use Python stdlib only (struct, collections, etc.).

Instructions:
1. Read each exercise function's docstring carefully.
2. Implement your solution in the exercise_N() function.
3. Compare with the corresponding solution_N() function.
4. Run this file to execute all solutions and verify output.
"""

import struct
from collections import defaultdict, Counter
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ===========================================================================
# QUIZ SECTION
# ===========================================================================
#
# Q1: Which ITCH message type character represents an Add Order (no attribution)?
#   A) 'T'
#   B) 'A'
#   C) 'F'
#   D) 'E'
#
# Q2: ITCH encodes prices as integers. If the price field contains the value
#     250000 and the protocol specifies 4 decimal places, what is the actual
#     price in dollars?
#   A) $250.00
#   B) $2500.00
#   C) $25.00
#   D) $25000.00
#
# Q3: In SoupBinTCP, the 2-byte length prefix indicates the length of:
#   A) The entire packet including the length field itself
#   B) The payload only, excluding the packet type byte
#   C) The packet type byte plus the payload (everything after the length field)
#   D) The payload plus a 4-byte CRC trailer
#
# Q4: In OUCH, an EnterOrder message with side byte 'B' means:
#   A) A market order bypass
#   B) A buy order
#   C) A batch submission
#   D) A broker-routed order
#
# Q5: Compared to FIX, ITCH is designed primarily for:
#   A) Order entry with human-readable tag=value pairs
#   B) High-throughput, low-latency market data dissemination in binary format
#   C) Cross-venue order routing with session negotiation
#   D) Post-trade clearing and settlement reporting
#


# ===========================================================================
# QUIZ ANSWERS
# ===========================================================================
#
# Q1: B) 'A'
#   The Add Order (no MPID attribution) message uses type character 'A'.
#   'F' is Add Order with MPID attribution. 'T' is Seconds. 'E' is
#   Order Executed.
#
# Q2: C) $25.00
#   250000 / 10^4 = 25.0000 = $25.00. ITCH uses fixed-point integer
#   representation to avoid floating-point ambiguity.
#
# Q3: C) The packet type byte plus the payload (everything after the length field)
#   SoupBinTCP length = len(packet_type) + len(payload). The 2-byte length
#   field itself is NOT included in the count.
#
# Q4: B) A buy order
#   In OUCH, 'B' = Buy and 'S' = Sell. The side field is a single ASCII
#   character.
#
# Q5: B) High-throughput, low-latency market data dissemination in binary format
#   ITCH is a one-way market data feed. FIX is bidirectional and text-based.
#   ITCH's binary encoding minimizes message size and parsing overhead for
#   the extremely high message rates seen on modern exchanges.
#


# ===========================================================================
# EXERCISE FUNCTIONS
# ===========================================================================

def exercise_1():
    """
    ITCH Message Parser
    -------------------
    TODO: Implement a parser that can decode three ITCH message types from
    raw bytes:

    1. SystemEvent (type 'S'):
       - Fields: message_type (1 byte char), timestamp (6 bytes, big-endian
         unsigned), event_code (1 byte char)
       - Total: 8 bytes

    2. AddOrder (type 'A'):
       - Fields: stock_locate (2 bytes, big-endian unsigned),
         tracking_number (2 bytes, big-endian unsigned),
         timestamp (6 bytes, big-endian unsigned),
         order_ref (8 bytes, big-endian unsigned), side (1 byte char),
         shares (4 bytes, big-endian unsigned), stock (8 bytes,
         ASCII padded with spaces), price (4 bytes, big-endian unsigned,
         4 implied decimal places)
       - Total: 36 bytes (including 1-byte message type prefix)

    3. Trade (type 'P'):
       - Fields: message_type (1 byte char), timestamp (6 bytes, big-endian
         unsigned), order_ref (8 bytes, big-endian unsigned), side (1 byte
         char), shares (4 bytes, big-endian unsigned), stock (8 bytes,
         ASCII padded with spaces), price (4 bytes, big-endian unsigned,
         4 decimal places), match_number (8 bytes, big-endian unsigned)
       - Total: 40 bytes

    For the 6-byte timestamp, use a manual approach: read 2 bytes as
    unsigned short (high part) and 4 bytes as unsigned int (low part),
    then combine as (high << 32) | low.

    Return a dict with the parsed fields for each message type. Price should
    be converted to a float (divide by 10000). Stock should be stripped of
    trailing spaces.
    """
    pass


def exercise_2():
    """
    OUCH Order Builder
    ------------------
    TODO: Build a binary OUCH EnterOrder message with the following layout:

    - message_type: 1 byte char ('O' for EnterOrder)
    - order_token: 14 bytes ASCII, right-padded with spaces
    - side: 1 byte char ('B' for buy, 'S' for sell)
    - shares: 4 bytes big-endian unsigned int
    - stock: 8 bytes ASCII, right-padded with spaces
    - price: 4 bytes big-endian unsigned int (price * 10000)
    - time_in_force: 4 bytes big-endian unsigned int (0=DAY, 99998=IOC)

    Total: 36 bytes

    Implement build_ouch_enter_order(token, side, shares, stock, price, tif)
    that returns the packed bytes. Also implement a decoder that parses
    the bytes back into a dict.

    Test with: token="ORD00000000001", side='B', shares=100,
               stock="AAPL", price=150.25, tif=0
    """
    pass


def exercise_3():
    """
    SoupBinTCP Framer
    -----------------
    TODO: Implement SoupBinTCP framing and deframing.

    Framing format:
    - 2 bytes: big-endian unsigned short = length of (packet_type + payload)
    - 1 byte: packet type character
      Common types: 'S' = sequenced data, 'U' = unsequenced data,
                    'H' = heartbeat
    - N bytes: payload

    Implement:
    1. frame(packet_type: str, payload: bytes) -> bytes
       Prepend the 2-byte length header to packet_type + payload.

    2. deframe(data: bytes) -> list of (packet_type, payload) tuples
       Parse a stream of bytes that may contain multiple framed messages.
       Handle the case where data may be incomplete (return only fully
       parsed messages).

    Test by framing several messages, concatenating them, and deframing.
    """
    pass


def exercise_4():
    """
    Order Book from ITCH Messages
    -----------------------------
    TODO: Process a sequence of ITCH-like messages to build and maintain
    an order book.

    Message types to handle:
    1. AddOrder:    {'type': 'A', 'order_ref': int, 'side': 'B'|'S',
                     'shares': int, 'stock': str, 'price': float}
    2. OrderCancel: {'type': 'X', 'order_ref': int, 'cancelled_shares': int}
    3. OrderExecuted: {'type': 'E', 'order_ref': int, 'executed_shares': int}

    The order book tracks:
    - A dict of active orders: order_ref -> {side, shares_remaining, price}
    - Bids: dict of price -> total_quantity (side == 'B')
    - Asks: dict of price -> total_quantity (side == 'S')

    When shares are cancelled or executed, reduce the order's remaining
    quantity and update the corresponding price level. Remove price levels
    with zero quantity.

    Implement process_messages(messages) that returns (bids, asks) dicts.
    """
    pass


def exercise_5():
    """
    ITCH Message Type Statistics
    ----------------------------
    TODO: Given a list of ITCH message type characters, compute:

    1. Count of each message type
    2. Percentage of total for each type (rounded to 2 decimal places)
    3. The most frequent message type
    4. A sorted breakdown (by count, descending)
    5. Grouping into categories:
       - system: ['S', 'R', 'H']  (SystemEvent, StockDirectory, TradingAction)
       - order:  ['A', 'F', 'E', 'C', 'X', 'D', 'U']
         (AddOrder, AddOrderMPID, Executed, ExecutedWithPrice, Cancel,
          Delete, Replace)
       - trade:  ['P', 'Q', 'B']  (Trade, CrossTrade, BrokenTrade)

    Return a dict with keys: 'counts', 'percentages', 'most_frequent',
    'sorted_breakdown', 'category_counts'.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python struct.unpack: ~1-5us per ITCH message
# C memcpy-based parser: ~50-200ns per message (10-50x faster)
# The gap is Python interpreter overhead, not protocol complexity
# ─────────────────────────────────────────────────────────────────

def solution_1():
    """ITCH Message Parser - Solution"""

    def parse_itch_message(data):
        """Parse a single ITCH message from raw bytes."""
        msg_type = chr(data[0])

        if msg_type == 'S':
            # SystemEvent: type(1) + timestamp(6) + event_code(1) = 8 bytes
            ts_high, ts_low = struct.unpack_from('!HI', data, 1)
            timestamp = (ts_high << 32) | ts_low
            event_code = chr(data[7])
            return {
                'message_type': 'S',
                'timestamp': timestamp,
                'event_code': event_code
            }

        elif msg_type == 'A':
            # AddOrder per ITCH 5.0: type(1) + stock_locate(2) +
            #   tracking_number(2) + timestamp(6) + order_ref(8) + side(1)
            #   + shares(4) + stock(8) + price(4) = 36 bytes
            stock_locate = struct.unpack_from('!H', data, 1)[0]
            tracking_number = struct.unpack_from('!H', data, 3)[0]
            ts_high, ts_low = struct.unpack_from('!HI', data, 5)
            timestamp = (ts_high << 32) | ts_low
            order_ref = struct.unpack_from('!Q', data, 11)[0]
            side = chr(data[19])
            shares = struct.unpack_from('!I', data, 20)[0]
            stock = data[24:32].decode('ascii').rstrip()
            price_raw = struct.unpack_from('!I', data, 32)[0]
            price = price_raw / 10000.0
            return {
                'message_type': 'A',
                'timestamp': timestamp,
                'order_ref': order_ref,
                'side': side,
                'shares': shares,
                'stock': stock,
                'price': price
            }

        elif msg_type == 'P':
            # Trade: type(1) + timestamp(6) + order_ref(8) + side(1)
            #        + shares(4) + stock(8) + price(4) + match_number(8) = 40
            ts_high, ts_low = struct.unpack_from('!HI', data, 1)
            timestamp = (ts_high << 32) | ts_low
            order_ref = struct.unpack_from('!Q', data, 7)[0]
            side = chr(data[15])
            shares = struct.unpack_from('!I', data, 16)[0]
            stock = data[20:28].decode('ascii').rstrip()
            price_raw = struct.unpack_from('!I', data, 28)[0]
            price = price_raw / 10000.0
            match_number = struct.unpack_from('!Q', data, 32)[0]
            return {
                'message_type': 'P',
                'timestamp': timestamp,
                'order_ref': order_ref,
                'side': side,
                'shares': shares,
                'stock': stock,
                'price': price,
                'match_number': match_number
            }

        else:
            return {'message_type': msg_type, 'error': 'unknown type'}

    # --- Build test messages ---

    # SystemEvent: 'O' = start of messages
    ts = 34200000000000  # 09:30:00.000000 in nanoseconds
    ts_high = (ts >> 32) & 0xFFFF
    ts_low = ts & 0xFFFFFFFF
    sys_event = struct.pack('!cHIc', b'S', ts_high, ts_low, b'O')

    # AddOrder: buy 100 shares of AAPL at $150.25
    order_ref = 1000001
    price = int(150.25 * 10000)
    add_order = struct.pack('!cHHHIQcI8sI',
                            b'A', 0, 0, ts_high, ts_low, order_ref,
                            b'B', 100, b'AAPL    ', price)

    # Trade: 50 shares of MSFT at $310.00
    trade_price = int(310.00 * 10000)
    match_num = 999
    trade_msg = struct.pack('!cHIQcI8sIQ',
                            b'P', ts_high, ts_low, 2000002,
                            b'S', 50, b'MSFT    ', trade_price, match_num)

    print("=== Exercise 1: ITCH Message Parser ===")
    for label, raw in [("SystemEvent", sys_event),
                       ("AddOrder", add_order),
                       ("Trade", trade_msg)]:
        parsed = parse_itch_message(raw)
        print(f"  {label} ({len(raw)} bytes): {parsed}")

    return parse_itch_message


def solution_2():
    """OUCH Order Builder - Solution"""

    def build_ouch_enter_order(token, side, shares, stock, price, tif):
        """Build a binary OUCH EnterOrder message.

        Args:
            token: order token string (max 14 chars)
            side: 'B' or 'S'
            shares: number of shares (int)
            stock: stock symbol (max 8 chars)
            price: price as float (will be multiplied by 10000)
            tif: time in force (0=DAY, 99998=IOC)

        Returns:
            bytes of length 36
        """
        msg_type = b'O'
        token_bytes = token.encode('ascii').ljust(14)[:14]
        side_bytes = side.encode('ascii')
        stock_bytes = stock.encode('ascii').ljust(8)[:8]
        price_int = int(price * 10000)

        return struct.pack('!c14scI8sII',
                           msg_type, token_bytes, side_bytes,
                           shares, stock_bytes, price_int, tif)

    def decode_ouch_enter_order(data):
        """Decode a binary OUCH EnterOrder message back to a dict."""
        (msg_type, token, side, shares,
         stock, price_raw, tif) = struct.unpack('!c14scI8sII', data)

        return {
            'message_type': msg_type.decode('ascii'),
            'order_token': token.decode('ascii').rstrip(),
            'side': side.decode('ascii'),
            'shares': shares,
            'stock': stock.decode('ascii').rstrip(),
            'price': price_raw / 10000.0,
            'time_in_force': tif
        }

    print("=== Exercise 2: OUCH Order Builder ===")

    # Build a test order
    raw = build_ouch_enter_order(
        token="ORD00000000001",
        side='B',
        shares=100,
        stock="AAPL",
        price=150.25,
        tif=0
    )
    print(f"  Encoded ({len(raw)} bytes): {raw.hex()}")

    decoded = decode_ouch_enter_order(raw)
    print(f"  Decoded: {decoded}")

    # Build a sell IOC order
    raw2 = build_ouch_enter_order(
        token="ORD00000000002",
        side='S',
        shares=500,
        stock="TSLA",
        price=245.50,
        tif=99998
    )
    decoded2 = decode_ouch_enter_order(raw2)
    print(f"  Sell IOC: {decoded2}")

    assert len(raw) == 36, f"Expected 36 bytes, got {len(raw)}"
    assert decoded['side'] == 'B'
    assert decoded['shares'] == 100
    assert decoded['price'] == 150.25
    print("  All assertions passed.")

    return build_ouch_enter_order, decode_ouch_enter_order


def solution_3():
    """SoupBinTCP Framer - Solution"""

    def frame(packet_type, payload):
        """Frame a message with SoupBinTCP header.

        Args:
            packet_type: single character string (e.g. 'S', 'U', 'H')
            payload: bytes of the message body

        Returns:
            bytes: 2-byte length + 1-byte packet type + payload
        """
        ptype_byte = packet_type.encode('ascii')
        body = ptype_byte + payload
        length = len(body)
        return struct.pack('!H', length) + body

    def deframe(data):
        """Deframe a byte stream into a list of (packet_type, payload) tuples.

        Handles partial messages by only returning fully received messages.

        Args:
            data: bytes that may contain multiple framed messages

        Returns:
            list of (packet_type, payload) tuples
            int: number of bytes consumed (for stream processing)
        """
        messages = []
        offset = 0

        while offset + 2 <= len(data):
            length = struct.unpack_from('!H', data, offset)[0]
            if offset + 2 + length > len(data):
                # Incomplete message, stop here
                break
            packet_type = chr(data[offset + 2])
            payload = data[offset + 3: offset + 2 + length]
            messages.append((packet_type, payload))
            offset += 2 + length

        return messages, offset

    print("=== Exercise 3: SoupBinTCP Framer ===")

    # Frame several messages
    msg1 = frame('S', b'Hello ITCH world')
    msg2 = frame('U', b'\x01\x02\x03\x04')
    msg3 = frame('H', b'')  # Heartbeat with empty payload

    print(f"  Framed msg1 ({len(msg1)} bytes): {msg1.hex()}")
    print(f"  Framed msg2 ({len(msg2)} bytes): {msg2.hex()}")
    print(f"  Framed msg3 ({len(msg3)} bytes): {msg3.hex()}")

    # Concatenate and deframe
    stream = msg1 + msg2 + msg3
    parsed, consumed = deframe(stream)
    print(f"  Deframed {len(parsed)} messages from {consumed} bytes:")
    for ptype, payload in parsed:
        print(f"    type='{ptype}', payload={payload}")

    # Test with partial data (simulate incomplete read)
    partial = stream[:len(msg1) + 3]  # msg1 complete, msg2 partial
    parsed_partial, consumed_partial = deframe(partial)
    print(f"  Partial stream: {len(parsed_partial)} complete message(s) "
          f"from {consumed_partial}/{len(partial)} bytes")

    assert len(parsed) == 3
    assert parsed[0] == ('S', b'Hello ITCH world')
    assert parsed[2] == ('H', b'')
    assert len(parsed_partial) == 1
    print("  All assertions passed.")

    return frame, deframe


def solution_4():
    """Order Book from ITCH Messages - Solution"""

    def process_messages(messages):
        """Process ITCH messages and build an order book.

        Args:
            messages: list of dicts, each with a 'type' key

        Returns:
            (bids, asks): each is a dict of price -> total_quantity
        """
        orders = {}  # order_ref -> {side, shares_remaining, price}
        bids = defaultdict(int)  # price -> quantity
        asks = defaultdict(int)  # price -> quantity

        for msg in messages:
            if msg['type'] == 'A':
                ref = msg['order_ref']
                side = msg['side']
                shares = msg['shares']
                price = msg['price']

                orders[ref] = {
                    'side': side,
                    'shares_remaining': shares,
                    'price': price
                }

                if side == 'B':
                    bids[price] += shares
                else:
                    asks[price] += shares

            elif msg['type'] == 'X':
                ref = msg['order_ref']
                if ref not in orders:
                    continue
                order = orders[ref]
                cancel_qty = msg['cancelled_shares']
                actual_cancel = min(cancel_qty, order['shares_remaining'])

                book = bids if order['side'] == 'B' else asks
                book[order['price']] -= actual_cancel
                order['shares_remaining'] -= actual_cancel

                if book[order['price']] <= 0:
                    del book[order['price']]
                if order['shares_remaining'] <= 0:
                    del orders[ref]

            elif msg['type'] == 'E':
                ref = msg['order_ref']
                if ref not in orders:
                    continue
                order = orders[ref]
                exec_qty = msg['executed_shares']
                actual_exec = min(exec_qty, order['shares_remaining'])

                book = bids if order['side'] == 'B' else asks
                book[order['price']] -= actual_exec
                order['shares_remaining'] -= actual_exec

                if book[order['price']] <= 0:
                    del book[order['price']]
                if order['shares_remaining'] <= 0:
                    del orders[ref]

        return dict(bids), dict(asks)

    print("=== Exercise 4: Order Book from ITCH ===")

    messages = [
        # Add buy orders at various prices
        {'type': 'A', 'order_ref': 1, 'side': 'B', 'shares': 100,
         'stock': 'AAPL', 'price': 150.00},
        {'type': 'A', 'order_ref': 2, 'side': 'B', 'shares': 200,
         'stock': 'AAPL', 'price': 150.00},
        {'type': 'A', 'order_ref': 3, 'side': 'B', 'shares': 150,
         'stock': 'AAPL', 'price': 149.50},
        # Add sell orders
        {'type': 'A', 'order_ref': 4, 'side': 'S', 'shares': 300,
         'stock': 'AAPL', 'price': 150.50},
        {'type': 'A', 'order_ref': 5, 'side': 'S', 'shares': 100,
         'stock': 'AAPL', 'price': 151.00},
        # Execute part of order 1
        {'type': 'E', 'order_ref': 1, 'executed_shares': 50},
        # Cancel order 3 entirely
        {'type': 'X', 'order_ref': 3, 'cancelled_shares': 150},
        # Execute all of order 4
        {'type': 'E', 'order_ref': 4, 'executed_shares': 300},
    ]

    bids, asks = process_messages(messages)

    print("  Bids (price -> qty):")
    for price in sorted(bids.keys(), reverse=True):
        print(f"    ${price:.2f}: {bids[price]} shares")

    print("  Asks (price -> qty):")
    for price in sorted(asks.keys()):
        print(f"    ${price:.2f}: {asks[price]} shares")

    # Verify expected state
    # Bids: 150.00 should have 300-50=250 (order1: 50 remaining, order2: 200)
    # 149.50 cancelled entirely
    assert bids[150.00] == 250, f"Expected 250 at 150.00, got {bids.get(150.00)}"
    assert 149.50 not in bids, "149.50 should be removed"
    # Asks: 150.50 executed entirely, 151.00 still has 100
    assert 150.50 not in asks, "150.50 should be removed"
    assert asks[151.00] == 100
    print("  All assertions passed.")

    return process_messages


def solution_5():
    """ITCH Message Type Statistics - Solution"""

    SYSTEM_TYPES = {'S', 'R', 'H'}
    ORDER_TYPES = {'A', 'F', 'E', 'C', 'X', 'D', 'U'}
    TRADE_TYPES = {'P', 'Q', 'B'}

    TYPE_NAMES = {
        'S': 'SystemEvent', 'R': 'StockDirectory', 'H': 'TradingAction',
        'A': 'AddOrder', 'F': 'AddOrderMPID', 'E': 'OrderExecuted',
        'C': 'ExecutedWithPrice', 'X': 'OrderCancel', 'D': 'OrderDelete',
        'U': 'OrderReplace', 'P': 'Trade', 'Q': 'CrossTrade',
        'B': 'BrokenTrade'
    }

    def compute_statistics(msg_types):
        """Compute statistics for a list of ITCH message type characters.

        Args:
            msg_types: list of single-character strings

        Returns:
            dict with keys: counts, percentages, most_frequent,
                  sorted_breakdown, category_counts
        """
        total = len(msg_types)
        if total == 0:
            return {
                'counts': {},
                'percentages': {},
                'most_frequent': None,
                'sorted_breakdown': [],
                'category_counts': {'system': 0, 'order': 0, 'trade': 0}
            }

        counter = Counter(msg_types)

        counts = dict(counter)

        percentages = {
            k: round(v / total * 100, 2) for k, v in counter.items()
        }

        most_frequent = counter.most_common(1)[0][0]

        sorted_breakdown = [
            {
                'type': t,
                'name': TYPE_NAMES.get(t, 'Unknown'),
                'count': c,
                'percentage': round(c / total * 100, 2)
            }
            for t, c in counter.most_common()
        ]

        category_counts = {
            'system': sum(counter[t] for t in SYSTEM_TYPES if t in counter),
            'order': sum(counter[t] for t in ORDER_TYPES if t in counter),
            'trade': sum(counter[t] for t in TRADE_TYPES if t in counter)
        }

        return {
            'counts': counts,
            'percentages': percentages,
            'most_frequent': most_frequent,
            'sorted_breakdown': sorted_breakdown,
            'category_counts': category_counts
        }

    print("=== Exercise 5: Message Type Statistics ===")

    # Simulate a realistic ITCH message stream distribution
    # In real markets, AddOrder and OrderExecuted/Cancel/Delete dominate
    msg_types = (
        ['S'] * 5 +          # System events (start/end of day)
        ['R'] * 8000 +       # Stock directory (one per listed stock)
        ['H'] * 20 +         # Trading action halts
        ['A'] * 50000 +      # Add orders (most frequent)
        ['F'] * 5000 +       # Add orders with MPID
        ['E'] * 30000 +      # Executions
        ['X'] * 15000 +      # Cancels
        ['D'] * 20000 +      # Deletes
        ['U'] * 10000 +      # Replaces
        ['P'] * 25000 +      # Trades
        ['Q'] * 50 +         # Cross trades (opening/closing)
        ['B'] * 10           # Broken trades (rare)
    )

    stats = compute_statistics(msg_types)

    print(f"  Total messages: {sum(stats['counts'].values())}")
    print(f"  Most frequent: '{stats['most_frequent']}' "
          f"({TYPE_NAMES.get(stats['most_frequent'], '?')})")
    print("  Top 5 message types:")
    for entry in stats['sorted_breakdown'][:5]:
        print(f"    {entry['type']} ({entry['name']}): "
              f"{entry['count']:>6} ({entry['percentage']:.2f}%)")
    print("  Category breakdown:")
    for cat, cnt in stats['category_counts'].items():
        pct = round(cnt / sum(stats['counts'].values()) * 100, 2)
        print(f"    {cat}: {cnt} ({pct}%)")

    assert stats['most_frequent'] == 'A'
    assert stats['category_counts']['system'] == 8025
    assert stats['category_counts']['trade'] == 25060
    print("  All assertions passed.")

    return compute_statistics


# ===========================================================================
# EDGE CASE TESTS
# ===========================================================================


def test_edge_cases(parse_itch, build_ouch, decode_ouch, frame, deframe,
                    process_messages):
    """Test edge cases for ITCH/OUCH/SoupBinTCP protocol functions."""
    print("\n--- Edge Case Tests ---\n")
    passed = 0
    total = 0

    # Test 1: Empty data should raise
    total += 1
    try:
        parse_itch(b'')
        print("  FAIL: Empty data should raise an exception")
    except (struct.error, IndexError):
        print("  PASS: Empty data raises exception")
        passed += 1

    # Test 2: Single byte with unknown message type
    total += 1
    result = parse_itch(b'Z')
    if result.get('message_type') == 'Z' and 'error' in result:
        print("  PASS: Unknown message type 'Z' returns error dict")
        passed += 1
    else:
        print(f"  FAIL: Unknown type result: {result}")

    # Test 3: Maximum uint32 price and uint64 order ref in AddOrder
    total += 1
    max_u32 = 0xFFFFFFFF
    max_u64 = 0xFFFFFFFFFFFFFFFF
    add_max = struct.pack('!cHHHIQcI8sI',
                          b'A', 0, 0, 0, 0, max_u64,
                          b'B', max_u32, b'TESTTEST', max_u32)
    result = parse_itch(add_max)
    expected_price = max_u32 / 10000.0
    if (result['order_ref'] == max_u64 and
            result['shares'] == max_u32 and
            abs(result['price'] - expected_price) < 0.01):
        print(f"  PASS: Max field values (price={result['price']:.4f}, "
              f"order_ref={result['order_ref']}, shares={result['shares']})")
        passed += 1
    else:
        print(f"  FAIL: Max values: {result}")

    # Test 4: Full 8-character stock symbol (no trailing spaces to strip)
    total += 1
    add_full_sym = struct.pack('!cHHHIQcI8sI',
                               b'A', 1, 1, 0, 0, 12345,
                               b'S', 200, b'ABCDEFGH', 1500000)
    result = parse_itch(add_full_sym)
    if result['stock'] == 'ABCDEFGH':
        print(f"  PASS: Full 8-char stock symbol: '{result['stock']}'")
        passed += 1
    else:
        print(f"  FAIL: Stock symbol: '{result['stock']}'")

    # Test 5: Price at exactly 0
    total += 1
    add_zero_price = struct.pack('!cHHHIQcI8sI',
                                  b'A', 0, 0, 0, 0, 1,
                                  b'B', 100, b'FREE    ', 0)
    result = parse_itch(add_zero_price)
    if result['price'] == 0.0:
        print(f"  PASS: Zero price parsed correctly: {result['price']}")
        passed += 1
    else:
        print(f"  FAIL: Zero price: {result['price']}")

    # Test 6: Truncated AddOrder (too few bytes for struct.unpack)
    total += 1
    truncated = struct.pack('!cHH', b'A', 0, 0)  # Only 5 bytes, needs 36
    try:
        parse_itch(truncated)
        print("  FAIL: Truncated AddOrder should raise struct.error")
    except struct.error:
        print("  PASS: Truncated AddOrder raises struct.error")
        passed += 1

    # Test 7: OUCH builder/decoder with max field values
    total += 1
    raw = build_ouch("MAXTOKEN999999", 'S', max_u32, "ZZZZZZZZ",
                     max_u32 / 10000.0, 99998)
    decoded = decode_ouch(raw)
    if (decoded['shares'] == max_u32 and
            decoded['stock'] == 'ZZZZZZZZ' and
            decoded['order_token'] == 'MAXTOKEN999999'):
        print(f"  PASS: OUCH max values round-trip (shares={decoded['shares']})")
        passed += 1
    else:
        print(f"  FAIL: OUCH max values: {decoded}")

    # Test 8: OUCH zero shares and zero price
    total += 1
    raw = build_ouch("ZERO000000000", 'B', 0, "TEST", 0.0, 0)
    decoded = decode_ouch(raw)
    if decoded['shares'] == 0 and decoded['price'] == 0.0:
        print(f"  PASS: OUCH zero shares/price round-trip")
        passed += 1
    else:
        print(f"  FAIL: OUCH zero values: {decoded}")

    # Test 9: SoupBinTCP heartbeat with empty payload
    total += 1
    framed = frame('H', b'')
    msgs, consumed = deframe(framed)
    if len(msgs) == 1 and msgs[0] == ('H', b'') and consumed == 3:
        print("  PASS: SoupBinTCP heartbeat (empty payload) round-trip")
        passed += 1
    else:
        print(f"  FAIL: Heartbeat deframe: {msgs}, consumed={consumed}")

    # Test 10: SoupBinTCP incomplete header (only 1 byte)
    total += 1
    msgs, consumed = deframe(b'\x00')
    if len(msgs) == 0 and consumed == 0:
        print("  PASS: SoupBinTCP handles incomplete header (1 byte)")
        passed += 1
    else:
        print(f"  FAIL: Incomplete header: {msgs}, consumed={consumed}")

    # Test 11: Order book - cancel more shares than available
    total += 1
    msgs_data = [
        {'type': 'A', 'order_ref': 1, 'side': 'B', 'shares': 100,
         'stock': 'TEST', 'price': 10.0},
        {'type': 'X', 'order_ref': 1, 'cancelled_shares': 500},
    ]
    bids, asks = process_messages(msgs_data)
    if 10.0 not in bids:
        print("  PASS: Over-cancel removes price level correctly")
        passed += 1
    else:
        print(f"  FAIL: Over-cancel left bids: {bids}")

    # Test 12: Order book - execute on nonexistent order ref
    total += 1
    msgs_data = [
        {'type': 'E', 'order_ref': 9999, 'executed_shares': 100},
    ]
    bids, asks = process_messages(msgs_data)
    if bids == {} and asks == {}:
        print("  PASS: Execute on nonexistent order produces empty book")
        passed += 1
    else:
        print(f"  FAIL: Nonexistent order: bids={bids}, asks={asks}")

    print(f"\n  Edge case results: {passed}/{total} passed")


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == '__main__':
    print()
    parse_itch = solution_1()
    print()
    build_ouch, decode_ouch = solution_2()
    print()
    frame, deframe = solution_3()
    print()
    process_messages = solution_4()
    print()
    solution_5()
    print()
    test_edge_cases(parse_itch, build_ouch, decode_ouch, frame, deframe,
                    process_messages)
    print()
    print("All exercises completed.")
