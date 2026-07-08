"""
=============================================================================
Day 4 — Availability, Latency & Throughput
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google, Stripe — the reliability vocabulary a
senior engineer is expected to wield precisely.

"Highly available", "low latency", "high throughput" are the adjectives every
candidate uses and few can quantify. This lesson makes them NUMBERS: how the
nines multiply and divide across a topology, why the p99 (not the average) is
the number that matters, and how Little's Law ties arrival rate, concurrency,
and latency together. The gotcha interviewers probe: candidates who quote "five
nines" without knowing it means ~5 minutes of downtime a YEAR, or who optimize
the average while the tail (p99) is what users actually feel.

Everything here is a RUNNABLE CALCULATOR with asserts.

-----------------------------------------------------------------------------
THE NINES (availability = fraction of time the system is up)
-----------------------------------------------------------------------------
    Availability   "nines"   Downtime / year     Downtime / day
    90%            one nine   ~36.5 days           ~2.4 hours
    99%            two nines  ~3.65 days            ~14.4 min
    99.9%          three      ~8.76 hours           ~1.44 min
    99.99%         four       ~52.6 min            ~8.6 sec
    99.999%        five       ~5.26 min            ~0.86 sec

-----------------------------------------------------------------------------
SERIAL vs REDUNDANT (how availability composes)
-----------------------------------------------------------------------------
SERIAL dependency (a request needs ALL of them; failure of any = failure):
    A_total = A1 * A2 * ... * An        (availabilities MULTIPLY -> go DOWN)
    Three 99.9% services in series -> 0.999^3 ~= 99.7%. More hops = less uptime.

REDUNDANT / parallel (any ONE surviving keeps you up):
    A_total = 1 - (1-A1) * (1-A2) * ... (UNavailabilities multiply -> go UP)
    Two 99% replicas in parallel -> 1 - 0.01^2 = 99.99%. Redundancy adds nines.

    serial:   [A]--[B]--[C]     you're up only if A AND B AND C are up
    parallel: [A]
              [B]   you're up if A OR B is up (a load balancer picks a live one)

-----------------------------------------------------------------------------
SLA / SLO / SLI (don't mix these up — interviewers check)
-----------------------------------------------------------------------------
    SLI = Indicator: the measured number (e.g. "99.95% of reads < 200 ms").
    SLO = Objective: your internal TARGET for the SLI (e.g. "99.9% availability").
    SLA = Agreement: the CONTRACT with the customer + penalty if the SLO is
          missed. Rule: SLA < SLO (promise less than you target, so you have
          headroom before you owe refunds).

-----------------------------------------------------------------------------
TAIL LATENCY (p50 / p99 / p99.9)
-----------------------------------------------------------------------------
p99 = the value 99% of requests come in UNDER (1 in 100 is slower). The average
hides the tail; users and downstream fan-out feel the tail. If one page makes
100 backend calls and each has a p99 of 100 ms, the chance the WHOLE page dodges
that tail is 0.99^100 ~= 37% — so most page loads hit at least one slow call.
This is why tail latency dominates at fan-out scale.

-----------------------------------------------------------------------------
THROUGHPUT & LITTLE'S LAW
-----------------------------------------------------------------------------
Throughput = requests completed per second (capacity), distinct from latency
(time per request). Little's Law ties them together for any stable system:

    L = lambda * W
    (avg concurrency) = (arrival rate) * (avg time in system)

Rearranged: the concurrency you must support = QPS * latency. At 10K QPS with a
100 ms service time you have ~1,000 requests in flight at once — that sizes your
thread pool / connection pool. Cut latency and you cut required concurrency for
the same throughput.
=============================================================================
"""

from __future__ import annotations

import math

SECONDS_PER_YEAR = 365 * 24 * 3600
SECONDS_PER_DAY = 24 * 3600


# --- The nines ---------------------------------------------------------------

def downtime_seconds_per_year(availability: float) -> float:
    """Downtime per year (seconds) for a given availability fraction (0..1)."""
    if not 0.0 <= availability <= 1.0:
        raise ValueError("availability is a fraction in [0, 1]")
    return (1.0 - availability) * SECONDS_PER_YEAR


def nines(availability: float) -> float:
    """How many 'nines' an availability represents: -log10(1 - A).

    99% -> 2.0, 99.9% -> 3.0, 99.999% -> 5.0.
    """
    unavail = 1.0 - availability
    if unavail <= 0:
        return math.inf
    return -math.log10(unavail)


# --- Composing availability across a topology --------------------------------

def serial_availability(*components: float) -> float:
    """A request needs ALL components -> availabilities MULTIPLY (goes down)."""
    total = 1.0
    for a in components:
        total *= a
    return total


def redundant_availability(*components: float) -> float:
    """Any ONE survivor keeps you up -> UNavailabilities multiply (goes up)."""
    fail = 1.0
    for a in components:
        fail *= (1.0 - a)
    return 1.0 - fail


# --- SLA / SLO / SLI sanity ---------------------------------------------------

def sla_is_safe(sla_target: float, slo_target: float) -> bool:
    """A sane contract promises LESS than you internally target: SLA <= SLO."""
    return sla_target <= slo_target


# --- Tail latency ------------------------------------------------------------

def percentile(samples: list[float], p: float) -> float:
    """The p-th percentile (p in [0,100]) via nearest-rank on sorted samples."""
    if not samples:
        raise ValueError("no samples")
    if not 0 <= p <= 100:
        raise ValueError("p must be in [0, 100]")
    ordered = sorted(samples)
    rank = math.ceil(p / 100 * len(ordered))
    idx = min(max(rank - 1, 0), len(ordered) - 1)
    return ordered[idx]


def prob_all_fast(p99_hit_prob: float, fanout: int) -> float:
    """Probability a request making `fanout` calls dodges the tail on ALL of them.

    If each call is 'fast' (under p99) with prob `p99_hit_prob`, all-fast is
    p^fanout. Shows why tail latency dominates under fan-out.
    """
    return p99_hit_prob ** fanout


# --- Throughput & Little's Law ------------------------------------------------

def littles_law_concurrency(arrival_rate_qps: float, avg_latency_s: float) -> float:
    """L = lambda * W : average number of in-flight requests (concurrency)."""
    return arrival_rate_qps * avg_latency_s


def littles_law_throughput(concurrency: float, avg_latency_s: float) -> float:
    """lambda = L / W : max throughput given a concurrency cap and latency.

    If you can only hold `concurrency` requests in flight and each takes
    `avg_latency_s`, this is the QPS ceiling. Cutting latency lifts the ceiling.
    """
    if avg_latency_s <= 0:
        raise ValueError("latency must be positive")
    return concurrency / avg_latency_s


# --- Demos -------------------------------------------------------------------

def demo_the_nines() -> None:
    print("Demo 1: the nines -> real downtime")
    for a in (0.99, 0.999, 0.9999, 0.99999):
        dt_year = downtime_seconds_per_year(a)
        print(f"    {a*100:.3f}% ({nines(a):.0f} nines) -> "
              f"{dt_year/60:,.1f} min/yr  ({dt_year/SECONDS_PER_YEAR*SECONDS_PER_DAY:,.1f} s/day)")
    # Five nines is famously ~5.26 minutes per year.
    assert abs(downtime_seconds_per_year(0.99999) / 60 - 5.26) < 0.1
    assert abs(nines(0.999) - 3.0) < 1e-9


def demo_serial_hurts() -> None:
    print("\nDemo 2: SERIAL dependencies MULTIPLY (more hops = less uptime)")
    one = 0.999
    chain = serial_availability(one, one, one)
    print(f"    three 99.9% services in series -> {chain*100:.4f}% "
          f"({nines(chain):.2f} nines)")
    # Serial is strictly worse than the weakest link.
    assert chain < one
    assert abs(chain - 0.999 ** 3) < 1e-12


def demo_redundancy_adds_nines() -> None:
    print("\nDemo 3: REDUNDANCY adds nines (any one survivor keeps you up)")
    single = 0.99
    pair = redundant_availability(single, single)
    triple = redundant_availability(single, single, single)
    print(f"    one 99%   replica      -> {single*100:.2f}%  ({nines(single):.1f} nines)")
    print(f"    two 99%   in parallel  -> {pair*100:.4f}%  ({nines(pair):.1f} nines)")
    print(f"    three 99% in parallel  -> {triple*100:.6f}%  ({nines(triple):.1f} nines)")
    # Two 99% replicas -> 99.99% (four nines).
    assert abs(pair - 0.9999) < 1e-9
    assert triple > pair > single


def demo_sla_slo_sli() -> None:
    print("\nDemo 4: SLA < SLO (promise less than you target)")
    slo = 0.999          # internal target
    good_sla = 0.995     # what you contract to customers
    bad_sla = 0.9999     # promising MORE than you target = trouble
    print(f"    SLO={slo*100:.2f}%  SLA={good_sla*100:.2f}%  safe? "
          f"{sla_is_safe(good_sla, slo)}")
    print(f"    SLO={slo*100:.2f}%  SLA={bad_sla*100:.2f}% safe? "
          f"{sla_is_safe(bad_sla, slo)}")
    assert sla_is_safe(good_sla, slo)
    assert not sla_is_safe(bad_sla, slo)


def demo_tail_latency() -> None:
    print("\nDemo 5: the p99 is the number that matters, not the average")
    # 100 requests: 95 fast at 10ms, 4 at 200ms, 1 at 1000ms.
    samples = [10.0] * 95 + [200.0] * 4 + [1000.0]
    avg = sum(samples) / len(samples)
    p50 = percentile(samples, 50)
    p99 = percentile(samples, 99)
    print(f"    avg={avg:.0f} ms, p50={p50:.0f} ms, p99={p99:.0f} ms  "
          f"(avg hides the tail)")
    assert p50 == 10.0 and p99 == 200.0
    # Fan-out: 100 calls each 99% likely to be fast -> most pages hit a slow one.
    all_fast = prob_all_fast(0.99, 100)
    print(f"    a page of 100 calls, each 99% fast -> all-fast only "
          f"{all_fast:.0%} of the time")
    assert all_fast < 0.40          # ~37%: the tail dominates at fan-out


def demo_littles_law() -> None:
    print("\nDemo 6: Little's Law ties QPS, latency, and concurrency")
    qps = 10_000
    latency = 0.100                 # 100 ms
    concurrency = littles_law_concurrency(qps, latency)
    print(f"    L = lambda*W = {qps:,} QPS * {latency*1000:.0f} ms "
          f"= {concurrency:,.0f} requests in flight")
    assert concurrency == 1000
    # Halving latency halves the concurrency needed for the same throughput.
    faster = littles_law_concurrency(qps, latency / 2)
    print(f"    halve latency -> {faster:,.0f} in flight (half the pool needed)")
    assert faster == concurrency / 2
    # Inverse view: a 500-slot pool at 50 ms caps throughput at 10K QPS.
    ceiling = littles_law_throughput(500, 0.050)
    print(f"    a 500-slot pool at 50 ms latency caps out at {ceiling:,.0f} QPS")
    assert ceiling == 10_000


def main() -> None:
    demo_the_nines()
    demo_serial_hurts()
    demo_redundancy_adds_nines()
    demo_sla_slo_sli()
    demo_tail_latency()
    demo_littles_law()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The nines are downtime you can quote: 99.9% ~ 8.8 h/yr, 99.99% ~ 53 min/yr,
#   99.999% ~ 5 min/yr. Each extra nine is ~10x less downtime and much more cost.
# - Availability COMPOSES: serial dependencies multiply (0.999^3 ~ 99.7%, so every
#   hop costs you), redundant paths multiply UNavailability (two 99% -> 99.99%,
#   so replication adds nines). Fewer serial hops + more parallel redundancy.
# - SLI (measured) < SLO (your target) and SLA (the contract) < SLO — always
#   promise the customer less than you internally aim for, to keep headroom.
# - Optimize the TAIL, not the average: p99/p99.9 is what users feel, and under
#   fan-out (100 calls) even a rare tail becomes the common case (0.99^100 ~ 37%).
# - Throughput (QPS) is capacity; latency (W) is time-per-request — different
#   axes. Little's Law L = lambda*W links them: concurrency = QPS * latency.
# - Use Little's Law to size pools: 10K QPS * 100 ms = 1,000 in flight. Cut
#   latency and you cut the concurrency (threads/connections) you must provision.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jeffrey Dean & Luiz André Barroso, "The Tail at Scale" (2013, CACM 56(2))
#   — why the p99, not the mean, is the latency users feel, and how to tolerate
#   tail variability under fan-out —
#   https://www.barroso.org/publications/TheTailAtScale.pdf
# - Google SRE Book, ch.4 "Service Level Objectives" — SLI vs SLO vs SLA and
#   error budgets, defined precisely —
#   https://sre.google/sre-book/service-level-objectives/
# - John D. C. Little, "Little's Law as Viewed on Its 50th Anniversary" (2011,
#   Operations Research 59(3)) — the formal L = λW, its proof and where it
#   holds, by Little himself —
#   https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf
# =============================================================================
