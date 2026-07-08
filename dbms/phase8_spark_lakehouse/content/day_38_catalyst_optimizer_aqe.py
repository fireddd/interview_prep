"""
=============================================================================
Day 38 — Catalyst & AQE: Rule-Based Rewrites, Join Strategy, Runtime Re-Planning
=============================================================================

Probed at: Databricks (guaranteed — they wrote Catalyst), Snowflake, Google,
Uber. "What does Catalyst actually do?", "when does Spark broadcast a join?",
"what problem does Adaptive Query Execution solve?". Day 37 built the engine
that RUNS plans; this day builds the thing that CHOOSES them — and then fixes
its own mistakes at runtime.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION built ON TOP of Day 37's
mini-Spark: logical plans compile down to Day 37 RDD graphs, so every claim
("fewer records crossed the shuffle") is measured by the same Metrics counter.

-----------------------------------------------------------------------------
THE CATALYST PIPELINE (know the four phases by name)
-----------------------------------------------------------------------------
    SQL / DataFrame ops
        -> LOGICAL PLAN        (a tree of Scan/Filter/Project/Join/Aggregate)
        -> OPTIMIZED LOGICAL   (rule-based rewrites: fixed-point tree transforms)
        -> PHYSICAL PLAN       (pick algorithms using cost/size ESTIMATES)
        -> RDD / codegen       (Day 37: stages, shuffles, tasks)

Catalyst's core trick: plans are IMMUTABLE TREES and optimizations are
PATTERN-MATCHING TREE TRANSFORMS applied until fixed point. We implement the
three classics every interviewer asks for:
  PREDICATE PUSHDOWN — move a filter below a join/shuffle so fewer rows flow.
  COLUMN PRUNING     — read only referenced columns (columnar scan, Day 31).
  CONSTANT FOLDING   — evaluate literal math once at plan time, not per row.

-----------------------------------------------------------------------------
PHYSICAL JOIN SELECTION (the size-estimate decision)
-----------------------------------------------------------------------------
Estimated sizes come from catalog stats + the selectivity math of
dbms/phase3_indexing/content/day_12c_cost_based_optimizer.py (1/NDV equality,
1/max(NDV) joins) — we reuse those estimators, not re-derive them. Then:

    smaller side fits in one executor's memory (< broadcast threshold)?
        -> BROADCAST HASH JOIN: ship the small table to every task; the big
           side is NEVER shuffled. (0 exchanges of the big table)
    else, cheap to hash one side per partition?
        -> SHUFFLE HASH JOIN: exchange both sides, build a hash table on the
           smaller per-partition input. (2 exchanges, no sort)
    else
        -> SORT-MERGE JOIN: exchange both sides, sort each partition, merge.
           The robust default: sorts SPILL gracefully (Day 37), hash tables
           blow up. (2 exchanges + sorts)

Day 12b built these join algorithms row-by-row; here we only CHOOSE among them.

-----------------------------------------------------------------------------
ADAPTIVE QUERY EXECUTION (AQE) — re-plan where the barrier already is
-----------------------------------------------------------------------------
The optimizer's estimates are guesses from stale stats; a filter's TRUE
selectivity is unknowable until you run it. Classic failure: stats say a join
input is 10M rows, so the planner picks sort-merge; at runtime the filtered
input is 200 rows and a broadcast would have been free. Spark 3's insight:
a shuffle boundary is a FULL BARRIER anyway (Day 37) — map output sizes are
sitting right there — so re-run the planner mid-query with TRUE sizes:
  1. Late-decide join strategy (sort-merge -> broadcast when actual size is tiny).
  2. Split SKEWED shuffle partitions into sub-tasks (duplicate the other side's
     matching bucket) so one hot partition stops defining stage runtime.
  3. Coalesce hundreds of near-empty post-shuffle partitions into a few.

War story shape: nightly job fine for months, then a marketing campaign made
one customer_id 40% of events. Static plan: sort-merge join, one 3-hour task,
2 a.m. page. AQE skew-split (or salting, pre-AQE) turned the straggler into 8
parallel sub-tasks. That incident is demo 4.
=============================================================================
"""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass


# --- Import Day 37's engine by path (same pattern as the phase capstones) ----

def _load(module_name: str, filename: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


d37 = _load("day_37_spark_execution_model", "day_37_spark_execution_model.py")


# =============================================================================
# 1. Expressions and logical plan nodes — immutable trees.
# =============================================================================

@dataclass(frozen=True)
class Col:
    name: str


@dataclass(frozen=True)
class Lit:
    value: object


@dataclass(frozen=True)
class BinOp:
    op: str                    # '+', '*', '==', '>', '<'
    left: object
    right: object


def eval_expr(e, row: dict):
    if isinstance(e, Col):
        return row[e.name]
    if isinstance(e, Lit):
        return e.value
    l, r = eval_expr(e.left, row), eval_expr(e.right, row)
    return {"+": lambda: l + r, "*": lambda: l * r, "==": lambda: l == r,
            ">": lambda: l > r, "<": lambda: l < r}[e.op]()


def refs(e) -> frozenset:
    """Which columns does this expression reference? Drives pushdown + pruning."""
    if isinstance(e, Col):
        return frozenset([e.name])
    if isinstance(e, Lit):
        return frozenset()
    return refs(e.left) | refs(e.right)


# Logical operators. Filter keeps a TUPLE of conjuncts so pushdown can route
# each predicate independently (WHERE a AND b splits).

@dataclass(frozen=True)
class Scan:
    table: str
    columns: tuple


@dataclass(frozen=True)
class Filter:
    child: object
    conjuncts: tuple           # tuple of boolean expressions, ANDed


@dataclass(frozen=True)
class Project:
    child: object
    columns: tuple


@dataclass(frozen=True)
class Join:
    left: object
    right: object
    key: str                   # equi-join column present on both sides


@dataclass(frozen=True)
class Aggregate:
    child: object
    group_col: str
    agg_col: str               # SUM(agg_col) GROUP BY group_col


def output_columns(plan, catalog) -> frozenset:
    """The columns a subtree produces — pushdown needs to know which side of a
    join can absorb a predicate."""
    if isinstance(plan, Scan):
        return frozenset(plan.columns)
    if isinstance(plan, Filter):
        return output_columns(plan.child, catalog)
    if isinstance(plan, Project):
        return frozenset(plan.columns)
    if isinstance(plan, Join):
        return output_columns(plan.left, catalog) | output_columns(plan.right, catalog)
    if isinstance(plan, Aggregate):
        return frozenset([plan.group_col, plan.agg_col])
    raise AssertionError(plan)


def format_plan(plan, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(plan, Scan):
        return f"{pad}Scan {plan.table}{list(plan.columns)}"
    if isinstance(plan, Filter):
        preds = " AND ".join(_fmt_expr(c) for c in plan.conjuncts)
        return f"{pad}Filter [{preds}]\n" + format_plan(plan.child, indent + 1)
    if isinstance(plan, Project):
        return f"{pad}Project {list(plan.columns)}\n" + format_plan(plan.child, indent + 1)
    if isinstance(plan, Join):
        return (f"{pad}Join key={plan.key}\n" + format_plan(plan.left, indent + 1)
                + "\n" + format_plan(plan.right, indent + 1))
    if isinstance(plan, Aggregate):
        return (f"{pad}Aggregate SUM({plan.agg_col}) BY {plan.group_col}\n"
                + format_plan(plan.child, indent + 1))
    raise AssertionError(plan)


def _fmt_expr(e) -> str:
    if isinstance(e, Col):
        return e.name
    if isinstance(e, Lit):
        return repr(e.value)
    return f"({_fmt_expr(e.left)} {e.op} {_fmt_expr(e.right)})"


# =============================================================================
# 2. Rule-based rewrites: pattern-matching tree transforms.
# =============================================================================

def fold_constants(e):
    """Rewrite Lit-only subtrees to their value: (Lit(0.9) * Lit(1000)) -> Lit(900).
    Real Catalyst does this so the comparison isn't re-computed per row."""
    if isinstance(e, BinOp):
        l, r = fold_constants(e.left), fold_constants(e.right)
        if isinstance(l, Lit) and isinstance(r, Lit):
            return Lit(eval_expr(BinOp(e.op, l, r), {}))
        return BinOp(e.op, l, r)
    return e


def rule_constant_folding(plan, catalog):
    if isinstance(plan, Filter):
        return Filter(rule_constant_folding(plan.child, catalog),
                      tuple(fold_constants(c) for c in plan.conjuncts))
    if isinstance(plan, Project):
        return Project(rule_constant_folding(plan.child, catalog), plan.columns)
    if isinstance(plan, Join):
        return Join(rule_constant_folding(plan.left, catalog),
                    rule_constant_folding(plan.right, catalog), plan.key)
    if isinstance(plan, Aggregate):
        return Aggregate(rule_constant_folding(plan.child, catalog),
                         plan.group_col, plan.agg_col)
    return plan


def rule_predicate_pushdown(plan, catalog):
    """Filter(Join(L, R), preds): route each conjunct to the side that has all
    its columns. A pushed filter runs BEFORE the shuffle -> fewer records
    exchanged (Day 37 demo 3, now done automatically)."""
    if isinstance(plan, Filter):
        child = rule_predicate_pushdown(plan.child, catalog)
        if isinstance(child, Filter):                     # merge stacked filters
            return rule_predicate_pushdown(
                Filter(child.child, child.conjuncts + plan.conjuncts), catalog)
        if isinstance(child, Join):
            left_cols = output_columns(child.left, catalog)
            right_cols = output_columns(child.right, catalog)
            to_left, to_right, stay = [], [], []
            for c in plan.conjuncts:
                if refs(c) <= left_cols:
                    to_left.append(c)
                elif refs(c) <= right_cols:
                    to_right.append(c)
                else:
                    stay.append(c)                        # touches both sides
            new_l = Filter(child.left, tuple(to_left)) if to_left else child.left
            new_r = Filter(child.right, tuple(to_right)) if to_right else child.right
            out = Join(rule_predicate_pushdown(new_l, catalog),
                       rule_predicate_pushdown(new_r, catalog), child.key)
            return Filter(out, tuple(stay)) if stay else out
        return Filter(child, plan.conjuncts)
    if isinstance(plan, Project):
        return Project(rule_predicate_pushdown(plan.child, catalog), plan.columns)
    if isinstance(plan, Join):
        return Join(rule_predicate_pushdown(plan.left, catalog),
                    rule_predicate_pushdown(plan.right, catalog), plan.key)
    if isinstance(plan, Aggregate):
        return Aggregate(rule_predicate_pushdown(plan.child, catalog),
                         plan.group_col, plan.agg_col)
    return plan


def rule_column_pruning(plan, catalog, required: frozenset | None = None):
    """Top-down: track which columns the parent actually needs; the Scan at the
    bottom reads ONLY those. This is what makes columnar formats pay off
    (Day 31: bytes read scale with referenced columns)."""
    if required is None:
        required = output_columns(plan, catalog)
    if isinstance(plan, Scan):
        keep = tuple(c for c in plan.columns if c in required)
        return Scan(plan.table, keep)
    if isinstance(plan, Filter):
        need = required | frozenset().union(*[refs(c) for c in plan.conjuncts])
        return Filter(rule_column_pruning(plan.child, catalog, need), plan.conjuncts)
    if isinstance(plan, Project):
        keep = tuple(c for c in plan.columns if c in required)
        return Project(rule_column_pruning(plan.child, catalog, frozenset(keep)), keep)
    if isinstance(plan, Join):
        need = required | {plan.key}
        left_cols = output_columns(plan.left, catalog)
        right_cols = output_columns(plan.right, catalog)
        return Join(rule_column_pruning(plan.left, catalog, need & left_cols),
                    rule_column_pruning(plan.right, catalog, need & right_cols),
                    plan.key)
    if isinstance(plan, Aggregate):
        need = frozenset([plan.group_col, plan.agg_col])
        return Aggregate(rule_column_pruning(plan.child, catalog, need),
                         plan.group_col, plan.agg_col)
    raise AssertionError(plan)


def optimize(plan, catalog):
    """The optimizer = an ordered batch of rules run over the tree (real
    Catalyst runs batches to fixed point; ours converge in one pass each)."""
    plan = rule_constant_folding(plan, catalog)
    plan = rule_predicate_pushdown(plan, catalog)
    plan = rule_column_pruning(plan, catalog)
    return plan


# =============================================================================
# 3. Physical planning: size estimates -> join strategy.
#    Selectivity math reused from day_12c (phase 3): 1/NDV, 1/max(NDV).
# =============================================================================

BROADCAST_THRESHOLD_BYTES = 10_000       # "spark.sql.autoBroadcastJoinThreshold"
HASH_BUILD_BUDGET_BYTES = 200_000        # per-partition hash table budget
ROW_BYTES_PER_COL = 8                    # teaching knob, like Day 31's BYTES


def estimate_rows(plan, catalog) -> float:
    """Cardinality estimation — day_12c's estimators applied to a plan tree."""
    if isinstance(plan, Scan):
        return catalog[plan.table]["rows"]
    if isinstance(plan, Filter):
        rows = estimate_rows(plan.child, catalog)
        for c in plan.conjuncts:
            if isinstance(c, BinOp) and c.op == "==" and isinstance(c.left, Col):
                ndv = _ndv(plan.child, c.left.name, catalog)
                rows *= 1.0 / max(ndv, 1)               # day_12c: sel(=) = 1/NDV
            else:
                rows *= 1.0 / 3.0                       # System R range default
        return rows
    if isinstance(plan, Project):
        return estimate_rows(plan.child, catalog)
    if isinstance(plan, Join):
        l, r = estimate_rows(plan.left, catalog), estimate_rows(plan.right, catalog)
        ndv = max(_ndv(plan.left, plan.key, catalog), _ndv(plan.right, plan.key, catalog))
        return l * r / max(ndv, 1)                      # day_12c join estimator
    if isinstance(plan, Aggregate):
        return _ndv(plan.child, plan.group_col, catalog)
    raise AssertionError(plan)


def _ndv(plan, col: str, catalog) -> int:
    """NDV for a column: find the scan under `plan` that carries it."""
    if isinstance(plan, Scan):
        return catalog[plan.table]["ndv"].get(col, catalog[plan.table]["rows"])
    if isinstance(plan, Join):
        for side in (plan.left, plan.right):
            if col in output_columns(side, catalog):
                return _ndv(side, col, catalog)
    if isinstance(plan, (Filter, Project, Aggregate)):
        return _ndv(plan.child, col, catalog)
    raise AssertionError(f"no NDV for {col}")


def estimate_bytes(plan, catalog) -> float:
    return estimate_rows(plan, catalog) * len(output_columns(plan, catalog)) \
        * ROW_BYTES_PER_COL


def choose_join_strategy(left_bytes: float, right_bytes: float,
                         num_partitions: int = 4) -> str:
    """The physical-join decision every Databricks loop asks about."""
    if min(left_bytes, right_bytes) <= BROADCAST_THRESHOLD_BYTES:
        return "broadcast_hash"          # ship small side; big side NOT shuffled
    if min(left_bytes, right_bytes) / num_partitions <= HASH_BUILD_BUDGET_BYTES:
        return "shuffle_hash"            # exchange both, hash smaller per partition
    return "sort_merge"                  # exchange both, sort+merge: spills safely


# =============================================================================
# 4. Compile a (logical) plan to Day 37's engine and execute it.
#    Join strategy changes the RDD graph -> the shuffle counter proves the win.
# =============================================================================

class Executor:
    def __init__(self, catalog, tables: dict[str, list[dict]],
                 num_partitions: int = 4):
        self.catalog = catalog
        self.tables = tables
        self.n = num_partitions
        self.scheduler = d37.DAGScheduler()
        self.scan_cells = 0              # rows * columns read at the scans
        self.broadcast_rows = 0

    def _compile(self, plan, join_strategy_for=None):
        """Logical tree -> Day 37 RDD graph. `join_strategy_for` lets AQE
        override the static choice for a specific Join node."""
        if isinstance(plan, Scan):
            rows = [{c: r[c] for c in plan.columns} for r in self.tables[plan.table]]
            self.scan_cells += len(rows) * max(len(plan.columns), 1)
            return d37.parallelize(rows, self.n)
        if isinstance(plan, Filter):
            child = self._compile(plan.child, join_strategy_for)
            conj = plan.conjuncts
            return child.filter(lambda row: all(eval_expr(c, row) for c in conj))
        if isinstance(plan, Project):
            child = self._compile(plan.child, join_strategy_for)
            cols = plan.columns
            return child.map(lambda row: {c: row[c] for c in cols})
        if isinstance(plan, Aggregate):
            child = self._compile(plan.child, join_strategy_for)
            g, a = plan.group_col, plan.agg_col
            return child.map(lambda row: (row[g], row[a])) \
                        .group_by_key(self.n).map_values(sum)
        if isinstance(plan, Join):
            strategy = (join_strategy_for or {}).get(id(plan)) \
                or self.static_strategy(plan)
            left = self._compile(plan.left, join_strategy_for)
            key = plan.key
            if strategy == "broadcast_hash":
                # materialize the small (right) side and ship it to every task:
                # the LEFT side never touches a shuffle.
                small = d37.DAGScheduler().collect(self._compile(plan.right, join_strategy_for))
                self.broadcast_rows += len(small)
                by_key: dict = {}
                for r in small:
                    by_key.setdefault(r[key], []).append(r)
                return left.flat_map(
                    lambda row: [{**row, **m} for m in by_key.get(row[key], [])])
            # shuffle_hash and sort_merge both EXCHANGE BOTH SIDES (Day 37 join);
            # they differ in the per-partition algorithm (hash build vs sort+merge,
            # see day_12b) — same data movement, which is what we count.
            right = self._compile(plan.right, join_strategy_for)
            return left.map(lambda row: (row[key], row)) \
                .join(right.map(lambda row: (row[key], row)), self.n) \
                .map(lambda kv: {**kv[1][0], **kv[1][1]})
        raise AssertionError(plan)

    def static_strategy(self, join: Join) -> str:
        return choose_join_strategy(estimate_bytes(join.left, self.catalog),
                                    estimate_bytes(join.right, self.catalog))

    def run(self, plan, join_strategy_for=None) -> list:
        rdd = self._compile(plan, join_strategy_for)
        return self.scheduler.collect(rdd)


# =============================================================================
# 5. AQE: execute the join inputs FIRST, re-plan with TRUE sizes.
# =============================================================================

def run_with_aqe(plan, catalog, tables) -> tuple[list, dict]:
    """Find the Join, run its two input subtrees to completion (that barrier
    exists anyway — it's the shuffle boundary), then choose the join strategy
    from ACTUAL sizes instead of estimates."""
    join = _find_join(plan)
    ex_probe = Executor(catalog, tables)
    left_rows = d37.DAGScheduler().collect(ex_probe._compile(join.left))
    right_rows = d37.DAGScheduler().collect(ex_probe._compile(join.right))
    true_left = len(left_rows) * len(output_columns(join.left, catalog)) * ROW_BYTES_PER_COL
    true_right = len(right_rows) * len(output_columns(join.right, catalog)) * ROW_BYTES_PER_COL
    runtime_choice = choose_join_strategy(true_left, true_right)
    info = {
        "static": Executor(catalog, tables).static_strategy(join),
        "adaptive": runtime_choice,
        "true_left_bytes": true_left,
        "true_right_bytes": true_right,
    }
    ex = Executor(catalog, tables)
    result = ex.run(plan, join_strategy_for={id(join): runtime_choice})
    info["shuffle_records"] = ex.scheduler.metrics.shuffle_records
    return result, info


def _find_join(plan):
    if isinstance(plan, Join):
        return plan
    for attr in ("child", "left", "right"):
        if hasattr(plan, attr):
            found = _find_join(getattr(plan, attr))
            if found:
                return found
    return None


# --- AQE skew handling: split an oversized shuffle partition into sub-tasks --

def skew_split_join(left: list[tuple], right: list[tuple], num_partitions: int,
                    skew_factor: float = 3.0) -> tuple[list, dict]:
    """A shuffle join where, AFTER the map-side exchange, any reducer bucket
    bigger than skew_factor * median is split into sub-tasks; each sub-task
    joins its slice against a DUPLICATED copy of the right side's bucket.
    Returns (joined rows, info about task sizes)."""
    lbuckets = [[] for _ in range(num_partitions)]
    rbuckets = [[] for _ in range(num_partitions)]
    for k, v in left:
        lbuckets[d37.bucket_of(k, num_partitions)].append((k, v))
    for k, v in right:
        rbuckets[d37.bucket_of(k, num_partitions)].append((k, v))

    sizes = sorted(len(b) for b in lbuckets)
    median = sizes[len(sizes) // 2] or 1
    tasks: list[tuple[list, list]] = []           # (left slice, right bucket copy)
    for lb, rb in zip(lbuckets, rbuckets):
        if len(lb) > skew_factor * median:        # SKEWED: split into sub-tasks
            n_sub = -(-len(lb) // median)         # ceil to ~median-sized slices
            step = -(-len(lb) // n_sub)
            for i in range(0, len(lb), step):
                tasks.append((lb[i:i + step], rb))  # right bucket DUPLICATED
        else:
            tasks.append((lb, rb))

    out = []
    for lslice, rb in tasks:
        build: dict = {}
        for k, v in rb:
            build.setdefault(k, []).append(v)
        for k, v in lslice:
            for rv in build.get(k, []):
                out.append((k, (v, rv)))
    info = {"tasks": len(tasks),
            "max_task_input": max(len(t[0]) for t in tasks),
            "unsplit_max": max(len(b) for b in lbuckets)}
    return sorted(out), info


# --- Demos -------------------------------------------------------------------

def make_catalog_and_tables():
    """sales: 20k rows, 6 cols. users: 500 rows, 4 cols, 5 regions. The stats
    the optimizer sees are CORRECT here (AQE demo later corrupts them)."""
    sales = [{"sale_id": i, "user_id": i % 500, "amount": (i * 7) % 1000,
              "category": ["hw", "sw", "svc"][i % 3], "ts": i, "coupon": i % 11}
             for i in range(20_000)]
    users = [{"user_id": u, "region": ["EU", "US", "APAC", "LATAM", "ME"][u % 5],
              "name": f"user{u}", "age": 20 + u % 50} for u in range(500)]
    catalog = {
        "sales": {"rows": len(sales), "ndv": {"sale_id": 20_000, "user_id": 500,
                                              "amount": 1000, "category": 3,
                                              "ts": 20_000, "coupon": 11}},
        "users": {"rows": len(users), "ndv": {"user_id": 500, "region": 5,
                                              "name": 500, "age": 50}},
    }
    return catalog, {"sales": sales, "users": users}


def the_query():
    """SELECT category, SUM(amount) FROM sales JOIN users USING(user_id)
       WHERE region == 'EU' AND amount > 0.9 * 1000  GROUP BY category
    — written the NAIVE way: every filter sits ABOVE the join."""
    scan_sales = Scan("sales", ("sale_id", "user_id", "amount", "category", "ts", "coupon"))
    scan_users = Scan("users", ("user_id", "region", "name", "age"))
    joined = Join(scan_sales, scan_users, key="user_id")
    filtered = Filter(joined, (
        BinOp("==", Col("region"), Lit("EU")),
        BinOp(">", Col("amount"), BinOp("*", Lit(0.9), Lit(1000))),  # foldable
    ))
    return Aggregate(filtered, group_col="category", agg_col="amount")


def eager_answer(tables) -> dict:
    out: dict = {}
    users = {u["user_id"]: u for u in tables["users"]}
    for s in tables["sales"]:
        u = users[s["user_id"]]
        if u["region"] == "EU" and s["amount"] > 900:
            out[s["category"]] = out.get(s["category"], 0) + s["amount"]
    return out


def demo_rewrites_change_the_tree() -> None:
    print("Demo 1: the three classic rewrites, as tree transforms")
    catalog, _ = make_catalog_and_tables()
    plan = the_query()
    opt = optimize(plan, catalog)
    print("  NAIVE:\n" + _indent(format_plan(plan), 4))
    print("  OPTIMIZED:\n" + _indent(format_plan(opt), 4))
    # constant folding: 0.9 * 1000 became a literal
    txt = format_plan(opt)
    assert "0.9" not in txt and "900.0" in txt
    # pushdown: filters now live UNDER the join
    assert txt.index("Filter") > txt.index("Aggregate")
    assert txt.index("Join") < txt.index("Filter"), "filters pushed below the join"
    # pruning: sales scan lost ts/coupon/sale_id, users scan lost name/age
    assert _scan_cols(opt, "sales") == ("user_id", "amount", "category")
    assert _scan_cols(opt, "users") == ("user_id", "region")
    print("  [ok] folding + pushdown + pruning, all as pattern-matched tree rewrites")


def _scan_cols(plan, table):
    if isinstance(plan, Scan):
        return plan.columns if plan.table == table else None
    for attr in ("child", "left", "right"):
        if hasattr(plan, attr):
            got = _scan_cols(getattr(plan, attr), table)
            if got is not None:
                return got
    return None


def _indent(text, n):
    return "\n".join(" " * n + line for line in text.splitlines())


def demo_optimized_moves_fewer_rows() -> None:
    print("\nDemo 2: same answer, measurably fewer records through the pipeline")
    catalog, tables = make_catalog_and_tables()
    naive, opt = the_query(), optimize(the_query(), catalog)

    ex_naive = Executor(catalog, tables)
    r1 = dict(ex_naive.run(naive))
    ex_opt = Executor(catalog, tables)
    r2 = dict(ex_opt.run(opt))
    assert r1 == r2 == eager_answer(tables), "rewrites must NEVER change results"

    n, o = ex_naive.scheduler.metrics, ex_opt.scheduler.metrics
    print(f"  shuffled records: naive {n.shuffle_records:>7,} -> optimized {o.shuffle_records:>7,}")
    print(f"  scan cells read:  naive {ex_naive.scan_cells:>7,} -> optimized {ex_opt.scan_cells:>7,}")
    assert o.shuffle_records < n.shuffle_records / 4
    assert ex_opt.scan_cells * 2 <= ex_naive.scan_cells
    print("  [ok] pushdown shrinks the shuffle; pruning shrinks the scan; answers identical")


def demo_join_strategy_by_size() -> None:
    print("\nDemo 3: physical join selection is a size-estimate decision")
    # 500-row users table -> tiny -> broadcast; two big tables -> sort-merge.
    small = 500 * 2 * ROW_BYTES_PER_COL
    big = 20_000 * 3 * ROW_BYTES_PER_COL
    huge = 5_000_000 * 3 * ROW_BYTES_PER_COL
    assert choose_join_strategy(big, small) == "broadcast_hash"
    assert choose_join_strategy(big, big) == "shuffle_hash"
    assert choose_join_strategy(huge, huge) == "sort_merge"
    print(f"  (big, small=8KB)  -> {choose_join_strategy(big, small)}")
    print(f"  (big, big=480KB)  -> {choose_join_strategy(big, big)}")
    print(f"  (huge, huge)      -> {choose_join_strategy(huge, huge)}")

    # and the choice changes the PHYSICAL DAG: broadcast never shuffles sales.
    catalog, tables = make_catalog_and_tables()
    opt = optimize(the_query(), catalog)
    join = _find_join(opt)
    ex_b = Executor(catalog, tables)
    rb = dict(ex_b.run(opt, join_strategy_for={id(join): "broadcast_hash"}))
    ex_s = Executor(catalog, tables)
    rs = dict(ex_s.run(opt, join_strategy_for={id(join): "sort_merge"}))
    assert rb == rs == eager_answer(tables)
    b, s = ex_b.scheduler.metrics, ex_s.scheduler.metrics
    print(f"  broadcast join: {b.shuffles} shuffle (only the final GROUP BY), "
          f"{b.shuffle_records:,} records")
    print(f"  sort-merge:     {s.shuffles} shuffles, {s.shuffle_records:,} records")
    assert b.shuffles < s.shuffles and b.shuffle_records < s.shuffle_records
    print("  [ok] broadcasting the 500-row side deletes the big side's exchange entirely")


def demo_aqe_flips_the_join() -> None:
    print("\nDemo 4a: AQE — stale stats pick sort-merge; runtime truth says broadcast")
    catalog, tables = make_catalog_and_tables()
    # Corrupt the stats: ANALYZE hasn't run since a big purge, so the catalog
    # still claims both tables are huge. The planner can only trust it.
    catalog["users"]["rows"] = 2_000_000
    catalog["sales"]["rows"] = 5_000_000
    plan = optimize(the_query(), catalog)
    static_choice = Executor(catalog, tables).static_strategy(_find_join(plan))
    result, info = run_with_aqe(plan, catalog, tables)
    assert static_choice == "sort_merge", "planner trusted the stale 2M estimate"
    assert info["adaptive"] == "broadcast_hash", \
        "at the stage barrier the filtered users side is truly tiny"
    assert dict(result) == eager_answer(tables)
    print(f"  static plan (stats say 2M users):   {info['static']}")
    print(f"  AQE re-plan (true size "
          f"{info['true_right_bytes']:,} bytes): {info['adaptive']}")
    print("  [ok] the shuffle barrier already exists — re-planning there is free")


def demo_aqe_skew_split() -> None:
    print("\nDemo 4b: AQE — split the skewed shuffle partition into sub-tasks")
    # 70% of left rows share one hot key (the marketing-campaign customer).
    left = [("hot", i) if i % 10 < 7 else (f"k{i % 40}", i) for i in range(8_000)]
    right = [("hot", "vip")] + [(f"k{i}", f"tier{i % 3}") for i in range(40)]

    split_out, info = skew_split_join(left, right, num_partitions=8)
    plain_out, _ = skew_split_join(left, right, num_partitions=8,
                                   skew_factor=float("inf"))  # splitting disabled
    assert split_out == plain_out, "skew split must not change the join result"
    print(f"  without split: max task input = {info['unsplit_max']:,} rows "
          f"(the straggler)")
    print(f"  with split:    {info['tasks']} tasks, max task input = "
          f"{info['max_task_input']:,} rows")
    assert info["max_task_input"] < info["unsplit_max"] / 4
    print("  [ok] one 3-hour task becomes N parallel median-sized ones; result identical")


def main() -> None:
    demo_rewrites_change_the_tree()
    demo_optimized_moves_fewer_rows()
    demo_join_strategy_by_size()
    demo_aqe_flips_the_join()
    demo_aqe_skew_split()
    print("\nAll demos passed (Catalyst-style optimizer + AQE over the Day 37 engine).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW REAL CATALYST/AQE DIFFER
# =============================================================================
# - Catalyst rules are written against a generic TreeNode with `transformUp`/
#   `transformDown` + Scala pattern matching; batches run until FIXED POINT.
#   Ours are hand-recursive one-pass functions — same shape, less machinery.
# - Real analysis phase first resolves names/types against the catalog
#   (UnresolvedAttribute -> AttributeReference with an exprId); we skip analysis.
# - Spark's CBO (when stats exist) also reorders multi-way joins — exactly the
#   day_12c dynamic program; we deliberately kept one join and reused 12c's
#   selectivity math instead of duplicating the DP.
# - AQE really re-optimizes the WHOLE remaining logical plan at each stage
#   completion (query stages), using MapOutputStatistics; it also COALESCES
#   small post-shuffle partitions, which we mention but don't model.
# - Broadcast in real Spark ships the table to executors once (torrent), not
#   per task; and "sort_merge vs shuffle_hash" differ in sort order + spill
#   behavior — day_12b builds those algorithms row by row.
# - Photon (Day 39) replaces the generated JVM code with a native vectorized
#   engine — Catalyst still plans; Photon executes.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Catalyst = SQL/DataFrame -> logical plan -> RULE-REWRITTEN logical plan ->
#   cost-picked physical plan -> Day 37 stages. Plans are immutable trees;
#   optimizations are pattern-matching tree transforms run to fixed point.
# - The big three rewrites: PREDICATE PUSHDOWN (filter below the join/shuffle),
#   COLUMN PRUNING (scan only referenced columns), CONSTANT FOLDING (evaluate
#   literal math once). Same answer, provably fewer rows/bytes in flight.
# - Physical join choice is a SIZE decision: small side under the broadcast
#   threshold -> broadcast hash (big side never shuffled); else shuffle-hash
#   (memory-risky) vs sort-merge (spills safely, the robust default).
# - Estimates come from stats (1/NDV selectivity, 1/max(NDV) joins — day_12c)
#   and estimates LIE: stale stats, correlated predicates, opaque UDFs.
# - AQE fixes wrong guesses at runtime: the shuffle is already a barrier, so
#   Spark re-plans there with TRUE sizes — flipping sort-merge to broadcast,
#   SPLITTING skewed partitions (duplicate the other side's bucket), and
#   coalescing tiny partitions.
# - Interview one-liner: "Catalyst optimizes the plan it can PROVE; AQE
#   re-optimizes with the numbers it can only OBSERVE."
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Armbrust et al., "Spark SQL: Relational Data Processing in Spark" (2015,
#   SIGMOD) — the Catalyst paper: immutable plan trees, rule batches to fixed
#   point, the four phases (analysis/optimization/physical/codegen) —
#   https://people.csail.mit.edu/matei/papers/2015/sigmod_spark_sql.pdf
# - Databricks — "Deep Dive into Spark SQL's Catalyst Optimizer" — pattern-
#   matching tree transforms in Scala; predicate pushdown/pruning worked out —
#   https://www.databricks.com/blog/2015/04/13/deep-dive-into-spark-sqls-catalyst-optimizer.html
# - Databricks — "Adaptive Query Execution: Speeding Up Spark SQL at Runtime"
#   — coalesce partitions, sort-merge->broadcast, skew-split, all at the
#   shuffle barrier —
#   https://www.databricks.com/blog/2020/05/29/adaptive-query-execution-speeding-up-spark-sql-at-runtime.html
# - Spark — SQL Performance Tuning, "Adaptive Query Execution" — the exact
#   config knobs for AQE (coalesce, skew join, join-strategy switching) —
#   https://spark.apache.org/docs/latest/sql-performance-tuning.html#adaptive-query-execution
# =============================================================================
