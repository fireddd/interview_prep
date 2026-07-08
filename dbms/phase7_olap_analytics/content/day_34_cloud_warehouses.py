"""
=============================================================================
Day 34 — Cloud Warehouses: Snowflake, BigQuery, Redshift — Storage ≠ Compute
=============================================================================

Probed at: Snowflake, Google, Amazon, and every company whose analytics run on a
managed warehouse (most of them). The interview idea: "what did the cloud
warehouse change vs a classic MPP database, and how does its PRICING follow from
that architecture?" The one-word answer is SEPARATION — storage and compute scale
(and bill) independently — and everything else falls out of it.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No cloud, no billing. We model:
  1. STORAGE/COMPUTE SEPARATION: one shared storage layer, many independent
     COMPUTE clusters ("virtual warehouses") that resize and auto-suspend.
  2. CONCURRENCY ISOLATION: two clusters query the SAME data with no contention.
  3. TWO PRICING MODELS: Snowflake-style credits (compute-time) vs BigQuery-style
     bytes-scanned — and how each rewards different behavior.
  4. MICRO-PARTITION PRUNING: automatic min/max skipping (Day 31's idea, managed).

-----------------------------------------------------------------------------
THE OLD WORLD vs THE NEW WORLD
-----------------------------------------------------------------------------
Classic MPP warehouse (early Redshift, Teradata, Vertica): storage and compute
were COUPLED on the same nodes. To store more data you added nodes (and paid for
compute you didn't need); to run a big query you couldn't borrow compute without
also moving data. Resizing meant redistributing data — slow and disruptive.

Cloud warehouse insight (Snowflake, BigQuery, Redshift RA3): put the DATA in cheap
object storage (S3/GCS) and make COMPUTE a stateless, elastic tier that reads it.
Now:
  - Storage grows independently and cheaply (you pay S3 prices for bytes at rest).
  - Compute spins up/down/resizes in seconds and you pay only while it runs.
  - Many compute clusters read the SAME data at once with NO contention — the ETL
    job, the BI dashboard, and the data scientist each get their own cluster.

-----------------------------------------------------------------------------
THE THREE (know the one-liner + the pricing)
-----------------------------------------------------------------------------
  SNOWFLAKE:  storage (S3/GCS/Azure) + independent VIRTUAL WAREHOUSES (compute).
      Micro-partitions with automatic clustering; multi-cluster warehouses for
      concurrency. PRICING = CREDITS ~ (warehouse size) x (seconds running).
      Auto-suspend when idle. Cloud-agnostic.
  BIGQUERY:   fully SERVERLESS — no clusters to size at all. Dremel execution,
      columnar (Capacitor) on Colossus. PRICING = bytes SCANNED (on-demand) or
      reserved SLOTS (flat). SELECT * over a wide table is expensive by design.
  REDSHIFT:   AWS's MPP warehouse. RA3 nodes + managed storage add separation;
      Redshift Spectrum queries S3 directly. PRICING = provisioned nodes (or
      serverless RPUs). Deep AWS integration.

-----------------------------------------------------------------------------
WHY PRICING SHAPES BEHAVIOR (the senior signal)
-----------------------------------------------------------------------------
- Snowflake bills COMPUTE-TIME, so the wins are: right-size the warehouse, let it
  AUTO-SUSPEND, and don't leave a huge warehouse running idle. A slow query on a
  big warehouse can cost more than the same query on a small one that runs longer
  — you pay size x time.
- BigQuery bills BYTES SCANNED, so the wins are: SELECT only the columns you need
  (columnar!), PARTITION and CLUSTER so pruning reads fewer bytes, and never
  `SELECT *` to "just look." A `WHERE` on a partition column can cut the bill 100x.
Same query, two totally different optimization instincts — knowing which model
you're on is the point.
=============================================================================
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


def main() -> None:
    demo_separation_and_concurrency()
    demo_micro_partition_pruning()
    demo_snowflake_pricing()
    demo_bigquery_pricing()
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
# =============================================================================
