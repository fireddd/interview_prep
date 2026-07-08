r"""
=============================================================================
Day 12c — The cost-based optimizer: selectivity, cardinality & join order
=============================================================================

Probed at: DE Shaw, Google, Databricks, Snowflake. Day 12/12b showed you how to
READ a plan and which physical operators exist. This lesson builds a toy version
of the thing that CHOOSES the plan: a cost-based optimizer (CBO) in the lineage
of Selinger et al., "Access Path Selection in a Relational Database Management
System", SIGMOD 1979 — the System R paper every real optimizer descends from.

The CBO's job, for a query like

    SELECT ...
    FROM   a JOIN b ON a.x=b.x JOIN c ON b.y=c.y
    WHERE  a.region = ?

is to answer three questions with MATH, not guesswork:

    1. SELECTIVITY  — what fraction of rows does each predicate keep?
    2. CARDINALITY  — how many rows does each (intermediate) result have?
    3. JOIN ORDER   — in which order do we join the tables so the intermediate
                      results (and thus the work) stay small?

It costs every candidate plan using ESTIMATED cardinalities and picks the
cheapest. Bad estimates -> bad plans; this is the #1 source of real-world
"why did the planner do THAT?" incidents.

-----------------------------------------------------------------------------
1) SELECTIVITY from statistics (the textbook estimators)
-----------------------------------------------------------------------------
The optimizer keeps per-column stats: row count, and NDV = number of distinct
values. Under the uniform-distribution assumption:

    equality predicate   col = ?      selectivity = 1 / NDV(col)
    equi-join            a.x = b.x     selectivity = 1 / max(NDV(a.x), NDV(b.x))

The join estimator is the famous one. Intuition: think of the join key as a
foreign key. If b.x has NDV_b distinct values and a.x has NDV_a, each row on the
side with FEWER distinct values matches roughly rows/NDV on the other side; the
containment assumption gives 1/max(NDV_a, NDV_b). Hence:

    |A ⋈ B| ≈ |A| * |B| / max(NDV(a.x), NDV(b.x))

-----------------------------------------------------------------------------
2) WHY JOIN ORDER IS EVERYTHING (the intermediate-cardinality blow-up)
-----------------------------------------------------------------------------
Joins are associative & commutative for INNER joins, so the optimizer is free to
reorder. It matters enormously because the COST of a join is driven by the size
of its inputs, and a bad order builds a huge intermediate that a good order never
materializes. Classic star schema: one big FACT table, small filtered DIMENSIONS.

    Good order:  filter a dimension small FIRST, join the fact through the small
                 side  -> every intermediate stays small.
    Bad order:   join two big tables with a weak predicate first -> a giant
                 intermediate you then have to probe again.

We demonstrate a concrete case below where the bad left-deep order produces an
intermediate ~100x larger than the good order, for the identical query.

-----------------------------------------------------------------------------
3) ENUMERATION — Selinger's left-deep dynamic programming
-----------------------------------------------------------------------------
Selinger restricts the search to LEFT-DEEP trees (each join's inner side is a
base table, so it can be an index nested-loop) and uses DP over subsets:

    best[{t}]      = access the base table t
    best[S]        = min over t in S of  best[S-{t}]  ⋈  t
    answer         = best[all tables]

This is O(2^n * n) instead of O(n!) brute force — the reason optimizers can plan
~10-way joins. (Beyond ~12 tables even DP explodes; Postgres then switches to a
genetic algorithm, GEQO.) We implement the DP AND cross-check it against a brute-
force minimum over every permutation, so you can trust the result.

-----------------------------------------------------------------------------
HONEST CAVEAT — what real optimizers add that this toy omits
-----------------------------------------------------------------------------
- HISTOGRAMS / MCVs: real stats capture skew (a few hot values), not just NDV, so
  `col = 'hot'` and `col = 'rare'` get different selectivities. We assume uniform.
- Multi-column correlation (extended stats / `CREATE STATISTICS`): we assume
  predicates are independent and multiply selectivities, which over-/under-counts
  when columns are correlated (city & zip).
- Bushy trees, physical properties ("interesting orders" a sort-merge preserves),
  and per-operator cost (CPU vs I/O vs memory). We cost by intermediate rows only.
- Genetic / randomized join ordering for many-way joins (Postgres GEQO).
Naming these is the senior signal — the estimator is simple; knowing where it
lies is the point.
=============================================================================
"""

from itertools import combinations, permutations


# =========================================================================
# Statistics model.  stats[table] = {"rows": R, "ndv": {col: distinct_count}}
# An edge is an equi-join predicate: (tableA, colA, tableB, colB).
# =========================================================================
def predicate_selectivity(ndv: int) -> float:
    """Selectivity of an equality predicate `col = const` given NDV(col).
    Uniform assumption: each distinct value owns 1/NDV of the rows."""
    return 1.0 / max(ndv, 1)


def join_selectivity(ndv_a: int, ndv_b: int) -> float:
    """Selectivity of an equi-join a.x = b.x  =  1 / max(NDV_a, NDV_b)."""
    return 1.0 / max(ndv_a, ndv_b, 1)


def estimate_join_cardinality(rows_a: int, rows_b: int,
                              ndv_a: int, ndv_b: int) -> float:
    """|A ⋈ B| ≈ |A| * |B| / max(NDV(a.x), NDV(b.x)).  The Selinger estimator.

    Importable + pure; the tests pin a known value against this.
    """
    return rows_a * rows_b * join_selectivity(ndv_a, ndv_b)


def _edge_selectivity(stats: dict, edge: tuple) -> float:
    ta, ca, tb, cb = edge
    return join_selectivity(stats[ta]["ndv"][ca], stats[tb]["ndv"][cb])


def _edges_between(edges: list, t: str, joined: set) -> list:
    """Edges connecting base table `t` to any table already in `joined`."""
    out = []
    for e in edges:
        ta, _, tb, _ = e
        if (ta == t and tb in joined) or (tb == t and ta in joined):
            out.append(e)
    return out


# =========================================================================
# Cost of one concrete left-deep order.  Cost = sum of intermediate result
# cardinalities produced at each join step (minimize what you materialize).
# =========================================================================
def cost_of_order(order: list, stats: dict, edges: list) -> tuple:
    """Return (total_cost, final_cardinality, steps) for a left-deep `order`.

    steps is a list of (added_table, running_cardinality) for display. When a
    table joins with no connecting edge it's a CARTESIAN product (selectivity 1)
    — the cardinality explodes, which is exactly what a good order avoids.
    """
    card = float(stats[order[0]]["rows"])
    joined = {order[0]}
    steps = [(order[0], card)]
    total = 0.0
    for t in order[1:]:
        rows_t = stats[t]["rows"]
        sel = 1.0
        for e in _edges_between(edges, t, joined):
            sel *= _edge_selectivity(stats, e)
        card = card * rows_t * sel        # estimated size of the new intermediate
        total += card                     # you pay for what you materialize
        joined.add(t)
        steps.append((t, card))
    return total, card, steps


# =========================================================================
# Enumeration: Selinger left-deep DP  +  a brute-force cross-check.
# =========================================================================
def best_join_order(stats: dict, edges: list) -> dict:
    """System-R style left-deep DP. Returns
        {"order": [...], "cost": float, "cardinality": float, "steps": [...]}.

    dp[S] = cheapest left-deep plan joining exactly the set S of base tables.
    Build S-{t} first (outer), add base table t as the inner (left-deep).
    """
    tables = list(stats)
    # dp[frozenset] = (cost, cardinality, order_tuple)
    dp: dict = {frozenset([t]): (0.0, float(stats[t]["rows"]), (t,))
                for t in tables}

    for size in range(2, len(tables) + 1):
        for subset in combinations(tables, size):
            S = frozenset(subset)
            best = None
            for t in subset:
                sub = S - {t}
                if sub not in dp:
                    continue
                cost_sub, card_sub, order_sub = dp[sub]
                # add t as inner: multiply by selectivity of edges t<->sub
                sel = 1.0
                for e in _edges_between(edges, t, set(sub)):
                    sel *= _edge_selectivity(stats, e)
                card = card_sub * stats[t]["rows"] * sel
                cost = cost_sub + card
                cand = (cost, card, order_sub + (t,))
                if best is None or cand[0] < best[0]:
                    best = cand
            dp[S] = best

    cost, card, order = dp[frozenset(tables)]
    _, _, steps = cost_of_order(list(order), stats, edges)
    return {"order": list(order), "cost": cost, "cardinality": card, "steps": steps}


def brute_force_best(stats: dict, edges: list) -> tuple:
    """Minimum cost over EVERY left-deep permutation (ground truth for the DP)."""
    tables = list(stats)
    best = None
    for perm in permutations(tables):
        cost, _, _ = cost_of_order(list(perm), stats, edges)
        if best is None or cost < best[0]:
            best = (cost, list(perm))
    return best


# =========================================================================
# Emit a readable plan tree from a chosen order.
# =========================================================================
def _access_path(stats: dict, table: str) -> str:
    """Toy access-path choice: a filtered table with a very selective local
    predicate is a SEARCH; otherwise a SCAN. Encoded via an optional 'filtered'
    flag on the stats entry for the demo."""
    if stats[table].get("filtered"):
        return f"SEARCH {table} USING INDEX (est {stats[table]['rows']:.0f} rows)"
    return f"SCAN {table} (est {stats[table]['rows']:.0f} rows)"


def format_plan(stats: dict, edges: list, plan: dict) -> str:
    """Render a left-deep plan tree: access path per table, join method &
    estimated rows per node. Join method: hash if the freshly-added inner is
    small enough to build a hash on, else nested-loop."""
    order, steps = plan["order"], plan["steps"]
    lines = [f"Chosen left-deep plan (est total cost {plan['cost']:,.0f} rows "
             f"materialized, final {plan['cardinality']:,.0f} rows):"]
    lines.append(f"  {_access_path(stats, order[0])}")
    for idx in range(1, len(order)):
        t = order[idx]
        inner_rows = stats[t]["rows"]
        method = "HASH JOIN" if inner_rows <= 1000 else "NESTED-LOOP JOIN"
        running = steps[idx][1]
        lines.append(f"    |> {method}  {_access_path(stats, t)}"
                     f"  -> est {running:,.0f} rows")
    return "\n".join(lines)


# =========================================================================
# Demos
# =========================================================================
def demo_cardinality_estimate() -> None:
    print("Demo 1: cardinality estimation from statistics")
    # orders(cust_id) has NDV 1000; customers(id) is a PK -> NDV 1000 too.
    est = estimate_join_cardinality(rows_a=100_000, rows_b=1_000,
                                    ndv_a=1_000, ndv_b=1_000)
    print(f"  100k orders ⋈ 1k customers on cust_id (NDV 1000):")
    print(f"    |result| ≈ 100000 * 1000 / max(1000,1000) = {est:,.0f}")
    # each of 100k orders matches exactly one of its 1000 customers -> 100k rows
    assert est == 100_000

    # A local equality predicate on a 3-value column keeps ~1/3.
    sel = predicate_selectivity(ndv=3)
    print(f"  WHERE region = ? on a 3-distinct-value column -> selectivity {sel:.3f}"
          f"  (~{100_000 * sel:,.0f} of 100k rows)")
    assert abs(sel - 1 / 3) < 1e-9


def demo_join_order_matters() -> None:
    print("Demo 2: SAME query, good vs bad join order (intermediate blow-up)")
    # Star-ish schema:
    #   fact         : 100k rows, cust_id NDV 1000, prod_id NDV 500
    #   customers    : 1k rows (PK id, NDV 1000)
    #   products     : 500 rows filtered to 1 category -> 5 rows (PK id, NDV 5)
    # Query: fact ⋈ customers ON cust_id ⋈ products ON prod_id, products filtered.
    stats = {
        "fact":      {"rows": 100_000, "ndv": {"cust_id": 1000, "prod_id": 500}},
        "customers": {"rows": 1_000,   "ndv": {"id": 1000}},
        "products":  {"rows": 5,       "ndv": {"id": 5}, "filtered": True},
    }
    edges = [
        ("fact", "cust_id", "customers", "id"),
        ("fact", "prod_id", "products", "id"),
    ]

    good = ["products", "fact", "customers"]   # filter tiny dim first
    bad = ["customers", "fact", "products"]     # blow up fact*customers style

    gc, gcard, gsteps = cost_of_order(good, stats, edges)
    bc, bcard, bsteps = cost_of_order(bad, stats, edges)
    print(f"  GOOD order {good}:")
    for t, c in gsteps:
        print(f"      + {t:10s} running est rows = {c:,.0f}")
    print(f"      total intermediate cost = {gc:,.0f}")
    print(f"  BAD  order {bad}:")
    for t, c in bsteps:
        print(f"      + {t:10s} running est rows = {c:,.0f}")
    print(f"      total intermediate cost = {bc:,.0f}")
    print(f"  -> bad order materializes ~{bc / gc:.0f}x more rows for the SAME query")
    assert bc > gc * 10          # bad order is at least 10x worse here


def demo_optimizer_picks_best() -> None:
    print("Demo 3: the DP optimizer enumerates orders and picks the cheapest")
    stats = {
        "fact":      {"rows": 100_000, "ndv": {"cust_id": 1000, "prod_id": 500}},
        "customers": {"rows": 1_000,   "ndv": {"id": 1000}},
        "products":  {"rows": 5,       "ndv": {"id": 5}, "filtered": True},
    }
    edges = [
        ("fact", "cust_id", "customers", "id"),
        ("fact", "prod_id", "products", "id"),
    ]
    plan = best_join_order(stats, edges)
    print(f"  optimizer chose order: {plan['order']}  (cost {plan['cost']:,.0f})")

    # Cross-check the DP against brute-force minimum over all permutations.
    bf_cost, bf_order = brute_force_best(stats, edges)
    print(f"  brute-force minimum  : {bf_order}  (cost {bf_cost:,.0f})")
    assert abs(plan["cost"] - bf_cost) < 1e-6, "DP disagreed with brute force!"
    # The cheapest plan must start from the tiny filtered dimension.
    assert plan["order"][0] == "products"
    print("  -> DP result matches the brute-force optimum (Selinger left-deep DP)")


def demo_plan_tree() -> None:
    print("Demo 4: emit the chosen plan tree (access path + join method + rows)")
    stats = {
        "fact":      {"rows": 100_000, "ndv": {"cust_id": 1000, "prod_id": 500}},
        "customers": {"rows": 1_000,   "ndv": {"id": 1000}},
        "products":  {"rows": 5,       "ndv": {"id": 5}, "filtered": True},
    }
    edges = [
        ("fact", "cust_id", "customers", "id"),
        ("fact", "prod_id", "products", "id"),
    ]
    plan = best_join_order(stats, edges)
    print(format_plan(stats, edges, plan))
    # tiny inner (products, 5 rows) uses a hash build; fact (100k) is nested-loop.
    rendered = format_plan(stats, edges, plan)
    assert "HASH JOIN" in rendered and "NESTED-LOOP JOIN" in rendered


def demo_four_table_dp() -> None:
    print("Demo 5: a 4-table join — DP still matches brute force")
    stats = {
        "a": {"rows": 10_000, "ndv": {"bk": 100, "id": 10_000}},
        "b": {"rows": 100,    "ndv": {"id": 100, "ck": 50}},
        "c": {"rows": 50,     "ndv": {"id": 50, "dk": 20}},
        "d": {"rows": 20,     "ndv": {"id": 20}},
    }
    edges = [
        ("a", "bk", "b", "id"),
        ("b", "ck", "c", "id"),
        ("c", "dk", "d", "id"),
    ]
    plan = best_join_order(stats, edges)
    bf_cost, bf_order = brute_force_best(stats, edges)
    print(f"  DP order   : {plan['order']}  cost {plan['cost']:,.0f}")
    print(f"  brute-force: {bf_order}  cost {bf_cost:,.0f}")
    assert abs(plan["cost"] - bf_cost) < 1e-6
    print("  -> DP (O(2^n·n)) finds the same optimum brute force (O(n!)) does")


def main() -> None:
    demo_cardinality_estimate()
    print()
    demo_join_order_matters()
    print()
    demo_optimizer_picks_best()
    print()
    demo_plan_tree()
    print()
    demo_four_table_dp()
    print("\nAll demos ran (pure-Python cost-based optimizer, Selinger 1979).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A cost-based optimizer estimates SELECTIVITY -> CARDINALITY -> COST for many
#   candidate plans and picks the cheapest. It is the descendant of Selinger's
#   System R optimizer (SIGMOD 1979).
# - Equality selectivity ≈ 1/NDV(col); equi-join selectivity ≈ 1/max(NDV_a,NDV_b),
#   so |A⋈B| ≈ |A||B|/max(NDV_a,NDV_b). All under a uniform-distribution assumption.
# - JOIN ORDER dominates cost because a bad order materializes a huge intermediate.
#   Filter/join the small (dimension) side first; never build a giant cross-ish
#   intermediate you must re-probe.
# - Selinger restricts to LEFT-DEEP trees and uses subset DP: O(2^n·n) instead of
#   O(n!). Beyond ~12 tables even that explodes -> Postgres falls back to GEQO.
# - Estimates are the weak link: no histograms (skew), assumed column independence,
#   and stale stats all produce wrong cardinalities -> wrong plans. Real engines
#   add histograms/MCVs, extended (multi-column) stats, and physical costing.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Selinger et al. — "Access Path Selection in a Relational Database
#   Management System" (SIGMOD 1979) — the System R optimizer: selectivity,
#   cost, and left-deep join enumeration (this lesson's source) —
#   https://courses.cs.duke.edu/compsci516/cps216/spring03/papers/selinger-etal-1979.pdf
# - CMU 15-445 — "Query Planning & Optimization" lecture notes — cost-based
#   optimization, cardinality estimation, and join ordering —
#   https://15445.courses.cs.cmu.edu/fall2024/notes/15-optimization.pdf
# - PostgreSQL — Genetic Query Optimizer (GEQO) — how Postgres orders joins
#   once subset DP becomes too expensive (~12+ tables) —
#   https://www.postgresql.org/docs/current/geqo.html
# =============================================================================
