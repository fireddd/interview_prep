"""
ITCH 5.0 Feed Handler — HFT Interview Capstone
================================================

This module implements a complete ITCH 5.0 feed handler: binary message parsing,
order book construction, and BBO (Best Bid/Offer) calculation from raw market
data. ITCH parsing is the #1 coding question at HFT firms (HRT, Jump, Jane
Street, Citadel, Two Sigma).

SoupBinTCP Framing
------------------
ITCH messages arrive inside SoupBinTCP frames. Each frame has:
  - 2-byte big-endian length prefix (uint16, does NOT include itself)
  - Payload of exactly that many bytes

So to read a stream: read 2 bytes -> unpack as >H -> read that many bytes.

ITCH 5.0 Message Types Covered
-------------------------------
Each message starts with a 1-byte ASCII type indicator, followed by fixed-width
binary fields. All multi-byte integers are big-endian unsigned. Prices are
represented as integers with 4 implied decimal places (price 100000 = $10.0000).

SystemEvent (S) — 12 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s, 48-bit nanoseconds since midnight)
  event_code      : 1 byte  (ASCII: O=start, S=start_system, Q=market_open,
                              M=market_close, E=end_system, C=end_messages)

AddOrder (A) — 36 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s)
  order_ref       : 8 bytes (>Q)
  side            : 1 byte  (ASCII: B=buy, S=sell)
  shares          : 4 bytes (>I)
  stock           : 8 bytes (8s, right-padded with spaces)
  price           : 4 bytes (>I, 4 implied decimals)

OrderExecuted (E) — 31 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s)
  order_ref       : 8 bytes (>Q)
  executed_shares : 4 bytes (>I)
  match_number    : 8 bytes (>Q)

OrderCancel (X) — 23 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s)
  order_ref       : 8 bytes (>Q)
  cancelled_shares: 4 bytes (>I)

OrderReplace (U) — 35 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s)
  orig_order_ref  : 8 bytes (>Q)
  new_order_ref   : 8 bytes (>Q)
  shares          : 4 bytes (>I)
  price           : 4 bytes (>I, 4 implied decimals)

Trade (P) — 44 bytes total
  stock_locate    : 2 bytes (>H)
  tracking_number : 2 bytes (>H)
  timestamp       : 6 bytes (>6s)
  order_ref       : 8 bytes (>Q)
  side            : 1 byte  (ASCII: B=buy, S=sell)
  shares          : 4 bytes (>I)
  stock           : 8 bytes (8s, right-padded with spaces)
  price           : 4 bytes (>I, 4 implied decimals)
  match_number    : 8 bytes (>Q)

Order Book Construction
-----------------------
The book is built incrementally:
  AddOrder   -> insert order into bid or ask side
  Execute    -> reduce order quantity (remove if fully filled)
  Cancel     -> reduce order quantity (remove if fully cancelled)
  Replace    -> remove old order, insert new one at new price/qty

BBO Calculation
---------------
Best bid  = highest price on bid side with non-zero quantity
Best offer = lowest price on ask side with non-zero quantity
Spread = best_offer - best_bid (in price ticks, 4 decimal places)
"""

import struct
import time
from collections import defaultdict


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Message type bytes
MSG_SYSTEM_EVENT = ord('S')
MSG_ADD_ORDER = ord('A')
MSG_ORDER_EXECUTED = ord('E')
MSG_ORDER_CANCEL = ord('X')
MSG_ORDER_REPLACE = ord('U')
MSG_TRADE = ord('P')

# struct format strings (excluding the 1-byte message type prefix)
# Each format starts with > for big-endian
FMT_SYSTEM_EVENT = '>HH6sc'          # 2+2+6+1 = 11 bytes after type
FMT_ADD_ORDER = '>HH6sQcI8sI'        # 2+2+6+8+1+4+8+4 = 35 bytes after type
FMT_ORDER_EXECUTED = '>HH6sQIQ'       # 2+2+6+8+4+8 = 30 bytes after type
FMT_ORDER_CANCEL = '>HH6sQI'          # 2+2+6+8+4 = 22 bytes after type
FMT_ORDER_REPLACE = '>HH6sQQII'       # 2+2+6+8+8+4+4 = 34 bytes after type
FMT_TRADE = '>HH6sQcI8sIQ'            # 2+2+6+8+1+4+8+4+8 = 43 bytes after type

# Expected payload sizes (type byte + body)
MSG_SIZES = {
    MSG_SYSTEM_EVENT: 12,
    MSG_ADD_ORDER: 36,
    MSG_ORDER_EXECUTED: 31,
    MSG_ORDER_CANCEL: 23,
    MSG_ORDER_REPLACE: 35,
    MSG_TRADE: 44,
}

MSG_NAMES = {
    MSG_SYSTEM_EVENT: 'SystemEvent',
    MSG_ADD_ORDER: 'AddOrder',
    MSG_ORDER_EXECUTED: 'OrderExecuted',
    MSG_ORDER_CANCEL: 'OrderCancel',
    MSG_ORDER_REPLACE: 'OrderReplace',
    MSG_TRADE: 'Trade',
}

PRICE_SCALE = 10000  # 4 implied decimal places


def _ts_bytes(nanos):
    """Encode a 48-bit nanosecond timestamp into 6 bytes big-endian."""
    return nanos.to_bytes(6, byteorder='big')


def _ts_from_bytes(raw):
    """Decode 6 raw bytes into an integer nanosecond timestamp."""
    return int.from_bytes(raw, byteorder='big')


def _price_to_float(price_int):
    """Convert ITCH integer price to float (4 implied decimals)."""
    return price_int / PRICE_SCALE


def _format_price(price_int):
    """Format ITCH integer price as a dollar string."""
    return f"${price_int / PRICE_SCALE:.4f}"


# ---------------------------------------------------------------------------
# ITCHParser
# ---------------------------------------------------------------------------

class ITCHParser:
    """
    Stateless parser for ITCH 5.0 binary messages.

    Each parse method accepts raw bytes (starting with the message type byte)
    and returns a dict of decoded fields. Timestamps are returned as integer
    nanoseconds since midnight. Prices are returned as raw integers (caller
    can convert with _price_to_float).
    """

    def parse(self, raw):
        """Dispatch to the correct parse method based on message type byte."""
        if not raw:
            raise ValueError("Empty message")
        msg_type = raw[0]
        parser = self._dispatch.get(msg_type)
        if parser is None:
            raise ValueError(f"Unknown message type: {chr(msg_type)!r} (0x{msg_type:02x})")
        return parser(self, raw)

    def parse_system_event(self, raw):
        """Parse SystemEvent (S) message — 12 bytes."""
        assert raw[0] == MSG_SYSTEM_EVENT, f"Expected 'S', got {chr(raw[0])}"
        fields = struct.unpack(FMT_SYSTEM_EVENT, raw[1:])
        return {
            'type': 'SystemEvent',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'event_code': fields[3].decode('ascii'),
        }

    def parse_add_order(self, raw):
        """Parse AddOrder (A) message — 36 bytes."""
        assert raw[0] == MSG_ADD_ORDER, f"Expected 'A', got {chr(raw[0])}"
        fields = struct.unpack(FMT_ADD_ORDER, raw[1:])
        return {
            'type': 'AddOrder',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'order_ref': fields[3],
            'side': fields[4].decode('ascii'),
            'shares': fields[5],
            'stock': fields[6].decode('ascii').rstrip(),
            'price': fields[7],
        }

    def parse_order_executed(self, raw):
        """Parse OrderExecuted (E) message — 31 bytes."""
        assert raw[0] == MSG_ORDER_EXECUTED, f"Expected 'E', got {chr(raw[0])}"
        fields = struct.unpack(FMT_ORDER_EXECUTED, raw[1:])
        return {
            'type': 'OrderExecuted',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'order_ref': fields[3],
            'executed_shares': fields[4],
            'match_number': fields[5],
        }

    def parse_order_cancel(self, raw):
        """Parse OrderCancel (X) message — 23 bytes."""
        assert raw[0] == MSG_ORDER_CANCEL, f"Expected 'X', got {chr(raw[0])}"
        fields = struct.unpack(FMT_ORDER_CANCEL, raw[1:])
        return {
            'type': 'OrderCancel',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'order_ref': fields[3],
            'cancelled_shares': fields[4],
        }

    def parse_order_replace(self, raw):
        """Parse OrderReplace (U) message — 35 bytes."""
        assert raw[0] == MSG_ORDER_REPLACE, f"Expected 'U', got {chr(raw[0])}"
        fields = struct.unpack(FMT_ORDER_REPLACE, raw[1:])
        return {
            'type': 'OrderReplace',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'orig_order_ref': fields[3],
            'new_order_ref': fields[4],
            'shares': fields[5],
            'price': fields[6],
        }

    def parse_trade(self, raw):
        """Parse Trade (P) message — 44 bytes."""
        assert raw[0] == MSG_TRADE, f"Expected 'P', got {chr(raw[0])}"
        fields = struct.unpack(FMT_TRADE, raw[1:])
        return {
            'type': 'Trade',
            'stock_locate': fields[0],
            'tracking_number': fields[1],
            'timestamp': _ts_from_bytes(fields[2]),
            'order_ref': fields[3],
            'side': fields[4].decode('ascii'),
            'shares': fields[5],
            'stock': fields[6].decode('ascii').rstrip(),
            'price': fields[7],
            'match_number': fields[8],
        }

    # Dispatch table
    _dispatch = {
        MSG_SYSTEM_EVENT: parse_system_event,
        MSG_ADD_ORDER: parse_add_order,
        MSG_ORDER_EXECUTED: parse_order_executed,
        MSG_ORDER_CANCEL: parse_order_cancel,
        MSG_ORDER_REPLACE: parse_order_replace,
        MSG_TRADE: parse_trade,
    }


# ---------------------------------------------------------------------------
# OrderBook
# ---------------------------------------------------------------------------

class OrderBook:
    """
    Price-level order book built from ITCH messages.

    Internal structures:
      _orders: dict mapping order_ref -> {side, price, shares, stock}
      _bids:   dict mapping price -> total_shares (buy side)
      _asks:   dict mapping price -> total_shares (sell side)

    All prices are stored as raw ITCH integers (4 implied decimal places).
    """

    def __init__(self):
        self._orders = {}       # order_ref -> order dict
        self._bids = defaultdict(int)   # price -> aggregate shares
        self._asks = defaultdict(int)   # price -> aggregate shares

    def add_order(self, msg):
        """Process an AddOrder message. Adds to the correct book side."""
        ref = msg['order_ref']
        side = msg['side']
        price = msg['price']
        shares = msg['shares']

        self._orders[ref] = {
            'side': side,
            'price': price,
            'shares': shares,
            'stock': msg['stock'],
        }

        book_side = self._bids if side == 'B' else self._asks
        book_side[price] += shares

    def execute_order(self, msg):
        """
        Process an OrderExecuted message. Reduces order quantity.
        Removes the order and price level if fully executed.
        """
        ref = msg['order_ref']
        executed = msg['executed_shares']

        order = self._orders.get(ref)
        if order is None:
            return  # Order not tracked (e.g., from before our snapshot)

        book_side = self._bids if order['side'] == 'B' else self._asks
        price = order['price']

        order['shares'] -= executed
        book_side[price] -= executed

        if book_side[price] <= 0:
            del book_side[price]
        if order['shares'] <= 0:
            del self._orders[ref]

    def cancel_order(self, msg):
        """
        Process an OrderCancel message. Reduces order quantity by
        cancelled_shares. Removes if fully cancelled.
        """
        ref = msg['order_ref']
        cancelled = msg['cancelled_shares']

        order = self._orders.get(ref)
        if order is None:
            return

        book_side = self._bids if order['side'] == 'B' else self._asks
        price = order['price']

        order['shares'] -= cancelled
        book_side[price] -= cancelled

        if book_side[price] <= 0:
            del book_side[price]
        if order['shares'] <= 0:
            del self._orders[ref]

    def replace_order(self, msg):
        """
        Process an OrderReplace message. Removes old order entirely,
        inserts a new order at the new price/quantity. The side and
        stock are inherited from the original order.
        """
        orig_ref = msg['orig_order_ref']
        new_ref = msg['new_order_ref']

        old_order = self._orders.get(orig_ref)
        if old_order is None:
            return

        # Remove old order from the book
        book_side = self._bids if old_order['side'] == 'B' else self._asks
        old_price = old_order['price']
        book_side[old_price] -= old_order['shares']
        if book_side[old_price] <= 0:
            del book_side[old_price]
        del self._orders[orig_ref]

        # Insert replacement
        new_price = msg['price']
        new_shares = msg['shares']
        self._orders[new_ref] = {
            'side': old_order['side'],
            'price': new_price,
            'shares': new_shares,
            'stock': old_order['stock'],
        }
        book_side[new_price] += new_shares

    def bbo(self):
        """
        Return the best bid and offer (BBO).

        Returns:
            dict with keys:
              bid_price, bid_size  (None if no bids)
              ask_price, ask_size  (None if no asks)
              spread               (None if either side is empty)
        """
        best_bid_price = max(self._bids.keys()) if self._bids else None
        best_ask_price = min(self._asks.keys()) if self._asks else None

        result = {
            'bid_price': best_bid_price,
            'bid_size': self._bids.get(best_bid_price) if best_bid_price else None,
            'ask_price': best_ask_price,
            'ask_size': self._asks.get(best_ask_price) if best_ask_price else None,
            'spread': None,
        }

        if best_bid_price is not None and best_ask_price is not None:
            result['spread'] = best_ask_price - best_bid_price

        return result

    def depth(self, n=5):
        """
        Return the top N price levels on each side.

        Returns:
            dict with:
              bids: [(price, size), ...] sorted best (highest) first
              asks: [(price, size), ...] sorted best (lowest) first
        """
        bid_levels = sorted(self._bids.items(), key=lambda x: -x[0])[:n]
        ask_levels = sorted(self._asks.items(), key=lambda x: x[0])[:n]
        return {'bids': bid_levels, 'asks': ask_levels}

    def order_count(self):
        """Return the number of live orders in the book."""
        return len(self._orders)

    def __repr__(self):
        bbo = self.bbo()
        bid_str = f"{_format_price(bbo['bid_price'])} x {bbo['bid_size']}" if bbo['bid_price'] else "empty"
        ask_str = f"{_format_price(bbo['ask_price'])} x {bbo['ask_size']}" if bbo['ask_price'] else "empty"
        spread_str = f"{_price_to_float(bbo['spread']):.4f}" if bbo['spread'] is not None else "N/A"
        return f"OrderBook(bid={bid_str} | ask={ask_str} | spread={spread_str})"


# ---------------------------------------------------------------------------
# FeedHandler
# ---------------------------------------------------------------------------

class FeedHandler:
    """
    Complete ITCH 5.0 feed handler.

    Ties together SoupBinTCP deframing, ITCH parsing, and order book
    maintenance. Tracks statistics on messages processed.
    """

    def __init__(self):
        self.parser = ITCHParser()
        self.books = {}             # stock -> OrderBook
        self.msg_count = 0
        self.type_counts = defaultdict(int)
        self.trade_volume = defaultdict(int)  # stock -> total traded shares
        self.tob_changes = 0        # top-of-book change count
        self._last_bbo = {}         # stock -> last BBO snapshot

    def _get_book(self, stock):
        """Get or create the order book for a stock."""
        if stock not in self.books:
            self.books[stock] = OrderBook()
        return self.books[stock]

    def _check_tob_change(self, stock):
        """Detect if top-of-book changed after processing a message."""
        if stock not in self.books:
            return
        current_bbo = self.books[stock].bbo()
        last = self._last_bbo.get(stock)
        if last is None or (
            current_bbo['bid_price'] != last['bid_price']
            or current_bbo['ask_price'] != last['ask_price']
        ):
            self.tob_changes += 1
        self._last_bbo[stock] = current_bbo

    def process_message(self, raw):
        """
        Process a single raw ITCH message (bytes starting with type byte).

        Returns the parsed message dict.
        """
        msg = self.parser.parse(raw)
        msg_type = msg['type']
        self.msg_count += 1
        self.type_counts[msg_type] += 1

        if msg_type == 'AddOrder':
            stock = msg['stock']
            book = self._get_book(stock)
            book.add_order(msg)
            self._check_tob_change(stock)

        elif msg_type == 'OrderExecuted':
            stock = self._stock_for_order(msg['order_ref'])
            if stock:
                book = self.books[stock]
                book.execute_order(msg)
                self._check_tob_change(stock)

        elif msg_type == 'OrderCancel':
            stock = self._stock_for_order(msg['order_ref'])
            if stock:
                book = self.books[stock]
                book.cancel_order(msg)
                self._check_tob_change(stock)

        elif msg_type == 'OrderReplace':
            stock = self._stock_for_order(msg['orig_order_ref'])
            if stock:
                book = self.books[stock]
                book.replace_order(msg)
                self._check_tob_change(stock)

        elif msg_type == 'Trade':
            stock = msg['stock']
            self.trade_volume[stock] += msg['shares']

        return msg

    def _stock_for_order(self, order_ref):
        """Look up which stock an order belongs to."""
        for stock, book in self.books.items():
            if order_ref in book._orders:
                return stock
        return None

    def process_stream(self, data):
        """
        Process a byte stream of SoupBinTCP-framed ITCH messages.

        Reads 2-byte length prefix, then payload of that length, repeatedly
        until the data is exhausted.

        Returns list of all parsed messages.
        """
        messages = []
        offset = 0
        while offset + 2 <= len(data):
            msg_len = struct.unpack('>H', data[offset:offset + 2])[0]
            offset += 2
            if offset + msg_len > len(data):
                break  # Incomplete message at end of stream
            raw = data[offset:offset + msg_len]
            offset += msg_len
            messages.append(self.process_message(raw))
        return messages

    def stats(self):
        """Return a summary dict of feed handler statistics."""
        return {
            'total_messages': self.msg_count,
            'type_counts': dict(self.type_counts),
            'tob_changes': self.tob_changes,
            'stocks_tracked': list(self.books.keys()),
            'trade_volume': dict(self.trade_volume),
        }


# ---------------------------------------------------------------------------
# Message builders (for testing)
# ---------------------------------------------------------------------------

def _build_system_event(stock_locate, tracking, timestamp_ns, event_code):
    """Build a raw SystemEvent (S) message."""
    return struct.pack(
        '>c' + FMT_SYSTEM_EVENT[1:],  # prepend type byte
        b'S',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        event_code.encode('ascii'),
    )


def _build_add_order(stock_locate, tracking, timestamp_ns, order_ref,
                     side, shares, stock, price):
    """Build a raw AddOrder (A) message."""
    return struct.pack(
        '>c' + FMT_ADD_ORDER[1:],
        b'A',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        order_ref,
        side.encode('ascii'),
        shares,
        stock.ljust(8).encode('ascii'),
        price,
    )


def _build_order_executed(stock_locate, tracking, timestamp_ns, order_ref,
                          executed_shares, match_number):
    """Build a raw OrderExecuted (E) message."""
    return struct.pack(
        '>c' + FMT_ORDER_EXECUTED[1:],
        b'E',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        order_ref,
        executed_shares,
        match_number,
    )


def _build_order_cancel(stock_locate, tracking, timestamp_ns, order_ref,
                        cancelled_shares):
    """Build a raw OrderCancel (X) message."""
    return struct.pack(
        '>c' + FMT_ORDER_CANCEL[1:],
        b'X',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        order_ref,
        cancelled_shares,
    )


def _build_order_replace(stock_locate, tracking, timestamp_ns, orig_ref,
                         new_ref, shares, price):
    """Build a raw OrderReplace (U) message."""
    return struct.pack(
        '>c' + FMT_ORDER_REPLACE[1:],
        b'U',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        orig_ref,
        new_ref,
        shares,
        price,
    )


def _build_trade(stock_locate, tracking, timestamp_ns, order_ref, side,
                 shares, stock, price, match_number):
    """Build a raw Trade (P) message."""
    return struct.pack(
        '>c' + FMT_TRADE[1:],
        b'P',
        stock_locate,
        tracking,
        _ts_bytes(timestamp_ns),
        order_ref,
        side.encode('ascii'),
        shares,
        stock.ljust(8).encode('ascii'),
        price,
        match_number,
    )


def _frame_message(raw):
    """Wrap a raw ITCH message in a SoupBinTCP frame (2-byte length prefix)."""
    return struct.pack('>H', len(raw)) + raw


# ---------------------------------------------------------------------------
# Test stream builder
# ---------------------------------------------------------------------------

def build_test_stream():
    """
    Build a realistic binary stream of SoupBinTCP-framed ITCH messages.

    Scenario: AAPL trading session
      1. System event: market open
      2. Add buy  100 @ $150.0000  (ref 1001)
      3. Add buy  200 @ $149.5000  (ref 1002)
      4. Add sell 150 @ $150.5000  (ref 1003)
      5. Add sell 100 @ $151.0000  (ref 1004)
      6. Add buy   50 @ $150.2500  (ref 1005)
      7. Execute 50 shares of order 1003 (partial fill)
      8. Cancel 100 shares of order 1002 (partial cancel)
      9. Replace order 1001: new ref 1006, 120 shares @ $150.1000
     10. Trade cross: 30 shares @ $150.5000
     11. Add sell  80 @ $150.3000  (ref 1007)
     12. Execute all 100 of order 1003 (remaining, full fill)
     13. Cancel all 50 of order 1005
     14. Add buy  300 @ $149.8000  (ref 1008)
     15. Replace order 1004: new ref 1009, 200 shares @ $150.7500
     16. Trade cross: 60 shares @ $150.2500
     17. System event: market close
    """
    base_ts = 34_200_000_000_000  # 09:30:00.000000000 in nanoseconds
    loc = 1  # stock_locate for AAPL
    trk = 0  # tracking number

    messages = []

    # 1. Market open
    messages.append(_build_system_event(loc, trk, base_ts, 'Q'))

    # 2-6. Initial orders
    messages.append(_build_add_order(
        loc, trk, base_ts + 1_000_000, 1001, 'B', 100, 'AAPL', 1_500_000))
    messages.append(_build_add_order(
        loc, trk, base_ts + 2_000_000, 1002, 'B', 200, 'AAPL', 1_495_000))
    messages.append(_build_add_order(
        loc, trk, base_ts + 3_000_000, 1003, 'S', 150, 'AAPL', 1_505_000))
    messages.append(_build_add_order(
        loc, trk, base_ts + 4_000_000, 1004, 'S', 100, 'AAPL', 1_510_000))
    messages.append(_build_add_order(
        loc, trk, base_ts + 5_000_000, 1005, 'B', 50, 'AAPL', 1_502_500))

    # 7. Partial execute on sell order 1003
    messages.append(_build_order_executed(
        loc, trk, base_ts + 10_000_000, 1003, 50, 5001))

    # 8. Partial cancel on buy order 1002
    messages.append(_build_order_cancel(
        loc, trk, base_ts + 15_000_000, 1002, 100))

    # 9. Replace buy order 1001 -> 1006
    messages.append(_build_order_replace(
        loc, trk, base_ts + 20_000_000, 1001, 1006, 120, 1_501_000))

    # 10. Trade cross
    messages.append(_build_trade(
        loc, trk, base_ts + 25_000_000, 0, 'B', 30, 'AAPL', 1_505_000, 5002))

    # 11. New sell order
    messages.append(_build_add_order(
        loc, trk, base_ts + 30_000_000, 1007, 'S', 80, 'AAPL', 1_503_000))

    # 12. Full execute on remaining 100 of order 1003
    messages.append(_build_order_executed(
        loc, trk, base_ts + 35_000_000, 1003, 100, 5003))

    # 13. Full cancel of order 1005
    messages.append(_build_order_cancel(
        loc, trk, base_ts + 40_000_000, 1005, 50))

    # 14. New buy order
    messages.append(_build_add_order(
        loc, trk, base_ts + 45_000_000, 1008, 'B', 300, 'AAPL', 1_498_000))

    # 15. Replace sell order 1004 -> 1009
    messages.append(_build_order_replace(
        loc, trk, base_ts + 50_000_000, 1004, 1009, 200, 1_507_500))

    # 16. Trade cross
    messages.append(_build_trade(
        loc, trk, base_ts + 55_000_000, 0, 'S', 60, 'AAPL', 1_502_500, 5004))

    # 17. Market close
    messages.append(_build_system_event(loc, trk, base_ts + 60_000_000, 'M'))

    # Frame each message with SoupBinTCP length prefix
    stream = b''.join(_frame_message(m) for m in messages)
    return stream, messages


# ---------------------------------------------------------------------------
# Demos
# ---------------------------------------------------------------------------

def demo_itch_parsing():
    """Parse individual ITCH messages and display their decoded fields."""
    print("=" * 72)
    print("DEMO 1: ITCH Message Parsing")
    print("=" * 72)

    parser = ITCHParser()
    ts = 34_200_001_000_000  # 09:30:00.001

    # Build sample messages
    samples = [
        ("SystemEvent", _build_system_event(1, 0, ts, 'Q')),
        ("AddOrder (buy)", _build_add_order(1, 0, ts, 42, 'B', 100, 'AAPL', 1_500_000)),
        ("AddOrder (sell)", _build_add_order(1, 0, ts, 43, 'S', 200, 'MSFT', 3_100_000)),
        ("OrderExecuted", _build_order_executed(1, 0, ts, 42, 50, 9999)),
        ("OrderCancel", _build_order_cancel(1, 0, ts, 43, 75)),
        ("OrderReplace", _build_order_replace(1, 0, ts, 42, 44, 150, 1_505_000)),
        ("Trade", _build_trade(1, 0, ts, 0, 'B', 100, 'AAPL', 1_502_500, 10001)),
    ]

    for label, raw in samples:
        print(f"\n--- {label} ({len(raw)} bytes) ---")
        print(f"  Raw hex: {raw.hex()}")
        msg = parser.parse(raw)
        for key, val in msg.items():
            if key == 'timestamp':
                hours = val // 3_600_000_000_000
                mins = (val % 3_600_000_000_000) // 60_000_000_000
                secs = (val % 60_000_000_000) / 1_000_000_000
                print(f"  {key:20s}: {val} ({hours:02d}:{mins:02d}:{secs:012.9f})")
            elif key == 'price':
                print(f"  {key:20s}: {val} ({_format_price(val)})")
            else:
                print(f"  {key:20s}: {val}")

    # Verify message sizes
    print("\n--- Message Size Verification ---")
    for label, raw in samples:
        msg_type = raw[0]
        expected = MSG_SIZES.get(msg_type, '?')
        actual = len(raw)
        status = "OK" if actual == expected else "MISMATCH"
        print(f"  {label:20s}: {actual:3d} bytes (expected {expected}) [{status}]")


def demo_order_book_construction():
    """Process a message stream and show book evolution at each step."""
    print("\n" + "=" * 72)
    print("DEMO 2: Order Book Construction")
    print("=" * 72)

    parser = ITCHParser()
    book = OrderBook()
    _, raw_messages = build_test_stream()

    step = 0
    for raw in raw_messages:
        msg = parser.parse(raw)
        msg_type = msg['type']
        step += 1

        # Process order-related messages
        if msg_type == 'AddOrder':
            book.add_order(msg)
            action = (f"ADD {msg['side']} {msg['shares']} @ "
                      f"{_format_price(msg['price'])} (ref {msg['order_ref']})")
        elif msg_type == 'OrderExecuted':
            book.execute_order(msg)
            action = (f"EXEC {msg['executed_shares']} shares of "
                      f"ref {msg['order_ref']}")
        elif msg_type == 'OrderCancel':
            book.cancel_order(msg)
            action = (f"CANCEL {msg['cancelled_shares']} shares of "
                      f"ref {msg['order_ref']}")
        elif msg_type == 'OrderReplace':
            book.replace_order(msg)
            action = (f"REPLACE ref {msg['orig_order_ref']} -> "
                      f"ref {msg['new_order_ref']} "
                      f"{msg['shares']} @ {_format_price(msg['price'])}")
        elif msg_type == 'Trade':
            action = (f"TRADE {msg['shares']} @ {_format_price(msg['price'])}")
        elif msg_type == 'SystemEvent':
            action = f"SYSTEM {msg['event_code']}"
        else:
            action = msg_type

        bbo = book.bbo()
        bid_str = (f"{_format_price(bbo['bid_price'])} x {bbo['bid_size']}"
                   if bbo['bid_price'] else "---")
        ask_str = (f"{_format_price(bbo['ask_price'])} x {bbo['ask_size']}"
                   if bbo['ask_price'] else "---")

        print(f"\n  Step {step:2d}: {action}")
        print(f"          BBO: {bid_str} | {ask_str}")
        if bbo['spread'] is not None:
            print(f"          Spread: {_price_to_float(bbo['spread']):.4f}")
        print(f"          Live orders: {book.order_count()}")

    # Final depth snapshot
    print("\n  --- Final Book Depth (top 5) ---")
    d = book.depth(5)
    print(f"  {'BIDS':>30s}  |  {'ASKS':<30s}")
    print(f"  {'Price':>15s} {'Size':>13s}  |  {'Price':<15s} {'Size':<13s}")
    print(f"  {'-'*30}  |  {'-'*30}")
    max_levels = max(len(d['bids']), len(d['asks']))
    for i in range(max_levels):
        if i < len(d['bids']):
            bp, bs = d['bids'][i]
            bid_col = f"{_format_price(bp):>15s} {bs:>13d}"
        else:
            bid_col = " " * 30
        if i < len(d['asks']):
            ap, az = d['asks'][i]
            ask_col = f"{_format_price(ap):<15s} {az:<13d}"
        else:
            ask_col = " " * 30
        print(f"  {bid_col}  |  {ask_col}")


def demo_feed_handler_stats():
    """Process the full test stream through FeedHandler and report stats."""
    print("\n" + "=" * 72)
    print("DEMO 3: Feed Handler Statistics")
    print("=" * 72)

    handler = FeedHandler()
    stream, _ = build_test_stream()

    print(f"\n  Stream size: {len(stream)} bytes")

    t0 = time.perf_counter_ns()
    parsed = handler.process_stream(stream)
    elapsed_ns = time.perf_counter_ns() - t0

    stats = handler.stats()

    print(f"  Processing time: {elapsed_ns / 1_000:.1f} us")
    print(f"  Messages parsed: {stats['total_messages']}")
    print(f"  Top-of-book changes: {stats['tob_changes']}")

    print("\n  Message type breakdown:")
    for msg_type, count in sorted(stats['type_counts'].items()):
        print(f"    {msg_type:20s}: {count}")

    print(f"\n  Stocks tracked: {stats['stocks_tracked']}")
    print(f"  Trade volume by stock:")
    for stock, vol in sorted(stats['trade_volume'].items()):
        print(f"    {stock:8s}: {vol:,} shares")

    # Show final books
    print("\n  Final order books:")
    for stock, book in sorted(handler.books.items()):
        print(f"\n    {stock}:")
        bbo = book.bbo()
        if bbo['bid_price']:
            print(f"      Best bid: {_format_price(bbo['bid_price'])} x {bbo['bid_size']}")
        else:
            print(f"      Best bid: empty")
        if bbo['ask_price']:
            print(f"      Best ask: {_format_price(bbo['ask_price'])} x {bbo['ask_size']}")
        else:
            print(f"      Best ask: empty")
        if bbo['spread'] is not None:
            print(f"      Spread:   {_price_to_float(bbo['spread']):.4f}")
        print(f"      Live orders: {book.order_count()}")

    # Round-trip verification: re-parse each message individually
    print("\n  --- Round-trip Verification ---")
    parser = ITCHParser()
    offset = 0
    errors = 0
    while offset + 2 <= len(stream):
        msg_len = struct.unpack('>H', stream[offset:offset + 2])[0]
        offset += 2
        raw = stream[offset:offset + msg_len]
        offset += msg_len
        msg_type_byte = raw[0]
        expected_size = MSG_SIZES.get(msg_type_byte)
        if expected_size is not None and len(raw) != expected_size:
            print(f"    SIZE ERROR: type={chr(msg_type_byte)} "
                  f"expected={expected_size} got={len(raw)}")
            errors += 1
        try:
            parser.parse(raw)
        except Exception as e:
            print(f"    PARSE ERROR: {e}")
            errors += 1

    if errors == 0:
        print("    All messages round-trip correctly. No errors.")
    else:
        print(f"    {errors} error(s) found!")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    demo_itch_parsing()
    demo_order_book_construction()
    demo_feed_handler_stats()
