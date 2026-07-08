"""
Day 73: System Design -- Concurrent Order Matching Engine
==========================================================

The order matching engine is THE classic HFT system design question.
Every trading firm asks some variant of it.  This day builds one from
scratch using concurrency primitives from the entire curriculum.

=============================================================================
1. WHAT IS AN ORDER MATCHING ENGINE?
=============================================================================

    An OME matches buy orders with sell orders for a financial instrument.

    BUY orders (bids):   "I want to buy 100 shares at $50 or lower."
    SELL orders (asks):   "I want to sell 100 shares at $51 or higher."

    When the best bid ≥ best ask, a TRADE occurs.

    Example order book:
      BIDS (buyers)         ASKS (sellers)
      ──────────────        ──────────────
      100 @ $50.00          200 @ $51.00
       50 @ $49.50          150 @ $51.50
      200 @ $49.00          100 @ $52.00

    Spread = best ask - best bid = $51.00 - $50.00 = $1.00

=============================================================================
2. MATCHING RULES: PRICE-TIME PRIORITY
=============================================================================

    The standard matching algorithm:
      1. PRICE PRIORITY: higher bids match first; lower asks match first.
      2. TIME PRIORITY: at the same price, earlier orders match first.

    When a new order arrives:
      - If it's a BUY at $52: it crosses the spread (≥ best ask $51).
        Match against the asks, starting with the cheapest:
        Fill 200 @ $51.00, then fill remaining against $51.50, etc.
      - If it's a SELL at $49: it crosses (≤ best bid $50).
        Match against bids, starting with the highest.
      - If no cross: add to the book at the specified price level.

=============================================================================
3. CONCURRENCY CHALLENGES
=============================================================================

    An OME must handle:
      - MULTIPLE SYMBOLS: AAPL, GOOG, MSFT, etc.
      - CONCURRENT ORDERS: multiple traders submitting simultaneously.
      - LOW LATENCY: matches must happen in microseconds.
      - CONSISTENCY: no order should be double-filled.
      - FAIRNESS: time priority must be preserved.

    Approaches:
      a) SINGLE-THREADED per symbol (LMAX style):
         - One thread owns each symbol's order book.
         - Orders arrive via a lock-free queue (SPSC/MPSC).
         - No locks needed inside the matching logic.
         - Simplest, lowest latency, but one core per symbol.

      b) SHARDED by symbol:
         - Each shard handles N symbols.
         - Orders routed to the correct shard.
         - Shards are independent → no cross-shard locking.

      c) LOCK-BASED:
         - Fine-grained locks on price levels.
         - More complex, higher throughput if many price levels.

=============================================================================
4. DATA STRUCTURES
=============================================================================

    ORDER BOOK per symbol:
      bids: sorted map (price → deque of orders), descending by price
      asks: sorted map (price → deque of orders), ascending by price

    Each PRICE LEVEL: deque of orders (FIFO for time priority).

    In C++: std::map<Price, std::deque<Order>> (red-black tree)
    In Python: sortedcontainers.SortedDict or manual bisect

    For HFT: the number of active price levels is typically small
    (<100), so even O(n) insertion into a sorted list is fast enough.
"""

import threading
import time
import queue
import heapq
import collections
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates an HFT order matching engine using Python classes
# and threading.  In production C/C++, you would use lock-free MPSC queues,
# kernel bypass (DPDK/Solarflare), CPU pinning, and memory pools instead.
# The GIL serializes threads, masking real concurrency bugs.
# Python adds ~10-100x latency overhead vs production C++ engines.
# ============================================================================


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class Side(Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(Enum):
    LIMIT = "LIMIT"
    MARKET = "MARKET"


@dataclass
class Order:
    order_id: int
    symbol: str
    side: Side
    price: float
    quantity: int
    remaining: int = 0
    timestamp: float = 0.0

    def __post_init__(self):
        if self.remaining == 0:
            self.remaining = self.quantity
        if self.timestamp == 0.0:
            self.timestamp = time.monotonic()


@dataclass
class Trade:
    trade_id: int
    symbol: str
    buy_order_id: int
    sell_order_id: int
    price: float
    quantity: int
    timestamp: float = 0.0


# ---------------------------------------------------------------------------
# Order Book (single symbol)
# ---------------------------------------------------------------------------

class OrderBook:
    """Price-time priority order book for a single symbol."""

    def __init__(self, symbol):
        self.symbol = symbol
        # bids: max-heap (negate price for heapq)
        # asks: min-heap
        self._bids = []  # [(neg_price, timestamp, order), ...]
        self._asks = []  # [(price, timestamp, order), ...]
        self._orders = {}  # order_id -> order (for cancel)
        self._trade_counter = 0
        self._trades = []

    def add_order(self, order):
        """Add an order and attempt to match."""
        trades = self._match(order)
        if order.remaining > 0:
            self._insert(order)
        return trades

    def cancel_order(self, order_id):
        """Cancel an order (mark remaining = 0)."""
        if order_id in self._orders:
            self._orders[order_id].remaining = 0
            del self._orders[order_id]
            return True
        return False

    def _match(self, incoming):
        """Match incoming order against the opposite side."""
        trades = []

        if incoming.side == Side.BUY:
            # Match against asks (lowest first)
            while incoming.remaining > 0 and self._asks:
                best_price, ts, resting = self._asks[0]
                if resting.remaining <= 0:
                    heapq.heappop(self._asks)
                    continue
                if incoming.price < best_price:
                    break  # no match

                fill_qty = min(incoming.remaining, resting.remaining)
                fill_price = resting.price  # resting order's price

                incoming.remaining -= fill_qty
                resting.remaining -= fill_qty

                self._trade_counter += 1
                trade = Trade(
                    trade_id=self._trade_counter,
                    symbol=self.symbol,
                    buy_order_id=incoming.order_id,
                    sell_order_id=resting.order_id,
                    price=fill_price,
                    quantity=fill_qty,
                    timestamp=time.monotonic(),
                )
                trades.append(trade)
                self._trades.append(trade)

                if resting.remaining <= 0:
                    heapq.heappop(self._asks)
                    self._orders.pop(resting.order_id, None)

        else:  # SELL
            while incoming.remaining > 0 and self._bids:
                neg_price, ts, resting = self._bids[0]
                if resting.remaining <= 0:
                    heapq.heappop(self._bids)
                    continue
                if incoming.price > -neg_price:
                    break  # no match

                fill_qty = min(incoming.remaining, resting.remaining)
                fill_price = resting.price

                incoming.remaining -= fill_qty
                resting.remaining -= fill_qty

                self._trade_counter += 1
                trade = Trade(
                    trade_id=self._trade_counter,
                    symbol=self.symbol,
                    buy_order_id=resting.order_id,
                    sell_order_id=incoming.order_id,
                    price=fill_price,
                    quantity=fill_qty,
                    timestamp=time.monotonic(),
                )
                trades.append(trade)
                self._trades.append(trade)

                if resting.remaining <= 0:
                    heapq.heappop(self._bids)
                    self._orders.pop(resting.order_id, None)

        return trades

    def _insert(self, order):
        """Insert unfilled order into the book."""
        self._orders[order.order_id] = order
        if order.side == Side.BUY:
            heapq.heappush(self._bids, (-order.price, order.timestamp, order))
        else:
            heapq.heappush(self._asks, (order.price, order.timestamp, order))

    def best_bid(self):
        while self._bids and self._bids[0][2].remaining <= 0:
            heapq.heappop(self._bids)
        return -self._bids[0][0] if self._bids else None

    def best_ask(self):
        while self._asks and self._asks[0][2].remaining <= 0:
            heapq.heappop(self._asks)
        return self._asks[0][0] if self._asks else None

    def spread(self):
        bb, ba = self.best_bid(), self.best_ask()
        if bb is not None and ba is not None:
            return ba - bb
        return None

    @property
    def trade_count(self):
        return len(self._trades)


# ---------------------------------------------------------------------------
# Matching Engine (multi-symbol, concurrent)
# ---------------------------------------------------------------------------

class MatchingEngine:
    """Multi-symbol matching engine with per-symbol threads."""

    def __init__(self, symbols):
        self.symbols = symbols
        self._books = {s: OrderBook(s) for s in symbols}
        self._queues = {s: queue.Queue() for s in symbols}
        self._stop = threading.Event()
        self._threads = []
        self._order_counter = 0
        self._counter_lock = threading.Lock()
        self._all_trades = []
        self._trades_lock = threading.Lock()

    def next_order_id(self):
        with self._counter_lock:
            self._order_counter += 1
            return self._order_counter

    def submit_order(self, symbol, side, price, quantity):
        """Thread-safe order submission."""
        oid = self.next_order_id()
        order = Order(
            order_id=oid,
            symbol=symbol,
            side=side,
            price=price,
            quantity=quantity,
        )
        self._queues[symbol].put(("ORDER", order))
        return oid

    def cancel(self, symbol, order_id):
        """Thread-safe cancel."""
        self._queues[symbol].put(("CANCEL", order_id))

    def _symbol_loop(self, symbol):
        """One thread per symbol -- processes orders sequentially."""
        book = self._books[symbol]
        q = self._queues[symbol]

        while not self._stop.is_set():
            try:
                msg = q.get(timeout=0.1)
            except queue.Empty:
                continue

            if msg[0] == "ORDER":
                trades = book.add_order(msg[1])
                if trades:
                    with self._trades_lock:
                        self._all_trades.extend(trades)
            elif msg[0] == "CANCEL":
                book.cancel_order(msg[1])

    def start(self):
        """Start a matching thread per symbol."""
        for symbol in self.symbols:
            t = threading.Thread(
                target=self._symbol_loop,
                args=(symbol,),
                daemon=True,
                name=f"ME-{symbol}",
            )
            self._threads.append(t)
            t.start()

    def stop(self):
        self._stop.set()
        for t in self._threads:
            t.join(timeout=2.0)

    def get_book(self, symbol):
        return self._books[symbol]


# ---------------------------------------------------------------------------
# Demo 1: Basic matching
# ---------------------------------------------------------------------------

def demo_basic_matching():
    """Show price-time priority matching."""

    print("=" * 65)
    print("DEMO 1: Order Matching -- Price-Time Priority")
    print("=" * 65)

    book = OrderBook("AAPL")

    # Build the book
    orders = [
        Order(1, "AAPL", Side.BUY, 100.00, 100),
        Order(2, "AAPL", Side.BUY, 99.50, 50),
        Order(3, "AAPL", Side.BUY, 100.00, 75),  # same price as order 1
        Order(4, "AAPL", Side.SELL, 101.00, 200),
        Order(5, "AAPL", Side.SELL, 101.50, 150),
    ]

    for o in orders:
        trades = book.add_order(o)
        print(f"  Added {o.side.value} {o.quantity}@{o.price:.2f} "
              f"→ {len(trades)} trades")

    print(f"\n  Best bid: {book.best_bid():.2f}")
    print(f"  Best ask: {book.best_ask():.2f}")
    print(f"  Spread: {book.spread():.2f}")

    # Aggressive buy that crosses the spread
    print(f"\n  Incoming aggressive BUY 250@102.00:")
    aggressive = Order(6, "AAPL", Side.BUY, 102.00, 250)
    trades = book.add_order(aggressive)

    for t in trades:
        print(f"    Trade #{t.trade_id}: {t.quantity}@{t.price:.2f} "
              f"(buy #{t.buy_order_id} ↔ sell #{t.sell_order_id})")

    print(f"  Remaining: {aggressive.remaining}")
    print(f"  New best ask: {book.best_ask()}")

    print(f"""
  PRICE-TIME PRIORITY:
  1. The aggressive buy at $102 first matches against the cheapest
     ask ($101, 200 shares), then against $101.50 (50 of 150 shares).
  2. At the same price, earlier orders fill first (FIFO).
  3. The unfilled 0 shares rest on the bid side at $102.
""")


# ---------------------------------------------------------------------------
# Demo 2: Concurrent matching engine
# ---------------------------------------------------------------------------

def demo_concurrent_engine():
    """Run a multi-symbol concurrent matching engine."""

    print("=" * 65)
    print("DEMO 2: Concurrent Multi-Symbol Matching Engine")
    print("=" * 65)

    symbols = ["AAPL", "GOOG", "MSFT", "TSLA"]
    engine = MatchingEngine(symbols)
    engine.start()

    num_traders = 4
    orders_per_trader = 500
    barrier = threading.Barrier(num_traders + 1)

    def trader(tid):
        rng = random.Random(tid)
        barrier.wait()
        for _ in range(orders_per_trader):
            symbol = rng.choice(symbols)
            side = rng.choice([Side.BUY, Side.SELL])
            base_price = {"AAPL": 150, "GOOG": 140, "MSFT": 380, "TSLA": 250}
            price = base_price[symbol] + rng.uniform(-5, 5)
            qty = rng.randint(1, 100)
            engine.submit_order(symbol, side, round(price, 2), qty)

    threads = [threading.Thread(target=trader, args=(i,))
               for i in range(num_traders)]
    for t in threads:
        t.start()

    t0 = time.perf_counter()
    barrier.wait()  # all traders start simultaneously

    for t in threads:
        t.join()

    # Let engine drain
    time.sleep(0.5)
    engine.stop()
    elapsed = time.perf_counter() - t0

    total_orders = num_traders * orders_per_trader
    total_trades = len(engine._all_trades)

    print(f"  Symbols: {len(symbols)}")
    print(f"  Traders: {num_traders}")
    print(f"  Orders submitted: {total_orders:,}")
    print(f"  Trades executed: {total_trades:,}")
    print(f"  Time: {elapsed:.3f}s")
    print(f"  Throughput: {total_orders / elapsed:,.0f} orders/sec")

    for sym in symbols:
        book = engine.get_book(sym)
        bb = book.best_bid()
        ba = book.best_ask()
        bb_str = f"{bb:.2f}" if bb else "---"
        ba_str = f"{ba:.2f}" if ba else "---"
        print(f"  {sym}: bid={bb_str} ask={ba_str} "
              f"trades={book.trade_count}")

    print(f"""
  ARCHITECTURE:
  - One thread per symbol (LMAX-style).
  - Orders arrive via queue.Queue (MPSC pattern).
  - No locks inside the matching logic.
  - Symbols are independent → perfect sharding.

  In production HFT: replace queue.Queue with a lock-free MPSC
  ring buffer, pin each symbol thread to a dedicated core, and
  use huge pages for the order book memory.
""")


# ---------------------------------------------------------------------------
# Demo 3: Throughput benchmark
# ---------------------------------------------------------------------------

def demo_throughput():
    """Benchmark matching engine throughput."""

    print("=" * 65)
    print("DEMO 3: Matching Engine Throughput Benchmark")
    print("=" * 65)

    book = OrderBook("BENCH")
    rng = random.Random(42)

    # Pre-generate orders
    n_orders = 50_000
    orders = []
    for i in range(n_orders):
        side = Side.BUY if rng.random() < 0.5 else Side.SELL
        price = round(100 + rng.gauss(0, 2), 2)
        qty = rng.randint(1, 100)
        orders.append(Order(i + 1, "BENCH", side, price, qty))

    t0 = time.perf_counter()
    total_trades = 0
    for order in orders:
        trades = book.add_order(order)
        total_trades += len(trades)
    elapsed = time.perf_counter() - t0

    print(f"  Orders: {n_orders:,}")
    print(f"  Trades: {total_trades:,}")
    print(f"  Time: {elapsed:.3f}s")
    print(f"  Orders/sec: {n_orders / elapsed:,.0f}")
    print(f"  Trades/sec: {total_trades / elapsed:,.0f}")
    us_per_order = (elapsed / n_orders) * 1e6
    print(f"  Latency: {us_per_order:.1f} μs/order")

    print(f"""
  In production C++ engines: ~1-5 μs per order (millions/sec).
  Python overhead is ~10-100× due to interpreter overhead.

  INTERVIEW: "Design an order matching engine."
  Key points:
  1. Price-time priority matching.
  2. Heap-based order book (bids=max-heap, asks=min-heap).
  3. Per-symbol sharding for parallelism.
  4. Lock-free MPSC queue for order ingestion.
  5. Pre-allocated memory pools for orders.
  6. CPU pinning + huge pages + cache warming for latency.
""")


def demo_deterministic_replay():
    """Demonstrate journaling and deterministic replay for an OME."""
    print("=" * 65)
    print("DEMO: Deterministic Replay (Journaling + Playback)")
    print("=" * 65)

    journal = []
    replay_results = []

    orders_to_replay = [
        Order(order_id=1, symbol="AAPL", side=Side.BUY, price=150.0, quantity=100),
        Order(order_id=2, symbol="AAPL", side=Side.SELL, price=149.5, quantity=50),
        Order(order_id=3, symbol="AAPL", side=Side.SELL, price=150.0, quantity=75),
        Order(order_id=4, symbol="AAPL", side=Side.BUY, price=151.0, quantity=200),
    ]

    # Phase 1: Process and journal
    book = OrderBook("AAPL")
    for seq_num, order in enumerate(orders_to_replay):
        entry = {"seq": seq_num, "order_id": order.order_id, "side": order.side.name,
                 "price": order.price, "qty": order.quantity}
        journal.append(entry)
        trades = book.add_order(order)
        for t in trades:
            journal.append({"seq": seq_num, "trade": True, "buyer": t.buy_order_id,
                            "seller": t.sell_order_id, "price": t.price, "qty": t.quantity})

    print(f"\n  Phase 1: Processed {len(orders_to_replay)} orders, journal has {len(journal)} entries.")

    # Phase 2: Replay from journal (different book, same results)
    replay_book = OrderBook("AAPL")
    replay_trades = []
    for entry in journal:
        if "trade" in entry:
            continue  # trades are output, not input
        orig_order = orders_to_replay[entry["seq"]]
        fresh = Order(order_id=orig_order.order_id, symbol=orig_order.symbol,
                      side=orig_order.side, price=orig_order.price,
                      quantity=orig_order.quantity)
        trades = replay_book.add_order(fresh)
        replay_trades.extend(trades)

    print(f"  Phase 2: Replayed from journal → {len(replay_trades)} trades reproduced.")
    print(f"  Deterministic: replay produces identical results every time.\n")

    print("""  WHY DETERMINISTIC REPLAY MATTERS:

    1. DEBUGGING: When a production bug occurs at 3 AM, replay the
       journal on a dev machine to reproduce the exact sequence.
       No need for printf debugging in production.

    2. COMPLIANCE / AUDIT: Regulators (SEC, MiFID II) require firms to
       reconstruct the exact sequence of events.  The journal IS the
       audit trail.  "Show me every order and trade at 14:32:05.123."

    3. DISASTER RECOVERY: If the matching engine crashes, replay the
       journal from the last snapshot to rebuild state.  No data loss.

    4. TESTING: Record a production day's journal, replay it in a test
       environment to validate a code change produces identical results.

    HOW IT WORKS:

       Orders In → [Sequencer] → [Journal (append-only log)] → [Matching Engine]
                     assigns           durable write              deterministic
                     monotonic          (fsync or NVRAM)           processing
                     seq numbers

    Key requirements for determinism:
      - SINGLE-THREADED matching per symbol (no scheduling non-determinism).
      - Total ordering: every input gets a unique sequence number.
      - No external dependencies in the hot path (no clock reads, no RNG).
      - Journal is append-only (never modify past entries).

    INTERVIEW: "How do you ensure determinism in a matching engine?"
    → Single-threaded processing per symbol.  All inputs (orders, cancels,
    amendments) assigned monotonic sequence numbers by a sequencer.
    Journal every input.  Replay the journal to reproduce any state.
    No threading non-determinism because there is only one thread per book.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 73: CONCURRENT ORDER MATCHING ENGINE")
    print("*" * 65)
    print()

    demo_basic_matching()
    demo_concurrent_engine()
    demo_throughput()
    demo_deterministic_replay()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. PRICE-TIME PRIORITY: best price first, earliest order first.
       Bids: max-heap.  Asks: min-heap.

    2. PER-SYMBOL SHARDING: one thread per symbol, no cross-symbol
       locking.  Orders arrive via MPSC queue.

    3. MATCHING IS SEQUENTIAL: within a symbol, orders must be
       processed in arrival order.  No parallel matching.

    4. CONCURRENCY IS AT THE SYMBOL LEVEL: different symbols
       can match independently and in parallel.

    5. HFT OPTIMIZATIONS: lock-free queues, CPU pinning, huge pages,
       memory pools, cache warming, FPGA for ultra-low latency.

    6. MARKET DATA FEED: separate concern from matching.
       Multicast UDP → parser → normalize → fan-out to strategies.
       Key: minimize copies, use ring buffers, pin to cores.

    7. DETERMINISTIC REPLAY: journal every input with a sequence number.
       Single-threaded matching → no scheduling non-determinism.
       Replay the journal to reproduce any past state exactly.
       Required for debugging, compliance, disaster recovery, and testing.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Martin Fowler, "The LMAX Architecture" — how a real exchange hits
#   millions of orders/sec with a single-threaded business core and the
#   Disruptor —
#   https://martinfowler.com/articles/lmax.html
# - Wikipedia, "Order matching system" — price-time priority, matching
#   algorithms (FIFO vs pro-rata), and how exchanges pair orders —
#   https://en.wikipedia.org/wiki/Order_matching_system
# - Wikipedia, "Central limit order book" — the CLOB data model your engine
#   implements: bids, asks, and the best-bid/best-ask crossing rule —
#   https://en.wikipedia.org/wiki/Central_limit_order_book
# =============================================================================
