"""
=============================================================================
Day 31 — Columnar Storage & File Formats: Why a Column Store Wins the Scan
=============================================================================

Probed at: Snowflake, Databricks, Uber, Cloudera, ClickHouse-adjacent loops, and
any "why is the warehouse so much faster than Postgres for this" question. This
is the file that turns Day 30's claim ("it's a storage-layout decision") into
NUMBERS you can quote.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO Parquet/ORC file,
NO disk. We model the three things a real column store buys you and MEASURE each:
  1. LESS I/O — a scan reads only the referenced columns, not whole rows.
  2. COMPRESSION — a column is homogeneous, so dictionary/RLE/delta shrink it.
  3. DATA SKIPPING — per-block min/max ("zone maps") skip blocks a predicate
     can't match, so you don't even read them.
Plus a word on VECTORIZED execution — aggregating a contiguous column array.

-----------------------------------------------------------------------------
ROW LAYOUT vs COLUMN LAYOUT (the picture)
-----------------------------------------------------------------------------
Table: (id, region, amount)  — 3 rows

  ROW-oriented (Postgres/MySQL) — row is the storage unit:
      [1|US|10.0][2|EU|20.0][3|US|30.0]
      SUM(amount) must read every block -> drags id and region along for free.

  COLUMN-oriented (Parquet/warehouse) — column is the storage unit:
      id:     [1, 2, 3]
      region: [US, EU, US]
      amount: [10.0, 20.0, 30.0]
      SUM(amount) reads ONLY the amount column. id and region are never touched.

For a 200-column table where the query names 3 columns, the column store reads
~3/200 of the bytes. That ratio — not clever code — is the headline win.

-----------------------------------------------------------------------------
WHY A COLUMN COMPRESSES AND A ROW DOESN'T
-----------------------------------------------------------------------------
A row mixes an int, a short string, a float — heterogeneous, hard to compress. A
COLUMN is one type with repetition and low cardinality:
  DICTIONARY: region has 2 distinct values in a million rows -> store the 2
    strings once + 1 tiny code per row. (Great for low-cardinality strings.)
  RLE (run-length): sorted/streaky data -> store (value, run_length) pairs.
  DELTA / FRAME-OF-REFERENCE: near-sorted ints (timestamps, ids) -> store small
    deltas instead of full values.
Result: columnar files are commonly 3-10x smaller than the raw rows, which means
proportionally less I/O ON TOP of only reading the needed columns.

-----------------------------------------------------------------------------
PARQUET / ORC — the on-disk anatomy (know these words)
-----------------------------------------------------------------------------
  ROW GROUP / STRIPE:  a horizontal slice of N rows (e.g. 1M) stored together.
  COLUMN CHUNK:        within a row group, one column's values, encoded+compressed.
  FOOTER / METADATA:   per-row-group, per-column STATISTICS (min, max, count,
                       nulls) — the ZONE MAP a reader uses to SKIP a row group
                       whose [min,max] can't satisfy the WHERE predicate.
  PREDICATE PUSHDOWN:  push `WHERE amount > 1000` down to the reader so it drops
                       row groups (via min/max) and reads only surviving chunks.

That footer is why `WHERE date = '2026-07-04'` on a date-sorted Parquet table
reads a handful of row groups instead of the whole file.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


# =============================================================================
# A tiny table we can store two ways and measure.
# =============================================================================

# Byte "costs" are a SIMULATION knob so the I/O math is visible and deterministic.
BYTES = {"int": 8, "float": 8, "code": 1, "str": 6}  # str = avg encoded string


def make_rows(n: int) -> list[dict]:
    """n deterministic rows: (id, region, category, amount). region/category are
    LOW cardinality (compress well); id is unique; amount is a float measure."""
    regions = ["US", "EU", "APAC", "LATAM"]
    cats = ["hardware", "software"]
    rows = []
    for i in range(n):
        rows.append({
            "id": i,
            "region": regions[i % len(regions)],
            "category": cats[i % len(cats)],
            "amount": float((i * 7) % 1000),
        })
    return rows


# =============================================================================
# 1. I/O: bytes a scan must READ, row store vs column store
# =============================================================================

def row_store_scan_bytes(rows: list[dict]) -> int:
    """A row store reads WHOLE rows even if the query wants one column. Cost =
    every row's every column."""
    per_row = BYTES["int"] + BYTES["str"] + BYTES["str"] + BYTES["float"]
    return per_row * len(rows)


def column_store_scan_bytes(rows: list[dict], projected: list[str]) -> int:
    """A column store reads ONLY the projected columns. Cost = sum over the
    referenced columns of (per-value bytes * rows)."""
    col_bytes = {"id": BYTES["int"], "region": BYTES["str"],
                 "category": BYTES["str"], "amount": BYTES["float"]}
    return sum(col_bytes[c] for c in projected) * len(rows)


# =============================================================================
# 2. COMPRESSION: encode a single column, report the ratio
# =============================================================================

def dictionary_encode(values: list) -> tuple[list, list[int]]:
    """Map distinct values -> small integer codes. Returns (dictionary, codes).
    Wins hard when cardinality << number of rows (region, category, status)."""
    dictionary: list = []
    index: dict = {}
    codes: list[int] = []
    for v in values:
        if v not in index:
            index[v] = len(dictionary)
            dictionary.append(v)
        codes.append(index[v])
    return dictionary, codes


def dict_encoded_bytes(values: list) -> int:
    """Bytes after dictionary encoding: the small dictionary + 1 code/row."""
    dictionary, codes = dictionary_encode(values)
    return len(dictionary) * BYTES["str"] + len(codes) * BYTES["code"]


def rle_encode(values: list) -> list[tuple]:
    """Run-length encode: consecutive equal values -> (value, run_length).
    Great for sorted or streaky columns; terrible for high-churn columns."""
    if not values:
        return []
    runs = []
    cur, count = values[0], 1
    for v in values[1:]:
        if v == cur:
            count += 1
        else:
            runs.append((cur, count))
            cur, count = v, 1
    runs.append((cur, count))
    return runs


# =============================================================================
# 3. DATA SKIPPING: per-block min/max (zone maps) + predicate pushdown
# =============================================================================

@dataclass
class RowGroup:
    """A horizontal slice with per-column min/max stats — the Parquet footer."""
    start: int
    rows: list[dict]
    stats: dict          # column -> (min, max)


def build_row_groups(rows: list[dict], group_size: int) -> list[RowGroup]:
    """Chop rows into row groups and compute per-column min/max — the metadata a
    reader consults BEFORE reading a chunk."""
    groups = []
    for start in range(0, len(rows), group_size):
        chunk = rows[start:start + group_size]
        stats = {}
        for col in ("id", "amount"):
            col_vals = [r[col] for r in chunk]
            stats[col] = (min(col_vals), max(col_vals))
        groups.append(RowGroup(start, chunk, stats))
    return groups


def scan_with_pushdown(groups: list[RowGroup], col: str,
                       lo: float, hi: float) -> tuple[int, int, list[dict]]:
    """Scan for rows where lo <= col <= hi, SKIPPING any row group whose
    [min,max] can't overlap [lo,hi]. Returns (groups_read, groups_skipped, hits).

    This is the whole point of the footer: prune blocks before reading them."""
    read = skipped = 0
    hits = []
    for g in groups:
        gmin, gmax = g.stats[col]
        if gmax < lo or gmin > hi:          # zone map says: cannot contain a hit
            skipped += 1
            continue
        read += 1
        hits.extend(r for r in g.rows if lo <= r[col] <= hi)
    return read, skipped, hits


# =============================================================================
# 4. VECTORIZED aggregate — operate on a contiguous column array
# =============================================================================

def vectorized_sum(column: list[float]) -> float:
    """A column store aggregates a CONTIGUOUS array of one type — cache-friendly,
    branch-free, SIMD-able in a real engine. We just sum the array; the point is
    the DATA is already laid out as the array (no row-by-row field extraction)."""
    return sum(column)


# --- Demos ------------------------------------------------------------------

def demo_io_projection() -> None:
    print("Demo 1: bytes READ for SUM(amount) — row store drags all columns")
    rows = make_rows(100_000)
    row_bytes = row_store_scan_bytes(rows)
    col_bytes = column_store_scan_bytes(rows, projected=["amount"])
    ratio = row_bytes / col_bytes
    assert col_bytes < row_bytes
    print(f"  row store reads   {row_bytes:>10,} bytes (id+region+category+amount)")
    print(f"  column store reads{col_bytes:>10,} bytes (amount only)")
    print(f"  -> column store reads {ratio:.0f}x less for a 1-column aggregate")
    assert ratio >= 3
    print("  [ok] projection = read only the columns you asked for")


def demo_compression() -> None:
    print("\nDemo 2: a low-cardinality column compresses hugely")
    rows = make_rows(100_000)
    regions = [r["region"] for r in rows]
    raw = len(regions) * BYTES["str"]
    dict_bytes = dict_encoded_bytes(regions)
    dictionary, _ = dictionary_encode(regions)
    print(f"  region: {len(regions):,} rows, {len(dictionary)} distinct values")
    print(f"  raw {raw:,} bytes -> dictionary-encoded {dict_bytes:,} bytes "
          f"({raw/dict_bytes:.0f}x smaller)")
    assert dict_bytes < raw / 3

    # RLE shines on a SORTED column (streaky runs); loses on shuffled data.
    sorted_regions = sorted(regions)
    runs_sorted = rle_encode(sorted_regions)
    runs_shuffled = rle_encode(regions)
    print(f"  RLE on SORTED region: {len(runs_sorted)} runs "
          f"(vs {len(runs_shuffled):,} on the interleaved order)")
    assert len(runs_sorted) < len(runs_shuffled)
    print("  [ok] homogeneous + low-cardinality (+ sorted) = big compression")


def demo_data_skipping() -> None:
    print("\nDemo 3: zone-map data skipping (predicate pushdown)")
    rows = make_rows(100_000)
    groups = build_row_groups(rows, group_size=10_000)   # 10 row groups
    # amount is (i*7)%1000, so within a row group its [min,max] spans ~0..999;
    # id is monotonic, so an id predicate prunes cleanly. Push down id in [25000,25100].
    read, skipped, hits = scan_with_pushdown(groups, "id", 25_000, 25_100)
    print(f"  WHERE id BETWEEN 25000 AND 25100: read {read} row groups, "
          f"SKIPPED {skipped}")
    assert skipped == 9 and read == 1        # only the 3rd group's id range overlaps
    assert len(hits) == 101
    print(f"  matched {len(hits)} rows by touching 1/{len(groups)} of the file")
    print("  [ok] per-block min/max prunes blocks BEFORE reading them")


def demo_vectorized() -> None:
    print("\nDemo 4: vectorized aggregate over a contiguous column array")
    rows = make_rows(100_000)
    amount_col = [r["amount"] for r in rows]     # the column already lives as an array
    total = vectorized_sum(amount_col)
    # Cross-check against a row-by-row extraction (same answer, worse layout).
    row_by_row = sum(r["amount"] for r in rows)
    assert total == row_by_row
    print(f"  SUM(amount) over {len(amount_col):,} values = {total:,.0f}")
    print("  [ok] column is stored AS the array the aggregate wants — no per-row unpack")


def demo_combined_win() -> None:
    print("\nDemo 5: the wins stack — projection x compression x skipping")
    rows = make_rows(100_000)
    # Query: SUM(amount) WHERE id BETWEEN 25000 AND 25100.
    groups = build_row_groups(rows, group_size=10_000)
    read, skipped, hits = scan_with_pushdown(groups, "id", 25_000, 25_100)
    # Row store: reads ALL rows, ALL columns. Column store: reads amount+id, and
    # only in the 1 surviving row group.
    row_bytes = row_store_scan_bytes(rows)
    survivors = read * 10_000
    col_bytes = column_store_scan_bytes(rows[:survivors], projected=["id", "amount"])
    print(f"  row store:    {row_bytes:>10,} bytes (all rows, all cols)")
    print(f"  column store: {col_bytes:>10,} bytes (2 cols, 1/{len(groups)} row groups)")
    print(f"  -> {row_bytes/col_bytes:.0f}x less I/O for the same result "
          f"({len(hits)} rows)")
    assert col_bytes * 10 < row_bytes
    print("  [ok] projection + pushdown compound into the warehouse's real speedup")


def main() -> None:
    demo_io_projection()
    demo_compression()
    demo_data_skipping()
    demo_vectorized()
    demo_combined_win()
    print("\nAll demos passed (in-process columnar model — not a real Parquet reader).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL FORMATS DIFFER
# =============================================================================
# - Our BYTES table is a teaching knob. Real Parquet/ORC apply layered encodings
#   (dictionary THEN bit-packing THEN a general codec like Snappy/ZSTD), so the
#   ratios are workload-specific but the DIRECTION is exactly this.
# - Row groups are ~128MB / ~1M rows in practice; column chunks are further split
#   into pages with their own stats. Readers also use dictionary filtering and
#   bloom filters in the footer, not just min/max — more skipping than we model.
# - Predicate pushdown in a real engine also pushes down PROJECTION (only fetch
#   referenced column chunks) and sometimes whole aggregates; we split projection
#   and skipping into separate demos for clarity.
# - Vectorized execution is the deep part we only gesture at: engines process
#   columns in batches of ~1024 values through SIMD kernels with no per-row
#   virtual calls — the other half of the win beyond I/O. (See ClickHouse, Day 35.)
# - Sorting/clustering the data on the predicate column is what makes zone maps
#   effective; unsorted data gives overlapping [min,max] ranges and little
#   skipping. That's why warehouses expose CLUSTER BY / sort keys.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A column store's headline win is I/O: a scan reads only the PROJECTED columns.
#   For a 200-column table and a 3-column query that's ~3/200 of the bytes — a
#   storage-layout win, not a code win.
# - A column is homogeneous and low-cardinality, so it COMPRESSES: dictionary
#   encoding (few distinct values), RLE (sorted/streaky), delta (near-sorted ids/
#   timestamps). Commonly 3-10x smaller -> proportionally less I/O again.
# - Parquet/ORC anatomy: ROW GROUPS (horizontal slices) contain per-column CHUNKS,
#   and a FOOTER holds per-row-group min/max/count/null STATS.
# - DATA SKIPPING / predicate pushdown: the reader uses those min/max ZONE MAPS to
#   skip whole row groups a WHERE clause can't match — so sorting on the filter
#   column is what makes pruning effective.
# - VECTORIZED execution: the column is already the contiguous array the aggregate
#   wants, so engines run SIMD batch kernels with no per-row field extraction.
# - The wins STACK: projection x compression x data-skipping compound into the
#   order-of-magnitude speedup a warehouse shows over a row store for analytics.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Stonebraker et al. — "C-Store: A Column-oriented DBMS" (VLDB 2005) —
#   the foundational read-optimized column store: projections, compression,
#   the read/write store split —
#   http://www.vldb.org/archives/website/2005/program/paper/thu/p553-stonebraker.pdf
# - Abadi, Boncz, Harizopoulos, Idreos & Madden — "The Design and
#   Implementation of Modern Column-Oriented Database Systems" — the survey
#   on dictionary/RLE/bit-packing, late materialization, vectorization —
#   http://www.cs.umd.edu/~abadi/papers/abadi-column-stores.pdf
# - Apache Parquet — "File Format" spec — row groups, column chunks, pages,
#   and the min/max page statistics that power zone-map skipping —
#   https://parquet.apache.org/docs/file-format/
# - CMU 15-721 — "Database Compression" lecture — dictionary, RLE, bit-packing
#   and frame-of-reference encodings with the tradeoffs —
#   https://15721.courses.cs.cmu.edu/spring2024/slides/03-data2.pdf
# =============================================================================
