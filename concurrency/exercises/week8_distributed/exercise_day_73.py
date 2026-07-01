"""
Exercise -- Day 73: Order Matching Engine
==========================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_65.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a standard exchange order book, what determines which order gets
    filled first when multiple orders exist at the same price?
    A) The order with the largest quantity
    B) The order that arrived first (price-time priority)
    C) Orders are matched randomly
    D) The order from the highest-priority trader

Q2: Why is a max-heap the natural data structure for the bid side of
    an order book?
    A) Max-heaps use less memory than sorted lists
    B) The best bid is the highest price, so the max element should
       be at the top for O(1) access
    C) Heaps automatically handle order cancellations
    D) Max-heaps support concurrent access without locks

Q3: Why do high-performance matching engines shard by symbol (one
    thread/core per symbol)?
    A) To reduce memory usage per thread
    B) Orders for different symbols never interact, so per-symbol
       threads eliminate cross-symbol locking entirely
    C) Sharding by symbol improves network throughput
    D) Regulatory requirements mandate per-symbol isolation

Q4: What type of queue is ideal for feeding orders from multiple
    gateway threads into a single matching thread?
    A) A priority queue sorted by price
    B) A SPSC (single-producer single-consumer) ring buffer
    C) An MPSC (multi-producer single-consumer) queue, since many
       gateways send to one matcher
    D) A shared deque with no synchronization

Q5: Why must matching within a single symbol be sequential (not parallel)?
    A) Python's GIL prevents parallel matching
    B) Price-time priority requires processing orders strictly in
       arrival order to guarantee fairness and determinism
    C) Parallel matching would use too much memory
    D) The SEC requires single-threaded execution

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Price-time priority: best price first, then earliest arrival.
Q2 = B  Highest bid = best bid; max-heap gives O(1) access to the top.
Q3 = B  Cross-symbol independence means zero contention with per-symbol threads.
Q4 = C  MPSC: many gateways (producers) feed one matcher (consumer) per symbol.
Q5 = B  Strict arrival-order processing ensures fair, deterministic matching.
"""

import threading
import time
import heapq
import queue
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement a single-symbol order book with price-time priority
# =============================================================================
def exercise_1_single_symbol_order_book():
    """
    TODO:
    Implement an OrderBook class for a single symbol that supports:
    - add_order(side, price, quantity, order_id) -> list of fills
    - Each fill is a dict: {"bid_id", "ask_id", "price", "quantity"}
    - Bids are matched against asks: incoming buy checks the ask side,
      incoming sell checks the bid side.
    - Use price-time priority: best price first, ties broken by arrival
      order (earlier order_id wins).
    - Use heapq: negate prices for the bid side (max-heap via min-heap).

    Test with a sequence of orders and verify correct fills.

    Return: list of all fills produced.
    """
    pass


# =============================================================================
# EXERCISE 2: Add cancel order functionality
# =============================================================================
def exercise_2_cancel_order():
    """
    TODO:
    Extend your order book with cancel_order(order_id) -> bool.
    - Returns True if the order was found and cancelled, False otherwise.
    - Cancelled orders should not participate in future matching.
    - Use lazy deletion: mark orders as cancelled and skip them during
      matching rather than removing from the heap (heap removal is O(n)).

    Test: place 5 orders, cancel 2 of them, then place a crossing order
    and verify only non-cancelled orders are matched.

    Return: dict {"placed": int, "cancelled": list[int],
                  "fills": list[dict], "remaining_orders": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Build a multi-threaded engine with per-symbol threads
# =============================================================================
def exercise_3_multithreaded_engine():
    """
    TODO:
    Build a MatchingEngine class that:
    - Manages multiple symbols, each with its own OrderBook.
    - Runs a dedicated matching thread per symbol.
    - Each thread reads from a queue.Queue (MPSC pattern).
    - submit_order(symbol, side, price, quantity) routes the order to
      the correct symbol's queue.
    - Collect all fills from all symbols.
    - Use a shutdown sentinel to stop each thread.

    Submit at least 10 orders across 3 symbols, then shut down and
    report all fills.

    Return: dict {"symbols": list[str], "total_orders": int,
                  "total_fills": int, "fills_by_symbol": dict}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class Side(Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass(order=True)
class Order:
    sort_key: tuple = field(repr=False)
    order_id: int = field(compare=False)
    side: Side = field(compare=False)
    price: float = field(compare=False)
    quantity: int = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


class OrderBook:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self.bids: list = []  # max-heap via negated prices
        self.asks: list = []  # min-heap
        self.orders: dict[int, Order] = {}
        self._seq = 0

    def _next_seq(self):
        self._seq += 1
        return self._seq

    def add_order(self, side: Side, price: float, quantity: int,
                  order_id: int) -> list[dict]:
        fills = []
        remaining = quantity

        if side == Side.BUY:
            # Match against ask side
            while remaining > 0 and self.asks:
                best_ask = self.asks[0]
                if best_ask.cancelled:
                    heapq.heappop(self.asks)
                    continue
                if best_ask.price > price:
                    break
                fill_qty = min(remaining, best_ask.quantity)
                fills.append({
                    "bid_id": order_id,
                    "ask_id": best_ask.order_id,
                    "price": best_ask.price,
                    "quantity": fill_qty,
                })
                remaining -= fill_qty
                best_ask.quantity -= fill_qty
                if best_ask.quantity == 0:
                    heapq.heappop(self.asks)
            if remaining > 0:
                seq = self._next_seq()
                order = Order(
                    sort_key=(-price, seq),
                    order_id=order_id, side=side,
                    price=price, quantity=remaining,
                )
                self.orders[order_id] = order
                heapq.heappush(self.bids, order)
        else:
            # Match against bid side
            while remaining > 0 and self.bids:
                best_bid = self.bids[0]
                if best_bid.cancelled:
                    heapq.heappop(self.bids)
                    continue
                # best_bid.sort_key[0] is -price
                if -best_bid.sort_key[0] < price:
                    break
                fill_qty = min(remaining, best_bid.quantity)
                fills.append({
                    "bid_id": best_bid.order_id,
                    "ask_id": order_id,
                    "price": -best_bid.sort_key[0],
                    "quantity": fill_qty,
                })
                remaining -= fill_qty
                best_bid.quantity -= fill_qty
                if best_bid.quantity == 0:
                    heapq.heappop(self.bids)
            if remaining > 0:
                seq = self._next_seq()
                order = Order(
                    sort_key=(price, seq),
                    order_id=order_id, side=side,
                    price=price, quantity=remaining,
                )
                self.orders[order_id] = order
                heapq.heappush(self.asks, order)

        return fills

    def cancel_order(self, order_id: int) -> bool:
        if order_id in self.orders:
            order = self.orders[order_id]
            if not order.cancelled:
                order.cancelled = True
                return True
        return False

    def active_order_count(self) -> int:
        count = 0
        for o in self.orders.values():
            if not o.cancelled and o.quantity > 0:
                count += 1
        return count


def solution_1_single_symbol_order_book():
    book = OrderBook("AAPL")
    all_fills = []

    # Place some sell orders (asks)
    all_fills.extend(book.add_order(Side.SELL, 100.0, 10, order_id=1))
    all_fills.extend(book.add_order(Side.SELL, 99.5, 5, order_id=2))
    all_fills.extend(book.add_order(Side.SELL, 101.0, 20, order_id=3))

    # Place a buy order that crosses with the best ask
    all_fills.extend(book.add_order(Side.BUY, 100.0, 12, order_id=4))
    # Should match: 5@99.5 (order 2), 7@100.0 (order 1, partial)

    # Place another buy that doesn't cross
    all_fills.extend(book.add_order(Side.BUY, 98.0, 10, order_id=5))

    # Place a sell that crosses with the resting buy
    all_fills.extend(book.add_order(Side.SELL, 97.0, 5, order_id=6))
    # Should match: 5@98.0 (order 5)

    print(f"[Solution 1] Order book for {book.symbol}:")
    print(f"  Total fills: {len(all_fills)}")
    for f in all_fills:
        print(f"    Fill: bid={f['bid_id']} ask={f['ask_id']} "
              f"price={f['price']} qty={f['quantity']}")
    print(f"  --> Price-time priority: best price matched first, then FIFO.")
    return all_fills


def solution_2_cancel_order():
    book = OrderBook("GOOG")

    # Place 5 sell orders
    for i in range(1, 6):
        book.add_order(Side.SELL, 100.0 + i, 10, order_id=i)

    placed = 5
    print(f"[Solution 2] Placed {placed} sell orders (ids 1-5)")

    # Cancel orders 2 and 4
    cancelled = [2, 4]
    for oid in cancelled:
        result = book.cancel_order(oid)
        print(f"  Cancel order {oid}: {result}")

    # Place a buy that would cross with orders 1-5
    fills = book.add_order(Side.BUY, 106.0, 30, order_id=100)

    remaining = book.active_order_count()
    # Should only match orders 1, 3, 5 (not cancelled 2, 4)

    result = {
        "placed": placed,
        "cancelled": cancelled,
        "fills": fills,
        "remaining_orders": remaining,
    }

    print(f"  Fills after crossing buy (should skip cancelled orders):")
    for f in fills:
        print(f"    Fill: bid={f['bid_id']} ask={f['ask_id']} "
              f"price={f['price']} qty={f['quantity']}")
    matched_asks = [f["ask_id"] for f in fills]
    print(f"  Matched ask order ids: {matched_asks}")
    print(f"  Cancelled ids {cancelled} should NOT appear in fills.")
    assert 2 not in matched_asks, "Cancelled order 2 was matched!"
    assert 4 not in matched_asks, "Cancelled order 4 was matched!"
    print(f"  Remaining active orders: {remaining}")
    print(f"  --> Lazy deletion correctly skips cancelled orders during matching.")
    return result


def solution_3_multithreaded_engine():
    SENTINEL = None

    class MatchingEngine:
        def __init__(self, symbols: list[str]):
            self.symbols = symbols
            self.books = {s: OrderBook(s) for s in symbols}
            self.queues = {s: queue.Queue() for s in symbols}
            self.fills = {s: [] for s in symbols}
            self.threads = {}
            self._order_id = 0
            self._lock = threading.Lock()

        def _next_order_id(self):
            with self._lock:
                self._order_id += 1
                return self._order_id

        def start(self):
            for symbol in self.symbols:
                t = threading.Thread(
                    target=self._matcher_loop,
                    args=(symbol,),
                    name=f"matcher-{symbol}",
                    daemon=True,
                )
                self.threads[symbol] = t
                t.start()

        def _matcher_loop(self, symbol: str):
            book = self.books[symbol]
            q = self.queues[symbol]
            while True:
                msg = q.get()
                if msg is SENTINEL:
                    break
                side, price, qty, oid = msg
                new_fills = book.add_order(side, price, qty, oid)
                self.fills[symbol].extend(new_fills)

        def submit_order(self, symbol: str, side: Side, price: float,
                         quantity: int) -> int:
            oid = self._next_order_id()
            self.queues[symbol].put((side, price, quantity, oid))
            return oid

        def shutdown(self):
            for symbol in self.symbols:
                self.queues[symbol].put(SENTINEL)
            for t in self.threads.values():
                t.join(timeout=5)

    symbols = ["AAPL", "GOOG", "MSFT"]
    engine = MatchingEngine(symbols)
    engine.start()

    orders = [
        ("AAPL", Side.SELL, 150.0, 10),
        ("AAPL", Side.SELL, 149.5, 5),
        ("GOOG", Side.SELL, 2800.0, 3),
        ("MSFT", Side.BUY, 300.0, 20),
        ("AAPL", Side.BUY, 150.0, 12),   # crosses AAPL asks
        ("GOOG", Side.BUY, 2800.0, 3),   # crosses GOOG ask
        ("MSFT", Side.SELL, 299.0, 10),   # crosses MSFT bid
        ("MSFT", Side.SELL, 300.0, 15),   # crosses MSFT bid
        ("GOOG", Side.SELL, 2750.0, 5),
        ("AAPL", Side.BUY, 148.0, 10),   # rests on book
    ]

    total_orders = len(orders)
    for symbol, side, price, qty in orders:
        engine.submit_order(symbol, side, price, qty)

    # Small delay to let queues drain
    time.sleep(0.1)
    engine.shutdown()

    fills_by_symbol = {s: len(f) for s, f in engine.fills.items()}
    total_fills = sum(fills_by_symbol.values())

    result = {
        "symbols": symbols,
        "total_orders": total_orders,
        "total_fills": total_fills,
        "fills_by_symbol": fills_by_symbol,
    }

    print(f"[Solution 3] Multi-threaded matching engine:")
    print(f"  Symbols: {symbols}")
    print(f"  Total orders submitted: {total_orders}")
    print(f"  Total fills: {total_fills}")
    for sym in symbols:
        print(f"  {sym}: {fills_by_symbol[sym]} fills")
        for f in engine.fills[sym]:
            print(f"    bid={f['bid_id']} ask={f['ask_id']} "
                  f"price={f['price']} qty={f['quantity']}")
    print(f"  --> Each symbol ran on its own thread with zero cross-symbol locking.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 65 Exercises -- Order Matching Engine")
    print("=" * 60)

    print("\n--- Solution 1: Single-Symbol Order Book ---")
    solution_1_single_symbol_order_book()

    print("\n--- Solution 2: Cancel Order ---")
    solution_2_cancel_order()

    print("\n--- Solution 3: Multi-Threaded Engine ---")
    solution_3_multithreaded_engine()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
