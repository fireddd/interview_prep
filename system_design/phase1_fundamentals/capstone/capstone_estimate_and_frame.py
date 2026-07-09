"""
=============================================================================
CAPSTONE — Framing & Sizing a URL Shortener (the 7-step method, with the math)
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google, Meta, Stripe (the canonical warm-up
system-design question, and the one where estimation earns or loses you points).

This capstone ties Phase 1 together by taking ONE small service — a URL
shortener ("shorten a long URL, redirect the short one") — through the 7-step
frame from Day 1, and BACKING each hand-wave with a runnable calculator:

  - CAPACITY ESTIMATION (Day 2): DAU -> QPS -> storage/year -> bandwidth, every
    number asserted against arithmetic written in the comments.
  - AVAILABILITY MATH (Day 4): how nines MULTIPLY down a serial chain and how
    redundancy MULTIPLIES the failure probability down instead — asserted.
  - LATENCY BUDGET (Day 4): the serial hops of one request must sum inside the
    SLO; adding one hop blows it — asserted both ways.
  - TAIL LATENCY UNDER FAN-OUT (Day 4): why one slow shard out of N dominates a
    scatter-gather's p99, and why p99 != average — asserted.
  - BUILDING-BLOCK SELECTION (Day 3): a tiny requirement -> component map.

Everything is an IN-PROCESS MODEL of the *method and the math*, not a running
shortener. Deterministic, stdlib only, side-effect-free import, exits 0.

=============================================================================
STEP 1 — FUNCTIONAL REQUIREMENTS  (what it DOES; agree scope out loud)
=============================================================================
- shorten(long_url) -> short_code       : create a short alias for a long URL.
- redirect(short_code) -> long_url      : resolve the alias (HTTP 301/302).
- (in scope)  custom aliases, expiry TTL.
- (OUT of scope, say so) analytics/click-tracking, user accounts, edit/delete.

=============================================================================
STEP 2 — NON-FUNCTIONAL REQUIREMENTS  (how WELL — the "-ilities")
=============================================================================
- READ-HEAVY: redirects >> creates (~100:1). Redirect must be O(1) and fast.
- Low latency: redirect < ~200 ms p99 (a click should feel instant).
- High availability > strong consistency: a redirect being served is worth more
  than a just-created link being globally visible in the same millisecond.
- Durable mappings (a short code must never resolve to the WRONG URL).

=============================================================================
STEP 3 — CAPACITY ESTIMATION  (numbers pick the architecture; see estimate())
=============================================================================
- 100M DAU. Each does ~10 redirects/day => 1B reads/day => ~11,600 QPS avg,
  ~5x peak => ~58,000 redirects/sec.
- Creates: ~0.1/user/day => 10M writes/day => ~116 QPS. => read:write ~= 100:1.
  DECISION: reads dominate -> serve redirects from a CACHE + read replicas; the
  write path can be a single modest primary.
- Storage: 10M new links/day * 500 B/row * 365 * 3 (replication) ~= 5.5 TB/yr.
  DECISION: this is small — a single sharded KV store holds years of links; the
  key IS the short code (point lookups), so a KV/SQL-by-PK store fits.
- Key space: a 7-char base62 code = 62^7 ~= 3.5 * 10^12 codes — decades of runway
  at 10M/day. DECISION: hash-or-counter -> base62, no coordination needed.
- Bandwidth: ~11,600 reads/s * 500 B ~= 5.8 MB/s egress — trivial; the redirect
  body is tiny. The COST is request rate, not bytes -> cache, don't fat-pipe.

=============================================================================
STEP 4 — API
=============================================================================
- POST /urls        {long_url, ttl?}      -> {short_code}
- GET  /{code}                            -> 301 Location: <long_url>

=============================================================================
STEP 5 — DATA MODEL  (access pattern picks the store)
=============================================================================
links:  short_code (PK) | long_url | created_ts | expires_ts
  Only access pattern is point lookup BY short_code -> a KV store or a SQL table
  keyed by short_code. No range scans, no joins => sharding by short_code is
  trivial and every read is a single-key GET.

=============================================================================
STEP 6 — HIGH-LEVEL DESIGN
=============================================================================
                         (writes: ~116 QPS)
   [Client] ─POST─▶ [ API / L7 LB ] ─▶ [ Shorten svc ] ─▶ [ id/base62 ] ─▶ [ Primary DB ]
                                                                                 │
                                                                          async replicate
                                                                                 ▼
   [Client] ─GET──▶ [ API / L7 LB ] ─▶ [ Redirect svc ] ─▶ [ Cache ] ─miss─▶ [ Read replicas ]
                         (reads: ~58k QPS peak)               (hot codes)      (sharded by code)
                                                                 │
                                                              301 hit
                         [ CDN / edge ]  caches very hot codes closest to users.

=============================================================================
STEP 7 — DEEP DIVE & BOTTLENECKS  (all exercised by the runnable core below)
=============================================================================
- AVAILABILITY: the redirect path is a serial chain (LB -> svc -> cache -> DB).
  Each hop's nines MULTIPLY, so more hops = LESS uptime; the fix is redundancy
  (parallel replicas) whose failure probabilities multiply DOWN. Proven below.
- LATENCY: the redirect must fit a budget across its serial hops; one extra hop
  (e.g. a synchronous cross-region call) can blow the SLO. Proven below.
- TAIL AT FAN-OUT: if a redirect ever scatter-gathers across N shards, its p99
  is the SLOWEST shard's latency, not the average — proven below.

`main()` runs the estimation, the availability/latency/tail math, and the
building-block selector, asserting every printed claim.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

SECONDS_PER_DAY = 86_400
DAYS_PER_YEAR = 365


# --- Step 3: capacity estimation (Day 2) -------------------------------------

def daily_to_qps(daily_requests: float) -> float:
    """Average QPS = daily requests / 86,400. The one identity to memorize:
    86,400 requests/day == exactly 1 QPS."""
    return daily_requests / SECONDS_PER_DAY


def peak_qps(avg_qps: float, peak_factor: float) -> float:
    """Traffic is bursty; size for the PEAK, not the average. Peak factor is
    usually 2-10x depending on how spiky the diurnal/event pattern is."""
    return avg_qps * peak_factor


def storage_bytes_per_year(writes_per_day: float, bytes_per_row: int,
                           replication: int) -> float:
    """rows/day * bytes/row * days * replication. The replication factor (x3 is
    typical) is the part candidates forget."""
    return writes_per_day * bytes_per_row * DAYS_PER_YEAR * replication


def egress_bytes_per_sec(read_qps: float, bytes_per_response: int) -> float:
    """Bandwidth = request rate * response size. For a shortener the response
    (a redirect header) is tiny, so the pipe is cheap; the RATE is the cost."""
    return read_qps * bytes_per_response


@dataclass
class Estimate:
    read_qps: float
    write_qps: float
    read_write_ratio: float
    peak_read_qps: float
    storage_tb_per_year: float
    egress_mb_per_sec: float


def estimate(dau: int = 100_000_000, redirects_per_user_per_day: float = 10.0,
             creates_per_user_per_day: float = 0.1, bytes_per_row: int = 500,
             bytes_per_response: int = 500, replication: int = 3,
             peak_factor: float = 5.0) -> Estimate:
    """Turn product numbers into the rates + sizes that drive every later
    decision (cache? replicas? shard? CDN?)."""
    reads_per_day = dau * redirects_per_user_per_day
    writes_per_day = dau * creates_per_user_per_day
    read_qps = daily_to_qps(reads_per_day)
    write_qps = daily_to_qps(writes_per_day)
    return Estimate(
        read_qps=read_qps,
        write_qps=write_qps,
        read_write_ratio=read_qps / write_qps,
        peak_read_qps=peak_qps(read_qps, peak_factor),
        storage_tb_per_year=storage_bytes_per_year(
            writes_per_day, bytes_per_row, replication) / 1e12,
        egress_mb_per_sec=egress_bytes_per_sec(read_qps, bytes_per_response) / 1e6,
    )


# --- Step 7a: availability math (Day 4) --------------------------------------

def availability_series(components: List[float]) -> float:
    """A serial chain is up only if EVERY component is up => availabilities
    MULTIPLY. More hops -> strictly lower total availability."""
    total = 1.0
    for a in components:
        total *= a
    return total


def availability_parallel(replicas: List[float]) -> float:
    """Redundant replicas: up if ANY one survives => the UNavailabilities
    multiply, driving total availability UP (redundancy adds nines)."""
    down = 1.0
    for a in replicas:
        down *= (1.0 - a)
    return 1.0 - down


# --- Step 7b: latency budget (Day 4) -----------------------------------------

def fits_slo(hops_ms: Dict[str, float], slo_ms: float) -> bool:
    """Serial hops add up: a request's latency is the SUM of its sequential
    hops. It meets the SLO only if that sum is within budget."""
    return sum(hops_ms.values()) <= slo_ms


# --- Step 7c: tail latency under fan-out (Day 4) -----------------------------

def prob_any_slow(p_slow: float, fan_out: int) -> float:
    """P(at least one of N independent shards is slow) = 1 - (1-p)^N. Grows fast
    with N: this is why tail latency dominates a scatter-gather."""
    return 1.0 - (1.0 - p_slow) ** fan_out


def scatter_gather_latency(shard_latencies_ms: List[float]) -> float:
    """A scatter-gather waits for the SLOWEST shard (it must gather ALL results),
    so its latency is the max — dominated by the tail, not the average."""
    return max(shard_latencies_ms)


# --- Step 3/6: building-block selector (Day 3) -------------------------------

_BLOCK_FOR_REQUIREMENT: Dict[str, str] = {
    "serve hot reads with low latency": "Cache",
    "spread traffic across a stateless app tier": "Load Balancer",
    "serve static assets close to users": "CDN",
    "decouple producers and absorb write bursts": "Message Queue",
    "full-text / faceted search the DB is bad at": "Search index",
    "locks, leader election, config": "Coordination service",
    "big immutable objects (images, backups)": "Blob store",
}


def select_block(requirement: str) -> str:
    """Map a requirement to the ONE primitive you reach for. Being able to name
    the block AND its tradeoff on demand is what lets you compose on the fly."""
    return _BLOCK_FOR_REQUIREMENT[requirement]


# --- Demos: prove every claim in the frame -----------------------------------

def demo_estimation_drives_design() -> None:
    print("Demo 1: capacity estimation (DAU -> QPS -> storage -> bandwidth)")
    # The identity: 86,400 requests/day is EXACTLY 1 QPS.
    assert daily_to_qps(86_400) == 1.0

    est = estimate()
    # 100M DAU * 10 redirects = 1e9 reads/day; 1e9 / 86,400 ~= 11,574 QPS.
    assert abs(est.read_qps - 11_574.07) < 1.0, est.read_qps
    # 100M DAU * 0.1 creates = 1e7 writes/day; 1e7 / 86,400 ~= 115.7 QPS.
    assert abs(est.write_qps - 115.74) < 0.1, est.write_qps
    # read:write ~= 100:1 -> reads dominate -> cache + replicas.
    assert abs(est.read_write_ratio - 100.0) < 0.5, est.read_write_ratio
    # peak = avg * 5 ~= 57,870 QPS.
    assert abs(est.peak_read_qps - est.read_qps * 5) < 1e-6
    assert abs(est.peak_read_qps - 57_870.4) < 2.0, est.peak_read_qps
    # storage: 1e7/day * 500 B * 365 * 3 = 5.475e12 B = 5.475 TB/yr.
    assert abs(est.storage_tb_per_year - 5.475) < 0.001, est.storage_tb_per_year
    # egress: 11,574 QPS * 500 B ~= 5.79 MB/s.
    assert abs(est.egress_mb_per_sec - 5.787) < 0.01, est.egress_mb_per_sec
    print(f"  reads~{est.read_qps:,.0f} QPS (peak~{est.peak_read_qps:,.0f}), "
          f"writes~{est.write_qps:,.0f} QPS, read:write~{est.read_write_ratio:.0f}:1")
    print(f"  storage~{est.storage_tb_per_year:.2f} TB/yr, "
          f"egress~{est.egress_mb_per_sec:.2f} MB/s")
    print("[ok] numbers => cache + read replicas + single modest write primary")


def demo_availability_series_vs_parallel() -> None:
    print("Demo 2: availability math — series multiplies DOWN, redundancy UP")
    # Three 99.9% services in SERIES: 0.999^3 = 0.997002999 ~= 99.7%.
    chain = availability_series([0.999, 0.999, 0.999])
    assert abs(chain - 0.997003) < 1e-6, chain
    # The chain is WORSE than any single component (0.999).
    assert chain < 0.999
    # Two redundant 99.9% replicas in PARALLEL: 1 - 0.001^2 = 0.999999.
    pair = availability_parallel([0.999, 0.999])
    assert abs(pair - 0.999999) < 1e-9, pair
    # Redundancy is BETTER than a single replica; ~4 extra nines here.
    assert pair > 0.99999
    print(f"  3x 99.9% in series  = {chain:.6f}  (~99.7%, worse than one hop)")
    print(f"  2x 99.9% in parallel= {pair:.6f}  (~99.9999%, redundancy adds nines)")
    print("[ok] add hops -> lose nines; add redundancy -> gain nines")


def demo_latency_budget() -> None:
    print("Demo 3: latency budget — serial hops must sum inside the SLO")
    slo_ms = 200.0
    hops = {                          # the redirect path, hop by hop
        "lb": 1.0,
        "api_gateway": 3.0,
        "auth": 15.0,
        "redirect_svc": 25.0,
        "cache_lookup": 2.0,
        "db_on_miss": 30.0,
        "serialize_response": 10.0,
    }
    # Sum = 86 ms <= 200 ms SLO: fits.
    assert sum(hops.values()) == 86.0
    assert fits_slo(hops, slo_ms)
    # Add ONE synchronous cross-region hop (~150 ms) -> 236 ms > 200 ms: breaks.
    with_cross_region = dict(hops, cross_region_call=150.0)
    assert sum(with_cross_region.values()) == 236.0
    assert not fits_slo(with_cross_region, slo_ms)
    print(f"  serial hops sum = {sum(hops.values()):.0f} ms <= {slo_ms:.0f} ms SLO -> OK")
    print(f"  + one 150 ms cross-region hop = "
          f"{sum(with_cross_region.values()):.0f} ms > {slo_ms:.0f} ms -> SLO BROKEN")
    print("[ok] one extra serial hop can blow the whole budget")


def demo_tail_latency_under_fanout() -> None:
    print("Demo 4: tail latency under fan-out — the slowest shard dominates")
    # P(at least one slow) = 1 - (1-p)^N. Even a 1%-slow shard, fanned to N=100:
    #   1 - 0.99^100 ~= 0.634 -> >60% of scatter-gather requests hit a slow shard.
    p = 0.01
    assert abs(prob_any_slow(p, 100) - 0.6340) < 0.001, prob_any_slow(p, 100)
    assert prob_any_slow(p, 100) > 0.60
    # It grows fast and monotonically with the fan-out N.
    assert prob_any_slow(p, 1) < prob_any_slow(p, 10) < prob_any_slow(p, 100)
    assert abs(prob_any_slow(p, 1) - 0.01) < 1e-9      # N=1 -> just p
    # p99 != average: 99 fast shards at 10 ms, ONE slow shard at 500 ms.
    latencies = [10.0] * 99 + [500.0]
    average = sum(latencies) / len(latencies)          # (990 + 500)/100 = 14.9 ms
    gathered = scatter_gather_latency(latencies)        # max = 500 ms
    assert abs(average - 14.9) < 1e-9, average
    assert gathered == 500.0
    # The request feels the tail (500 ms), ~33x the average (14.9 ms).
    assert gathered > 30 * average
    print(f"  p_slow={p}, N=100 -> P(any slow) = {prob_any_slow(p, 100):.3f} "
          f"(>60% of requests)")
    print(f"  scatter-gather latency = {gathered:.0f} ms (max), "
          f"but average shard = {average:.1f} ms  -> p99 != average")
    print("[ok] one slow shard of N dominates the fan-out p99")


def demo_building_block_selector() -> None:
    print("Demo 5: building-block selection (requirement -> the ONE primitive)")
    assert select_block("serve hot reads with low latency") == "Cache"
    assert select_block("spread traffic across a stateless app tier") == "Load Balancer"
    assert select_block("serve static assets close to users") == "CDN"
    assert select_block("decouple producers and absorb write bursts") == "Message Queue"
    assert select_block("full-text / faceted search the DB is bad at") == "Search index"
    for requirement, block in _BLOCK_FOR_REQUIREMENT.items():
        print(f"  - {requirement:<44} -> {block}")
    print("[ok] every requirement maps to a nameable building block")


def main() -> None:
    print("=== CAPSTONE: framing & sizing a URL shortener (Phase 1) ===\n")
    demo_estimation_drives_design()
    print()
    demo_availability_series_vs_parallel()
    print()
    demo_latency_budget()
    print()
    demo_tail_latency_under_fanout()
    print()
    demo_building_block_selector()
    print("\nAll capstone demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Run the 7-step SCRIPT every time: requirements -> non-functionals ->
#   ESTIMATE -> API -> data model -> HLD -> deep dive. Estimation comes before
#   architecture because the numbers pick the architecture, not the other way.
# - The shortener's ~100:1 read:write skew (derived, not guessed) is what forces
#   cache + read replicas while the write path stays a single modest primary;
#   ~5.5 TB/yr and 62^7 codes prove storage and key space are non-issues.
# - Availability COMPOSES: a serial chain multiplies down (three 99.9% hops =
#   99.7%, worse than any one), while redundant replicas multiply the FAILURE
#   probability down (two 99.9% = 99.9999%). More hops lose nines; redundancy
#   adds them.
# - A latency SLO is a BUDGET across serial hops: they sum, and one extra
#   synchronous hop (a cross-region call) can blow it — which is why you never
#   put a 150 ms hop on a hot path.
# - Tail latency dominates at fan-out: P(any of N slow) = 1-(1-p)^N grows fast
#   (p=1%, N=100 -> 63%), and a scatter-gather waits for the SLOWEST shard, so
#   its p99 is the tail, NOT the average. Optimize p99, not the mean.
# - Every requirement maps to a named building block with a known tradeoff;
#   composing them fluently is the difference between designing and flailing.
# =============================================================================
