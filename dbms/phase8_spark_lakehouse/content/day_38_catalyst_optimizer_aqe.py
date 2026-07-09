"""
=============================================================================
Day 38 — Catalyst & AQE: Rule-Based Rewrites, Join Strategy, Runtime Re-Planning
=============================================================================

Probed at: Databricks (guaranteed — they wrote Catalyst), Snowflake, Google,
Uber. "What does Catalyst actually do?", "when does Spark broadcast a join?",
"what problem does Adaptive Query Execution solve?". Day 37 built the engine
that RUNS plans; this day builds the thing that CHOOSES them — and then fixes
its own mistakes at runtime.

Catalyst is Spark's query optimizer: it takes a SQL string or a DataFrame
program, turns it into a tree of relational operators, and rewrites that tree
into a physical plan for the Day 37 engine to run. Adaptive Query Execution
(AQE) is the newer half of the story — it re-plans the query WHILE IT RUNS,
using the exact row counts it measures at each shuffle boundary. The one thing
an operator says that a reader doesn't: "The optimizer can only optimize what it
can PROVE about your plan, and two things routinely defeat it — a UDF (an opaque
black box it cannot see through) and stale statistics (so it guesses sizes and
picks the wrong join). AQE exists precisely because those static guesses are so
often wrong; it swaps them for measured truth at the one place the query is
already paused."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION built ON TOP of Day 37's
mini-Spark: logical plans compile down to Day 37 RDD graphs, so every claim
("fewer records crossed the shuffle") is measured by the same Metrics counter.
There is no real Scala TreeNode, no codegen, no catalog server — we model the
tree rewrites, the size-based join choice, and the runtime re-plan, which is
the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
THE FOUR CATALYST PHASES (know them by name):

    SQL / DataFrame ops
      1. ANALYSIS            resolve names/types against the CATALOG
                             (UnresolvedAttribute -> AttributeReference)
      2. LOGICAL OPTIMIZATION rule-based rewrites to fixed point: predicate
                             pushdown, projection (column) pruning, constant
                             folding, null propagation, boolean simplification
      3. PHYSICAL PLANNING   generate candidate PHYSICAL plans, pick one with
                             the COST MODEL (join strategy, exchange placement)
      4. CODE GENERATION     whole-stage codegen fuses a whole pipeline of
                             operators into ONE generated Java method
        -> RDD               (Day 37: stages, shuffles, tasks)

Catalyst's core trick: plans are IMMUTABLE TREES and optimizations are
PATTERN-MATCHING TREE TRANSFORMS applied until fixed point. We implement the
three classic logical rewrites every interviewer asks for:
  PREDICATE PUSHDOWN — move a filter below a join/shuffle so fewer rows flow.
  COLUMN PRUNING     — read only referenced columns (columnar scan, Day 31).
  CONSTANT FOLDING   — evaluate literal math once at plan time, not per row.

WHOLE-STAGE CODEGEN is the big CONSTANT-FACTOR win, so it earns its own note.
Without it, each operator is a separate object and the engine walks the tree
row-by-row with a virtual `next()` call per operator per row (the "Volcano"
model, Day 39) and materializes a row between every operator. Whole-stage
codegen instead emits a single Java method for an entire chain of narrow
operators — a tight `for` loop with the filter and projection inlined —
eliminating the virtual calls and the intermediate materialization. This is why
a plan node reads `*(2) Project` (the star meaning "codegen'd") and why losing
codegen quietly makes a stage several times slower.

-----------------------------------------------------------------------------
PHYSICAL JOIN SELECTION (the size-estimate decision)
-----------------------------------------------------------------------------
Cost-based optimization needs STATISTICS. They come from
`ANALYZE TABLE t COMPUTE STATISTICS FOR COLUMNS ...`, which populates row counts
and per-column NDV in the catalog. WITHOUT them Spark falls back to guessing
sizes (often from raw file bytes), and a wrong size estimate means a wrong join
strategy. Given estimated sizes (we reuse the selectivity math of
dbms/phase3_indexing/content/day_12c_cost_based_optimizer.py — 1/NDV equality,
1/max(NDV) joins), Catalyst picks among:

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

And the one to fear: BROADCAST NESTED LOOP JOIN — the fallback when there is NO
equi-join condition (a `<`, a `<>`, or a UDF predicate). It compares every left
row against every right row: an O(L x R) cartesian product that, on two large
tables, never finishes. Seeing `BroadcastNestedLoopJoin` on big inputs in a plan
is a red flag that your join condition isn't an equality the planner can hash on.

Day 12b built these join algorithms row-by-row; here we only CHOOSE among them.

-----------------------------------------------------------------------------
ADAPTIVE QUERY EXECUTION (AQE) — re-plan where the barrier already is
-----------------------------------------------------------------------------
WHY AQE EXISTS AT ALL: static cost-based optimization is only as good as its
statistics, and in a lakehouse the statistics are usually stale (no one ran
ANALYZE since the last big load), missing entirely (raw files just landed), or
defeated by filters the optimizer cannot see through (a UDF's selectivity is
unknowable at plan time). RUNTIME statistics, by contrast, are EXACT. Spark 3's
insight: a shuffle boundary is a FULL BARRIER anyway (Day 37) — the map output
sizes it just wrote are sitting right there — so re-run the planner mid-query
with TRUE sizes for the rest of the plan. The three things AQE does:
  1. COALESCE shuffle partitions: after a shuffle it sees the real output is
     5 MB, not the 200 partitions the static plan assumed, and merges the near-
     empty ones into a handful (auto-fixing the "200 partitions for 5 MB" knob).
  2. SWITCH a sort-merge join to a BROADCAST join once it measures that the
     build side is actually tiny (the estimate said 10M rows; it's 200).
  3. SKEW JOIN handling: detect a partition far above the median and SPLIT it
     into sub-partitions, replicating the matching side's bucket, so one hot
     partition stops defining the stage's runtime.

War story shape: nightly job fine for months, then a marketing campaign made
one customer_id 40% of events. Static plan: sort-merge join, one 3-hour task,
2 a.m. page. AQE skew-split (or salting, pre-AQE) turned the straggler into 8
parallel sub-tasks. That incident is demo 4b.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
Catalyst is not opt-in — every DataFrame/Dataset/Spark SQL query goes through
it, which is the whole argument for preferring the DataFrame API over raw RDDs
(Day 37): the optimizer can only help a plan it can SEE. Lean on it hardest
when your query is relational (filters, projections, joins, aggregations) over
structured data. Turn ON and keep AQE on (`spark.sql.adaptive.enabled`, default
true in Spark 3.2+) for essentially every real job: skewed keys, stale stats,
and over-partitioned shuffles are the norm, not the exception, and AQE's fixes
cost nothing because the barrier already exists. Run `ANALYZE TABLE` on tables
you join repeatedly so CBO has real numbers before the first shuffle.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT / ITS LIMITS
-----------------------------------------------------------------------------
- AQE only re-plans AT SHUFFLE BOUNDARIES. A single-stage job (a map-only scan-
  filter-write with no wide dependency) never hits a barrier, so AQE has nothing
  to adapt — don't expect it to rescue a plan that never shuffles.
- CBO needs statistics you must MAINTAIN. `ANALYZE TABLE` is not automatic; stats
  go stale after every load, and stale stats are worse than none because the
  planner trusts them confidently.
- WHOLE-STAGE CODEGEN has a generated-method SIZE LIMIT (the JVM's 64 KB method
  cap; Spark's `hugeMethodLimit` guards it). On a very wide plan it silently
  FALLS BACK to the interpreted path — you lose the codegen speedup with no
  error, only a missing `*` in the plan.
- The optimizer cannot rewrite what it cannot see: a UDF, or a bad join key you
  chose, is beyond its reach (see the pathologies below). Don't rely on Catalyst
  to fix a fundamentally bad query.

-----------------------------------------------------------------------------
THE PRODUCTION PATHOLOGIES
-----------------------------------------------------------------------------
  (1) UDFs ARE OPTIMIZER BLACK BOXES — the named pathology. A Python UDF is
      opaque to Catalyst: it BLOCKS predicate pushdown (the optimizer can't know
      the UDF is a filter, so it can't move it below a join or into the scan), it
      BREAKS whole-stage codegen (the fused Java loop stops at the UDF), and it
      forces SERIALIZATION of every row to a separate Python worker process and
      back, one row at a time. A single `udf(lambda x: ...)` in a WHERE clause
      can turn a pruned, pushed-down scan of 1% of the table into a FULL SCAN of
      100%. Arrow/pandas (vectorized) UDFs mitigate the per-row serialization by
      batching, but they still don't let the optimizer see through the logic.
      Prefer built-in Spark SQL expressions (`col(...) > lit(...)`,
      `regexp_extract`, `when/otherwise`) over UDFs whenever one exists.

  (2) STALE / MISSING STATISTICS. Without fresh stats the planner picks a
      SORT-MERGE join (two shuffles, sorts) where a BROADCAST would have been
      free, because it thinks the small side is big. Worse, on a NON-EQUI join
      condition it falls back to a BROADCAST NESTED LOOP JOIN — a cartesian
      product that never finishes on large inputs. Run ANALYZE, and check the
      plan actually chose the join you expect.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR / HOW TO READ THE PLAN
-----------------------------------------------------------------------------
Everything here is read off `EXPLAIN FORMATTED` or the SQL tab's physical plan:
- JOIN NODE: `BroadcastHashJoin` vs `SortMergeJoin`. A SortMergeJoin where you
  expected a broadcast means the small side's stats are stale/missing — the 3am
  "why is this join shuffling both sides" page.
- `PushedFilters:` in the scan node. A NON-EMPTY list means predicate pushdown
  worked; an EMPTY list (often because a UDF sits in the filter) means every row
  is read — the leading indicator of an accidental full scan.
- `WholeStageCodegen` boxes (and the `*` prefix on operators). An operator with
  NO star broke the fusion — usually a UDF or an unsupported operator — and that
  stage will run several times slower.
- AQE: `AdaptiveSparkPlan isFinalPlan=true` at the root, with re-optimized
  sub-plans (coalesced partitions, a join flipped to broadcast, `skewedJoin`
  annotations). If AQE ran, the final plan differs from the initial one.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "The optimizer will fix my slow query, right?" (COMMON MISCONCEPTION)
   Only within what it can prove. It CANNOT see through a UDF (that blocks
   pushdown and codegen and forces per-row Python serialization), and it CANNOT
   fix a bad join key or a cartesian join you asked for. Catalyst optimizes the
   plan you gave it; it does not rewrite bad logic.

Q: "What does AQE actually do that CBO can't?"
   It uses EXACT runtime statistics measured at each shuffle boundary, instead
   of CBO's plan-time ESTIMATES from (often stale) catalog stats. Concretely: it
   coalesces post-shuffle partitions, flips a sort-merge join to broadcast once
   it sees the build side is tiny, and splits skewed partitions — all decided
   from measured sizes, not guesses.

Q: "Why is `WholeStageCodegen` missing from a chunk of my plan?"
   Some operator broke the fusion — most often a Python UDF, sometimes an
   operator codegen doesn't support, or a plan so wide the generated method hit
   the 64 KB JVM limit and Spark fell back to the interpreted path.

Q: "When does Spark broadcast a join, and when does it refuse?"
   It broadcasts when the estimated (or, under AQE, measured) smaller side is
   below `spark.sql.autoBroadcastJoinThreshold` (default 10 MB). It refuses when
   the side is too big, or when stats are missing so it can't tell — which is
   why stale stats produce needless sort-merge joins.

Q: "What is a broadcast nested loop join and why is it scary?"
   The fallback for a join with no equality condition (a `<` or a UDF). It
   compares every left row with every right row — O(L x R) — so on two large
   tables it effectively never finishes. Seeing it on big inputs means your
   join condition isn't hashable.

Q: "When would AQE NOT help you?"
   A job with no shuffle (single stage) — AQE only re-plans at a barrier, and a
   map-only job has none.

Q: "One-liner on the whole day?"
   "Catalyst optimizes the plan it can PROVE; AQE re-optimizes with the numbers
   it can only OBSERVE."

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
We model immutable logical-plan trees (Scan/Filter/Project/Join/Aggregate), the
three classic rule-based rewrites as recursive tree transforms, size-based join
selection reusing Day 12c's selectivity math, and AQE as "run the join inputs
first, then choose from true sizes" plus a skew-split of an oversized shuffle
bucket. Everything compiles down to Day 37's RDD engine so the shuffle-record
counter proves each win. We deliberately OMIT the real name/type analysis phase,
Scala's generic TreeNode machinery and fixed-point batches, actual whole-stage
codegen (we describe its effect, we don't emit Java), multi-way join reordering
(that is day_12c's dynamic program), and the torrent broadcast transport.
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


# --- UDF opacity + AQE partition coalescing: small additive models -----------

@dataclass(frozen=True)
class Udf:
    """An opaque user function. Catalyst cannot see inside it, so it cannot be
    pushed into the scan or fused into whole-stage codegen — it runs AFTER a
    full read of the column. Contrast a native BinOp, which Catalyst rewrites."""
    fn: object
    col: str


def scan_rows_read(table_rows: list, predicate) -> int:
    """Model a columnar scan's pushdown accounting. A NATIVE BinOp predicate is
    pushed INTO the scan, so only surviving rows are read. A UDF is opaque, so
    the scan reads EVERY row and the filter runs afterward (no pushdown)."""
    if isinstance(predicate, Udf):
        return len(table_rows)                      # full scan: UDF blocks pushdown
    return sum(1 for r in table_rows if eval_expr(predicate, r))


def coalesce_partitions(partition_sizes: list[int], target_size: int) -> list[int]:
    """AQE post-shuffle coalescing: greedily merge adjacent partitions until the
    running size reaches target_size, so a tiny result stops being spread over
    hundreds of near-empty partitions (each of which would launch a task)."""
    merged, cur = [], 0
    for s in partition_sizes:
        cur += s
        if cur >= target_size:
            merged.append(cur)
            cur = 0
    if cur > 0:
        merged.append(cur)
    return merged


def demo_udf_blocks_predicate_pushdown() -> None:
    print("\nDemo 5: a UDF is a black box — it blocks pushdown and forces a full scan")
    _, tables = make_catalog_and_tables()
    sales = tables["sales"]                          # 20_000 rows
    total = len(sales)

    # NATIVE predicate: amount > 900. Catalyst pushes it into the scan, so the
    # scan reads only the surviving rows.
    native = BinOp(">", Col("amount"), Lit(900))
    native_scanned = scan_rows_read(sales, native)

    # SAME logic wrapped in a UDF: opaque to the optimizer -> full-table scan.
    udf_pred = Udf(fn=lambda amount: amount > 900, col="amount")
    udf_scanned = scan_rows_read(sales, udf_pred)

    survivors = sum(1 for r in sales if r["amount"] > 900)
    assert native_scanned == survivors < total, "native predicate pushed into the scan"
    assert udf_scanned == total, "the UDF forced a full-table scan"
    print(f"  native amount > 900   : scanned {native_scanned:,}/{total:,} rows (pushed down)")
    print(f"  udf(lambda a: a > 900): scanned {udf_scanned:,}/{total:,} rows (FULL scan)")
    print("  [ok] one UDF in a filter defeats pushdown and codegen — prefer built-in expressions")


def demo_aqe_coalesces_shuffle_partitions() -> None:
    print("\nDemo 4c: AQE coalesces the 200-partition default down to the data's real size")
    # spark.sql.shuffle.partitions default is 200; here the real post-shuffle
    # result is tiny (600 rows spread three-ish to a partition).
    static_partitions, total_rows = 200, 600
    sizes = [total_rows // static_partitions
             + (1 if i < total_rows % static_partitions else 0)
             for i in range(static_partitions)]
    assert len(sizes) == 200 and sum(sizes) == total_rows

    coalesced = coalesce_partitions(sizes, target_size=64)
    assert sum(coalesced) == total_rows, "coalescing must not drop or add rows"
    assert len(coalesced) < 20, "hundreds of near-empty partitions merged into a few"
    print(f"  static:    {len(sizes)} partitions, avg {sum(sizes) / len(sizes):.1f} rows each")
    print(f"  coalesced: {len(coalesced)} partitions (target 64 rows) — "
          f"{len(sizes) // len(coalesced)}x fewer downstream tasks")
    print("  [ok] AQE reads the true post-shuffle size and stops wasting tasks on empty partitions")


def demo_aqe_splits_a_skewed_partition() -> None:
    print("\nDemo 4d: AQE splits ONE oversized shuffle partition into sub-tasks")
    # 70% of left rows on the hot key; that one reducer bucket dwarfs the rest.
    left = [("hot", i) if i % 10 < 7 else (f"k{i % 40}", i) for i in range(4_000)]
    right = [("hot", "vip")] + [(f"k{i}", f"t{i % 3}") for i in range(40)]

    split_out, info = skew_split_join(left, right, num_partitions=8)
    plain_out, plain_info = skew_split_join(left, right, num_partitions=8,
                                            skew_factor=float("inf"))  # no splitting
    assert split_out == plain_out, "splitting a partition must not change the result"
    assert info["max_task_input"] < plain_info["unsplit_max"] / 3
    print(f"  one skewed partition of {plain_info['unsplit_max']:,} rows -> "
          f"{info['tasks']} tasks, max {info['max_task_input']:,} rows")
    print("  [ok] the hot bucket is replicate-split; the straggler is gone, result identical")


def demo_missing_stats_picks_the_wrong_join() -> None:
    print("\nDemo 6: missing/stale stats make CBO pick sort-merge where broadcast was free")
    catalog, tables = make_catalog_and_tables()
    opt = optimize(the_query(), catalog)
    join = _find_join(opt)

    # (a) FRESH stats: the users side is truly tiny -> broadcast, big side never
    # shuffled.
    good = Executor(catalog, tables).static_strategy(join)

    # (b) MISSING stats: ANALYZE never ran, so the planner guesses sizes from raw
    # file bytes and believes BOTH tables are huge.
    stale = {"sales": {**catalog["sales"], "rows": 5_000_000},
             "users": {**catalog["users"], "rows": 3_000_000}}
    bad = Executor(stale, tables).static_strategy(join)

    assert good == "broadcast_hash", "fresh stats see the 500-row users table"
    assert bad == "sort_merge", "missing stats guess huge -> needless shuffle join"

    # the wrong choice pays a real shuffle of the big side (same actual data):
    ex_good = Executor(catalog, tables)
    ex_good.run(opt, join_strategy_for={id(join): good})
    ex_bad = Executor(stale, tables)
    ex_bad.run(opt, join_strategy_for={id(join): bad})
    g, b = ex_good.scheduler.metrics, ex_bad.scheduler.metrics
    print(f"  fresh stats -> {good}: {g.shuffles} shuffle(s), {g.shuffle_records:,} records")
    print(f"  no stats    -> {bad}: {b.shuffles} shuffle(s), {b.shuffle_records:,} records")
    assert b.shuffle_records > g.shuffle_records
    print("  [ok] run ANALYZE TABLE, or let AQE catch it at the shuffle barrier (demo 4a)")


def demo_how_real_catalyst_differs() -> None:
    print("\nDemo 7: how the real optimizer differs from this model")
    catalog, tables = make_catalog_and_tables()
    # anchor: our rewrites preserve the answer — the ONE invariant real Catalyst
    # also guarantees, no matter how it re-plans.
    assert dict(Executor(catalog, tables).run(optimize(the_query(), catalog))) \
        == eager_answer(tables)
    print("  [note] How the real system differs: real Catalyst is a generic Scala TreeNode "
          "with transformUp/transformDown and rule BATCHES run to FIXED POINT (ours are one-pass "
          "recursive functions); it runs a real analysis phase resolving names and types against a "
          "live catalog; whole-stage codegen actually EMITS Java that fuses operators (we only "
          "describe the effect); CBO reorders multi-way joins with the day_12c dynamic program; and "
          "AQE re-optimizes the whole remaining logical plan at every query-stage boundary using "
          "MapOutputStatistics, coalescing and skew-splitting for real over a torrent broadcast "
          "transport. Our record and byte counts are exact; codegen speed is not modelled.")


def main() -> None:
    demo_rewrites_change_the_tree()
    demo_optimized_moves_fewer_rows()
    demo_join_strategy_by_size()
    demo_aqe_flips_the_join()
    demo_aqe_skew_split()
    demo_aqe_coalesces_shuffle_partitions()
    demo_aqe_splits_a_skewed_partition()
    demo_udf_blocks_predicate_pushdown()
    demo_missing_stats_picks_the_wrong_join()
    demo_how_real_catalyst_differs()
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
