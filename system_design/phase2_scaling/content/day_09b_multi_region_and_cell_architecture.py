"""
=============================================================================
Day 9b — Multi-Region, Active-Active & Cell-Based Architecture
=============================================================================

Probed at: Uber (signature), AWS, Slack, Roblox, Amazon, DE Shaw, Cloudflare.

Day 9 sharded ONE region's database. This lesson zooms out to the two questions
that separate a senior answer from a staff one:

  1) How do you run across MULTIPLE REGIONS (single-region -> active-passive ->
     active-active) and what does each cost in latency, consistency, and money?
  2) Inside a region, how do you stop ONE bad deploy or ONE poison request from
     taking down ALL users? Answer: CELL-BASED architecture — slice the entire
     stack into independent cells so a failure is contained to 1/N of users.

Everything below is deterministic and in-process: no real network, no clocks.
We SIMULATE a cell router, inject a failure into one cell, and prove only that
cell's users are hurt; then we show shuffle sharding shrinks the blast radius
of a "noisy neighbor" from 1/(#shards) to 1/C(M, k).

-----------------------------------------------------------------------------
PART 1 — MULTI-REGION TOPOLOGIES
-----------------------------------------------------------------------------
A "region" is a geographic cluster of datacenters (us-east, eu-west, ...).
Cross-region round-trips are SLOW because they're bounded by the speed of light:

    US-East  <-> US-West      ~60-70 ms  RTT
    US-East  <-> EU-West      ~80-90 ms  RTT
    US-East  <-> AP-Southeast ~200-250 ms RTT

Rule of thumb: ~1 ms RTT per 100 km of fiber (light in glass is ~200,000 km/s,
and the path is not a straight line). You CANNOT make a synchronous cross-region
write feel local — so the topology you pick is really a latency/consistency bet.

TOPOLOGY A — SINGLE REGION
    One region serves everyone. Simple, strongly consistent, cheap. But: users
    far away eat the cross-region RTT on every request, and a regional outage =
    total outage. No DR story.

TOPOLOGY B — ACTIVE-PASSIVE (DR / warm standby)
    A primary region serves ALL traffic; a secondary region replicates the data
    (async) and sits idle until failover. Measured by:
      - RTO (Recovery Time Objective): how long to fail over (minutes to ~1 hr).
      - RPO (Recovery Point Objective): how much data you may lose = the
        replication lag at the moment of failure (async => RPO > 0, e.g. a few
        seconds of writes). Synchronous replication gives RPO=0 but pays the
        cross-region RTT on every write.
    Warm standby wastes a whole region's capacity for the rare failover, but it's
    the simplest correct DR posture and keeps writes single-writer (no conflicts).

TOPOLOGY C — ACTIVE-ACTIVE
    Every region serves reads AND writes locally. Best latency + survives a full
    region loss with no failover. The price: two regions can accept CONFLICTING
    writes to the same key concurrently, so you MUST pick a conflict strategy:

      - SINGLE-WRITER-PER-KEY ("home region"): each key/user is OWNED by one
        region; writes route there (write-global), reads served locally
        (read-local). No conflicts by construction; a write from the wrong region
        pays one cross-region hop. Uber pins a trip to the rider's home region.
      - LAST-WRITE-WINS (LWW): keep the write with the highest timestamp. Simple,
        but SILENTLY DROPS the loser's update — data loss under concurrency.
      - CRDTs (conflict-free replicated data types): types (counters, sets, ...)
        whose merge is commutative/associative/idempotent, so concurrent writes
        MERGE deterministically with no loss. More design work, no lost updates.

    Consistency vs availability (CAP, Day 14): active-active across regions is an
    AP system under a cross-region partition — you keep serving, and reconcile.

DATA RESIDENCY / GDPR: some data legally MUST stay in-region (EU user data in
the EU). That forces a home-region model regardless of latency: you route by the
user's legal region, not the nearest one.

ROUTING USERS TO REGIONS:
    - Geo-DNS: DNS resolves the same hostname to different regional IPs by the
      resolver's location. Coarse, cached by TTL, slow to react to an outage.
    - Anycast: the SAME IP is announced from many regions; BGP routes each client
      to the nearest one. Reroutes automatically when a region withdraws its
      route — the backbone of modern global load balancing.

-----------------------------------------------------------------------------
PART 2 — CELL-BASED ARCHITECTURE (the blast-radius answer)
-----------------------------------------------------------------------------
Even within ONE region, a shared fleet has a fatal property: a bad deploy, a
poison-pill request, or a corrupted cache entry can take down EVERY user at once.
A CELL is a complete, independent copy of the stack — its own load balancer,
service instances, and database partition:

     Region us-east
     ┌──────────────────────────────────────────────────────────┐
     │   Cell Router  (user_id -> cell, a thin, super-reliable   │
     │                 mapping layer — the ONE shared component)  │
     └───────┬───────────────┬───────────────┬──────────────────┘
             ▼               ▼               ▼
        ┌─────────┐     ┌─────────┐     ┌─────────┐
        │ CELL 0  │     │ CELL 1  │     │ CELL 2  │   ... N cells
        │ LB      │     │ LB      │     │ LB      │
        │ service │     │ service │     │ service │
        │ DB shard│     │ DB shard│     │ DB shard│
        └─────────┘     └─────────┘     └─────────┘
        users 0..1/N     next 1/N        next 1/N

    Users are PARTITIONED across cells (hash the user_id). A cell handles a
    request end-to-end; cells do NOT talk to each other. Used by AWS (its
    internal "cellular" pattern), Uber, Slack, and Roblox.

WHY IT WINS — BLAST-RADIUS CONTAINMENT:
    A failure that would have been global is now confined to ONE cell:
        blast radius = 1 / N   of users.
    N=10 cells -> a bad deploy or poison request hits at most 10% of users; the
    other 90% never notice. You also get a natural CANARY: deploy to one cell
    first, watch it, then roll the rest ("cell-by-cell" / wave deploys). And a
    cell is a fixed, tested unit of capacity, so you scale by ADDING CELLS
    (predictable) instead of growing one blob until it tips over.

CELL MIGRATION: to rebalance or drain a bad cell, move a user by updating the
router mapping and copying their data to the target cell — like resharding, but
the unit is a whole cell.

SHUFFLE SHARDING — shrinking the blast radius further:
    Suppose instead of full cells you have a POOL of M worker nodes and give each
    tenant a small subset of k of them (their "shard"). A "noisy" tenant (or a
    poison request that crashes whatever node touches it) takes down its k nodes.

      - SIMPLE sharding: nodes grouped into M/k FIXED shards; a tenant lives in
        one shard. A noisy tenant kills its whole shard -> every tenant in that
        shard is fully down = 1 / (M/k) of tenants. M=8, k=2 -> 1/4 = 25%.

      - SHUFFLE sharding: each tenant gets a RANDOM k-subset of the M nodes, one
        of C(M, k) possible combinations. A victim is FULLY down only if ALL k of
        its nodes are the noisy tenant's k nodes — i.e. it drew the SAME subset:
            P(fully down) = 1 / C(M, k).
        M=8, k=2 -> C(8,2)=28 -> ~1/28 ≈ 3.6% (AWS's canonical example). Tenants
        that share only SOME nodes keep a healthy one and survive (degraded).
    Shuffle sharding turns "25% of tenants share your fate" into "~4%" for the
    same 8 nodes — with retries against the surviving node, near-total isolation.

We simulate both below and check the fractions against the math.

CAVEAT (what this file simplifies): cross-region RTT, replication lag, DNS/BGP,
and clocks are all modeled as constants or ignored — we're proving the ROUTING
and ISOLATION logic, not network physics. Real cells still share a few global
dependencies (the router, DNS, sometimes a control plane); the discipline is to
keep that shared surface tiny and boring. "Fully down vs degraded" here is a
clean all-nodes-down test; production adds partial-capacity and retry nuance.
=============================================================================
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Dict, List, Set, Tuple


# --- Stable hashing (Python's built-in hash() is salted per process) ---------

def _stable_hash(key: str) -> int:
    """Deterministic hash across processes/runs (md5 -> int). We need the same
    user_id -> cell mapping every run, which Python's salted hash() won't give."""
    return int.from_bytes(hashlib.md5(key.encode()).digest()[:8], "big")


# --- Multi-region reference numbers (docstring made importable/checkable) -----

def replication_rpo_seconds(write_rate_per_s: float, replication_lag_s: float) -> float:
    """Active-passive RPO = data lost on failover = writes not yet replicated =
    write_rate * replication_lag (async). Synchronous replication => lag 0 => RPO 0,
    but every write then pays the cross-region RTT."""
    return write_rate_per_s * replication_lag_s


def resolve_conflict_lww(value_a, ts_a: int, value_b, ts_b: int):
    """Last-write-wins: keep the higher timestamp. Simple but the loser's write
    is SILENTLY DROPPED (data loss). Ties broken deterministically by value."""
    if ts_a != ts_b:
        return value_a if ts_a > ts_b else value_b
    return max(value_a, value_b)


# --- Part 2: the cell router -------------------------------------------------

@dataclass
class Cell:
    cell_id: int
    healthy: bool = True


class CellRouter:
    """Maps user_id -> cell (hash mod N) and tracks per-cell health. The router
    is the ONE shared, deliberately-tiny component; cells are independent."""

    def __init__(self, num_cells: int):
        if num_cells <= 0:
            raise ValueError("need >= 1 cell")
        self.num_cells = num_cells
        self.cells: Dict[int, Cell] = {i: Cell(i) for i in range(num_cells)}
        # Explicit per-user overrides model cell MIGRATION (move a user's mapping).
        self._overrides: Dict[str, int] = {}

    def cell_for(self, user_id: str) -> int:
        """Deterministically route a user to a cell. Migration overrides win."""
        if user_id in self._overrides:
            return self._overrides[user_id]
        return _stable_hash(user_id) % self.num_cells

    def migrate(self, user_id: str, target_cell: int) -> None:
        """Move one user to another cell by updating the mapping (data copy would
        accompany this in production). This is resharding at cell granularity."""
        self._overrides[user_id] = target_cell

    def fail_cell(self, cell_id: int) -> None:
        self.cells[cell_id].healthy = False

    def is_user_healthy(self, user_id: str) -> bool:
        """A user is served iff THEIR cell is healthy — no cross-cell fallback,
        which is exactly why the blast radius is contained."""
        return self.cells[self.cell_for(user_id)].healthy


def blast_radius_fraction(num_cells: int) -> float:
    """Fraction of users a single-cell failure can affect = 1 / N."""
    return 1.0 / num_cells


# --- Part 2: shuffle sharding ------------------------------------------------

def simple_shard(tenant: str, num_nodes: int, k: int) -> Tuple[int, ...]:
    """Assign a tenant to ONE fixed shard of k contiguous nodes. There are
    num_nodes // k such shards; the tenant's whole fate rides on that one shard."""
    num_shards = num_nodes // k
    shard_idx = _stable_hash(tenant) % num_shards
    start = shard_idx * k
    return tuple(range(start, start + k))


def shuffle_shard(tenant: str, num_nodes: int, k: int) -> Tuple[int, ...]:
    """Assign a tenant a deterministic RANDOM k-subset of the node pool — one of
    C(num_nodes, k) possible combinations. Two tenants rarely draw the SAME set,
    so a noisy tenant rarely shares ALL of a victim's nodes."""
    # Deterministic Fisher-Yates using a per-tenant seeded stream, then take k.
    nodes = list(range(num_nodes))
    seed = _stable_hash(tenant)
    for i in range(num_nodes - 1, 0, -1):
        seed = (seed * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        j = seed % (i + 1)
        nodes[i], nodes[j] = nodes[j], nodes[i]
    return tuple(sorted(nodes[:k]))


def n_choose_k(n: int, k: int) -> int:
    return math.comb(n, k)


def fraction_fully_down(assign, tenants: List[str], num_nodes: int, k: int,
                        noisy_tenant: str) -> float:
    """Fraction of tenants who are FULLY down (all k of their nodes are among the
    noisy tenant's k nodes) under a given assignment function."""
    down_nodes: Set[int] = set(assign(noisy_tenant, num_nodes, k))
    fully_down = 0
    for t in tenants:
        nodes = set(assign(t, num_nodes, k))
        if nodes <= down_nodes:          # every node this tenant uses is down
            fully_down += 1
    return fully_down / len(tenants)


# --- Demos -------------------------------------------------------------------

def demo_multi_region_rpo_and_conflict() -> None:
    # Active-passive: async replication lag of 5s at 2000 writes/s risks 10k writes.
    rpo = replication_rpo_seconds(write_rate_per_s=2000, replication_lag_s=5)
    assert rpo == 10_000                       # writes potentially lost on failover
    # Synchronous replication drives RPO to 0 (at the cost of cross-region RTT).
    assert replication_rpo_seconds(2000, 0) == 0.0
    # LWW keeps the newer write and silently drops the older one.
    assert resolve_conflict_lww("old", 100, "new", 200) == "new"
    print(f"[ok] multi-region: async RPO={int(rpo)} writes at risk; sync RPO=0; "
          f"LWW keeps newest (drops loser)")


def demo_cell_router_isolates_failure() -> None:
    """Inject a failure into ONE cell and prove ONLY that cell's users are hurt;
    everyone else stays healthy. This is blast-radius containment."""
    router = CellRouter(num_cells=10)
    users = [f"user-{i}" for i in range(10_000)]

    # Baseline: everyone healthy.
    assert all(router.is_user_healthy(u) for u in users)

    router.fail_cell(3)                        # one bad cell (bad deploy / poison)

    affected = [u for u in users if router.cell_for(u) == 3]
    unaffected = [u for u in users if router.cell_for(u) != 3]

    # Only cell 3's users are unhealthy; every other user is fine.
    assert all(not router.is_user_healthy(u) for u in affected)
    assert all(router.is_user_healthy(u) for u in unaffected)

    # Blast radius is ~1/N. With even hashing over 10k users it's close to 10%.
    frac = len(affected) / len(users)
    assert abs(frac - blast_radius_fraction(10)) < 0.02
    print(f"[ok] cell isolation: cell 3 down -> {len(affected)} users "
          f"({frac:.1%}) affected, {len(unaffected)} healthy; blast radius ~1/N")


def demo_cell_migration() -> None:
    # A user pinned to a failing cell can be MIGRATED to a healthy one.
    router = CellRouter(num_cells=4)
    u = "vip-user"
    home = router.cell_for(u)
    target = (home + 1) % 4
    router.fail_cell(home)
    assert router.is_user_healthy(u) is False   # down in their home cell
    router.migrate(u, target)                   # move mapping to a healthy cell
    assert router.cell_for(u) == target
    assert router.is_user_healthy(u) is True     # recovered after migration
    print(f"[ok] cell migration: user moved {home} -> {target}, recovered")


def demo_shuffle_sharding_shrinks_blast_radius() -> None:
    """Same 8 nodes, k=2 per tenant. Simple sharding: a noisy tenant sinks 1/4 of
    tenants. Shuffle sharding: only ~1/C(8,2)=1/28 share its exact node set."""
    num_nodes, k = 8, 2
    tenants = [f"tenant-{i}" for i in range(20_000)]
    noisy = tenants[0]

    simple_frac = fraction_fully_down(simple_shard, tenants, num_nodes, k, noisy)
    shuffle_frac = fraction_fully_down(shuffle_shard, tenants, num_nodes, k, noisy)

    # Simple sharding: fully-down fraction ~ 1/(M/k) = 1/4 = 25%.
    assert abs(simple_frac - 1 / (num_nodes // k)) < 0.02
    # Shuffle sharding: theoretical ~ 1/C(8,2) = 1/28 ≈ 3.6%, far smaller.
    combos = n_choose_k(num_nodes, k)
    assert combos == 28
    assert abs(shuffle_frac - 1 / combos) < 0.02
    assert shuffle_frac < simple_frac / 3       # dramatically smaller blast radius
    print(f"[ok] shuffle sharding: simple={simple_frac:.1%} of tenants fully down "
          f"vs shuffle={shuffle_frac:.1%} (~1/{combos}); "
          f"{simple_frac/shuffle_frac:.1f}x smaller blast radius")


def demo_more_cells_smaller_blast_radius() -> None:
    # Blast radius strictly shrinks as you add cells: it's just 1/N.
    assert blast_radius_fraction(4) == 0.25
    assert blast_radius_fraction(10) == 0.10
    assert blast_radius_fraction(100) == 0.01
    print("[ok] blast radius = 1/N: 4 cells=25%, 10 cells=10%, 100 cells=1%")


def main() -> None:
    demo_multi_region_rpo_and_conflict()
    demo_cell_router_isolates_failure()
    demo_cell_migration()
    demo_shuffle_sharding_shrinks_blast_radius()
    demo_more_cells_smaller_blast_radius()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Cross-region RTT is bounded by physics (~60-90 ms US-EU, ~1 ms per 100 km),
#   so you can't make a synchronous cross-region write feel local. The topology
#   you pick is a latency/consistency/cost bet, not a free choice.
# - Single-region: simple, strong, but no DR. Active-passive: a warm standby with
#   RTO (failover time) and RPO (data loss = write_rate * async replication lag;
#   sync => RPO 0 but pays RTT per write). Active-active: best latency, survives a
#   region loss, but must resolve concurrent writes.
# - Conflict strategies: single-writer-per-key/home-region (no conflicts, one hop
#   for foreign writes — Uber pins trips), LWW (simple, silently drops the loser),
#   CRDTs (merge with no loss, more design work). GDPR/residency can FORCE the
#   home-region model. Route users via geo-DNS (coarse) or anycast (auto-reroute).
# - CELL-BASED architecture partitions the WHOLE stack (LB -> service -> DB) into
#   independent cells with a tiny shared router. A failure is contained to 1/N of
#   users (blast radius), gives cell-by-cell canary deploys, and scales by ADDING
#   cells (fixed, tested units) rather than growing one fragile blob.
# - SHUFFLE SHARDING shrinks it further: give each tenant a random k-subset of M
#   nodes. A noisy tenant fully sinks only 1/C(M,k) of tenants (M=8,k=2 -> ~1/28 ≈
#   3.6%) vs 1/(M/k) = 25% for fixed shards — and shared-node victims survive
#   degraded. Keep the shared surface (router, DNS) small and boring.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - AWS Builders' Library — "Workload isolation using shuffle sharding" — the
#   1/C(M,k) blast-radius math behind this file's shuffle-sharding demo —
#   https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/
# - AWS Well-Architected, "Reducing the Scope of Impact with Cell-Based
#   Architecture: What is a cell-based architecture?" — the cell pattern, its
#   thin router, and 1/N blast-radius containment —
#   https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html
# =============================================================================
