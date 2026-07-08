r"""
=============================================================================
Day 12b — Physical JOIN algorithms: nested-loop, hash, sort-merge
=============================================================================

Probed at: DE Shaw, Google, Databricks, Meta. Day 6 taught join *types* (INNER
/LEFT/…) — the logical question of which rows survive. This lesson is the
*physical* question the executor actually answers: given two relations and an
equi-join predicate, HOW do we find the matching pairs? The planner picks one of
three operators, and knowing their cost curves is what separates "I can write a
JOIN" from "I know why this JOIN is slow."

Everything below is REAL Python over in-memory row lists (list[dict]) so you can
watch the algorithms run, then the sqlite3 section shows how the same choice
surfaces in `EXPLAIN QUERY PLAN`.

-----------------------------------------------------------------------------
THE THREE OPERATORS (equi-join  L.key = R.key)
-----------------------------------------------------------------------------
1) NESTED-LOOP JOIN (NLJ)              build: none        cost: O(M * N)
       for l in L:            <- outer
           for r in R:        <- inner rescanned every time
               if l.key == r.key: emit(l, r)
   The universal fallback: works for ANY predicate (<, BETWEEN, function), needs
   no preprocessing. Dies on big x big — M*N comparisons.

   INDEX NESTED-LOOP JOIN (INLJ)       build: index on R  cost: O(M * log N)
       for l in L:                       (or O(M) with a hash index)
           for r in R_index[l.key]:    <- seek, not scan
               emit(l, r)
   The workhorse when the outer is TINY and the inner has an index on the join
   key. One index probe per outer row instead of a full inner scan.

2) HASH JOIN                          build: hash on min  cost: O(M + N)
       build a dict  key -> [rows]  from the SMALLER relation   (build phase)
       for row in larger:  probe the dict, emit matches         (probe phase)
   The champion for big x big EQUI-joins with no useful sort order. Linear, but
   equality-only and wants the build side to fit in memory (else it spills to
   disk in "grace"/hybrid partitions).

        build side (small)              probe side (large)
        +-------------+                 stream rows, hash key,
        | k -> [rows] |  <-- probe ---  look up bucket, emit
        +-------------+

3) SORT-MERGE JOIN (SMJ)              build: sort both    cost: O(MlogM + NlogN)
       sort L by key; sort R by key
       walk both with two pointers, advancing the smaller key
   Wins when: inputs are ALREADY sorted (clustered index / prior sort / merge
   the output of an earlier merge-join), OR the query needs the output sorted
   anyway (ORDER BY / a following merge / GROUP BY on the join key) — the sort
   is not wasted. Also handles non-equi (band) joins that hash join cannot.

        L: 1 2 2 5        i,j walk forward; on equal keys, cross-product the
        R: 2 2 3 5        matching RUN on both sides (2x2 here), then advance.

-----------------------------------------------------------------------------
HOW THE PLANNER CHOOSES (the one-line mental model)
-----------------------------------------------------------------------------
    tiny outer + index on inner key ......... INDEX NESTED-LOOP
    big x big, equality, no order needed .... HASH JOIN
    inputs already sorted / output must be .. SORT-MERGE
    everything else / non-equi predicate .... NESTED-LOOP (the fallback)

-----------------------------------------------------------------------------
ENGINE NOTE — what each database actually has
-----------------------------------------------------------------------------
- SQLite: essentially ONLY nested-loop join. It leans hard on indexes and will
  even build an "automatic (transient) index" mid-query to turn an inner SCAN
  into a SEARCH — a poor-man's hash join. No standalone hash or merge operator.
- PostgreSQL: the full set — Nested Loop, Hash Join, Merge Join — chosen by cost.
- MySQL/InnoDB: nested-loop (block nested-loop historically); MySQL 8.0.18+ added
  a real Hash Join for equi-joins with no usable index. No merge join operator.
- Oracle / SQL Server / Spark / most analytics engines: all three.
So "which join algorithm?" is a Postgres/Spark-flavoured question; on SQLite the
honest answer is "NLJ, and I make the inner side indexed."
=============================================================================
"""

import math
import sqlite3


# =========================================================================
# The three physical operators, as real Python over list[dict] rows.
# Each performs an INNER equi-join on `key` and returns merged rows.
# =========================================================================
def _merge(a: dict, b: dict) -> dict:
    """Combine two matched rows into one output row (b's cols win on clash)."""
    out = dict(a)
    out.update(b)
    return out


def nested_loop_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    """Naive nested-loop join: O(M * N) comparisons. No preprocessing."""
    out = []
    for l in left:
        for r in right:                 # inner fully rescanned per outer row
            if l[key] == r[key]:
                out.append(_merge(l, r))
    return out


def index_nested_loop_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    """Index nested-loop: pre-index the inner (right) so each outer row does one
    O(1)/O(log N) probe instead of an O(N) scan. Total O(M) probes."""
    index: dict = {}
    for r in right:                     # build phase: index the inner relation
        index.setdefault(r[key], []).append(r)
    out = []
    for l in left:                      # probe phase: one lookup per outer row
        for r in index.get(l[key], ()):
            out.append(_merge(l, r))
    return out


def hash_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    """Hash join: build a hash table on the SMALLER relation, then probe it with
    the larger. O(M + N). Equality-only. This is the importable reference the
    tests use.

    Note we always build on the smaller side (less memory) and merge so that the
    result columns are identical regardless of which side that was.
    """
    if len(left) <= len(right):
        build, probe, build_is_left = left, right, True
    else:
        build, probe, build_is_left = right, left, False

    table: dict = {}
    for row in build:                   # BUILD phase (smaller relation)
        table.setdefault(row[key], []).append(row)

    out = []
    for row in probe:                   # PROBE phase (larger relation)
        for b in table.get(row[key], ()):
            # keep output column-order identical to a left-then-right merge
            out.append(_merge(b, row) if build_is_left else _merge(row, b))
    return out


def sort_merge_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    """Sort-merge join: sort both sides on the key, then merge with two pointers.
    O(M log M + N log N) dominated by the sorts; the merge itself is O(M + N).
    Correctly cross-products equal-key RUNS on both sides (handles duplicates)."""
    L = sorted(left, key=lambda r: r[key])
    R = sorted(right, key=lambda r: r[key])
    out = []
    i = j = 0
    while i < len(L) and j < len(R):
        if L[i][key] < R[j][key]:
            i += 1                       # advance the side with the smaller key
        elif L[i][key] > R[j][key]:
            j += 1
        else:                            # equal: gather the run on each side
            kv = L[i][key]
            ei = i
            while ei < len(L) and L[ei][key] == kv:
                ei += 1
            ej = j
            while ej < len(R) and R[ej][key] == kv:
                ej += 1
            for a in range(i, ei):       # cross-product the two runs
                for b in range(j, ej):
                    out.append(_merge(L[a], R[b]))
            i, j = ei, ej
    return out


# =========================================================================
# Correctness: a canonical, order-independent view of a result set so we can
# assert all four operators agree with a brute-force reference.
# =========================================================================
def _canonical(rows: list[dict]) -> list[tuple]:
    """Multiset-equality key: sort the list of (sorted-items) tuples. Order of
    output rows is an implementation detail, so we compare as multisets."""
    return sorted(tuple(sorted(r.items())) for r in rows)


def reference_join(left: list[dict], right: list[dict], key: str) -> list[dict]:
    """Ground-truth equi-join used only to verify the operators (plain NLJ)."""
    return nested_loop_join(left, right, key)


# =========================================================================
# A tiny cost model so we can print WHEN each operator wins. Units are
# "abstract work" (comparisons / probes / sort-compares), not seconds.
# =========================================================================
def join_costs(m: int, n: int, *, left_sorted: bool = False,
               right_sorted: bool = False, inner_indexed: bool = False) -> dict:
    """Estimate the abstract cost of each operator for |L|=m, |R|=n.

    - NLJ    : m * n                       (every pair)
    - INLJ   : m * log2(n)  if inner_indexed else n/a (falls back to NLJ)
    - HASH   : 2*min + max                 (build+store smaller @2/row, probe @1)
    - MERGE  : sortL + sortR + (m + n)     (a pre-sorted side costs 0 to sort)

    The hash build side is charged 2 units/row (hash the key AND store the row in
    the table); the probe side 1 unit/row. That extra build cost is why, when BOTH
    inputs are already sorted, a pure-streaming sort-merge (no auxiliary hash
    table) beats hash join.
    """
    log2 = lambda x: math.log2(x) if x > 1 else 1.0
    nlj = m * n
    inlj = m * log2(n) if inner_indexed else float("inf")
    hash_c = 2 * min(m, n) + max(m, n)     # build smaller (@2/row) + probe (@1/row)
    sort_l = 0.0 if left_sorted else m * log2(m)
    sort_r = 0.0 if right_sorted else n * log2(n)
    merge_c = sort_l + sort_r + (m + n)
    return {"nested_loop": float(nlj), "index_nlj": inlj,
            "hash": float(hash_c), "sort_merge": merge_c}


def cheapest(costs: dict) -> str:
    return min(costs, key=costs.get)


# =========================================================================
# In-memory demo data
# =========================================================================
def make_customers(n: int) -> list[dict]:
    return [{"cust_id": i, "name": f"Cust{i}"} for i in range(1, n + 1)]


def make_orders(n: int, n_customers: int) -> list[dict]:
    # each order points at a customer; deterministic
    return [{"order_id": 1000 + i, "cust_id": (i % n_customers) + 1,
             "amount": (i * 7) % 100} for i in range(n)]


# =========================================================================
# Demos
# =========================================================================
def demo_operators_agree() -> None:
    print("Demo 1: all four operators produce the SAME result set")
    customers = make_customers(6)
    orders = make_orders(20, 6)
    ref = reference_join(customers, orders, "cust_id")

    nlj = nested_loop_join(customers, orders, "cust_id")
    inlj = index_nested_loop_join(customers, orders, "cust_id")
    hj = hash_join(customers, orders, "cust_id")
    smj = sort_merge_join(customers, orders, "cust_id")

    print(f"  reference join produced {len(ref)} rows")
    for name, res in [("nested_loop", nlj), ("index_nlj", inlj),
                      ("hash", hj), ("sort_merge", smj)]:
        same = _canonical(res) == _canonical(ref)
        print(f"    {name:12s}: {len(res):3d} rows, matches reference = {same}")
        assert same, f"{name} disagreed with the reference join!"
    print("  -> physical algorithm is an OPTIMIZATION; the result is identical")


def demo_duplicate_keys() -> None:
    print("Demo 2: duplicate keys on BOTH sides (the merge-join run trap)")
    # 3 lefts with key=2, 2 rights with key=2  -> 3*2 = 6 output rows for that key
    left = [{"k": 1, "l": "a"}, {"k": 2, "l": "b"}, {"k": 2, "l": "c"},
            {"k": 2, "l": "d"}]
    right = [{"k": 2, "r": "x"}, {"k": 2, "r": "y"}, {"k": 5, "r": "z"}]
    ref = reference_join(left, right, "k")
    print(f"  key=2 appears 3x left, 2x right -> expect 6 rows for key=2")
    assert len(ref) == 6
    for fn in (index_nested_loop_join, hash_join, sort_merge_join):
        assert _canonical(fn(left, right, "k")) == _canonical(ref), fn.__name__
    print("  -> sort-merge correctly cross-products the equal-key runs (3x2)")


def demo_cost_table() -> None:
    print("Demo 3: cost comparison — WHEN each operator wins")
    header = f"  {'scenario':38s}{'NLJ':>10}{'INLJ':>10}{'HASH':>10}{'MERGE':>10}   winner"
    print(header)
    print("  " + "-" * (len(header) - 2))

    scenarios = [
        # (label, m, n, left_sorted, right_sorted, inner_indexed, expected)
        ("tiny outer(5) + indexed inner(100k)", 5, 100_000,
         False, False, True, "index_nlj"),
        ("big(50k) x small dim(200), no order", 50_000, 200,
         False, False, False, "hash"),
        ("both already sorted (100k x 100k)", 100_000, 100_000,
         True, True, False, "sort_merge"),
        ("big x big, unsorted, no index", 50_000, 50_000,
         False, False, False, "hash"),
    ]
    for label, m, n, ls, rs, idx, expected in scenarios:
        costs = join_costs(m, n, left_sorted=ls, right_sorted=rs, inner_indexed=idx)
        win = cheapest(costs)

        def fmt(x):
            return "inf" if x == float("inf") else f"{x:,.0f}"
        print(f"  {label:38s}{fmt(costs['nested_loop']):>10}"
              f"{fmt(costs['index_nlj']):>10}{fmt(costs['hash']):>10}"
              f"{fmt(costs['sort_merge']):>10}   {win}")
        assert win == expected, f"{label}: expected {expected}, got {win}"
    print("  -> tiny+indexed->INLJ; small dim->HASH; presorted->MERGE (matches model)")


def demo_sqlite_nlj_to_index() -> None:
    print("Demo 4: sqlite side — a JOIN's SCAN becomes a SEARCH once indexed")
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, cust_id INTEGER, amount INT);
        """
    )
    conn.executemany("INSERT INTO customers(id,name) VALUES (?,?)",
                     [(i, f"C{i}") for i in range(1, 501)])
    conn.executemany("INSERT INTO orders(id,cust_id,amount) VALUES (?,?,?)",
                     [(i, (i % 500) + 1, i % 100) for i in range(1, 20001)])
    conn.commit()

    sql = ("SELECT c.name, o.amount FROM customers c "
           "JOIN orders o ON o.cust_id = c.id WHERE c.id = ?")

    def plan(q, p=()):
        return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + q, p).fetchall()]

    before = plan(sql, (7,))
    print("  before index on orders.cust_id:")
    for line in before:
        print(f"    {line}")
    # customers (alias c) is reached by PK; orders (alias o) is a full SCAN
    # (the nested-loop inner is rescanned for every driving row).
    assert any("SCAN" in p for p in before)

    conn.execute("CREATE INDEX idx_orders_cust ON orders(cust_id)")
    conn.commit()
    after = plan(sql, (7,))
    print("  after CREATE INDEX idx_orders_cust ON orders(cust_id):")
    for line in after:
        print(f"    {line}")
    # now the inner side is an index SEARCH -> this IS an index nested-loop join.
    assert any("SEARCH" in p and "idx_orders_cust" in p for p in after)
    assert not any("SCAN" in p for p in after)
    conn.close()
    print("  -> the index turned SQLite's inner SCAN into an index nested-loop probe")


def demo_sqlite_automatic_index() -> None:
    print("Demo 5: sqlite builds an AUTOMATIC index when it must join unindexed")
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE a (x INTEGER, v TEXT);
        CREATE TABLE b (x INTEGER, w TEXT);   -- no index on either join column
        """
    )
    conn.executemany("INSERT INTO a VALUES (?,?)", [(i, f"a{i}") for i in range(400)])
    conn.executemany("INSERT INTO b VALUES (?,?)", [(i, f"b{i}") for i in range(400)])
    conn.commit()
    plan = [r[3] for r in conn.execute(
        "EXPLAIN QUERY PLAN SELECT a.v, b.w FROM a JOIN b ON a.x = b.x"
    ).fetchall()]
    for line in plan:
        print(f"    {line}")
    # SQLite's stand-in for a hash join: an on-the-fly transient index on one side.
    assert any("AUTOMATIC" in p for p in plan)
    conn.close()
    print("  -> 'USING AUTOMATIC ... INDEX' is SQLite faking hash-join behavior")


def main() -> None:
    demo_operators_agree()
    print()
    demo_duplicate_keys()
    print()
    demo_cost_table()
    print()
    demo_sqlite_nlj_to_index()
    print()
    demo_sqlite_automatic_index()
    print("\nAll demos ran (real Python operators + real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The join TYPE (Day 6) decides which rows survive; the join ALGORITHM decides
#   HOW pairs are found. All algorithms return the identical result set — the
#   choice is pure performance.
# - Nested-loop O(M*N): universal fallback, any predicate, no setup. Index
#   nested-loop O(M log N): tiny outer + indexed inner = one probe per outer row.
# - Hash join O(M+N): build a hash on the SMALLER relation, probe with the larger.
#   Equality-only, wants the build side to fit in memory. Best for big x big.
# - Sort-merge O(M logM + N logN): wins when inputs are ALREADY sorted/indexed or
#   the output must be sorted anyway (the sort isn't wasted); also does band joins.
# - Planner rule of thumb: tiny+indexed -> INLJ; small dim table -> HASH; presorted
#   or ordered output -> MERGE; anything else / non-equi -> NLJ.
# - Engine reality: SQLite = nested-loop only (+ automatic transient indexes as a
#   hash-join stand-in). Postgres = all three. MySQL 8 added hash join; no merge.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - CMU 15-445 — "Join Algorithms" lecture notes — nested-loop, hash, and
#   sort-merge join with their cost models worked out —
#   https://15445.courses.cs.cmu.edu/fall2024/notes/12-joins.pdf
# - Use The Index, Luke — "Hash Join" — the build/probe hash join and when
#   the planner reaches for it —
#   https://use-the-index-luke.com/sql/join/hash-join-partial-objects
# - Use The Index, Luke — "Nested Loops Join" — the index-driven inner probe
#   that wins when the outer side is tiny —
#   https://use-the-index-luke.com/sql/join/nested-loops-join
# =============================================================================
