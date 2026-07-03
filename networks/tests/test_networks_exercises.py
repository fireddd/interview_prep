"""Pytest test harness for critical networks exercises."""
import sys
import os
import struct

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase4_tcp.exercises.exercise_day_29 import solution_1_simulate_nagle
from phase6_application_protocols.exercises.exercise_day_45 import solution_1 as itch_solution_1


# =========================================================================
# Day 29: Nagle's Algorithm Simulation
# =========================================================================

def test_nagle_small_writes_no_coalescing():
    """Each 50B write sends immediately because ACK arrives after each send,
    so there is no unacked data when the next write occurs."""
    result = solution_1_simulate_nagle([50] * 10, mss=1460)
    assert result["num_writes"] == 10
    assert result["num_sends"] == 10
    assert sum(result["sends"]) == 500


def test_nagle_coalescing_ratio_no_coalescing():
    """When no coalescing occurs, ratio = num_writes / num_sends = 1.0."""
    result = solution_1_simulate_nagle([50] * 10, mss=1460)
    assert result["coalescing_ratio"] == 1.0


def test_nagle_large_writes_total_preserved():
    """Total bytes sent equals total bytes written regardless of segmentation."""
    result = solution_1_simulate_nagle([500, 500, 500, 500], mss=1460)
    assert sum(result["sends"]) == 2000
    assert result["num_writes"] == 4


def test_nagle_single_write():
    """A single write always sends immediately (no prior unacked data)."""
    result = solution_1_simulate_nagle([100], mss=1460)
    assert result["sends"] == [100]
    assert result["num_sends"] == 1
    assert result["coalescing_ratio"] == 1.0


def test_nagle_exact_mss_write():
    """A write exactly equal to MSS produces one full segment."""
    result = solution_1_simulate_nagle([1460], mss=1460)
    assert result["sends"] == [1460]
    assert result["num_sends"] == 1


def test_nagle_empty_input():
    """No writes produces no sends and zero counts."""
    result = solution_1_simulate_nagle([], mss=1460)
    assert result["sends"] == []
    assert result["num_sends"] == 0
    assert result["num_writes"] == 0


# =========================================================================
# Day 45: ITCH Message Parsing
# =========================================================================

# Shared timestamp for all ITCH test messages
_TS = 34200000000000  # 09:30:00.000000 in nanoseconds
_TS_HIGH = (_TS >> 32) & 0xFFFF
_TS_LOW = _TS & 0xFFFFFFFF


def _build_system_event(event_code='O'):
    """Build a raw SystemEvent ITCH message (type 'S', 8 bytes)."""
    return struct.pack('!cHIc', b'S', _TS_HIGH, _TS_LOW,
                       event_code.encode('ascii'))


def _build_add_order(order_ref=1000001, side='B', shares=100,
                     stock='AAPL', price_dollars=150.25):
    """Build a raw AddOrder ITCH message (type 'A', 36 bytes).
    Layout: type(1) + stock_locate(2) + tracking_number(2) + timestamp(6)
            + order_ref(8) + side(1) + shares(4) + stock(8) + price(4)."""
    price_raw = int(price_dollars * 10000)
    stock_padded = stock.encode('ascii').ljust(8)
    return struct.pack('!cHHHIQcI8sI',
                       b'A',
                       0,          # stock_locate
                       0,          # tracking_number
                       _TS_HIGH, _TS_LOW,
                       order_ref,
                       side.encode('ascii'),
                       shares, stock_padded, price_raw)


def _build_trade(order_ref=2000002, side='S', shares=50, stock='MSFT',
                 price_dollars=310.0, match_number=999):
    """Build a raw Trade ITCH message (type 'P', 40 bytes).
    Layout: type(1) + timestamp(6) + order_ref(8) + side(1) + shares(4)
            + stock(8) + price(4) + match_number(8)."""
    price_raw = int(price_dollars * 10000)
    stock_padded = stock.encode('ascii').ljust(8)
    return struct.pack('!cHIQcI8sIQ',
                       b'P', _TS_HIGH, _TS_LOW,
                       order_ref, side.encode('ascii'),
                       shares, stock_padded, price_raw, match_number)


def test_itch_parse_system_event():
    """SystemEvent: verify message_type, timestamp, and event_code fields."""
    parse_fn = itch_solution_1()
    raw = _build_system_event('O')
    parsed = parse_fn(raw)
    assert parsed['message_type'] == 'S'
    assert parsed['event_code'] == 'O'
    assert parsed['timestamp'] == _TS


def test_itch_parse_add_order():
    """AddOrder: verify stock, side, shares, price, and order_ref fields."""
    parse_fn = itch_solution_1()
    raw = _build_add_order(order_ref=1000001, side='B', shares=100,
                           stock='AAPL', price_dollars=150.25)
    parsed = parse_fn(raw)
    assert parsed['message_type'] == 'A'
    assert parsed['side'] == 'B'
    assert parsed['shares'] == 100
    assert parsed['stock'] == 'AAPL'
    assert parsed['price'] == 150.25
    assert parsed['order_ref'] == 1000001


def test_itch_parse_trade():
    """Trade: verify all fields including match_number."""
    parse_fn = itch_solution_1()
    raw = _build_trade(order_ref=2000002, side='S', shares=50,
                       stock='MSFT', price_dollars=310.0, match_number=999)
    parsed = parse_fn(raw)
    assert parsed['message_type'] == 'P'
    assert parsed['side'] == 'S'
    assert parsed['shares'] == 50
    assert parsed['stock'] == 'MSFT'
    assert parsed['price'] == 310.0
    assert parsed['match_number'] == 999


# =========================================================================
# ITCH Feed Handler Capstone: Delete/MPID/ExecWithPrice + O(1) order routing
# =========================================================================

from phase6_application_protocols.capstone import capstone_itch_feed_handler as itch


def test_itch_new_message_sizes_match_spec():
    """D=19, F=40, C=36 must match the ITCH 5.0 spec exactly."""
    assert itch.MSG_SIZES[ord('D')] == 19
    assert itch.MSG_SIZES[ord('F')] == 40
    assert itch.MSG_SIZES[ord('C')] == 36


def test_itch_parse_delete():
    """OrderDelete (D) parses to the right type and carries only an order_ref."""
    parser = itch.ITCHParser()
    raw = itch._build_order_delete(1, 0, _TS, 5001)
    assert len(raw) == 19
    msg = parser.parse(raw)
    assert msg['type'] == 'OrderDelete'
    assert msg['order_ref'] == 5001
    assert 'stock' not in msg  # ref-only message


def test_itch_parse_add_mpid():
    """AddOrderMPID (F) parses like AddOrder plus a 4-char attribution."""
    parser = itch.ITCHParser()
    raw = itch._build_add_order_mpid(1, 0, _TS, 42, 'B', 100, 'AAPL', 1_499_000, 'GSCO')
    assert len(raw) == 40
    msg = parser.parse(raw)
    assert msg['type'] == 'AddOrderMPID'
    assert msg['attribution'] == 'GSCO'
    assert msg['stock'] == 'AAPL'
    assert msg['shares'] == 100


def test_itch_parse_executed_with_price():
    """OrderExecutedWithPrice (C) exposes printable flag and execution price."""
    parser = itch.ITCHParser()
    raw = itch._build_order_executed_with_price(1, 0, _TS, 42, 25, 9998, 'Y', 1_500_000)
    assert len(raw) == 36
    msg = parser.parse(raw)
    assert msg['type'] == 'OrderExecutedWithPrice'
    assert msg['executed_shares'] == 25
    assert msg['printable'] == 'Y'
    assert msg['price'] == 1_500_000


def test_feed_handler_delete_removes_full_order():
    """A Delete removes the entire resting order from the book."""
    fh = itch.FeedHandler()
    fh.process_message(itch._build_add_order(1, 0, _TS, 7001, 'B', 300, 'AAPL', 1_500_000))
    assert fh.books['AAPL'].order_count() == 1
    fh.process_message(itch._build_order_delete(1, 0, _TS, 7001))
    assert fh.books['AAPL'].order_count() == 0
    assert fh.books['AAPL'].bbo()['bid_price'] is None
    assert 7001 not in fh.order_index  # index cleaned up


def test_feed_handler_routes_refonly_msgs_across_stocks():
    """The crux: Execute/Cancel/Delete carry NO symbol. The O(1) order_index
    must route each ref-only message to the correct book, not the wrong one."""
    fh = itch.FeedHandler()
    # Two different stocks, two different refs.
    fh.process_message(itch._build_add_order(1, 0, _TS, 100, 'B', 100, 'AAPL', 1_500_000))
    fh.process_message(itch._build_add_order(2, 0, _TS, 200, 'S', 100, 'MSFT', 3_100_000))
    assert fh.order_index == {100: 'AAPL', 200: 'MSFT'}

    # Delete ref 200 (a bare order_ref, no 'MSFT' in the message).
    fh.process_message(itch._build_order_delete(2, 0, _TS, 200))
    assert fh.books['MSFT'].order_count() == 0   # correct book touched
    assert fh.books['AAPL'].order_count() == 1   # other book untouched
    assert 200 not in fh.order_index

    # Execute ref 100 partially — must reduce the AAPL order.
    fh.process_message(itch._build_order_executed(1, 0, _TS, 100, 40, 999))
    assert fh.books['AAPL'].bbo()['bid_size'] == 60


def test_feed_handler_replace_rekeys_index():
    """Replace retires the old ref and re-keys the index to the new ref."""
    fh = itch.FeedHandler()
    fh.process_message(itch._build_add_order(1, 0, _TS, 300, 'B', 100, 'AAPL', 1_500_000))
    fh.process_message(itch._build_order_replace(1, 0, _TS, 300, 301, 120, 1_501_000))
    assert 300 not in fh.order_index
    assert fh.order_index[301] == 'AAPL'
    # Now a ref-only execute on the NEW ref must still route correctly.
    fh.process_message(itch._build_order_executed(1, 0, _TS, 301, 20, 1000))
    assert fh.books['AAPL'].bbo()['bid_size'] == 100
