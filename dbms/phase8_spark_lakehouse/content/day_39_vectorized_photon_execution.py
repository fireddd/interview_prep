"""
=============================================================================
Day 39 — Vectorized Execution: Volcano's next() Tax and the Photon Answer
=============================================================================

Probed at: Databricks ("why did we build Photon?" is practically the house
question), Snowflake, ClickHouse-adjacent loops, DuckDB fans on every panel,
Meta (Velox). Day 31 showed the STORAGE half of the columnar win (read fewer
bytes). This is the EXECUTION half: given the same bytes, why does a vectorized
engine beat a row-at-a-time one by an order of magnitude on the same machine?

The one thing someone who has actually run Photon says that a reader doesn't:
vectorization is a CONSTANT-FACTOR CPU win, not a parallelism win, and it is
fragile — one unsupported expression makes an operator (often the whole stage)
SILENTLY FALL BACK to the JVM row engine and the speedup evaporates while you
keep paying for the cluster. "Why didn't Photon help my job?" almost always
answers to "it fell back" or "you were never CPU-bound in the first place."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION — but unlike most days, the
performance here is REAL: we build BOTH engines, run the SAME query over
~10^6 rows, assert bit-identical answers, and print the measured speedup.
(Asserts are on correctness and on operator-invocation counts, which are
deterministic; wall-clock is printed, not asserted.)

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
WHY THE VOLCANO ITERATOR MODEL IS SLOW. Graefe's Volcano (1990) is the classic
execution model. Every operator implements next() and returns ONE row; the
plan is a pull-pipeline of iterators, so the aggregate calls the filter's
next(), which calls the scan's next(), one row at a time. It is beautifully
composable (any operator stacks on any other) and memory-frugal (one row in
flight) — and SLOW on analytics, because PER ROW you pay: a VIRTUAL next() call
per operator (1M rows x 3 operators is 3M+ calls), a BRANCH MISPREDICT per call
because the CPU cannot predict which operator implementation it lands in, NO
SIMD (you touch one value at a time), and the row is MATERIALIZED at every
operator boundary (every column of every row is assembled into a tuple even if
a downstream filter is about to throw it away). This "interpretation overhead"
is fine for OLTP (10 rows) and brutal for OLAP (10^9 rows). Postgres executes
this way, with JIT patches to soften it.

WHAT VECTORIZED EXECUTION DOES INSTEAD. The same operator tree runs, but next()
returns a BATCH — a column vector of ~1000-4096 values per column — through
each operator. The per-row interpretation overhead is now amortized across the
whole batch (one virtual call per ~4096 rows, not per row), the inner loop
becomes a tight, branch-free, auto-vectorizable (SIMD) scan over contiguous
memory, and because the reads are sequential the CPU hardware PREFETCHER can
run ahead of the loop. MonetDB/X100 (2005) is the origin; DuckDB, ClickHouse,
Velox, and Photon are the modern descendants.

THE THREE CONSTANT-FACTOR WINS, NAMED:
  1. COLUMNAR BATCHES: each column is a contiguous array, so a scan is
     cache-line-friendly and the compiler can emit SIMD instructions that
     process 4/8/16 lanes per cycle.
  2. LATE MATERIALIZATION: evaluate predicates on the encoded columns first and
     produce a SELECTION VECTOR — an array of surviving row ids — then only
     materialize the columns and rows you actually output. The ~90% of rows a
     filter kills are never assembled into tuples at all.
  3. OPERATING ON ENCODED DATA DIRECTLY: compare DICTIONARY CODES (integers),
     not strings; skip rows using NULL BITMAPS; run kernels over RLE runs.
     `region == 'US'` becomes one dictionary lookup for the whole query, then
     integer compares per row (Day 31's storage encoding, reused at runtime).

TWO DIFFERENT ATTACKS ON THE SAME OVERHEAD. Spark's TUNGSTEN whole-stage
CODEGEN (2015) fuses a stage's operators into one generated Java loop, which
removes the virtual next() calls — but it is still fundamentally ROW-AT-A-TIME
within that generated loop, and it is bounded by the JVM: no explicit SIMD,
GC pauses, and a 64KB method-size limit that makes big fused loops fall back.
A NATIVE VECTORIZED ENGINE (Photon in C++, also Velox and DuckDB) instead runs
an interpreter of vectorized primitives that gets real SIMD and precise memory
control. Codegen removes the dispatch overhead; vectorization amortizes it over
a batch and adds SIMD. Photon's paper argues vectorization is comparable in
peak speed but far easier to make adaptive, profilable, and memory-bounded than
generated code you must compile per query. Photon plugs in UNDER Catalyst
(Day 38 still plans the query) and replaces execution of SUPPORTED operators
plan-node by plan-node.

THE NAMED PATHOLOGY — SILENT FALLBACK TO THE ROW ENGINE. Photon (like any
vectorized engine) supports only a SUBSET of expressions and types. One
unsupported UDF, a nested/complex type, or an odd data type in the middle of a
plan makes that operator — and often the WHOLE STAGE around it — fall back to
the JVM row engine. You pay a TRANSITION COST to hand columnar batches back to
the row world, and you lose the speedup while still renting the cluster. You
find it by reading the physical plan: `PhotonProject`/`PhotonScan` nodes are
vectorized; a plain `Project`/`Scan`/`SerializeFromObject` in the middle is the
fallback. The whole-stage-codegen path has the same failure mode: an operator
that codegen can't emit breaks `WholeStageCodegen` and splits the fused
pipeline, so you're back to per-operator dispatch.

A SECOND PATHOLOGY — BATCH SIZE MIS-TUNING. Too small (say 64) and you are back
to paying per-batch dispatch overhead too often; too large (say 262144) and the
batch's working set stops fitting in L2 cache, so throughput falls off a cliff.
The sweet spot (~1024-8192) is where dispatch is amortized AND the batch's
columns still fit in cache.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
CPU-bound analytical (OLAP) work is the sweet spot: large scans, filters,
projections, and aggregations over columnar data where the machine is pegged on
instruction throughput, not waiting on disk. This is exactly what Photon, Velox,
DuckDB, and ClickHouse are built for — full-table and wide-partition scans,
star-schema joins after pruning, group-bys over millions to billions of rows.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- WORKLOADS DOMINATED BY TINY RESULTS OR POINT LOOKUPS: if a query touches ten
  rows, the batch machinery (allocating vectors, selection arrays, kernel
  dispatch) is pure overhead. Reach for the row engine or an index/KV lookup.
- HEAVY UDF LOGIC that can't be expressed as native vectorized expressions:
  a Python/Scala UDF forces materialization back to rows and triggers the
  fallback above. Rewrite as native SQL expressions, or accept the row path.
- WHEN THE BOTTLENECK IS I/O OR SHUFFLE, NOT CPU. Vectorization speeds up the
  CPU. It will not help a shuffle-bound or scan-I/O-bound job AT ALL — the
  cores were already idle waiting on the network or disk. This is the key
  "is CPU even my bottleneck?" check: profile before blaming the engine.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- PHOTON COVERAGE: the fraction of the physical plan (by task time or by
  operators) actually executed by the vectorized engine. This is the LEADING
  indicator — coverage dropping is why a job got slower. On Databricks it is
  surfaced in the query profile as "Photon" vs non-Photon time.
- PRESENCE OF FALLBACK NODES in the physical plan (a non-Photon operator wedged
  between Photon ones) — the 3am "why is this suddenly 5x slower" page.
- ROWS/SEC PER CORE: the lagging throughput number; compare to a known-good run.
- TIME IN GC (JVM/Tungsten path only): high GC means you're object-churning in
  the row world, a tell that you fell back.
- MEMORY PER TASK: vectorized batches and hash tables are memory-hungry; spills
  turn a CPU win into an I/O loss.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: Is vectorized execution the same as running in parallel on more cores?
   (COMMON MISCONCEPTION.) No. "Vectorized" is about per-CORE instruction
   efficiency — amortized dispatch plus SIMD lanes within one thread. Task
   parallelism (more cores/executors) is ORTHOGONAL; a vectorized engine still
   parallelizes across tasks, and a row engine can too. Conflating them is the
   giveaway that someone has only read about it.

Q: Why didn't Photon speed up my job at all?
   Two usual answers. Either the job was never CPU-bound (it was shuffle- or
   I/O-bound, so faster CPU kernels change nothing), or the plan FELL BACK to
   the row engine because of a UDF, a nested type, or an unsupported expression.
   Read the physical plan for non-Photon nodes and check the CPU vs shuffle time
   split before touching anything.

Q: Vectorization vs whole-stage codegen — aren't they the same idea?
   Both kill the per-row virtual-call dispatch. Codegen fuses operators into one
   compiled loop (still row-at-a-time inside, JVM-bound, no explicit SIMD, and
   subject to the method-size limit). Vectorization amortizes dispatch over a
   batch and adds SIMD in native code. Photon chose vectorization for
   adaptivity and observability as much as raw speed.

Q: How big should a batch be?
   ~1024-8192. Small enough that a batch's columns fit in L2 cache, large enough
   that the per-batch dispatch cost is negligible. Too small and you're back to
   dispatch overhead; too large and you thrash cache.

Q: Why is dictionary encoding an EXECUTION win, not just a storage win?
   Because the filter compares integer codes instead of strings: one dictionary
   lookup translates the literal once per query, then the hot loop is
   integer-compare SIMD over a code array. Storage encoding doubles as a runtime
   optimization (Day 31).

Q: When would you NOT reach for a vectorized engine?
   Point lookups / tiny result sets (batch machinery is overhead), UDF-heavy
   pipelines that can't stay native, and any job whose bottleneck is I/O or
   shuffle rather than CPU.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
We build BOTH engines in-process and run the SAME query over ~10^6 rows,
modeling the part under examination: the per-operator INVOCATION pattern
(row-at-a-time vs batch), selection vectors, late materialization, and
dictionary-code filtering. We deliberately omit real SIMD (our "kernel" is a
CPython list comprehension whose loop runs in C, the same idea one level up),
real cache/L2 behavior (we MODEL the batch-size cliff with a cost function
instead of measuring it), Parquet decode, null bitmaps, and cross-task
parallelism. Correctness and invocation COUNTS are asserted; wall-clock is
printed, not asserted.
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


def demo_volcano_vs_vectorized_call_overhead() -> None:
    print("\nDemo 5: count the simulated per-ROW vs per-BATCH operator calls")
    cols = make_columns()
    _, row_calls = run_volcano(cols)
    _, vec_calls = run_vectorized(cols)
    n_batches = -(-N_ROWS // BATCH_SIZE)
    # Volcano pays one scan.next() PER ROW (plus one exhausted probe); the
    # vectorized scan pays one PER BATCH. That ratio IS the batch size.
    assert row_calls["scan_next"] == N_ROWS + 1
    assert vec_calls["scan_next"] == n_batches + 1
    ratio = row_calls["scan_next"] / vec_calls["scan_next"]
    print(f"  volcano scan.next() calls:    {row_calls['scan_next']:>10,}")
    print(f"  vectorized scan.next() calls: {vec_calls['scan_next']:>10,}")
    print(f"  -> {ratio:,.0f}x fewer invocations to interpret (== BATCH_SIZE {BATCH_SIZE})")
    print("  [ok] the dispatch/interpretation tax is amortized across the batch")


def demo_selection_vector_avoids_materialization() -> None:
    print("\nDemo 6: the selection vector materializes ONLY surviving cells")
    cols = make_columns()
    _, vec_calls = run_vectorized(cols)
    survivors = sum(1 for r, a in zip(cols["region"], cols["amount"])
                    if r == "US" and a < 500)
    volcano_cells = 3 * N_ROWS          # RowScan builds a 3-col tuple for EVERY row
    # The vectorized agg touched exactly 2 cells (category, amount) per survivor;
    # the ~90% of rows the filters killed were never assembled into tuples.
    assert vec_calls["cells_touched"] == 2 * survivors
    assert vec_calls["cells_touched"] < volcano_cells / 7
    print(f"  survivors: {survivors:,} of {N_ROWS:,} rows")
    print(f"  cells materialized: volcano {volcano_cells:,} vs "
          f"vectorized {vec_calls['cells_touched']:,}")
    print("  [ok] filters emit surviving row ids; rows are built late, for winners only")


def _run_plan_with_fallback(cols: dict, has_unsupported_udf: bool) -> tuple[dict, dict]:
    """Model Photon's plan-node fallback. A vectorized engine supports a SUBSET
    of expressions; one unsupported UDF forces the operator — here the whole
    stage — onto the JVM ROW engine. Returns (result, info) where info carries
    `photon_coverage` (fraction of rows processed vectorized) and the engine's
    scan-call count, so the erased speedup is countable, not hand-waved."""
    if has_unsupported_udf:
        result, calls = run_volcano(cols)                    # fell back to rows
        return result, {"engine": "row_fallback", "photon_coverage": 0.0,
                        "scan_next": calls["scan_next"]}
    result, calls = run_vectorized(cols)
    return result, {"engine": "vectorized", "photon_coverage": 1.0,
                    "scan_next": calls["scan_next"]}


def demo_fallback_to_row_engine_erases_the_win() -> None:
    print("\nDemo 7: one unsupported UDF -> silent fallback -> the win is gone")
    cols = make_columns()
    fast, fast_info = _run_plan_with_fallback(cols, has_unsupported_udf=False)
    slow, slow_info = _run_plan_with_fallback(cols, has_unsupported_udf=True)
    n_batches = -(-N_ROWS // BATCH_SIZE)
    # Same answer either way — correctness is never the casualty, throughput is.
    assert fast == slow == eager_answer(cols)
    assert fast_info["photon_coverage"] == 1.0
    assert slow_info["photon_coverage"] == 0.0               # whole stage fell back
    assert fast_info["scan_next"] == n_batches + 1
    assert slow_info["scan_next"] == N_ROWS + 1              # back to per-row calls
    blowup = slow_info["scan_next"] / fast_info["scan_next"]
    print(f"  vectorized: coverage {fast_info['photon_coverage']:.0%}, "
          f"{fast_info['scan_next']:,} scan calls")
    print(f"  fallback:   coverage {slow_info['photon_coverage']:.0%}, "
          f"{slow_info['scan_next']:,} scan calls ({blowup:,.0f}x more work)")
    print("  read the plan: PhotonScan/PhotonProject vs a plain Scan/Project is the tell")
    print("  [ok] fallback is silent, correct, and slow — the classic 'why no speedup?'")


def _model_batch_cost(batch_size: int, n_rows: int) -> float:
    """MODEL (not a measurement) of why batch size has a sweet spot. Total cost
    = fixed per-batch dispatch overhead * number of batches
      + per-row kernel cost * rows, penalized when a batch's working set no
        longer fits in L2 cache. Small batches pay dispatch too often; huge
        batches thrash cache. The minimum sits in between."""
    bytes_per_row = 24                         # ~3 columns * 8 bytes
    l2_bytes = 256 * 1024                       # a typical per-core L2
    per_batch_overhead = 20_000.0              # cost units to set up one batch
    per_row_cost = 1.0
    n_batches = -(-n_rows // batch_size)
    working_set = batch_size * bytes_per_row
    cache_penalty = 1.0 if working_set <= l2_bytes else 1.0 + working_set / l2_bytes
    return per_batch_overhead * n_batches + per_row_cost * n_rows * cache_penalty


def demo_batch_size_sweet_spot() -> None:
    print("\nDemo 8: batch size has a sweet spot (dispatch floor vs L2 cliff)")
    n = N_ROWS
    sizes = [64, 256, 1024, 4096, 16384, 65536, 262144]
    costs = [(sz, _model_batch_cost(sz, n)) for sz in sizes]
    best_size, best_cost = min(costs, key=lambda sc: sc[1])
    for sz, c in costs:
        mark = "  <- best" if sz == best_size else ""
        print(f"  batch {sz:>7,}: modeled cost {c:>14,.0f}{mark}")
    # The optimum is INTERIOR: neither the smallest (dispatch-bound) nor the
    # largest (cache-thrashing) batch wins.
    assert best_size not in (sizes[0], sizes[-1])
    assert best_cost < _model_batch_cost(sizes[0], n)
    assert best_cost < _model_batch_cost(sizes[-1], n)
    print(f"  -> sweet spot at {best_size:,} (fits L2, dispatch amortized)")
    print("  [ok] too small = per-batch overhead; too large = falls out of cache")


def demo_how_real_photon_differs() -> None:
    print("\nDemo 9: how the real Photon/Velox/DuckDB engines differ")
    print("  [note] How the real system differs: our 'kernel' is a CPython list "
          "comprehension whose loop runs in C — real engines emit actual SIMD "
          "instructions over packed, often still-compressed columnar buffers "
          "(dictionary codes, RLE runs, null bitmaps), getting far larger "
          "per-core wins plus cache-line sequential reads. Photon is native C++ "
          "plugged UNDER Catalyst and falls back to Spark's Tungsten/row path "
          "per plan node (a hybrid plan, not all-or-nothing); Velox is the "
          "shared C++ engine behind Presto/Spark at Meta; DuckDB is the "
          "embedded case. Our batch-size 'cliff' is a cost MODEL, not a measured "
          "L2 effect, and we omit real parallelism across tasks entirely.")


def main() -> None:
    demo_same_answer_measured_speedup()
    demo_interpretation_overhead_is_countable()
    demo_selection_vector_late_materialization()
    demo_dictionary_aware_filter()
    demo_volcano_vs_vectorized_call_overhead()
    demo_selection_vector_avoids_materialization()
    demo_fallback_to_row_engine_erases_the_win()
    demo_batch_size_sweet_spot()
    demo_how_real_photon_differs()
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
