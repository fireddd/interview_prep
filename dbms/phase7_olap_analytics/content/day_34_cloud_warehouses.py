"""
=============================================================================
Day 34 — Cloud Warehouses: separation of storage and compute, and the bill as
architecture
=============================================================================

Probed at: Snowflake, Google, Amazon, Databricks, and every company whose
analytics run on a managed warehouse (most of them). The interview idea: "what did
the cloud warehouse change vs a classic MPP database, and how does its PRICING
follow from that architecture?" The one-word answer is SEPARATION — storage and
compute scale (and bill) independently — and almost everything else falls out of
it.

The one thing someone who has operated a cloud warehouse says that a reader
doesn't: the PRIMARY operational risk is COST, not latency. The 3am page is a
cost alert, not a slow-query alert. The pathologies are a runaway bill (an
always-on warehouse that never auto-suspends; a dashboard running `SELECT *` on an
unpartitioned table every minute; a cartesian join) and a "fast" table that
silently scans everything because the filter column isn't the clustering key so
micro-partition pruning does nothing. A senior engineer treats auto-suspend,
partition-required, `maximum_bytes_billed`, and clustering as COST controls, not
just speed controls.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is no cloud and no billing
system. We model the state and cost behaviour being examined: storage/compute
separation, concurrency isolation, the two pricing models, micro-partition
pruning (and its failure when the data isn't clustered on the filter column), the
runaway bill, auto-suspend, and zero-copy cloning over immutable files.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
The old world (early Redshift, Teradata, Vertica): storage and compute were
COUPLED on the same nodes. To store more data you added nodes (and paid for
compute you didn't need); to run a big query you couldn't borrow compute without
moving data. Resizing meant redistributing data — slow and disruptive.

The new world: put the DATA in cheap object storage (S3/GCS) and make COMPUTE a
stateless, elastic tier that reads it. Storage grows independently and cheaply;
compute spins up, resizes, and suspends in seconds and you pay only while it runs;
and many compute clusters read the SAME data at once with no contention — the ETL
job, the BI dashboard, and the data scientist each get their own cluster.

The three, by their real mechanism:
  SNOWFLAKE. Independent VIRTUAL WAREHOUSES (compute clusters, sized XS..6XL) over
    one shared cloud storage layer. Data is stored as MICRO-PARTITIONS — roughly
    50-500MB compressed, immutable, columnar files — each carrying per-column
    min/max metadata used for pruning. AUTOMATIC CLUSTERING keeps that min/max
    tight along the clustering key. A result cache and a metadata cache skip work
    entirely. Multi-cluster warehouses add MORE warehouses under concurrency load.
    Cloud-agnostic (AWS/GCP/Azure).
  BIGQUERY. Fully SERVERLESS — no clusters to size. The DREMEL execution engine
    runs a multi-level serving tree over COLOSSUS storage, with a SHUFFLE tier in
    between; the unit of compute is a SLOT. The columnar format is CAPACITOR. You
    either pay on-demand (bytes scanned) or reserve slots.
  REDSHIFT. AWS's MPP warehouse, originally shared-nothing with local disks; RA3
    nodes + managed storage now add separation, and Spectrum queries S3 directly.
    DISTKEY (how rows distribute across nodes) and SORTKEY (how they're ordered on
    disk) are YOURS to choose and are the whole performance story — the manual
    knobs Snowflake/BigQuery largely automate.

The PRICING MODEL IS THE ARCHITECTURE. Each system bills the resource its design
makes scarce:
  - Snowflake: per-SECOND compute — warehouse size x seconds running. A big idle
    warehouse bleeds money; a slow query on a big warehouse can cost more than the
    same query on a small one that runs a bit longer (you pay size x time).
  - BigQuery: BYTES SCANNED on-demand (or reserved SLOTS). `SELECT *` is literally
    a bill: it reads every column of every row. Partitioning and clustering are
    therefore COST controls, not just speed controls — a `WHERE` on a partition
    column can cut the bill 100x.
  - Redshift: node-hours (provisioned) or serverless RPUs.

CLUSTERING / SORTING is what makes pruning work. Micro-partition (or zone-map)
pruning skips a file when the query's filter range can't overlap the file's
min/max — but ONLY if the data is physically clustered on the filter column. If
the table is clustered on `customer_id` and you filter on `event_date`, every
micro-partition's date range spans the whole table, no file can be skipped, and a
"fast" table scans everything. Reclustering to keep min/max tight is a background
cost the warehouse charges you for.

CONCURRENCY is handled differently by each. Snowflake does NOT make one query
faster under load; it scales OUT to more warehouses (multi-cluster) so queries
don't queue behind each other. BigQuery QUEUES on slot availability — when the
reserved (or on-demand) slot pool is full, queries wait.

TIME TRAVEL and ZERO-COPY CLONING fall out of immutable files. Because
micro-partitions are immutable and the table is a set of pointers to them, a CLONE
is just a new set of pointers to the SAME files — instant and free of storage
until you write. A write creates NEW files (copy-on-write) and only the changed
files diverge. Time travel keeps the old pointers for N days so you can query the
table AS OF a past timestamp. Both cost storage: retained/old files can't be
deleted while a clone or a time-travel window references them.

THE NAMED PATHOLOGY — the runaway bill. This is the primary operational risk. An
unpartitioned table plus `SELECT *` plus a dashboard refreshing every minute
scans the whole table 1,440 times a day; an always-on warehouse that never
auto-suspends bills 24 hours for maybe 2 hours of work; a cartesian join reads an
enormous intermediate. The answer is cost controls: auto-suspend, a
partition-required policy, `maximum_bytes_billed` on the query, and slot
reservations to cap spend.

Second pathology — micro-partition pruning FAILS silently when the filter column
isn't the clustering key. The query returns correct results, just after scanning
the entire table, so it shows up only as a cost/latency regression, not an error.

The HMS single-point contention of Day 32 has an analogue here: BigQuery slot
contention and Snowflake warehouse queuing are where "everything is slow at once"
comes from.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Analytical / OLAP workloads: large scans, aggregations, and joins over columnar
  data, where seconds-to-minutes latency is fine.
- Elastic, bursty demand: scale compute up for a nightly ETL, suspend it the rest
  of the day, and pay only for what ran.
- Multi-team CONCURRENCY over one dataset: give ETL, BI, and data science their
  own compute so they don't contend — the separation payoff.
- When you want the platform to manage clustering/statistics/caching for you
  (Snowflake/BigQuery) rather than hand-tuning DISTKEY/SORTKEY (Redshift).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- LOW-LATENCY SERVING (single-digit milliseconds). Warehouses are seconds-scale;
  for a user-facing query use a serving store (Pinot/ClickHouse, Day 35) or a
  cache.
- HIGH-FREQUENCY SMALL UPDATES / point writes. Immutable micro-partitions make
  small mutations expensive; this is not an OLTP database.
- As an APPLICATION DATABASE behind a transactional service — use Postgres/MySQL.
- When DATA EGRESS or vendor LOCK-IN matters: a proprietary warehouse's storage
  format and egress fees are exactly the pitch for an open lakehouse (Day 41),
  where the files are open Parquet you can read with any engine.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- BYTES SCANNED PER QUERY and $ PER QUERY — the 3am page here is a COST alert, not
  a latency alert. A query whose bytes-scanned jumps is the first sign of a
  pruning regression or a `SELECT *`.
- WAREHOUSE IDLE TIME and AUTO-SUSPEND behaviour — a warehouse that stays resumed
  with no queries is money on fire; alert on resumed-but-idle minutes.
- QUEUE / SPILL — queries queuing (slots/warehouse full) or spilling to remote
  storage (working set exceeds compute memory) signal under-provisioned compute.
- PARTITION PRUNING RATIO — micro-partitions scanned vs total. A ratio near 1.0 on
  a filtered query means pruning isn't working (wrong clustering key) — the
  LEADING indicator of both the cost and latency problems.
- SLOT CONTENTION (BigQuery) — queries waiting on slot availability.
- TABLE CLUSTERING DEPTH (Snowflake) — how well-clustered a table is along its
  key; a rising depth means reclustering is falling behind and pruning is decaying.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What did cloud warehouses change vs a classic MPP database?"
A: They SEPARATED storage from compute. Data lives in cheap object storage;
   compute is a stateless elastic tier that reads it, resizes in seconds, and
   suspends when idle. Storage and compute now scale and bill independently, which
   also gives concurrency isolation — every team gets its own compute over the
   same data.

Q: "MISCONCEPTION — 'separation of storage and compute means compute is free or
   instant.'"
A: No. You still pay per second (Snowflake) or per byte scanned / per slot
   (BigQuery), and a suspended warehouse has a COLD START when it resumes (and may
   have a cold cache). Separation makes compute ELASTIC and independently billed,
   not free and not instantaneous.

Q: "Why is my warehouse query scanning the whole table?"
A: Micro-partition pruning only works if the data is CLUSTERED on the column you
   filter. If you filter on a non-clustering column, every micro-partition's
   min/max spans the whole range, nothing is skipped, and the scan is full — a
   silent cost/latency regression, not an error. Fix it by clustering/partitioning
   on the actual filter column.

Q: "How would you control cost on BigQuery / Snowflake?"
A: BigQuery: partition + cluster tables, SELECT only needed columns, require a
   partition filter, and set `maximum_bytes_billed` so a `SELECT *` is rejected
   rather than billed. Snowflake: right-size warehouses, enable AUTO-SUSPEND with
   a short idle timeout, and use separate warehouses so one team's load doesn't
   force a bigger shared one.

Q: "How do time travel and zero-copy cloning work — and are they free?"
A: Micro-partitions are immutable, and a table is a set of pointers to them. A
   clone is a new set of pointers to the SAME files (instant, no data copied);
   writes create new files (copy-on-write) so only changed files diverge. Time
   travel keeps the old pointers for a retention window. Neither is free of
   STORAGE: retained and cloned files can't be reclaimed while something points at
   them.

Q: "When would you NOT pick a cloud warehouse?"
A: For low-latency (millisecond) serving, high-frequency small updates, an
   application/OLTP database, or when egress fees and format lock-in matter — the
   last is the open-lakehouse pitch (Day 41), where the data is open Parquet any
   engine can read.

Q: "Snowflake handles a concurrency spike differently from BigQuery — how?"
A: Snowflake scales OUT (multi-cluster warehouses add more clusters so queries
   don't queue) rather than making one query faster. BigQuery QUEUES on slot
   availability until the slot pool frees up (or you reserve more slots).

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models one shared Storage of micro-partitions with min/max stats, many
independent VirtualWarehouses that resume/suspend, micro-partition pruning (and a
builder whose data is NOT clustered on the filter column so pruning fails), the
Snowflake credits and BigQuery bytes-scanned cost models, a runaway-bill scenario
with a maximum_bytes_billed cap, an auto-suspend idle-timeout policy, and a
zero-copy clone that shares immutable files until a copy-on-write. It deliberately
omits real billing, Dremel/Colossus, the result/metadata caches, automatic
reclustering, bloom filters, and slot scheduling.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# 1. Storage/compute separation: one storage, many independent compute clusters.
# =============================================================================

@dataclass
class Storage:
    """The shared, durable data layer (S3/GCS). Compute is stateless over it.
    Data is stored as micro-partitions, each with a min/max on a clustering col."""
    micro_partitions: list = field(default_factory=list)  # list of dicts w/ stats
    bytes_per_row: int = 200

    def total_bytes(self) -> int:
        return sum(len(mp["rows"]) for mp in self.micro_partitions) * self.bytes_per_row


@dataclass
class VirtualWarehouse:
    """An independent COMPUTE cluster. Sized (credits/hour ~ size), auto-suspends.
    Multiple warehouses read the SAME Storage with no contention."""
    name: str
    size: int                 # 1=XS, 2=S, 4=M, ... credits/hour scales with this
    running: bool = False
    credits_used: float = 0.0

    def resume(self) -> None:
        self.running = True

    def suspend(self) -> None:
        self.running = False   # you stop paying compute the moment it suspends


# =============================================================================
# 2. Micro-partition pruning: automatic min/max skipping over storage.
# =============================================================================

def pruned_partitions(storage: Storage, cluster_col: str,
                      lo: float, hi: float) -> tuple[list, int, int]:
    """Return (partitions_to_read, read, skipped) using each micro-partition's
    min/max on the clustering column — the same zone-map idea as Day 31, but the
    warehouse maintains it AUTOMATICALLY (no manual index)."""
    read_mps, read, skipped = [], 0, 0
    for mp in storage.micro_partitions:
        mn, mx = mp["stats"][cluster_col]
        if mx < lo or mn > hi:
            skipped += 1
        else:
            read += 1
            read_mps.append(mp)
    return read_mps, read, skipped


# =============================================================================
# 3. Two pricing models over the SAME query.
# =============================================================================

def snowflake_cost(vw: VirtualWarehouse, seconds: float) -> float:
    """Snowflake-style: CREDITS = warehouse size x time running. You pay for the
    box being on, regardless of how many bytes you touched."""
    credits = vw.size * (seconds / 3600.0)
    vw.credits_used += credits
    return credits


def bigquery_cost(bytes_scanned: int, price_per_tb: float = 5.0) -> float:
    """BigQuery on-demand: pay per BYTES SCANNED. Reading fewer columns / pruning
    partitions directly lowers the bill; runtime is irrelevant to cost."""
    return (bytes_scanned / 1e12) * price_per_tb


# --- builders ---------------------------------------------------------------

def build_storage(n_partitions: int, rows_per: int) -> Storage:
    """Storage whose micro-partitions are sorted by an 'day' clustering column so
    pruning is effective (partition k covers days [k*10, k*10+9])."""
    s = Storage()
    for k in range(n_partitions):
        rows = [{"day": k * 10 + (i % 10), "amount": float(i % 20),
                 "region": ["US", "EU"][i % 2]}
                for i in range(rows_per)]
        stats = {"day": (min(r["day"] for r in rows), max(r["day"] for r in rows))}
        s.micro_partitions.append({"rows": rows, "stats": stats})
    return s


def build_unclustered_storage(n_partitions: int, rows_per: int) -> Storage:
    """Same DATA as build_storage, but NOT clustered on 'day': each micro-partition
    holds rows spread across the WHOLE day range (round-robin), so every partition's
    min/max is ~[0, max_day]. No file can be skipped — pruning fails silently even
    though the query is 'the same'. This is the wrong-clustering-key pathology."""
    s = Storage()
    max_day = n_partitions * 10 - 1
    for k in range(n_partitions):
        rows = [{"day": (k + i * n_partitions) % (max_day + 1),
                 "amount": float(i % 20), "region": ["US", "EU"][i % 2]}
                for i in range(rows_per)]
        stats = {"day": (min(r["day"] for r in rows), max(r["day"] for r in rows))}
        s.micro_partitions.append({"rows": rows, "stats": stats})
    return s


# =============================================================================
# Cost controls and lifecycle: maximum_bytes_billed, auto-suspend, cloning.
# =============================================================================

class BytesBilledExceeded(RuntimeError):
    """Raised when a query would scan more than maximum_bytes_billed — the cost
    guardrail that turns a runaway `SELECT *` into a rejected query, not a bill."""


def run_with_cap(bytes_to_scan: int, maximum_bytes_billed: int | None) -> int:
    """Model BigQuery's maximum_bytes_billed: if the query would scan more than the
    cap, REJECT it before running (so it costs nothing) instead of billing the
    scan. Returns bytes actually billed when it runs."""
    if maximum_bytes_billed is not None and bytes_to_scan > maximum_bytes_billed:
        raise BytesBilledExceeded(
            f"query would scan {bytes_to_scan:,} bytes > cap "
            f"{maximum_bytes_billed:,} — rejected before billing")
    return bytes_to_scan


def auto_suspend_credits(vw: VirtualWarehouse, query_seconds: list[int],
                         gap_seconds: int, idle_timeout: int) -> float:
    """Bill a warehouse over a timeline of queries separated by `gap_seconds` of
    idle. With AUTO-SUSPEND, the warehouse suspends once idle exceeds
    `idle_timeout`, so you pay for query time plus at most `idle_timeout` per gap.
    With a huge idle_timeout (effectively 'never suspend'), you pay for every idle
    gap too. Returns credits billed. Mutates vw.credits_used via snowflake_cost."""
    for i, qs in enumerate(query_seconds):
        snowflake_cost(vw, qs)                     # pay for the query itself
        if i < len(query_seconds) - 1:             # an idle gap follows
            billed_idle = min(gap_seconds, idle_timeout)
            snowflake_cost(vw, billed_idle)        # pay idle until auto-suspend
    return vw.credits_used


@dataclass
class ClonedTable:
    """A zero-copy clone: it POINTS at the parent's immutable files. No bytes are
    copied at clone time. A write to the clone creates a NEW file (copy-on-write)
    that only the clone references; shared files stay shared."""
    shared_file_ids: set          # ids of files shared with the parent (no copy)
    own_file_ids: set = field(default_factory=set)  # files created by writes here

    def all_file_ids(self) -> set:
        return self.shared_file_ids | self.own_file_ids


def clone_table(parent_file_ids: set) -> ClonedTable:
    """Create a zero-copy clone: instant, shares all of the parent's files."""
    return ClonedTable(shared_file_ids=set(parent_file_ids))


def unique_stored_files(parent_file_ids: set, clone: ClonedTable) -> int:
    """Physical files actually stored for parent + clone. Shared files are counted
    ONCE (the clone only pointed at them); a copy-on-write adds one new file."""
    return len(parent_file_ids | clone.all_file_ids())


# --- Demos ------------------------------------------------------------------

def demo_separation_and_concurrency() -> None:
    print("Demo 1: one storage, many independent compute warehouses (no contention)")
    storage = build_storage(n_partitions=10, rows_per=1000)
    print(f"  shared storage: {len(storage.micro_partitions)} micro-partitions, "
          f"{storage.total_bytes():,} bytes at rest")
    # Three teams, three warehouses, all over the SAME storage — sized differently.
    etl = VirtualWarehouse("ETL", size=8)        # big, for a heavy load job
    bi = VirtualWarehouse("BI", size=2)          # small, for dashboards
    ds = VirtualWarehouse("DS", size=4)          # medium, for a data scientist
    for vw in (etl, bi, ds):
        vw.resume()
    assert all(vw.running for vw in (etl, bi, ds))
    print("  ETL(size8), BI(size2), DS(size4) all query the same data concurrently")
    print("  [ok] compute scales/bills independently of storage — the core idea")


def demo_micro_partition_pruning() -> None:
    print("\nDemo 2: automatic micro-partition pruning (managed zone maps)")
    storage = build_storage(n_partitions=10, rows_per=1000)  # days 0..99
    # Query one week: WHERE day BETWEEN 30 AND 39 -> only partition #3 overlaps.
    mps, read, skipped = pruned_partitions(storage, "day", 30, 39)
    print(f"  WHERE day BETWEEN 30 AND 39: read {read} micro-partitions, "
          f"skipped {skipped}")
    assert read == 1 and skipped == 9
    print("  [ok] the warehouse maintains min/max automatically — no manual index")


def demo_snowflake_pricing() -> None:
    print("\nDemo 3: Snowflake pricing = size x TIME (right-size + auto-suspend)")
    # Same query (10 min of work). Big warehouse finishes 4x faster but costs the
    # same size*time here; the real lever is SUSPENDING when idle.
    small = VirtualWarehouse("S", size=2)
    small.resume()
    snowflake_cost(small, seconds=600)                  # 10 min on a size-2 wh
    idle_wasted = VirtualWarehouse("idle", size=8)
    idle_wasted.resume()
    snowflake_cost(idle_wasted, seconds=3600)           # left ON, idle, 1 hour
    print(f"  size-2 wh, 10 min of work -> {small.credits_used:.3f} credits")
    print(f"  size-8 wh left running idle 1h -> {idle_wasted.credits_used:.3f} credits")
    assert idle_wasted.credits_used > small.credits_used * 10
    # Suspending stops the bleed.
    idle_wasted.suspend()
    before = idle_wasted.credits_used
    # (suspended: no more credits accrue)
    assert idle_wasted.credits_used == before
    print("  [ok] you pay for the box being ON — auto-suspend is the money saver")


def demo_bigquery_pricing() -> None:
    print("\nDemo 4: BigQuery pricing = BYTES SCANNED (project columns, prune!)")
    storage = build_storage(n_partitions=10, rows_per=1000)  # 10k rows
    total_bytes = storage.total_bytes()
    # SELECT *  -> scans everything.
    cost_all = bigquery_cost(total_bytes, price_per_tb=5.0)
    # SELECT amount WHERE day BETWEEN 30 AND 39 -> prune to 1 partition, 1 column.
    mps, read, _ = pruned_partitions(storage, "day", 30, 39)
    rows_read = sum(len(mp["rows"]) for mp in mps)
    one_col_bytes = rows_read * 8                        # just the 'amount' float
    cost_pruned = bigquery_cost(one_col_bytes, price_per_tb=5.0)
    print(f"  SELECT * (all rows, all cols): {total_bytes:,} bytes")
    print(f"  SELECT amount WHERE day IN [30,39]: {one_col_bytes:,} bytes")
    assert cost_pruned < cost_all
    print(f"  -> pruning + projection cut bytes scanned ~{total_bytes//max(1,one_col_bytes)}x")
    print("  [ok] on a bytes-scanned bill, `SELECT *` is money on fire")


def demo_bytes_scanned_is_the_bill() -> None:
    print("\nDemo 5: the runaway bill — SELECT * on a dashboard, and the cap that stops it")
    storage = build_storage(n_partitions=100, rows_per=1000)   # 100k rows
    full_scan_bytes = storage.total_bytes()
    # A dashboard runs SELECT * every minute, all day: the SAME scan, 1,440 times.
    refreshes_per_day = 24 * 60
    daily_cost = bigquery_cost(full_scan_bytes * refreshes_per_day, price_per_tb=5.0)
    # The pruned+projected version scans a tiny fraction.
    mps, _, _ = pruned_partitions(storage, "day", 30, 39)
    pruned_bytes = sum(len(mp["rows"]) for mp in mps) * 8       # one column
    good_daily_cost = bigquery_cost(pruned_bytes * refreshes_per_day, 5.0)
    print(f"  SELECT * x {refreshes_per_day}/day: scans {full_scan_bytes:,} B each; "
          f"daily $= {daily_cost:.4f}")
    print(f"  pruned+projected x {refreshes_per_day}/day: {pruned_bytes:,} B each; "
          f"daily $= {good_daily_cost:.6f}")
    assert daily_cost > good_daily_cost * 100
    # maximum_bytes_billed REJECTS the runaway query instead of billing it.
    cap = pruned_bytes * 10
    assert run_with_cap(pruned_bytes, cap) == pruned_bytes     # small query runs
    try:
        run_with_cap(full_scan_bytes, cap)                     # SELECT * rejected
        raise AssertionError("cap should have rejected the full scan")
    except BytesBilledExceeded as e:
        print(f"  maximum_bytes_billed cap: {e}")
    print("  [ok] on a bytes-scanned bill, cost is the operational risk; caps are the fix")


def demo_clustering_enables_micropartition_pruning() -> None:
    print("\nDemo 6: pruning fails silently when the filter column isn't the cluster key")
    clustered = build_storage(n_partitions=10, rows_per=1000)          # sorted by day
    unclustered = build_unclustered_storage(n_partitions=10, rows_per=1000)
    # Identical query on identical data volume; only the CLUSTERING differs.
    _, read_c, skipped_c = pruned_partitions(clustered, "day", 30, 39)
    _, read_u, skipped_u = pruned_partitions(unclustered, "day", 30, 39)
    print(f"  clustered on 'day':   read {read_c}, skipped {skipped_c}  (pruning works)")
    print(f"  NOT clustered on 'day': read {read_u}, skipped {skipped_u}  (scans all)")
    assert read_c == 1 and skipped_c == 9        # tight min/max -> skip 9 files
    assert read_u == 10 and skipped_u == 0       # every file's range spans 0..99
    print("  [ok] same query, same data — wrong cluster key => full scan, silently")


def demo_autosuspend_saves_idle_compute() -> None:
    print("\nDemo 7: auto-suspend — stop paying for the box the moment it's idle")
    queries = [60, 60, 60]                        # three 1-minute queries
    gap = 3600                                    # an hour of idle between each
    # Never-suspend: pay for both idle hours (huge idle_timeout).
    never = VirtualWarehouse("never", size=4)
    never.resume()
    auto_suspend_credits(never, queries, gap_seconds=gap, idle_timeout=10**9)
    # Auto-suspend after 60s idle: pay at most 60s per gap, not the full hour.
    suspends = VirtualWarehouse("suspends", size=4)
    suspends.resume()
    auto_suspend_credits(suspends, queries, gap_seconds=gap, idle_timeout=60)
    print(f"  never-suspend (2 idle hours billed): {never.credits_used:.4f} credits")
    print(f"  auto-suspend after 60s idle:         {suspends.credits_used:.4f} credits")
    assert suspends.credits_used < never.credits_used / 10
    print("  [ok] you pay size x TIME; auto-suspend removes the idle-gap bleed")


def demo_zero_copy_clone_shares_files_until_write() -> None:
    print("\nDemo 8: zero-copy clone — share immutable files, copy-on-write on change")
    parent_files = {"f1", "f2", "f3", "f4"}       # the parent table's files
    clone = clone_table(parent_files)             # instant: points at the same files
    # At clone time NO bytes are copied: unique stored files unchanged.
    assert unique_stored_files(parent_files, clone) == 4
    assert clone.all_file_ids() == parent_files
    # A write to the clone creates ONE new file (copy-on-write); shared files stay.
    clone.own_file_ids.add("f5-clone-write")
    assert unique_stored_files(parent_files, clone) == 5     # only +1 file stored
    assert parent_files == {"f1", "f2", "f3", "f4"}          # parent untouched
    print(f"  clone of 4-file table: stored files still 4 (no copy)")
    print(f"  after one write to clone: stored files = 5 (only the changed file)")
    print("  [ok] time travel & cloning are metadata over immutable files — but cost storage")


def demo_how_real_warehouses_differ() -> None:
    """One honest print about the gap between this model and the real systems."""
    print(
        "\n[note] How the real system differs: Snowflake micro-partitions are "
        "~50-500MB compressed, immutable, auto-created; automatic clustering (or "
        "an explicit CLUSTER BY) keeps min/max tight so pruning works, and a local "
        "SSD result cache plus a metadata cache skip work entirely. BigQuery is "
        "genuinely serverless — Dremel over Colossus with a shuffle tier, billed by "
        "bytes scanned (on-demand) or reserved slots, with a free metadata path for "
        "COUNT(*)/schema. Redshift RA3 separates compute from storage while classic "
        "DC/DS nodes coupled them, and DISTKEY/SORTKEY are manual knobs the others "
        "automate. All three cache results, keep rich statistics, and skip far more "
        "than our min/max model (bloom filters, search optimization, result reuse), "
        "and concurrency scaling (Snowflake multi-cluster, BigQuery slot autoscale) "
        "adds clusters/slots under load instead of queuing."
    )


def main() -> None:
    demo_separation_and_concurrency()
    demo_micro_partition_pruning()
    demo_snowflake_pricing()
    demo_bigquery_pricing()
    demo_bytes_scanned_is_the_bill()
    demo_clustering_enables_micropartition_pruning()
    demo_autosuspend_saves_idle_compute()
    demo_zero_copy_clone_shares_files_until_write()
    demo_how_real_warehouses_differ()
    print("\nAll demos passed (in-process warehouse model — not a real Snowflake/BigQuery).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL WAREHOUSES DIFFER
# =============================================================================
# - Snowflake micro-partitions are ~50-500MB compressed, immutable, auto-created;
#   automatic clustering (or an explicit CLUSTER BY) keeps min/max tight so pruning
#   works. A local SSD result cache and a metadata cache also skip work entirely.
# - BigQuery is genuinely SERVERLESS — no warehouse to size; you get SLOTS from a
#   shared pool (on-demand) or reserve them (flat-rate). Costs are bytes scanned
#   (on-demand) with partition/cluster pruning and a free metadata path for
#   COUNT(*)/schema. "Dremel" is the execution engine; Capacitor the columnar format.
# - Redshift RA3 + managed storage separates compute from storage; classic DC/DS
#   node types coupled them. Distribution keys and sort keys are manual tuning
#   knobs Snowflake/BigQuery largely automate. Spectrum reads external S3 (like a
#   built-in Trino-ish federation).
# - All three cache results, maintain rich statistics, and do far more skipping
#   (bloom filters, search optimization, result reuse) than our min/max model.
# - Concurrency scaling is real: Snowflake multi-cluster warehouses and BigQuery
#   slot autoscaling add clusters/slots under load instead of queuing.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The cloud-warehouse revolution is ONE idea: SEPARATE storage from compute.
#   Data sits in cheap object storage; compute is a stateless, elastic tier that
#   resizes and auto-suspends in seconds. Both scale — and bill — independently.
# - That separation gives CONCURRENCY ISOLATION: the ETL job, the BI dashboard,
#   and the data scientist each get their own compute cluster over the SAME data,
#   with no contention.
# - Snowflake = storage + independent VIRTUAL WAREHOUSES, priced by CREDITS
#   (size x time). BigQuery = SERVERLESS, priced by BYTES SCANNED (or slots).
#   Redshift = AWS MPP; RA3 adds separation, Spectrum federates to S3.
# - PRICING drives optimization instinct: on Snowflake, right-size and AUTO-SUSPEND
#   (you pay for the box being on); on BigQuery, PROJECT columns and PRUNE
#   partitions (you pay per byte read — `SELECT *` is expensive by design).
# - MICRO-PARTITION PRUNING is Day 31's zone-map idea, but the warehouse maintains
#   the min/max automatically — no manual index. Clustering/sorting on the filter
#   column is what keeps pruning effective.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Dageville et al. — "The Snowflake Elastic Data Warehouse" (SIGMOD 2016)
#   — storage/compute separation, virtual warehouses, micro-partition
#   pruning, time travel — the definitive architecture paper —
#   https://www.cs.cmu.edu/~15721-f24/papers/Snowflake.pdf
# - Melnik et al. — "Dremel: Interactive Analysis of Web-Scale Datasets"
#   (VLDB 2010) — the engine underneath BigQuery: multi-level serving tree
#   + columnar nested storage —
#   https://research.google.com/pubs/archive/36632.pdf
# - Google Cloud — "BigQuery under the hood" — how Dremel/Colossus/Jupiter
#   deliver serverless scan and the bytes-scanned pricing model —
#   https://cloud.google.com/blog/products/bigquery/bigquery-under-the-hood
# - Snowflake docs — "Zero-copy cloning" and "Time Travel" — how CLONE and
#   AS OF work as metadata pointers over immutable micro-partitions, and why
#   retention costs storage —
#   https://docs.snowflake.com/en/user-guide/tables-storage-considerations
# - Google Cloud docs — "Best practices for controlling costs" —
#   maximum_bytes_billed, partition-required, and clustering as cost controls,
#   not just performance controls —
#   https://cloud.google.com/bigquery/docs/best-practices-costs
# =============================================================================
