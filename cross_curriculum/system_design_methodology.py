#!/usr/bin/env python3
"""
System Design Methodology for HFT Interviews
=============================================

Cross-curriculum supplement covering structured approaches to system
design questions at HFT firms.

=============================================================================
1. THE 45-MINUTE FRAMEWORK
=============================================================================

    Minute  0-5:  CLARIFY requirements and constraints
    Minute  5-10: ESTIMATE scale (messages/sec, latency budget, data sizes)
    Minute 10-25: HIGH-LEVEL DESIGN (architecture diagram, components)
    Minute 25-40: DEEP DIVE into 1-2 critical components
    Minute 40-45: TRADEOFFS and follow-up discussion

    Common mistakes:
    - Jumping straight to implementation without clarifying
    - Spending too long on the high-level without going deep
    - Not discussing tradeoffs ("why this approach over alternatives")
    - Ignoring failure modes and operational concerns

=============================================================================
2. HFT SYSTEM ARCHETYPES
=============================================================================

Archetype A: MARKET DATA PIPELINE

    Exchange ──► NIC ──► Parser ──► Normalizer ──► Strategy ──► OMS
    (multicast)  (DPDK)  (ITCH/   (unified     (signal     (order
                         OUCH)    book format)  generation) management)

    ┌─────────────────────────────────────────────────────────────────┐
    │                    COLO RACK                                    │
    │  ┌────────┐   ┌──────────┐   ┌───────┐   ┌──────┐   ┌─────┐  │
    │  │  NIC   │──►│  Parser  │──►│ Norm  │──►│ Strat│──►│ OMS │  │
    │  │(10GbE) │   │(ITCH 5.0)│   │       │   │      │   │     │  │
    │  └────────┘   └──────────┘   └───────┘   └──────┘   └─────┘  │
    │     2us          3us           1us         2us         2us     │
    │                                                               │
    │  Total budget: ~10us tick-to-trade                             │
    └─────────────────────────────────────────────────────────────────┘

    Key design decisions:
    - Kernel bypass (DPDK/AF_XDP) vs kernel stack
    - Single-threaded pipeline vs parallel processing
    - Symbol sharding strategy for multi-core
    - A/B feed arbitration for redundancy

Archetype B: ORDER ROUTING

    Strategy ──► Risk ──► Smart ──► Exchange ──► Ack Path
    (signal)    Check    Router    Gateway      (fill/reject)

    ┌─────────────────────────────────────────────────────────────────┐
    │  Order Flow                                                     │
    │                                                                 │
    │  Signal ──► Pre-Trade ──► Smart ──► FIX/Binary ──► Exchange    │
    │            Risk Check    Router    Gateway                      │
    │            (position,    (venue    (session      (matching     │
    │             margin,      selection, mgmt,        engine)       │
    │             rate limit)  SOR algo) serialization)              │
    │                 │                       │                       │
    │                 ▼                       ▼                       │
    │           Risk DB              Fill/Reject callback             │
    │           (position            ──► Position Update              │
    │            tracking)           ──► Strategy Feedback            │
    └─────────────────────────────────────────────────────────────────┘

Archetype C: POSITION / RISK MANAGEMENT

    Fills ──► Position Engine ──► P&L Calculator ──► Risk Limits
    (from     (per-instrument    (mark-to-market,   (circuit breakers,
     venues)   quantities)        Greeks for opts)   kill switches)

    Design considerations:
    - Real-time vs batch P&L (HFT needs real-time)
    - Currency conversion for multi-venue
    - Greeks calculation for options (delta, gamma, vega)
    - Margin requirements per exchange
    - Kill switch: automated risk limit breach → cancel all orders

Archetype D: RECONCILIATION

    Internal State ◄──── Compare ────► Exchange State
    (order tracker)      (diff)        (drop copies,
                                        trade reports)

    Common issues:
    - Missed fills (exchange acked but internal state doesn't reflect)
    - Duplicate fills (same execution reported twice)
    - Time synchronization between internal and exchange clocks
    - End-of-day reconciliation vs real-time reconciliation

=============================================================================
3. LATENCY BUDGET ESTIMATION
=============================================================================

    Component               Typical Latency    Notes
    ────────────────────────────────────────────────────────────
    Wire (exchange→NIC)     0.5-2 us           Cross-connect in colo
    NIC to userspace        1-5 us             DPDK: ~1us, kernel: ~5us
    Protocol parsing        0.5-3 us           ITCH binary: fast
    Book building           0.5-2 us           Hash table lookups
    Signal computation      1-5 us             Depends on complexity
    Risk check              0.5-1 us           Pre-computed limits
    Order serialization     0.5-1 us           FIX/binary encode
    NIC to wire             1-2 us             DMA + PHY
    ────────────────────────────────────────────────────────────
    TOTAL                   5-20 us            Competitive range

    Interview tip: know these numbers by heart. Being able to say
    "parsing is ~1us, signal is ~3us, so our budget for the new
    feature is 2us" shows practical systems knowledge.

=============================================================================
4. COLO ARCHITECTURE
=============================================================================

    ┌─────────────────────────────────────────────────┐
    │             EXCHANGE COLO FACILITY               │
    │                                                  │
    │  ┌──────────┐  cross-    ┌──────────────────┐   │
    │  │ Exchange  │  connect   │  YOUR RACK        │   │
    │  │ Matching  │◄─────────►│  ┌────────────┐   │   │
    │  │ Engine    │  (<1m      │  │ Feed       │   │   │
    │  └──────────┘   cable)   │  │ Handler    │   │   │
    │                          │  ├────────────┤   │   │
    │  ┌──────────┐            │  │ Strategy   │   │   │
    │  │ Feed A   │◄──mcast───►│  │ Engine     │   │   │
    │  │ (primary)│            │  ├────────────┤   │   │
    │  └──────────┘            │  │ Order      │   │   │
    │  ┌──────────┐            │  │ Gateway    │   │   │
    │  │ Feed B   │◄──mcast───►│  ├────────────┤   │   │
    │  │ (backup) │            │  │ Risk/      │   │   │
    │  └──────────┘            │  │ Position   │   │   │
    │                          │  └────────────┘   │   │
    │                          └──────────────────┘   │
    └─────────────────────────────────────────────────┘

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "Design a market data feed handler for a US equities HFT firm."
    [Citadel] [Jane Street] [HRT]
A1: Clarify: which exchanges? (NASDAQ, NYSE, BATS). How many symbols?
    (~8000 NMS stocks). What latency target? (<10us tick-to-order).
    High-level: DPDK NIC → ITCH parser → per-symbol order book →
    strategy callback → order gateway. Key decisions: single-threaded
    for lowest latency (avoid cross-core communication), symbol
    sharding if throughput requires it, A/B feed arbitration,
    pre-allocated memory pools, huge pages + NUMA pinning.

Q2: "How would you handle A/B feed arbitration?"  [Two Sigma] [HRT]
A2: Two independent feeds from the exchange carry identical data.
    For each sequence number, accept whichever feed delivers first.
    Track per-feed: last_seq, gap count, latency stats. If one feed
    falls behind or has gaps, prefer the other. Implementation:
    hash map of seq→processed_flag, or a simple bitmap if sequences
    are contiguous. On gap: request retransmission from the exchange.

Q3: "Design a risk management system for a multi-venue HFT firm."
    [Citadel] [Jane Street]
A3: Pre-trade risk: position limits (per-symbol, per-sector, firm-wide),
    order rate limits, fat-finger checks (price reasonability),
    max notional per order. Implementation: in-process risk engine
    (not a separate service — latency). Position tracking via atomic
    counters (one per symbol). Kill switch: hardware circuit breaker
    that drops all outbound orders if P&L exceeds threshold.

Q4: "What happens when your strategy sends an order that's rejected?"
    [Two Sigma] [Jump]
A4: Exchange sends reject with reason code. Gateway parses reject,
    updates order state (REJECTED), feeds back to strategy. Strategy
    must handle: insufficient margin, price outside band, rate limit
    exceeded, market closed. Critical: don't retry blindly — could
    amplify the problem. Log the reject, alert if systematic.

Q5: "How do you ensure exactly-once processing of market data?"
    [Jane Street] [HRT]
A5: Sequence numbers in the feed guarantee ordering. Track last
    processed sequence per feed. On gap: buffer subsequent messages,
    request retransmission. On duplicate: skip (idempotent by
    sequence number). On feed switch (A→B): may re-process some
    messages — make book updates idempotent (full replace, not
    increment). This is at-least-once with idempotent processing.
"""

import time
import random
import collections


class LatencyBudgetCalculator:
    """Estimate end-to-end latency from component breakdown."""

    DEFAULT_COMPONENTS = collections.OrderedDict([
        ("wire_to_nic", {"mean_us": 1.0, "p99_us": 2.0, "desc": "Wire to NIC (cross-connect)"}),
        ("nic_to_userspace", {"mean_us": 2.0, "p99_us": 5.0, "desc": "NIC to userspace (DPDK)"}),
        ("parsing", {"mean_us": 1.5, "p99_us": 3.0, "desc": "Protocol parsing (ITCH/FIX)"}),
        ("book_update", {"mean_us": 0.8, "p99_us": 1.5, "desc": "Order book update"}),
        ("signal", {"mean_us": 2.0, "p99_us": 5.0, "desc": "Signal computation"}),
        ("risk_check", {"mean_us": 0.5, "p99_us": 1.0, "desc": "Pre-trade risk check"}),
        ("serialization", {"mean_us": 0.7, "p99_us": 1.5, "desc": "Order serialization"}),
        ("userspace_to_nic", {"mean_us": 1.5, "p99_us": 3.0, "desc": "Userspace to NIC (DMA)"}),
    ])

    def __init__(self, components=None):
        self.components = components or dict(self.DEFAULT_COMPONENTS)

    def calculate(self):
        total_mean = sum(c["mean_us"] for c in self.components.values())
        total_p99 = sum(c["p99_us"] for c in self.components.values())
        return {
            "components": dict(self.components),
            "total_mean_us": round(total_mean, 1),
            "total_p99_us": round(total_p99, 1),
        }

    def print_budget(self):
        result = self.calculate()
        print(f"  {'Component':<35} {'Mean (us)':>10} {'P99 (us)':>10}")
        print(f"  {'─' * 35} {'─' * 10} {'─' * 10}")
        for name, comp in self.components.items():
            print(f"  {comp['desc']:<35} {comp['mean_us']:>10.1f} {comp['p99_us']:>10.1f}")
        print(f"  {'─' * 35} {'─' * 10} {'─' * 10}")
        print(f"  {'TOTAL':<35} {result['total_mean_us']:>10.1f} {result['total_p99_us']:>10.1f}")
        return result


class SystemDesignTemplate:
    """Structured template for answering system design questions."""

    def __init__(self, problem):
        self.problem = problem
        self.requirements = []
        self.estimates = {}
        self.components = []
        self.deep_dive_topics = []
        self.tradeoffs = []

    def add_requirement(self, req):
        self.requirements.append(req)

    def add_estimate(self, key, value):
        self.estimates[key] = value

    def add_component(self, name, description, latency_us=None):
        self.components.append({
            "name": name, "description": description,
            "latency_us": latency_us
        })

    def add_tradeoff(self, option_a, option_b, recommendation):
        self.tradeoffs.append({
            "option_a": option_a, "option_b": option_b,
            "recommendation": recommendation
        })

    def print_outline(self):
        print(f"\n  PROBLEM: {self.problem}")
        print(f"\n  1. REQUIREMENTS ({len(self.requirements)}):")
        for r in self.requirements:
            print(f"     - {r}")
        print(f"\n  2. ESTIMATES:")
        for k, v in self.estimates.items():
            print(f"     - {k}: {v}")
        print(f"\n  3. COMPONENTS ({len(self.components)}):")
        for c in self.components:
            lat = f" [{c['latency_us']}us]" if c['latency_us'] else ""
            print(f"     - {c['name']}: {c['description']}{lat}")
        print(f"\n  4. TRADEOFFS ({len(self.tradeoffs)}):")
        for t in self.tradeoffs:
            print(f"     - {t['option_a']} vs {t['option_b']}")
            print(f"       → {t['recommendation']}")


PRACTICE_PROBLEMS = [
    {
        "title": "Market Data Feed Handler",
        "firms": ["Citadel", "HRT", "Jane Street"],
        "requirements": [
            "Process NASDAQ ITCH 5.0 feed (50M+ msg/day)",
            "Tick-to-trade latency < 10us",
            "A/B feed arbitration for redundancy",
            "Support 8000+ symbols",
        ],
        "key_components": [
            "DPDK NIC driver (kernel bypass)",
            "ITCH binary parser (zero-copy, struct overlay)",
            "Per-symbol order book (hash map → sorted levels)",
            "A/B feed arbiter (seq number dedup)",
            "Strategy callback interface",
        ],
    },
    {
        "title": "Order Management System",
        "firms": ["Two Sigma", "Jump", "Citadel"],
        "requirements": [
            "Sub-microsecond order creation and serialization",
            "Pre-trade risk checks inline (not separate service)",
            "Support multiple exchange protocols (FIX, binary)",
            "Handle fills, rejects, cancels, replaces",
        ],
        "key_components": [
            "Order state machine (NEW→SENT→ACKED→FILLED/REJECTED)",
            "Pre-trade risk engine (position, rate, notional limits)",
            "Protocol gateway per exchange",
            "Fill processor and position updater",
            "Kill switch / circuit breaker",
        ],
    },
    {
        "title": "Real-Time Risk Engine",
        "firms": ["Citadel", "Jane Street", "DE Shaw"],
        "requirements": [
            "Real-time P&L across all instruments",
            "Greeks computation for options (delta, gamma, vega)",
            "Position limits per symbol, sector, firm-wide",
            "Kill switch on max drawdown",
        ],
        "key_components": [
            "Position tracker (atomic counters per symbol)",
            "Mark-to-market engine (latest price × position)",
            "Greeks calculator (Black-Scholes / vol surface)",
            "Limit checker (pre-computed thresholds)",
            "Kill switch (hardware or OS-level order cancellation)",
        ],
    },
    {
        "title": "Multi-Venue Smart Order Router",
        "firms": ["Two Sigma", "Virtu", "Tower"],
        "requirements": [
            "Route orders to venue with best price/liquidity",
            "Comply with Reg NMS (no trade-through rule)",
            "Handle venue-specific protocols and latencies",
            "Minimize information leakage",
        ],
        "key_components": [
            "Consolidated book (BBO from all venues)",
            "Routing algorithm (price priority, then latency, then fill rate)",
            "Per-venue gateway (FIX sessions)",
            "Execution quality tracker (fill rate, slippage)",
            "IOC/FOK/ALO order type handling per venue rules",
        ],
    },
    {
        "title": "Trade Reconciliation System",
        "firms": ["Rubrik", "DE Shaw", "Point72"],
        "requirements": [
            "Match internal order state with exchange confirmations",
            "Detect missing fills, duplicates, and mismatches",
            "Run both real-time and end-of-day reconciliation",
            "Generate break reports for operations team",
        ],
        "key_components": [
            "Execution log (internal: ordered by time, indexed by order ID)",
            "Drop copy parser (exchange trade reports)",
            "Matching engine (join on execution ID or order ID + timestamp)",
            "Break detector (unmatched records after tolerance window)",
            "Alert system (pages ops on critical breaks)",
        ],
    },
]


def demo_latency_budget():
    print("=" * 70)
    print("DEMO 1: Latency Budget Calculator")
    print("=" * 70)

    calc = LatencyBudgetCalculator()
    result = calc.print_budget()

    print(f"\n  Interpretation:")
    print(f"    Mean tick-to-trade: {result['total_mean_us']}us")
    print(f"    P99 tick-to-trade:  {result['total_p99_us']}us")
    competitive = result['total_mean_us'] < 15
    print(f"    Competitive (<15us mean): {'YES' if competitive else 'NO'}")
    print()


def demo_system_design_walkthrough():
    print("=" * 70)
    print("DEMO 2: System Design Walkthrough")
    print("=" * 70)

    template = SystemDesignTemplate("Design a NASDAQ market data feed handler")
    template.add_requirement("Process ITCH 5.0 at ~300K msg/sec peak")
    template.add_requirement("Tick-to-book-update < 5us")
    template.add_requirement("A/B feed redundancy with seamless failover")
    template.add_requirement("Support 8000+ NMS symbols")

    template.add_estimate("Peak message rate", "~300K msg/sec")
    template.add_estimate("Average message size", "~40 bytes")
    template.add_estimate("Bandwidth", "~12 MB/sec (~100 Mbps)")
    template.add_estimate("Order book memory", "~8000 symbols × 20 levels × 2 sides × 16B ≈ 5 MB")

    template.add_component("DPDK NIC", "Kernel bypass, poll-mode driver", 1.5)
    template.add_component("ITCH Parser", "Binary struct overlay, zero-copy", 1.0)
    template.add_component("Order Book", "Price-level hash map, sorted for BBO", 0.8)
    template.add_component("A/B Arbiter", "Sequence-based dedup, feed health tracking", 0.3)
    template.add_component("Strategy Callback", "Function pointer / virtual dispatch", 0.1)

    template.add_tradeoff(
        "Single-threaded pipeline",
        "Multi-threaded with symbol sharding",
        "Single-threaded: lower latency, no cross-core sync. "
        "Use sharding only if throughput exceeds single-core capacity (~1M msg/sec)"
    )
    template.add_tradeoff(
        "DPDK (full bypass)",
        "AF_XDP (partial bypass)",
        "DPDK: lower latency (~1us less), but harder to debug (no tcpdump). "
        "AF_XDP: good enough for most, keeps kernel tools"
    )

    template.print_outline()
    print()


def demo_practice_problems():
    print("=" * 70)
    print("DEMO 3: Practice Problem Overview")
    print("=" * 70)

    for i, prob in enumerate(PRACTICE_PROBLEMS, 1):
        firms = ", ".join(prob["firms"])
        print(f"\n  Problem {i}: {prob['title']}  [{firms}]")
        print(f"  Requirements:")
        for r in prob["requirements"]:
            print(f"    - {r}")
        print(f"  Key components:")
        for c in prob["key_components"]:
            print(f"    - {c}")
    print()


def demo_market_data_pipeline():
    print("=" * 70)
    print("DEMO 4: Market Data Pipeline Simulation")
    print("=" * 70)

    stages = [
        ("NIC/DPDK", 1.5, 0.5),
        ("ITCH Parse", 1.0, 0.3),
        ("Book Update", 0.8, 0.2),
        ("Signal Calc", 2.0, 1.0),
        ("Risk Check", 0.5, 0.1),
        ("Order Encode", 0.7, 0.2),
        ("NIC TX", 1.5, 0.5),
    ]

    messages = [
        {"seq": 1, "type": "AddOrder", "symbol": "AAPL", "side": "B", "price": 150.25, "qty": 100},
        {"seq": 2, "type": "AddOrder", "symbol": "AAPL", "side": "S", "price": 150.30, "qty": 200},
        {"seq": 3, "type": "Execute", "symbol": "AAPL", "side": "B", "price": 150.25, "qty": 50},
        {"seq": 4, "type": "AddOrder", "symbol": "GOOG", "side": "B", "price": 140.00, "qty": 300},
        {"seq": 5, "type": "Cancel", "symbol": "AAPL", "side": "S", "price": 150.30, "qty": 200},
    ]

    print(f"  Processing {len(messages)} market data messages through pipeline:\n")

    for msg in messages:
        total_us = 0
        stage_times = []
        for name, mean, jitter in stages:
            t = max(0.1, random.gauss(mean, jitter))
            stage_times.append((name, t))
            total_us += t

        times_str = " → ".join(f"{n}({t:.1f})" for n, t in stage_times)
        print(f"  [{msg['seq']}] {msg['type']:>10} {msg['symbol']} "
              f"{msg['side']} {msg['price']}x{msg['qty']}")
        print(f"      Pipeline: {times_str}")
        print(f"      Total: {total_us:.1f}us")

    print(f"\n  Pipeline stages are sequential (single-threaded)")
    print(f"  Total latency ≈ sum of all stages")
    print(f"  Optimization: reduce any single stage to reduce total\n")


if __name__ == "__main__":
    print("=" * 70)
    print("  SYSTEM DESIGN METHODOLOGY FOR HFT INTERVIEWS")
    print("=" * 70)
    print()
    demo_latency_budget()
    demo_system_design_walkthrough()
    demo_practice_problems()
    demo_market_data_pipeline()
