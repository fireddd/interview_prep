"""
Exercise -- Bonus 10: Co-location & Exchange Architecture
==========================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_10.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why do exchanges equalize cable lengths in co-location facilities?
    A) To reduce electromagnetic interference between cables
    B) To ensure equal propagation delay (~5ns/meter in fiber)
    C) To simplify cable management and reduce installation costs
    D) To comply with fire safety regulations on cable density

Q2: Typical tick-to-trade: FPGA vs optimized software?
    A) FPGA ~100-500us vs Software ~1-5ms
    B) FPGA ~1-5us vs Software ~10-50us (roughly 10x)
    C) FPGA ~10-50ns vs Software ~100-500ns
    D) Both achieve identical latency on modern hardware

Q3: How much faster is parsing ITCH binary vs FIX text?
    A) ~2x faster
    B) ~10x faster (~100-500ns vs ~1-10us): fixed-length binary
       needs no delimiter scanning or ASCII conversion
    C) ~100x faster
    D) Same speed; network I/O is the bottleneck, not parsing

Q4: A/B feed arbitration -- what happens on gap detection?
    A) Discard all messages and wait for feed restart
    B) Send retransmission request while continuing to process
    C) Switch to backup C feed automatically
    D) Halt trading until gap is manually resolved

Q5: Three SELL limits at 100.00, timestamps T1<T2<T3. Incoming BUY
    market order fills only one. Which gets filled?
    A) T3 -- most recent has priority
    B) Largest quantity
    C) T1 -- earliest at same price has priority (FIFO)
    D) Random selection for fairness

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  ~5ns/meter means a 10m difference = 50ns head start.
Q2 = B  FPGA runs parse+decide+serialize in hardware pipeline.
Q3 = B  ITCH: struct unpack at known offsets. FIX: scan delimiters + atoi.
Q4 = B  Request retransmission, buffer arrivals, keep processing.
Q5 = C  Price-time priority: best price first, then FIFO within level.
"""

import struct
import time
import random
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: FIX Protocol Parser & Builder
# =============================================================================
def exercise_1():
    """
    TODO: FIX uses text "tag=value|" format. Implement:
      parse_fix(msg) -> {int_tag: str_value}
      build_fix(fields_dict) -> str with tag 10 = (sum of ASCII bytes mod 256, 03d)
    Benchmark 100k parses. Return {"parsed","built","checksum_valid","us_per_parse"}.
    """
    pass


# =============================================================================
# EXERCISE 2: ITCH Binary Protocol Encoder/Decoder
# =============================================================================
def exercise_2():
    """
    TODO: ITCH Add Order (36 bytes, big-endian):
      [0:1] char msg_type='A', [1:3] u16 stock_locate, [3:5] u16 tracking,
      [5:11] 6-byte timestamp_ns, [11:19] u64 order_ref, [19:20] char side,
      [20:24] u32 shares, [24:32] 8-char stock (space-padded), [32:36] u32 price*10000

    Implement encode_add_order(...)->bytes, decode_add_order(bytes)->dict.
    Benchmark 100k ITCH decodes vs 100k FIX parses.
    Return {"encoded_hex","decoded","roundtrip_ok","itch_us","fix_us","speed_ratio"}.
    """
    pass


# =============================================================================
# EXERCISE 3: A/B Feed Arbitrator
# =============================================================================
def exercise_3():
    """
    TODO: Implement ABFeedArbitrator with process_message(feed,seq,payload)
    returning "DELIVERED", "DUPLICATE", or "GAP:X-Y".
    Simulate 10k messages, each feed drops 5% (seeds 42,99).
    Return {"delivered","duplicates","gaps","a_first","b_first","lost"}.
    """
    pass


# =============================================================================
# EXERCISE 4: Order Book with Price-Time Priority
# =============================================================================
def exercise_4():
    """
    TODO: Implement OrderBook with add_order(id,side,price,qty,type) supporting
    LIMIT, MARKET, IOC. Price-time priority matching. Test scenario:
      Sells S1-S5 at 100-104 qty=10, Buys B1-B3 at 97-99 qty=10,
      AGG1 BUY LIMIT 25@102, IOC1 SELL IOC 5@99, MKT1 BUY MARKET qty=100.
    Return {"trades","final_bids","final_asks","total_volume"}.
    """
    pass


# =============================================================================
# EXERCISE 5: Latency Budget Calculator
# =============================================================================
def exercise_5():
    """
    TODO: Model tick-to-trade components (exchange switch, fiber, NIC, PCIe,
    kernel, parse, strategy, build order, NIC tx, fiber out) with min/typ/worst
    for FPGA and software paths. FPGA has no PCIe/kernel overhead.
    Return {"fpga","software","ratio","top3_sw","sw_overhead_pct"}.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    def parse_fix(msg):
        return {int(t): v for p in msg.split("|") if "=" in p for t, v in [p.split("=", 1)]}

    def build_fix(fields):
        body = "".join(f"{t}={v}|" for t, v in fields.items() if t != 10)
        return body + f"10={sum(ord(c) for c in body) % 256:03d}|"

    fields = {8:"FIX.4.2",35:"D",49:"SENDER",56:"TARGET",34:"1",
              52:"20240115-09:30:00",11:"ORD001",55:"AAPL",54:"1",38:"100",44:"150.25"}
    built = build_fix(fields)
    parsed = parse_fix(built)
    body = "".join(p + "|" for p in built.split("|") if p and not p.startswith("10="))
    checksum_valid = parsed[10] == f"{sum(ord(c) for c in body) % 256:03d}"

    N = 100_000
    t0 = time.perf_counter_ns()
    for _ in range(N): parse_fix(built)
    us = (time.perf_counter_ns() - t0) / N / 1000

    print(f"  FIX: parsed {len(parsed)} tags, checksum valid={checksum_valid}, {us:.2f} us/parse")
    return {"parsed": parsed, "built": built, "checksum_valid": checksum_valid, "us_per_parse": round(us, 3)}


def solution_2():
    FMT = ">cHH6sQcI8sI"

    def encode(sl, tr, ts, ref, side, shares, stock, price):
        return struct.pack(FMT, b"A", sl, tr, ts.to_bytes(8,"big")[2:],
                           ref, side.encode(), shares, stock.ljust(8).encode()[:8],
                           int(round(price * 10000)))

    def decode(data):
        mt, sl, tr, tsb, ref, sd, sh, stk, pr = struct.unpack(FMT, data)
        return {"message_type": mt.decode(), "stock_locate": sl, "tracking": tr,
                "timestamp_ns": int.from_bytes(b"\x00\x00" + tsb, "big"),
                "order_ref": ref, "side": sd.decode(), "shares": sh,
                "stock": stk.decode().strip(), "price": pr / 10000.0}

    def parse_fix(msg):
        return {int(t): v for p in msg.split("|") if "=" in p for t, v in [p.split("=", 1)]}

    raw = encode(1, 0, 34_200_000_000_000, 1000001, "B", 100, "AAPL", 150.25)
    dec = decode(raw)
    ok = raw == encode(dec["stock_locate"], dec["tracking"], dec["timestamp_ns"],
                       dec["order_ref"], dec["side"], dec["shares"], dec["stock"], dec["price"])

    fix_msg = "8=FIX.4.2|35=D|49=S|56=T|55=AAPL|54=1|38=100|44=150.25|10=000|"
    N = 100_000
    t0 = time.perf_counter_ns()
    for _ in range(N): decode(raw)
    itch_us = (time.perf_counter_ns() - t0) / N / 1000
    t0 = time.perf_counter_ns()
    for _ in range(N): parse_fix(fix_msg)
    fix_us = (time.perf_counter_ns() - t0) / N / 1000
    ratio = fix_us / itch_us if itch_us else float("inf")

    print(f"  ITCH: {len(raw)}B, stock={dec['stock']}, price={dec['price']}, "
          f"roundtrip={ok}, {itch_us:.2f} vs {fix_us:.2f} us, {ratio:.1f}x faster")
    return {"encoded_hex": raw.hex(), "decoded": dec, "roundtrip_ok": ok,
            "itch_us": round(itch_us, 3), "fix_us": round(fix_us, 3), "speed_ratio": round(ratio, 2)}


def solution_3():
    class Arbitrator:
        def __init__(self):
            self.delivered = set()
            self.expected = 1

        def process(self, feed, seq, payload):
            gap = None
            if seq > self.expected and seq not in self.delivered:
                missing = [s for s in range(self.expected, seq) if s not in self.delivered]
                if missing:
                    gap = f"GAP:{missing[0]}-{missing[-1]}"
            if seq in self.delivered:
                return "DUPLICATE"
            self.delivered.add(seq)
            if seq >= self.expected:
                self.expected = seq + 1
            return gap if gap else "DELIVERED"

    N = 10_000
    rng_a, rng_b = random.Random(42), random.Random(99)
    a_drop = {s for s in range(1, N+1) if rng_a.random() < 0.05}
    b_drop = {s for s in range(1, N+1) if rng_b.random() < 0.05}
    rng_d = random.Random(123)

    # Build interleaved stream: A in order, B with small delays
    a_msgs = [(s, "A") for s in range(1, N+1) if s not in a_drop]
    b_msgs = sorted([(s + rng_d.randint(0, 3) * 0.1, s, "B") for s in range(1, N+1) if s not in b_drop])
    combined, ai, bi = [], 0, 0
    while ai < len(a_msgs) or bi < len(b_msgs):
        if ai < len(a_msgs):
            combined.append(a_msgs[ai]); ai += 1
        if bi < len(b_msgs):
            combined.append((b_msgs[bi][1], b_msgs[bi][2])); bi += 1

    arb = Arbitrator()
    stats = {"delivered": 0, "duplicates": 0, "gaps": 0, "a_first": 0, "b_first": 0}
    for seq, feed in combined:
        r = arb.process(feed, seq, "")
        if r == "DUPLICATE":
            stats["duplicates"] += 1
        else:
            stats["delivered"] += 1
            stats["a_first" if feed == "A" else "b_first"] += 1
            if r and r.startswith("GAP"):
                stats["gaps"] += 1

    lost = len(a_drop & b_drop)
    print(f"  A/B: delivered={stats['delivered']}, dupes={stats['duplicates']}, "
          f"gaps={stats['gaps']}, lost={lost}, A first={stats['a_first']}, B first={stats['b_first']}")
    return {"delivered": stats["delivered"], "duplicates": stats["duplicates"],
            "gaps": stats["gaps"], "a_first": stats["a_first"],
            "b_first": stats["b_first"], "lost": lost}


def solution_4():
    class OrderBook:
        def __init__(self):
            self.bids, self.asks, self.ts = [], [], 0

        def add_order(self, oid, side, price, qty, otype="LIMIT"):
            self.ts += 1; ts = self.ts; trades = []; rem = qty
            if side == "BUY":
                self.asks.sort(key=lambda x: (x[0], x[1]))
                new = []
                for ap, at, ai, aq in self.asks:
                    if rem > 0 and (otype == "MARKET" or price >= ap):
                        fq = min(rem, aq); rem -= fq
                        trades.append({"buy_id": oid, "sell_id": ai, "price": ap, "qty": fq, "aggressor": "BUY"})
                        if aq - fq > 0: new.append((ap, at, ai, aq - fq))
                    else:
                        new.append((ap, at, ai, aq))
                self.asks = new
                if rem > 0 and otype == "LIMIT":
                    self.bids.append((price, ts, oid, rem))
            else:
                self.bids.sort(key=lambda x: (-x[0], x[1]))
                new = []
                for bp, bt, bi, bq in self.bids:
                    if rem > 0 and (otype == "MARKET" or price <= bp):
                        fq = min(rem, bq); rem -= fq
                        trades.append({"buy_id": bi, "sell_id": oid, "price": bp, "qty": fq, "aggressor": "SELL"})
                        if bq - fq > 0: new.append((bp, bt, bi, bq - fq))
                    else:
                        new.append((bp, bt, bi, bq))
                self.bids = new
                if rem > 0 and otype == "LIMIT":
                    self.asks.append((price, ts, oid, rem))
            return trades

        def state(self):
            bl, al = defaultdict(int), defaultdict(int)
            for p, *_, q in self.bids: bl[p] += q
            for p, *_, q in self.asks: al[p] += q
            return {"bids": sorted(bl.items(), reverse=True), "asks": sorted(al.items())}

    book = OrderBook(); all_t = []
    for i in range(5): book.add_order(f"S{i+1}", "SELL", 100.0+i, 10)
    for i in range(3): book.add_order(f"B{i+1}", "BUY", 97.0+i, 10)
    all_t += book.add_order("AGG1", "BUY", 102.0, 25, "LIMIT")
    all_t += book.add_order("IOC1", "SELL", 99.0, 5, "IOC")
    all_t += book.add_order("MKT1", "BUY", 0.0, 100, "MARKET")
    s = book.state(); vol = sum(t["qty"] for t in all_t)
    print(f"  OrderBook: {len(all_t)} trades, volume={vol}")
    for t in all_t:
        print(f"    {t['buy_id']}x{t['sell_id']} {t['qty']}@{t['price']}")
    print(f"    Final bids={s['bids']} asks={s['asks']}")
    return {"trades": all_t, "final_bids": s["bids"], "final_asks": s["asks"], "total_volume": vol}


def solution_5():
    C = [("Exchange switch", (70,90,150),(70,90,150)),
         ("Fiber in 5m",     (25,25,25),(25,25,25)),
         ("NIC receive",     (50,80,200),(800,1500,5000)),
         ("PCIe/DMA",        (0,0,0),(200,400,1200)),
         ("Kernel network",  (0,0,0),(500,2000,8000)),
         ("Parse data",      (100,200,400),(800,2000,5000)),
         ("Strategy logic",  (200,400,800),(1000,5000,20000)),
         ("Build order",     (50,100,200),(500,1000,3000)),
         ("NIC transmit",    (50,80,200),(800,1500,5000)),
         ("Fiber out 5m",    (25,25,25),(25,25,25))]

    fp = {k: sum(c[1][i] for c in C) for i, k in enumerate(("min","typical","worst"))}
    sw = {k: sum(c[2][i] for c in C) for i, k in enumerate(("min","typical","worst"))}
    ratio = {k: round(sw[k]/fp[k], 1) if fp[k] else 0 for k in fp}
    top3 = sorted([(c[0], c[2][1]) for c in C], key=lambda x: -x[1])[:3]
    oh = sum(c[2][1] for c in C if c[0] in ("PCIe/DMA","Kernel network"))
    oh_pct = round(oh / sw["typical"] * 100, 1)

    print(f"  Latency Budget:")
    print(f"    {'Component':<18s} {'FPGA typ':>9s} {'SW typ':>9s}")
    for n, f, s in C:
        print(f"    {n:<18s} {f[1]:>7d}ns {s[1]:>7d}ns")
    print(f"    FPGA:  {fp['min']}/{fp['typical']}/{fp['worst']}ns (min/typ/worst)")
    print(f"    SW:    {sw['min']}/{sw['typical']}/{sw['worst']}ns")
    print(f"    Ratio: {ratio['min']}/{ratio['typical']}/{ratio['worst']}x")
    print(f"    Top3 SW: {top3}")
    print(f"    Overhead (PCIe+Kernel): {oh_pct}%")
    return {"fpga": fp, "software": sw, "ratio": ratio,
            "top3_sw": top3, "sw_overhead_pct": oh_pct}


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 10: CO-LOCATION & EXCHANGE ARCHITECTURE")
    print("=" * 60)

    print("\n--- Solution 1: FIX Protocol Parser & Builder ---")
    solution_1()

    print("\n--- Solution 2: ITCH Binary Encoder/Decoder ---")
    solution_2()

    print("\n--- Solution 3: A/B Feed Arbitrator ---")
    solution_3()

    print("\n--- Solution 4: Order Book (Price-Time Priority) ---")
    solution_4()

    print("\n--- Solution 5: Latency Budget Calculator ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
