"""
=============================================================================
Day 39 — Vectorized Execution: Volcano's next() Tax and the Photon Answer
=============================================================================

Probed at: Databricks ("why did we build Photon?" is practically the house
question), Snowflake, ClickHouse-adjacent loops, DuckDB fans on every panel.
Day 31 showed the STORAGE half of the columnar win (read fewer bytes). This is
the EXECUTION half: given the same bytes, why does a vectorized engine beat a
row-at-a-time one by an order of magnitude on the same machine?

This is a CLEARLY-LABELED IN-PROCESS SIMULATION — but unlike most days, the
performance here is REAL: we build BOTH engines, run the SAME query over
~10^6 rows, assert bit-identical answers, and print the measured speedup.
(Asserts are on correctness and on operator-invocation counts, which are
deterministic; wall-clock is printed, not asserted.)

-----------------------------------------------------------------------------
ENGINE 1: THE VOLCANO ITERATOR MODEL (row-at-a-time)
-----------------------------------------------------------------------------
Graefe's Volcano (1990) — the classic. Every operator implements next() and
returns ONE row; the plan is a pull-pipeline of iterators:

    agg.next() -> filter.next() -> filter.next() ... -> scan.next()

Beautifully composable (any operator stacks on any other), memory-frugal (one
row in flight) — and SLOW on analytics, because PER ROW you pay:
  - a virtual next() call per operator  (1M rows x 3 ops = 3M+ calls)
  - re-interpreting the same predicate/expression per row
  - branchy code and pointer-chasing row layouts (cache-hostile)
This "interpretation overhead" is fine for OLTP (10 rows) and brutal for OLAP
(10^9 rows). Postgres executes this way (with JIT patches to soften it).

-----------------------------------------------------------------------------
ENGINE 2: VECTORIZED EXECUTION (batch-at-a-time) — MonetDB/X100 -> Photon
-----------------------------------------------------------------------------
Same operator tree, but next() returns a COLUMN BATCH (~1-4K values per
column). Three tricks carry the win:
  1. AMORTIZED INTERPRETATION: one next() per ~4096 rows, not per row. The
     inner loop is a tight primitive over a contiguous array (in a real engine:
     SIMD; in Python: a C-speed list comprehension — same idea, the loop runs
     in compiled code, not the interpreter).
  2. SELECTION VECTORS: a filter doesn't copy survivors; it emits the batch
     untouched plus an array of surviving INDICES. Downstream operators loop
     over indices — no materialization, fewer branches.
  3. LATE MATERIALIZATION: don't assemble rows until you must. Only the
     aggregated columns get touched, and only at selected positions.
Plus DICTIONARY-AWARE execution: `region == 'US'` on a dictionary-encoded
column (Day 31) is ONE string lookup, then integer-code compares per row.

-----------------------------------------------------------------------------
WHERE PHOTON SITS vs TUNGSTEN (the Databricks-specific probe)
-----------------------------------------------------------------------------
Spark's TUNGSTEN (2015) attacked the same overhead differently: whole-stage
CODE GENERATION — Catalyst fuses a stage's operators into one generated Java
loop, killing virtual calls (a "data-centric" compiled pipeline, per Neumann/
HyPer). But it still runs on the JVM (GC pauses, object headers, hard-to-
guarantee SIMD) and processes rows in the fused loop. PHOTON (2022 paper) is
Databricks' from-scratch NATIVE C++ engine: columnar + vectorized + explicit
SIMD, integrated UNDER Catalyst — the optimizer still plans (Day 38); Photon
replaces the generated-JVM execution of supported operators, falling back to
Tungsten for the rest, transparently, plan-node by plan-node. Why vectorized
rather than codegen? The Photon paper's argument: comparable peak speed,
but far easier to build adaptivity, profiling, and memory control into an
interpreter of vectorized primitives than into generated code you must
compile per query. This file is that argument, miniaturized.
=============================================================================
"""

from __future__ import annotations

import time


# =============================================================================
# The data: ~10^6 rows, generated deterministically, held COLUMNARLY.
# region is dictionary-encoded (Day 31): codes + a tiny dictionary.
# =============================================================================

N_ROWS = 1_000_000
BATCH_SIZE = 4_096

REGION_DICT = ["US", "EU", "APAC", "LATAM", "ME"]
CATEGORIES = ["hw", "sw", "svc"]


def make_columns(n: int = N_ROWS) -> dict:
    """Columnar table: region as dictionary CODES, plus decoded strings so the
    Volcano engine (and a naive string filter) can be fed the same data."""
    region_codes = [(i * 3) % 5 for i in range(n)]
    return {
        "id": list(range(n)),
        "region_code": region_codes,
        "region": [REGION_DICT[c] for c in region_codes],
        "category": [CATEGORIES[i % 3] for i in range(n)],
        "amount": [(i * 13) % 1000 for i in range(n)],
    }


# THE QUERY (both engines run exactly this):
#   SELECT category, SUM(amount) FROM t
#   WHERE region == 'US' AND amount < 500 GROUP BY category


# =============================================================================
# 1. Volcano: every operator returns ONE ROW per next() call.
# =============================================================================

class RowScan:
    """Rows are tuples (region, category, amount). One next() -> one row."""

    def __init__(self, cols: dict):
        self.cols = cols
        self.i = 0
        self.n = len(cols["id"])
        self.next_calls = 0

    def next(self):
        self.next_calls += 1
        if self.i >= self.n:
            return None
        i = self.i
        self.i += 1
        # row MATERIALIZED here: every column touched for every row
        return (self.cols["region"][i], self.cols["category"][i],
                self.cols["amount"][i])


class RowFilter:
    def __init__(self, child, pred):
        self.child = child
        self.pred = pred
        self.next_calls = 0

    def next(self):
        self.next_calls += 1
        while True:
            row = self.child.next()          # a call PER candidate row
            if row is None or self.pred(row):
                return row


class RowHashAgg:
    """Blocking operator: drains its child row by row, then emits groups."""

    def __init__(self, child, key_ix: int, val_ix: int):
        self.child = child
        self.key_ix = key_ix
        self.val_ix = val_ix

    def run(self) -> dict:
        acc: dict = {}
        while True:
            row = self.child.next()
            if row is None:
                return acc
            k = row[self.key_ix]
            acc[k] = acc.get(k, 0) + row[self.val_ix]


def run_volcano(cols: dict) -> tuple[dict, dict]:
    scan = RowScan(cols)
    filt = RowFilter(scan, lambda r: r[0] == "US" and r[2] < 500)
    agg = RowHashAgg(filt, key_ix=1, val_ix=2)
    result = agg.run()
    calls = {"scan_next": scan.next_calls, "filter_next": filt.next_calls}
    return result, calls


# =============================================================================
# 2. Vectorized: operators exchange COLUMN BATCHES + SELECTION VECTORS.
# =============================================================================

class ColumnBatch:
    """A horizontal slice of the table, kept as per-column arrays, plus `sel`:
    the indices (within the batch) that are still alive. Filters shrink `sel`;
    nobody copies column data (LATE MATERIALIZATION)."""

    __slots__ = ("columns", "sel")

    def __init__(self, columns: dict, sel: list[int]):
        self.columns = columns
        self.sel = sel


class VecScan:
    """One next() per BATCH (~4096 rows) — the interpretation cost is paid
    once per batch, and slicing a list is a single C-level memcpy-ish op."""

    def __init__(self, cols: dict, batch_size: int = BATCH_SIZE):
        self.cols = cols
        self.batch_size = batch_size
        self.offset = 0
        self.n = len(cols["id"])
        self.next_calls = 0

    def next(self) -> ColumnBatch | None:
        self.next_calls += 1
        if self.offset >= self.n:
            return None
        lo, hi = self.offset, min(self.offset + self.batch_size, self.n)
        self.offset = hi
        batch_cols = {name: col[lo:hi] for name, col in self.cols.items()}
        return ColumnBatch(batch_cols, sel=list(range(hi - lo)))


class VecDictFilter:
    """region == 'US' on a DICTIONARY-ENCODED column: translate the literal to
    its code ONCE, then the per-row work is an integer compare in a list
    comprehension (the Python stand-in for a SIMD compare kernel)."""

    def __init__(self, child, code_col: str, dictionary: list, literal):
        self.child = child
        self.code_col = code_col
        self.code = dictionary.index(literal)   # one lookup for the whole query
        self.next_calls = 0

    def next(self) -> ColumnBatch | None:
        self.next_calls += 1
        batch = self.child.next()
        if batch is None:
            return None
        codes = batch.columns[self.code_col]
        target = self.code
        batch.sel = [i for i in batch.sel if codes[i] == target]
        return batch


class VecRangeFilter:
    """amount < 500 — refines the selection vector; data untouched."""

    def __init__(self, child, col: str, upper):
        self.child = child
        self.col = col
        self.upper = upper
        self.next_calls = 0

    def next(self) -> ColumnBatch | None:
        self.next_calls += 1
        batch = self.child.next()
        if batch is None:
            return None
        vals = batch.columns[self.col]
        upper = self.upper
        batch.sel = [i for i in batch.sel if vals[i] < upper]
        return batch


class VecHashAgg:
    """Materializes ONLY (category, amount) and ONLY at selected indices —
    this is late materialization paying off."""

    def __init__(self, child, key_col: str, val_col: str):
        self.child = child
        self.key_col = key_col
        self.val_col = val_col
        self.cells_touched = 0

    def run(self) -> dict:
        acc: dict = {}
        get = acc.get
        while True:
            batch = self.child.next()
            if batch is None:
                return acc
            keys = batch.columns[self.key_col]
            vals = batch.columns[self.val_col]
            self.cells_touched += 2 * len(batch.sel)
            for i in batch.sel:
                k = keys[i]
                acc[k] = get(k, 0) + vals[i]


def run_vectorized(cols: dict) -> tuple[dict, dict]:
    scan = VecScan(cols)
    f1 = VecDictFilter(scan, "region_code", REGION_DICT, "US")
    f2 = VecRangeFilter(f1, "amount", 500)
    agg = VecHashAgg(f2, "category", "amount")
    result = agg.run()
    calls = {"scan_next": scan.next_calls, "filter_next": f1.next_calls + f2.next_calls,
             "cells_touched": agg.cells_touched}
    return result, calls


def eager_answer(cols: dict) -> dict:
    """Straight-line reference computation (no engine)."""
    acc: dict = {}
    for r, c, a in zip(cols["region"], cols["category"], cols["amount"]):
        if r == "US" and a < 500:
            acc[c] = acc.get(c, 0) + a
    return acc


# --- Demos -------------------------------------------------------------------

def demo_same_answer_measured_speedup() -> None:
    print(f"Demo 1: the same query, two engines, {N_ROWS:,} rows")
    cols = make_columns()
    expected = eager_answer(cols)

    t0 = time.perf_counter()
    volcano_result, _ = run_volcano(cols)
    t_volcano = time.perf_counter() - t0

    t0 = time.perf_counter()
    vec_result, _ = run_vectorized(cols)
    t_vec = time.perf_counter() - t0

    assert volcano_result == vec_result == expected, \
        "both engines must produce bit-identical answers"
    print(f"  volcano (row-at-a-time):  {t_volcano * 1000:8.1f} ms")
    print(f"  vectorized (batch):       {t_vec * 1000:8.1f} ms")
    print(f"  -> speedup: {t_volcano / t_vec:.1f}x on identical data & answer "
          f"(machine-dependent; the RATIO is the lesson)")
    print(f"  groups: {dict(sorted(vec_result.items()))}")
    print("  [ok] correctness asserted; performance printed")


def demo_interpretation_overhead_is_countable() -> None:
    print("\nDemo 2: WHY — count the interpreter's operator invocations")
    cols = make_columns()
    _, row_calls = run_volcano(cols)
    _, vec_calls = run_vectorized(cols)
    print(f"  volcano   : {row_calls['scan_next']:>9,} scan.next() + "
          f"{row_calls['filter_next']:>9,} filter.next() calls")
    print(f"  vectorized: {vec_calls['scan_next']:>9,} scan.next() + "
          f"{vec_calls['filter_next']:>9,} filter.next() calls")
    # Volcano pays >= 1 call per row per operator; vectorized pays per BATCH.
    assert row_calls["scan_next"] == N_ROWS + 1                  # + exhausted probe
    n_batches = -(-N_ROWS // BATCH_SIZE)
    assert vec_calls["scan_next"] == n_batches + 1
    assert vec_calls["filter_next"] == 2 * (n_batches + 1)
    ratio = row_calls["scan_next"] / vec_calls["scan_next"]
    print(f"  -> {ratio:,.0f}x fewer per-operator invocations "
          f"(= batch size, {BATCH_SIZE}); the loop body runs at C speed")
    print("  [ok] amortized interpretation, deterministic and countable")


def demo_selection_vector_late_materialization() -> None:
    print("\nDemo 3: selection vectors — filter without copying, touch cells late")
    cols = make_columns()
    _, vec_calls = run_vectorized(cols)
    survivors = sum(1 for r, a in zip(cols["region"], cols["amount"])
                    if r == "US" and a < 500)
    # The agg touched exactly 2 cells (category, amount) per SURVIVOR — nothing
    # was materialized for the ~90% of rows the filters killed.
    assert vec_calls["cells_touched"] == 2 * survivors
    volcano_cells = 3 * N_ROWS       # RowScan materializes 3 cells for EVERY row
    print(f"  survivors after both filters: {survivors:,} of {N_ROWS:,} rows")
    print(f"  cells materialized: volcano {volcano_cells:,} "
          f"(rows built at scan) vs vectorized {vec_calls['cells_touched']:,}")
    assert vec_calls["cells_touched"] < volcano_cells / 7
    print("  [ok] a filter emits INDICES, not rows; rows are assembled only for winners")


def demo_dictionary_aware_filter() -> None:
    print("\nDemo 4: dictionary encoding feeds the filter — compare ints, not strings")
    cols = make_columns()

    # (a) filter on the DECODED string column
    t0 = time.perf_counter()
    strings = cols["region"]
    sel_str = [i for i in range(len(strings)) if strings[i] == "US"]
    t_str = time.perf_counter() - t0

    # (b) same filter on dictionary CODES: one dict lookup, then int compares
    t0 = time.perf_counter()
    code = REGION_DICT.index("US")               # once per query, not per row
    codes = cols["region_code"]
    sel_int = [i for i in range(len(codes)) if codes[i] == code]
    t_int = time.perf_counter() - t0

    assert sel_str == sel_int, "identical selection either way"
    print(f"  string-compare filter: {t_str * 1000:7.1f} ms")
    print(f"  int-code filter:       {t_int * 1000:7.1f} ms "
          f"({t_str / t_int:.1f}x; real SIMD engines gain far more)")
    print(f"  selected {len(sel_int):,} rows identically")
    print("  [ok] Day 31's storage encoding doubles as an execution optimization")


def main() -> None:
    demo_same_answer_measured_speedup()
    demo_interpretation_overhead_is_countable()
    demo_selection_vector_late_materialization()
    demo_dictionary_aware_filter()
    print("\nAll demos passed (Volcano vs vectorized engines, same answers, measured gap).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW REAL ENGINES DIFFER (Photon/DuckDB/ClickHouse specifics worth saying)
# =============================================================================
# - Our "SIMD" is a CPython list comprehension: the per-element loop runs in
#   the interpreter's C internals rather than Python bytecode. Real vectorized
#   engines run actual SIMD instructions on packed columnar buffers and get
#   much larger per-core wins, plus cache-line-sized sequential reads.
# - Real batches carry null bitmaps, type-specialized buffers, and often stay
#   COMPRESSED (Day 31): filters can run directly on dictionary codes and RLE
#   runs, exactly like demo 4 but deeper.
# - Selection vectors vs bitmap masks is a live design choice (DuckDB: sel
#   vectors; some engines: bitmaps + popcount). Photon uses "position lists"
#   equivalently. Adaptive engines switch representation by selectivity.
# - Volcano isn't dead: it's fine where row counts are tiny (OLTP point
#   queries) and for operators that must see rows (some UDFs). Photon FALLS
#   BACK to Spark's row-based/Tungsten path per plan node when it lacks a
#   vectorized implementation — a hybrid plan, not all-or-nothing.
# - Whole-stage codegen (Tungsten/HyPer) removes the SAME overhead by fusing
#   operators into one compiled loop. Trade-off vs vectorization: codegen has
#   no batch-boundary costs but needs per-query compilation, is hard to debug/
#   profile, and resists runtime adaptivity. Photon chose vectorization for
#   engineering reasons as much as raw speed — say that in the interview.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Volcano model: every operator returns ONE row per next(); composable but
#   pays a virtual call + expression re-interpretation PER ROW PER OPERATOR —
#   3M+ calls for our 1M-row scan-filter-agg. Fine for OLTP, brutal for OLAP.
# - Vectorized model: next() returns a COLUMN BATCH (~4K values); per-tuple
#   interpretation cost drops by the batch size and the inner loop becomes a
#   tight kernel over a contiguous array (SIMD-able, cache-friendly).
# - SELECTION VECTORS: filters output surviving indices, not copied rows —
#   fewer branches, no materialization. LATE MATERIALIZATION: build rows only
#   for survivors, only for needed columns (we touched 2*survivors cells vs 3N).
# - Dictionary encoding is an EXECUTION win too: translate the literal once,
#   compare integer codes per row.
# - Tungsten = whole-stage Java codegen (fused loop, JVM-bound). Photon =
#   native C++ vectorized engine under the same Catalyst plans, falling back
#   per-operator. Vectorization chosen for adaptivity/observability as much as
#   speed.
# - The one-liner: "columnar storage saves the bytes you read; vectorized
#   execution saves the instructions you spend per byte."
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Graefe, "Volcano — An Extensible and Parallel Query Evaluation System"
#   (1994, IEEE TKDE) — the iterator/next() model this file's slow engine
#   implements; where the per-tuple interpretation tax comes from —
#   https://cs-people.bu.edu/mathan/reading-groups/papers-classics/volcano.pdf
# - Boncz, Zukowski & Nes, "MonetDB/X100: Hyper-Pipelining Query Execution"
#   (2005, CIDR) — the vectorized-execution paper: column batches, selection
#   vectors, why cache-resident kernels beat tuple-at-a-time —
#   https://www.cidrdb.org/cidr2005/papers/P19.pdf
# - Behm et al., "Photon: A Fast Query Engine for Lakehouse Systems" (2022,
#   SIGMOD) — Databricks' native C++ vectorized engine under Catalyst, and its
#   argument for vectorization over codegen (adaptivity/observability) —
#   https://www.databricks.com/wp-content/uploads/2022/07/Photon-A-Fast-Query-Engine-for-Lakehouse-Systems.pdf
# =============================================================================
