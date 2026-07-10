"""
=============================================================================
Day 31 — Columnar Storage & File Formats: Why a Column Store Wins the Scan
=============================================================================

Probed at: Snowflake, Databricks, Uber, Cloudera, ClickHouse-adjacent loops, and
any "why is the warehouse so much faster than Postgres for this" question. This
is the file that turns Day 30's claim ("it's a storage-layout decision") into
NUMBERS you can quote.

The one thing a candidate who has run a warehouse says that a reader hasn't:
"Parquet is fast" is NOT mainly about compression — the bigger wins are reading
only the COLUMNS you project and PRUNING the row groups you never read at all,
and pruning only works if the data is SORTED on the predicate column. Get that
backwards and you'll "optimize" the codec while scanning the whole table anyway.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO Parquet/ORC file,
NO disk, NO object store. We model the things a real column store buys you and
MEASURE each: less I/O from projection, compression from homogeneous columns,
data skipping from zone maps, vectorized execution over contiguous arrays, and
the small-files pathology. Byte "costs" are a deterministic teaching knob (the
BYTES table below), so the DIRECTION and RATIOS are real even though the absolute
numbers are stand-ins for a real reader.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) ROW LAYOUT vs COLUMN LAYOUT. Table (id, region, amount), 3 rows:

     ROW-oriented (Postgres/MySQL) — the row is the storage unit:
         [1|US|10.0][2|EU|20.0][3|US|30.0]
         SUM(amount) must read every block -> drags id and region along.
     COLUMN-oriented (Parquet/warehouse) — the column is the storage unit:
         id:     [1, 2, 3]
         region: [US, EU, US]
         amount: [10.0, 20.0, 30.0]
         SUM(amount) reads ONLY the amount column; id and region are untouched.

   For a 200-column table where the query names 3 columns, the column store
   reads ~3/200 of the bytes. That ratio — not clever code — is the headline.

b) THE PARQUET/ORC PHYSICAL LAYOUT (know these words, nested inside each other):
       FILE
         -> ROW GROUP / STRIPE: a horizontal slice of N rows (~128MB / ~1M rows)
              -> COLUMN CHUNK: within a row group, one column's values
                   -> PAGE: the smallest encoded+compressed unit (~1MB), with its
                      own stats
       FOOTER (at the end of the file): per-row-group, per-column METADATA —
         min, max, null_count (the ZONE MAP), plus offsets, and OPTIONALLY a
         BLOOM FILTER per column chunk for equality predicates on high-cardinality
         columns that min/max can't prune.
   A scan reads the FOOTER first, uses the zone maps to PRUNE row groups whose
   [min,max] can't satisfy the predicate, and then reads ONLY the needed column
   chunks of the surviving row groups.

c) TWO DISTINCT WINS: PROJECTION pushdown vs PREDICATE pushdown.
     PROJECTION pushdown: fetch only the COLUMN CHUNKS the query references
       (SELECT amount -> read the amount chunks, skip the other 199 columns).
       This cuts across the COLUMN axis.
     PREDICATE pushdown: use the zone maps to skip ROW GROUPS the WHERE clause
       can't match (WHERE date = X on a date-sorted table -> a handful of row
       groups). This cuts across the ROW axis.
   They are orthogonal and they COMPOUND: projection reduces columns read,
   predicate pushdown reduces row groups read; the bytes touched is the product
   of the two reductions. Conflating them is a common muddle in interviews.

d) ENCODINGS, AND WHEN EACH APPLIES (a column is one type with structure, so it
   compresses in ways a heterogeneous row cannot):
     DICTIONARY: LOW CARDINALITY (region, status, category) -> store the few
       distinct values once + a small integer code per row. The workhorse.
     RUN-LENGTH (RLE): SORTED/STREAKY columns -> store (value, run_length) pairs;
       a sorted low-cardinality column collapses to a few runs.
     BIT-PACKING: dictionary codes or small ints -> use only as many bits as the
       max value needs (4 distinct values -> 2 bits/row, not 8 bytes).
     DELTA / FRAME-OF-REFERENCE: near-SORTED ints (timestamps, monotonic ids) ->
       store small deltas instead of full values, then bit-pack the deltas.
   Then a GENERAL COMPRESSOR (Snappy for speed, ZSTD for ratio) runs ON TOP of
   the encoded bytes. Result: columnar files are commonly 3-10x smaller than the
   raw rows — proportionally less I/O ON TOP of only reading the needed columns.
   SORTING is the multiplier: sorting the data by the column you filter on is
   what makes zone maps effective (tight per-group min/max) AND what makes RLE/
   delta shrink; an UNSORTED column's min/max spans the whole domain and prunes
   nothing.

e) LATE MATERIALIZATION and VECTORIZED EXECUTION. A naive engine reconstructs
   full rows early ("materialize") then filters. A column engine does the
   opposite: it evaluates the predicate directly on the compressed/encoded
   predicate column, builds a SELECTION VECTOR (the positions that survive), and
   only then MATERIALIZES the other columns for the surviving positions — often
   never touching filtered-out rows' other columns at all. Execution is
   VECTORIZED: operate on a contiguous batch (~1024 values) of one type through
   branch-free SIMD kernels with no per-row field extraction. (Day 39.)

f) NESTED DATA (Dremel: REPETITION and DEFINITION LEVELS). Parquet stores nested
   and repeated fields (arrays, structs, maps) columnar by flattening each leaf
   field into a column plus two small integer streams per value: the DEFINITION
   LEVEL (how deep the value is actually defined — this is how NULLs at any
   nesting depth are encoded without storing the value) and the REPETITION LEVEL
   (at what level a new repeated element starts). Those two levels are enough to
   losslessly reconstruct the nested structure from flat columns — the trick
   from Google's Dremel paper that lets columnar formats handle JSON-shaped data.

g) WHY AN UPDATE IS A WHOLE-FILE REWRITE. Columnar files are IMMUTABLE, and a
   value is buried inside an encoded, compressed column chunk inside a row group.
   You cannot poke one value in place; changing one row means reading the file,
   applying the change, and writing a NEW file. That cost is what motivates the
   table formats' two strategies (Day 36/40): COPY-ON-WRITE (rewrite the whole
   file on update — read-optimized, write-amplified) vs MERGE-ON-READ (write a
   small delete/delta file and merge at read time — write-optimized, read-cost
   shifted to queries).

h) THE NAMED PATHOLOGIES.
   THE SMALL-FILES PROBLEM. A columnar table accumulating thousands of tiny files
     (a streaming writer committing every few seconds, or an over-partitioned
     layout) is slow to scan even though the total bytes are small: each file
     costs a FOOTER READ and an object-store ROUND TRIP (fixed per-file overhead),
     and its row groups are too small to prune or compress well. As file count
     grows for a fixed data size, that per-file overhead comes to DOMINATE the
     scan. Compaction / OPTIMIZE (coalesce into few big files) is the fix.
   ROW GROUPS SIZED WRONG. Too BIG (e.g. one row group for the whole file) means
     no pruning granularity — a predicate either reads everything or nothing —
     and high memory pressure per read. Too SMALL means the footer/metadata
     overhead per row group dominates and compression suffers. The ~128MB / ~1M-
     row default is a balance between pruning granularity and overhead.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Analytical scans over many rows but few columns: aggregations, GROUP BYs,
  filters over large fact tables — the whole OLAP workload (Day 30).
- Cheap, cold, columnar storage of large append-mostly datasets on object
  storage (S3/GCS), read by warehouses and query engines (Parquet/ORC as the
  on-disk format for Snowflake external tables, BigQuery, Trino, Spark).
- Anywhere the query touches a small fraction of the columns and can exploit
  predicate pushdown on a sorted/clustered column.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- POINT LOOKUPS BY KEY. Scanning a column chunk to find one row is absurd —
  reconstructing one full row means gathering from every column. Use a row store
  or a KV store (Postgres, Dynamo, Redis) for "give me this record by id".
- HIGH-FREQUENCY SINGLE-ROW UPDATES/DELETES. Every mutation is a file rewrite (or
  a merge-on-read delta that costs you at query time). A mutable row store is the
  right tool; batch-load the column store from it.
- TINY TABLES. For a few thousand rows the footer/metadata and per-file overhead
  dominate any scan saving — just keep it in the row store or a small file.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- BYTES SCANNED vs BYTES RETURNED — pruning effectiveness, and the literal bill
  on BigQuery. Scanning far more than you return means pruning failed (unsorted
  data, or a predicate on a non-clustered column). The leading cost signal.
- ROW GROUPS PRUNED / TOTAL — the direct measure of whether zone maps are
  working; a near-zero prune ratio on a filtered query is the tell to sort/
  cluster on that column.
- AVERAGE FILE SIZE and FILE COUNT PER PARTITION — the leading indicator of the
  small-files pathology; rising counts predict collapsing scan throughput.
- COMPRESSION RATIO — encoded bytes vs raw; a sudden drop flags a cardinality or
  sort-order change that broke dictionary/RLE.
- SPILL — a scan/aggregation exceeding memory spills to disk; the sign a row
  group is too big or the query under-provisioned.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "COMMON MISCONCEPTION — Parquet is fast because it's compressed." Compression
   helps, but the BIGGER wins are PROJECTION (reading only the columns you name)
   and PREDICATE PUSHDOWN (skipping whole row groups you never read at all). A
   perfectly compressed file you still scan end to end is slow.

Q: "Why doesn't zone-map pruning work on my table?" Almost certainly the data
   isn't SORTED / CLUSTERED on the predicate column. Unsorted data gives every
   row group a min/max that spans the whole domain, so no group can be excluded
   and you read everything. Sort/cluster on the filter column (CLUSTER BY / sort
   keys) to make the min/max ranges tight and disjoint.

Q: "What's the difference between projection and predicate pushdown?" Projection
   pushdown cuts COLUMNS (read only referenced column chunks); predicate pushdown
   cuts ROW GROUPS (skip those the WHERE can't match via zone maps). Orthogonal
   axes that compound.

Q: "Why is an UPDATE so expensive in a columnar table?" Files are immutable and a
   value is buried in an encoded, compressed column chunk, so changing one row
   rewrites a whole file. That's why table formats offer copy-on-write vs
   merge-on-read (Day 36).

Q: "My scan got slow and the data barely grew — why?" The small-files problem:
   file count exploded (streaming commits / over-partitioning), so per-file
   footer reads and object-store round trips now dominate. Run compaction /
   OPTIMIZE to coalesce into fewer, larger files.

Q: "How does Parquet store nested/repeated fields columnar?" Dremel's repetition
   and definition levels: each leaf field becomes a column plus two integer
   streams that encode where repeated elements start and how deep each value is
   defined (which also encodes nulls) — enough to reconstruct the nesting.

Q: "When would you NOT use columnar?" Point lookups by key, high-frequency single-
   row updates, and tiny tables — a row/KV store beats it on all three.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a deterministic row-vs-column BYTE model (projection), single-column
ENCODERS (dictionary, RLE, delta) with size measurements, a ROW-GROUP + zone-map
model with predicate pushdown and a sorted-vs-unsorted pruning contrast, a
vectorized aggregate over a contiguous array, and a small-files cost model where
per-file overhead dominates as file count grows for fixed data. The absolute
bytes are a teaching knob; the ratios and directions are what a real Parquet
reader shows. Layered codecs, pages, bloom filters, and true SIMD are omitted.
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


def delta_encode(values: list[int]) -> list[int]:
    """Delta encode: store the first value, then successive differences. Near-
    sorted ints (timestamps, monotonic ids) become small deltas that bit-pack
    tightly. On a SORTED monotonic column the deltas are tiny and near-constant;
    on shuffled data the deltas are as large as the values, so delta buys nothing.
    """
    if not values:
        return []
    out = [values[0]]
    for prev, cur in zip(values, values[1:]):
        out.append(cur - prev)
    return out


def max_bit_width(values: list[int]) -> int:
    """Bits needed to store the largest magnitude in `values` — what a bit-packer
    would use. Small deltas need few bits; full-range values need many. This is
    why delta-then-bit-pack shrinks a sorted column and not a shuffled one."""
    if not values:
        return 0
    m = max(abs(v) for v in values)
    return m.bit_length() or 1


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


# =============================================================================
# 5. THE SMALL-FILES PROBLEM: per-file overhead dominates as files multiply
# =============================================================================

# A footer read + object-store round trip is a FIXED cost paid ONCE PER FILE,
# independent of how much data the file holds. It is the tax the small-files
# pathology runs up.
PER_FILE_OVERHEAD_BYTES = 16_000     # footer + one object-store round trip, modeled


def file_scan_cost(total_data_bytes: int, n_files: int,
                   per_file_overhead: int = PER_FILE_OVERHEAD_BYTES) -> int:
    """Cost to scan `total_data_bytes` split across `n_files`, charging a fixed
    per-file overhead. For a FIXED total size, more files means more overhead:
    the same data in 1 big file pays the tax once; in 100k tiny files it pays it
    100k times, and the overhead swamps the actual data read."""
    return total_data_bytes + n_files * per_file_overhead


def overhead_fraction(total_data_bytes: int, n_files: int,
                     per_file_overhead: int = PER_FILE_OVERHEAD_BYTES) -> float:
    """Share of the scan cost that is pure per-file overhead (not data)."""
    cost = file_scan_cost(total_data_bytes, n_files, per_file_overhead)
    return (n_files * per_file_overhead) / cost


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


def demo_projection_and_predicate_pushdown_are_different_wins() -> None:
    print("\nDemo 6: projection and predicate pushdown are DIFFERENT, orthogonal wins")
    rows = make_rows(100_000)
    # PROJECTION cuts across COLUMNS: read amount only vs all four columns.
    all_cols = column_store_scan_bytes(rows, ["id", "region", "category", "amount"])
    projected = column_store_scan_bytes(rows, ["amount"])
    assert projected < all_cols
    # PREDICATE PUSHDOWN cuts across ROW GROUPS: skip groups the WHERE can't match.
    groups = build_row_groups(rows, group_size=10_000)   # 10 groups, id-monotonic
    read, skipped, _ = scan_with_pushdown(groups, "id", 25_000, 25_100)
    assert skipped == 9 and read == 1
    col_reduction = all_cols / projected                 # column-axis reduction
    row_reduction = len(groups) / read                   # row-group-axis reduction
    print(f"  projection:        {all_cols:,} -> {projected:,} bytes "
          f"({col_reduction:.0f}x fewer COLUMNS)")
    print(f"  predicate pushdown: read {read}/{len(groups)} row groups "
          f"({row_reduction:.0f}x fewer ROW GROUPS)")
    # They compound multiplicatively: different axes, both apply at once.
    assert col_reduction > 1 and row_reduction > 1
    print("  [ok] projection cuts columns, pushdown cuts row groups — they stack")


def demo_sorting_makes_zone_maps_prune() -> None:
    print("\nDemo 7: zone maps prune ONLY when the data is sorted on the column")
    rows = make_rows(100_000)                 # amount = (i*7)%1000 -> UNSORTED
    unsorted_groups = build_row_groups(rows, group_size=10_000)
    u_read, u_skipped, _ = scan_with_pushdown(unsorted_groups, "amount", 100, 110)
    # Every unsorted group's [min,max] spans ~0..999, so NONE can be pruned.
    assert u_skipped == 0 and u_read == len(unsorted_groups), (u_read, u_skipped)
    # Now SORT the rows by amount and rebuild: each group's range is tight/disjoint.
    sorted_rows = sorted(rows, key=lambda r: r["amount"])
    sorted_groups = build_row_groups(sorted_rows, group_size=10_000)
    s_read, s_skipped, hits = scan_with_pushdown(sorted_groups, "amount", 100, 110)
    assert s_skipped >= len(sorted_groups) - 2, (s_read, s_skipped)   # prunes most
    assert all(100 <= r["amount"] <= 110 for r in hits)
    print(f"  UNSORTED amount: skipped {u_skipped}/{len(unsorted_groups)} groups "
          f"(min/max spans everything -> no pruning)")
    print(f"  SORTED amount:   skipped {s_skipped}/{len(sorted_groups)} groups "
          f"(tight ranges -> prunes most)")
    print("  [ok] sorting/clustering on the predicate column is what enables pruning")


def demo_dictionary_encoding_shrinks_low_cardinality() -> None:
    print("\nDemo 8: dictionary encoding shrinks LOW-cardinality, not high")
    rows = make_rows(100_000)
    # LOW cardinality: region has 4 distinct values in 100k rows -> huge shrink.
    region = [r["region"] for r in rows]
    region_dict, _ = dictionary_encode(region)
    region_raw = len(region) * BYTES["str"]
    region_enc = dict_encoded_bytes(region)
    assert len(region_dict) == 4
    assert region_enc < region_raw / 3
    # HIGH cardinality: id is unique -> the dictionary is as big as the data, so
    # dictionary encoding buys ~nothing (this is why you don't dict-encode ids).
    ids = [r["id"] for r in rows]
    id_dict, _ = dictionary_encode(ids)
    assert len(id_dict) == len(ids)           # every value distinct
    # DELTA encoding is the right tool for a monotonic id column instead.
    deltas = delta_encode(sorted(ids))
    assert max_bit_width(deltas[1:]) < max_bit_width(ids)   # tiny deltas
    print(f"  region (4 distinct): {region_raw:,} -> {region_enc:,} bytes "
          f"({region_raw/region_enc:.0f}x smaller via dictionary)")
    print(f"  id (100k distinct): dictionary has {len(id_dict):,} entries "
          f"-> dictionary buys nothing; delta-encode instead "
          f"({max_bit_width(ids)} bits/value -> {max_bit_width(deltas[1:])} bits/delta)")
    print("  [ok] match the encoding to cardinality: dictionary=low, delta=sorted ids")


def demo_small_files_destroy_scan_efficiency() -> None:
    print("\nDemo 9: the small-files problem — per-file overhead swamps the scan")
    total_data = 1_000_000_000            # 1 GB of actual data, held FIXED
    # Same 1 GB laid out as few big files vs many tiny files.
    big = file_scan_cost(total_data, n_files=8)          # ~128MB files
    tiny = file_scan_cost(total_data, n_files=100_000)   # ~10KB files
    assert tiny > big
    frac_big = overhead_fraction(total_data, 8)
    frac_tiny = overhead_fraction(total_data, 100_000)
    # With few files the overhead is negligible; with 100k files it dominates.
    assert frac_big < 0.01
    assert frac_tiny > 0.5
    print(f"  1 GB in 8 files:      cost {big:,} bytes "
          f"({frac_big*100:.2f}% is per-file overhead)")
    print(f"  1 GB in 100k files:   cost {tiny:,} bytes "
          f"({frac_tiny*100:.0f}% is per-file overhead)")
    print("  -> same data, but the footer reads + round trips now dominate")
    print("  [ok] compaction/OPTIMIZE coalesces tiny files to kill this overhead")


def demo_how_real_formats_differ() -> None:
    """One honest print about the gap between this model and real Parquet/ORC."""
    print(
        "[note] How the real system differs: real Parquet/ORC layer encodings "
        "(dictionary THEN bit-packing THEN a codec like Snappy/ZSTD), split "
        "column chunks into ~1MB pages with their own stats, and carry bloom "
        "filters plus null counts in the footer — more skipping than the min/max "
        "modeled here. Nested data uses Dremel repetition/definition levels; "
        "execution is truly vectorized over ~1024-value SIMD batches with late "
        "materialization. Our BYTES table and per-file overhead are teaching "
        "knobs — the ratios and directions match a real reader; the absolute "
        "numbers do not."
    )


def main() -> None:
    demo_io_projection()
    demo_compression()
    demo_data_skipping()
    demo_vectorized()
    demo_combined_win()
    demo_projection_and_predicate_pushdown_are_different_wins()
    demo_sorting_makes_zone_maps_prune()
    demo_dictionary_encoding_shrinks_low_cardinality()
    demo_small_files_destroy_scan_efficiency()
    demo_how_real_formats_differ()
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
# - PROJECTION pushdown (fewer columns) and PREDICATE pushdown (fewer row groups)
#   are ORTHOGONAL wins on different axes — don't conflate them. "Parquet is fast
#   because it's compressed" is the misconception: projection + pruning matter more.
# - Match the ENCODING to the data: dictionary for low cardinality, RLE for
#   sorted/streaky, delta+bit-packing for monotonic ids/timestamps, then a codec
#   on top. Zone-map pruning needs the data SORTED on the predicate column.
# - An UPDATE rewrites a whole immutable file -> copy-on-write vs merge-on-read
#   (Day 36). PATHOLOGY: the small-files problem (per-file footer/round-trip
#   overhead dominates) and wrong row-group sizing; compaction/OPTIMIZE fixes it.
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
