"""
=============================================================================
Day 2 — Back-of-Envelope Estimation ⭐
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google, Meta, Stripe — asked in nearly every
system-design round, often as the make-or-break moment.

Estimation is the step that separates people who've *run* systems from people
who've only read about them. You will be asked "how many servers?", "how much
storage?", "does this fit in memory?", and the interviewer is not looking for a
precise answer — they're looking for a defensible one, computed out loud in
round numbers, in under two minutes. Get comfortable multiplying and dividing by
powers of ten and two on paper.

This file is a set of RUNNABLE CALCULATORS. Every rule of thumb below is a
function with asserts, so the arithmetic is executed, not just recited.

-----------------------------------------------------------------------------
THE NUMBERS TO MEMORIZE
-----------------------------------------------------------------------------
Time:
    1 day        = 86,400 seconds   (~10^5; "100k seconds a day" is the trick)
    1 month      ~ 2.5M seconds     (30 * 86400)
    1 year       ~ 31.5M seconds

Powers of two (for data sizes — bytes double, not ten-fold):
    2^10 = 1 KB (~ 1 thousand)
    2^20 = 1 MB (~ 1 million)
    2^30 = 1 GB (~ 1 billion)
    2^40 = 1 TB (~ 1 trillion)
    2^50 = 1 PB
    So: a value with N bits of address space = 2^N distinct values. A 6-char
    base62 code = 62^6 ~= 5.6 * 10^10 ~= 56 billion codes.

Typical object sizes (order-of-magnitude, for storage math):
    a char / ASCII byte          1 B
    a URL / short text field    ~500 B  (row with metadata)
    a tweet / chat message      ~1 KB
    a thumbnail                 ~10 KB
    a web page (HTML)          ~100 KB
    a photo (compressed)         ~1 MB
    a minute of video          ~10-50 MB

-----------------------------------------------------------------------------
LATENCY NUMBERS EVERY PROGRAMMER SHOULD KNOW (Jeff Dean's table, rounded)
-----------------------------------------------------------------------------
    L1 cache reference                     ~0.5 ns
    Branch mispredict                        ~5 ns
    L2 cache reference                       ~7 ns
    Mutex lock/unlock                       ~25 ns
    Main memory (RAM) reference            ~100 ns
    Compress 1 KB (fast)                  ~3,000 ns  (3 us)
    Send 1 KB over 1 Gbps network        ~10,000 ns  (10 us)
    Read 1 MB sequentially from RAM      ~250,000 ns  (250 us)
    Round trip within same datacenter    ~500,000 ns  (500 us)
    Read 1 MB sequentially from SSD    ~1,000,000 ns  (1 ms)
    Disk seek (spinning)              ~10,000,000 ns  (10 ms)
    Read 1 MB sequentially from disk  ~20,000,000 ns  (20 ms)
    Packet CA->Netherlands->CA       ~150,000,000 ns  (150 ms)

The two facts that decide most designs:
    - RAM is ~100x-1000x faster than SSD, which is ~10x-100x faster than a disk
      seek. This is WHY caches exist.
    - A cross-region / intercontinental round trip (~150 ms) dwarfs everything
      local. This is WHY you don't make a synchronous call across regions on a
      hot path.

-----------------------------------------------------------------------------
THE ESTIMATION RECIPE
-----------------------------------------------------------------------------
  1. QPS: daily requests / 86,400. Then PEAK = average * a peak factor (2-10x).
  2. Storage: rows * bytes/row * retention. Add a replication factor (x3).
  3. Bandwidth: QPS * bytes/response (egress) — the number that sizes your pipe.
  4. Memory: hot-set size — can the working set (e.g. 20% of keys) fit in RAM?
  5. Sanity-check against the machine: a box does ~10K-100K simple QPS, holds
     ~100s of GB RAM, ~TBs of SSD. Divide the requirement by the box to get a
     rough server count.
=============================================================================
"""

from __future__ import annotations

SECONDS_PER_DAY = 86_400
SECONDS_PER_MONTH = 30 * SECONDS_PER_DAY          # ~2.59M
SECONDS_PER_YEAR = 365 * SECONDS_PER_DAY          # ~31.5M


# --- QPS ---------------------------------------------------------------------

def daily_to_qps(daily_requests: float) -> float:
    """Average QPS from a daily request count: daily / 86,400.

    The single most-used estimation primitive. The harness imports THIS
    function by name, so keep the signature and behaviour stable.
    """
    return daily_requests / SECONDS_PER_DAY


def peak_qps(average_qps: float, peak_factor: float = 3.0) -> float:
    """Peak QPS = average * a peak factor. Traffic is bursty; you size for peak.

    A common rule of thumb is 2-10x. Default 3x is a reasonable midpoint for a
    consumer service with a daily usage curve. State your factor out loud.
    """
    if peak_factor < 1.0:
        raise ValueError("peak is never below average")
    return average_qps * peak_factor


def monthly_to_qps(monthly_requests: float) -> float:
    """Average QPS from a monthly count (many prompts give you monthly totals)."""
    return monthly_requests / SECONDS_PER_MONTH


# --- Storage -----------------------------------------------------------------

def storage_bytes(rows: int, bytes_per_row: int, replication: int = 1) -> int:
    """Total stored bytes = rows * bytes/row * replication factor.

    Replication defaults to 1 (logical size). Multiply by 3 for the classic
    3-replica durability story when you're sizing physical disk.
    """
    if replication < 1:
        raise ValueError("replication factor must be >= 1")
    return rows * bytes_per_row * replication


def rows_over_retention(rows_per_day: float, retention_days: int) -> int:
    """How many rows accumulate over a retention window (for storage sizing)."""
    return int(rows_per_day * retention_days)


# --- Bandwidth ---------------------------------------------------------------

def bandwidth_bytes_per_sec(qps: float, bytes_per_response: int) -> float:
    """Egress bandwidth = QPS * bytes/response. Sizes your network pipe/CDN."""
    return qps * bytes_per_response


# --- Powers of two / humanization -------------------------------------------

def bytes_to_human(n: float) -> str:
    """Powers-of-TWO humanization (1 KB = 1024 B). Data sizes are binary."""
    step = 1024.0
    val = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if val < step or unit == "PB":
            return f"{val:,.2f} {unit}"
        val /= step
    return f"{val:,.2f} PB"


def power_of_two(exp: int) -> int:
    """2^exp — the address-space / distinct-values calculator."""
    return 1 << exp


def base_n_space(alphabet_size: int, length: int) -> int:
    """How many distinct codes an `alphabet_size`-symbol, `length`-char id has.

    e.g. base62 (a-zA-Z0-9), length 6 -> 62^6. Sizes short-code / id schemes.
    """
    return alphabet_size ** length


# --- Latency reference (the numbers, as data you can query) ------------------

# nanoseconds — the rounded "numbers every programmer should know".
LATENCY_NS = {
    "l1_cache": 0.5,
    "branch_mispredict": 5,
    "l2_cache": 7,
    "mutex_lock_unlock": 25,
    "main_memory": 100,
    "compress_1kb": 3_000,
    "send_1kb_1gbps": 10_000,
    "read_1mb_ram": 250_000,
    "datacenter_roundtrip": 500_000,
    "read_1mb_ssd": 1_000_000,
    "disk_seek": 10_000_000,
    "read_1mb_disk": 20_000_000,
    "roundtrip_ca_netherlands": 150_000_000,
}


def latency_ratio(faster: str, slower: str) -> float:
    """How many times slower `slower` is than `faster` (the intuition builder)."""
    return LATENCY_NS[slower] / LATENCY_NS[faster]


# --- Demos -------------------------------------------------------------------

def demo_qps_basics() -> None:
    print("Demo 1: QPS from daily volume, then peak")
    # 86,400 requests/day is exactly 1 QPS (the anchor everyone should know).
    assert abs(daily_to_qps(86_400) - 1.0) < 1e-9
    # 1 billion requests/day.
    avg = daily_to_qps(1_000_000_000)
    pk = peak_qps(avg, peak_factor=3)
    print(f"    1B req/day  -> avg {avg:,.0f} QPS, peak(3x) {pk:,.0f} QPS")
    assert abs(avg - 11574.07) < 1.0          # ~11.6K average
    assert abs(pk - 3 * avg) < 1e-6
    # monthly path agrees with daily path.
    assert abs(monthly_to_qps(30 * 86_400) - 1.0) < 1e-9


def demo_storage() -> None:
    print("\nDemo 2: storage sizing (rows * size * retention * replication)")
    # 100M new URLs/month, 500 B/row, 5 years, 3 replicas.
    rows_per_day = 100_000_000 / 30
    rows = rows_over_retention(rows_per_day, 365 * 5)
    logical = storage_bytes(rows, 500, replication=1)
    physical = storage_bytes(rows, 500, replication=3)
    print(f"    rows over 5yr : {rows:,}")
    print(f"    logical size  : {bytes_to_human(logical)}")
    print(f"    with x3 repl  : {bytes_to_human(physical)}")
    assert rows == int(rows_per_day * 365 * 5)
    assert physical == 3 * logical


def demo_bandwidth() -> None:
    print("\nDemo 3: egress bandwidth = QPS * bytes/response")
    qps = 10_000
    bw = bandwidth_bytes_per_sec(qps, bytes_per_response=100 * 1024)  # 100 KB page
    print(f"    {qps:,} QPS * 100 KB  = {bytes_to_human(bw)}/s "
          f"({bw * 8 / 1e9:,.1f} Gbps)")
    assert bw == qps * 100 * 1024


def demo_powers_of_two() -> None:
    print("\nDemo 4: powers of two and id-space sizing")
    assert power_of_two(10) == 1024              # 2^10 = 1 KB
    assert power_of_two(20) == 1024 * 1024        # 2^20 = 1 MB
    assert power_of_two(30) == 1024 ** 3          # 2^30 = 1 GB
    codes = base_n_space(62, 6)                   # base62, 6 chars
    print(f"    2^10={power_of_two(10):,}, 2^20={power_of_two(20):,}, "
          f"2^30={power_of_two(30):,}")
    print(f"    base62^6 = {codes:,} codes (~{codes/1e9:,.0f} billion)")
    assert 5.6e10 < codes < 5.7e10                # ~56 billion


def demo_latency_intuition() -> None:
    print("\nDemo 5: latency numbers -> the two facts that shape designs")
    ram_vs_ssd = latency_ratio("read_1mb_ram", "read_1mb_ssd")
    ssd_vs_disk = latency_ratio("read_1mb_ssd", "read_1mb_disk")
    dc_vs_cross = latency_ratio("datacenter_roundtrip", "roundtrip_ca_netherlands")
    print(f"    SSD is  ~{ram_vs_ssd:.0f}x slower than RAM      -> why caches exist")
    print(f"    disk is ~{ssd_vs_disk:.0f}x slower than SSD")
    print(f"    cross-region RTT ~{dc_vs_cross:.0f}x a same-DC RTT "
          f"-> no sync cross-region calls on a hot path")
    assert ram_vs_ssd >= 4          # RAM meaningfully faster than SSD
    assert LATENCY_NS["main_memory"] < LATENCY_NS["read_1mb_ssd"]
    assert LATENCY_NS["disk_seek"] > LATENCY_NS["datacenter_roundtrip"]


def demo_end_to_end() -> None:
    print("\nDemo 6: a full worked estimate (Twitter-scale read path)")
    # 300M DAU, each opens the app ~10x/day to read a timeline.
    dau = 300_000_000
    reads_per_day = dau * 10
    avg = daily_to_qps(reads_per_day)
    pk = peak_qps(avg, peak_factor=4)
    print(f"    300M DAU * 10 reads/day = {reads_per_day:,} reads/day")
    print(f"    -> avg {avg:,.0f} QPS, peak(4x) {pk:,.0f} QPS")
    # If one box serves 10K QPS, how many boxes at peak?
    boxes = pk / 10_000
    print(f"    at 10K QPS/box -> ~{boxes:,.0f} read-serving boxes at peak")
    assert avg > 30_000
    assert boxes > 10


def main() -> None:
    demo_qps_basics()
    demo_storage()
    demo_bandwidth()
    demo_powers_of_two()
    demo_latency_intuition()
    demo_end_to_end()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The anchor: 1 day ~ 86,400 s ~ 10^5 s. So average QPS = daily / ~100,000.
#   Then multiply by a peak factor (2-10x) — you size infrastructure for peak.
# - Storage = rows * bytes/row * retention, then * replication (~3x) for physical
#   disk. Bandwidth = QPS * bytes/response — that's what sizes your pipe/CDN.
# - Data sizes are POWERS OF TWO: KB/MB/GB/TB = 2^10/20/30/40. Id/code space is
#   alphabet^length (base62^6 ~ 56 billion) — enough to size a key scheme.
# - Latency table, memorized: RAM ~100 ns, same-DC RTT ~0.5 ms, SSD read ~1 ms,
#   disk seek ~10 ms, cross-region RTT ~150 ms. RAM >> SSD >> disk is WHY caches
#   exist; cross-region >> local is WHY you avoid sync calls across regions.
# - Always sanity-check against a machine: ~10K-100K simple QPS, ~100s GB RAM,
#   ~TBs SSD per box. Requirement / box-capacity ~ server count.
# - Round aggressively and say your assumptions out loud. The interviewer grades
#   the METHOD and the sanity check, not the third significant figure.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Colin Scott, "Latency Numbers Every Programmer Should Know" (interactive)
#   — Jeff Dean's latency table rendered and projected across hardware years,
#   so you can sanity-check the numbers this lesson has you memorize —
#   https://colin-scott.github.io/personal_website/research/interactive_latency.html
# =============================================================================
