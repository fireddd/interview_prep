"""
=============================================================================
Day 25b — Design a Multi-Tenant B2B SaaS Platform
=============================================================================

Probed at: Rippling (payroll/HR/IT SaaS — its signature design round), Databricks
(per-tenant rate limiter, multi-tenant feature store), Glean (permission-aware
search, per-tenant index isolation), and any B2B-SaaS senior/staff loop.

Multi-tenancy is the design axis those firms test that generic "design Twitter"
prep misses entirely: many CUSTOMER ORGANIZATIONS (tenants) share one system, and
the whole game is **isolation** — a tenant must never see another tenant's data,
one tenant must never starve another, and one giant tenant must not destabilize
the platform. The cardinal sin here is a CROSS-TENANT DATA LEAK; it is a security
incident and a company-ending trust failure, not a bug.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - Each tenant (customer org) has users, data, config, and RBAC roles.
   - All reads/writes are scoped to the caller's tenant; admins manage their org.
   - Onboard a new tenant fast (self-serve), offboard cleanly (export + delete).

2) NON-FUNCTIONAL REQUIREMENTS
   - ISOLATION (the headline): data, performance, and security isolation between
     tenants. A tenant's query must be provably unable to read another's rows.
   - Tenant sizes are power-law: thousands of small tenants + a few WHALES
     (a 200k-employee enterprise) — the hot-partition/"celebrity" analog here.
   - Per-tenant fairness (no noisy neighbor) and per-tenant SLAs/quotas.
   - Compliance: data residency, per-tenant encryption, auditability (SOC2/GDPR).

3) CAPACITY / SHAPE
   - N tenants, skewed. Most fit together cheaply; whales need dedicated capacity.
   - This skew is what forces a HYBRID isolation model (below).

4) API — every request carries an authenticated tenant_id (from the token, NOT
   from a user-supplied field), injected server-side and non-overridable.

5) DATA MODEL — the three isolation models (the core tradeoff of the whole round):

   SILO (per-tenant DB/schema)   POOL (shared tables + tenant_id)   BRIDGE (hybrid)
   ┌──────────────┐              ┌──────────────────────────┐       silo the whales,
   │ tenant A → DB│              │ one DB: every row has a   │       pool the long tail
   │ tenant B → DB│              │ tenant_id; queries filter │
   └──────────────┘              └──────────────────────────┘
   strongest isolation,          cheapest & most scalable,           best of both:
   most expensive/ops,           but isolation is only as good       dedicated infra for
   hard at 10k tenants           as your query discipline            big/regulated tenants,
                                 (one missing WHERE = a leak)         shared pool for the rest

   The senior answer is almost always BRIDGE: pool the long tail (cost), silo the
   whales and compliance-bound tenants (isolation + noisy-neighbor containment).

6) HIGH-LEVEL DESIGN
   - Auth issues a token embedding tenant_id + roles; a gateway extracts it and
     stamps every downstream call. The data layer ENFORCES tenant scoping (row-
     level security / a mandatory tenant predicate), so app-code bugs can't leak.
   - A per-tenant rate limiter / quota bucket enforces fairness (noisy neighbor).
   - A tenant registry maps tenant → shard/placement (pool shard vs dedicated).

7) DEEP DIVE & FAILURE MODES — the hard parts:
   - CROSS-TENANT LEAK: never rely on the ORM/app remembering the WHERE clause.
     Enforce at the data layer (RLS / a query wrapper that injects tenant_id).
   - NOISY NEIGHBOR: one tenant's burst degrades everyone → per-tenant quotas +
     bulkheads; isolate whales onto their own capacity.
   - THE WHALE: a tenant too big for a shared shard → detect and migrate to a
     dedicated (silo) placement; the pool↔silo migration is the operational crux.
   - Onboarding cold-start; per-tenant encryption keys; "shuffle sharding" to
     bound blast radius (ties to Day 9b cells).

Below: a runnable pooled multi-tenant store that ENFORCES tenant scoping (so a
cross-tenant read is impossible), a per-tenant rate limiter that throttles a
noisy neighbor WITHOUT touching others, and whale-detection that flags a tenant
for dedicated placement — the three things this round lives or dies on.
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# --- The request context: tenant_id comes from the token, never the caller ----

@dataclass(frozen=True)
class TenantContext:
    tenant_id: str
    user: str
    roles: frozenset = frozenset()


# --- Pooled store with ENFORCED tenant scoping -------------------------------

@dataclass
class Row:
    tenant_id: str
    key: str
    value: str


class MultiTenantStore:
    """Shared (pool-model) table where EVERY row carries a tenant_id and every
    query is forced through a tenant predicate. The scoping is enforced HERE, not
    trusted to callers — a missing WHERE clause in app code cannot leak, because
    there is no path to read rows except through the tenant-scoped API."""

    def __init__(self) -> None:
        self._rows: List[Row] = []

    def put(self, ctx: TenantContext, key: str, value: str) -> None:
        # Writes are stamped with the caller's tenant; a caller CANNOT write
        # another tenant's row because tenant_id comes from ctx, not an argument.
        existing = self._find(ctx.tenant_id, key)
        if existing:
            existing.value = value
        else:
            self._rows.append(Row(ctx.tenant_id, key, value))

    def get(self, ctx: TenantContext, key: str) -> Optional[str]:
        row = self._find(ctx.tenant_id, key)
        return row.value if row else None

    def scan(self, ctx: TenantContext) -> List[Row]:
        # The ONLY scan path is tenant-scoped — there is no "scan all".
        return [r for r in self._rows if r.tenant_id == ctx.tenant_id]

    def _find(self, tenant_id: str, key: str) -> Optional[Row]:
        for r in self._rows:
            if r.tenant_id == tenant_id and r.key == key:  # tenant predicate ALWAYS applied
                return r
        return None


# --- Per-tenant rate limiter (noisy-neighbor containment) --------------------

class PerTenantRateLimiter:
    """Each tenant gets its own token bucket, so one tenant's burst throttles
    ONLY that tenant — everyone else is unaffected. This is the bulkhead that
    stops a noisy neighbor from degrading the platform."""

    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._tokens: Dict[str, int] = defaultdict(lambda: capacity)

    def allow(self, tenant_id: str) -> bool:
        if self._tokens[tenant_id] > 0:
            self._tokens[tenant_id] -= 1
            return True
        return False

    def refill(self, tenant_id: str) -> None:
        self._tokens[tenant_id] = self._capacity


# --- Whale detection (the hot-partition / celebrity analog) ------------------

def classify_placement(tenant_row_counts: Dict[str, int], whale_threshold: int
                       ) -> Dict[str, str]:
    """Route each tenant to 'pool' (shared shard) or 'silo' (dedicated) based on
    size. Whales get siloed for isolation + noisy-neighbor containment — the
    BRIDGE model in action."""
    return {t: ("silo" if n >= whale_threshold else "pool")
            for t, n in tenant_row_counts.items()}


# --- Demos -------------------------------------------------------------------

def demo_cross_tenant_read_is_impossible() -> None:
    store = MultiTenantStore()
    acme = TenantContext("acme", "alice")
    globex = TenantContext("globex", "bob")
    store.put(acme, "salary_policy", "acme-confidential")
    store.put(globex, "salary_policy", "globex-confidential")
    # Bob (globex) asking for the same KEY gets HIS tenant's value, never acme's.
    assert store.get(globex, "salary_policy") == "globex-confidential"
    assert store.get(acme, "salary_policy") == "acme-confidential"
    # A scan only ever returns the caller's tenant rows.
    assert all(r.tenant_id == "globex" for r in store.scan(globex))
    assert "acme-confidential" not in [r.value for r in store.scan(globex)]
    print("[ok] cross-tenant read impossible: same key, tenant-scoped values; "
          "globex scan never sees acme rows")


def demo_write_cannot_target_another_tenant() -> None:
    store = MultiTenantStore()
    acme = TenantContext("acme", "alice")
    globex = TenantContext("globex", "bob")
    # Both write key "config"; they are SEPARATE rows (tenant-stamped), so bob
    # cannot overwrite acme's data even with an identical key.
    store.put(acme, "config", "acme-v1")
    store.put(globex, "config", "globex-v1")
    store.put(globex, "config", "globex-v2")          # bob updates only his own
    assert store.get(acme, "config") == "acme-v1"     # acme untouched
    assert store.get(globex, "config") == "globex-v2"
    print("[ok] writes are tenant-stamped: globex cannot overwrite acme's key")


def demo_noisy_neighbor_isolated() -> None:
    rl = PerTenantRateLimiter(capacity=3)
    # 'loud' tenant bursts and gets throttled; 'quiet' tenant is unaffected.
    loud_results = [rl.allow("loud") for _ in range(5)]     # 3 ok, then throttled
    quiet_ok = rl.allow("quiet")
    assert loud_results == [True, True, True, False, False]
    assert quiet_ok is True                                  # unaffected by 'loud'
    print(f"[ok] noisy neighbor: 'loud' throttled after 3 ({loud_results}), "
          f"'quiet' still served ({quiet_ok})")


def demo_whale_gets_dedicated_placement() -> None:
    counts = {"small_a": 50, "small_b": 120, "whale": 500_000}
    placement = classify_placement(counts, whale_threshold=100_000)
    assert placement["whale"] == "silo"                 # dedicated capacity
    assert placement["small_a"] == "pool"               # shared, cheap
    assert placement["small_b"] == "pool"
    print(f"[ok] whale detection → placement: {placement} (bridge model)")


def demo_bridge_model_isolates_whale_load() -> None:
    # A siloed whale's traffic can't touch the pool tenants' limiter at all.
    pool_rl = PerTenantRateLimiter(capacity=2)
    # whale is on its own silo limiter (separate instance) → pool unaffected.
    silo_rl = PerTenantRateLimiter(capacity=1000)
    for _ in range(1000):
        silo_rl.allow("whale")
    assert pool_rl.allow("small_a") is True             # pool untouched by whale
    print("[ok] bridge model: siloed whale traffic never touches the pool limiter")


def main() -> None:
    demo_cross_tenant_read_is_impossible()
    demo_write_cannot_target_another_tenant()
    demo_noisy_neighbor_isolated()
    demo_whale_gets_dedicated_placement()
    demo_bridge_model_isolates_whale_load()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Multi-tenancy is the B2B-SaaS design axis (Rippling/Databricks/Glean) that
#   generic "design Twitter" prep misses. The whole round is ISOLATION: data,
#   performance, and security separation between customer orgs.
# - The cardinal sin is a CROSS-TENANT DATA LEAK — a security incident, not a bug.
#   NEVER trust app code to remember the tenant filter; enforce tenant scoping at
#   the DATA LAYER (row-level security / a query wrapper that injects tenant_id).
#   The demo makes cross-tenant reads structurally impossible.
# - tenant_id comes from the AUTHENTICATED TOKEN, injected server-side — never
#   from a user-supplied field a caller could forge.
# - Three isolation models: SILO (per-tenant DB — strongest isolation, priciest),
#   POOL (shared + tenant_id — cheapest, scales, but isolation = query discipline),
#   BRIDGE (hybrid — the senior answer: pool the long tail, silo whales/regulated).
# - NOISY NEIGHBOR: per-tenant quotas/rate-limits + bulkheads so one tenant's
#   burst can't degrade others. The per-tenant token bucket is the mechanism.
# - THE WHALE is the hot-partition/celebrity analog: detect oversized tenants and
#   migrate them to dedicated (silo) placement; the pool→silo migration is the
#   operational crux. Shuffle-sharding (Day 9b) bounds blast radius.
# - Close with compliance: data residency, per-tenant encryption keys, audit logs
#   (SOC2/GDPR/HIPAA) — table stakes for payroll/HR/enterprise tenants.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - AWS Whitepaper — "SaaS Tenant Isolation Strategies: The bridge model":
#   mixing silo and pool per service (the senior "pool the long tail, silo the
#   whales" answer) —
#   https://docs.aws.amazon.com/whitepapers/latest/saas-tenant-isolation-strategies/the-bridge-model.html
# - AWS Partner Network — "Explore SaaS Tenant Isolation Strategies": an
#   overview of silo vs pool vs bridge and enforcing isolation at the data
#   layer — https://aws.amazon.com/blogs/apn/explore-saas-tenant-isolation-strategies-in-new-saas-whitepaper/
# =============================================================================
