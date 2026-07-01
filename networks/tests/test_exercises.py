"""Pytest test harness for critical networks exercises."""
import sys
import os
import struct

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from exercises.phase4_tcp.exercise_day_29 import solution_1_simulate_nagle
from exercises.phase6_application_protocols.exercise_day_45 import solution_1 as itch_solution_1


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
