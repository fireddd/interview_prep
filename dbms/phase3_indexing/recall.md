# Recall — Phase 3: Indexing

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase3_indexing`.

## Day 10 — B+-Tree Internals
- Q: Why a B+-tree instead of a balanced binary tree for a disk index?
  A: I/O happens per PAGE, not per value. A binary tree stores one key per node
     (~log2 n page reads); a B+-tree packs hundreds of keys per page, giving huge
     fan-out and height 3-4 for billions of rows — far fewer page reads/seeks. It
     also stays balanced under inserts/deletes.
- Q: Why is a B+-tree the default index rather than a hash map, despite hash being
     O(1)?
  A: A hash only serves EQUALITY. A B+-tree keeps keys SORTED, so the same
     structure also serves range queries, prefix matches, ORDER BY, and MIN/MAX —
     versatility a hash can't match.
- Q: Clustered vs secondary index — what's physically different?
  A: A CLUSTERED index stores the table's rows IN its leaf pages, physically
     ordered by the key; exactly one per table. A SECONDARY index is a separate
     B+-tree whose leaves hold (key, rowid) and requires a second lookup into the
     clustered structure.
- Q: What is a "bookmark lookup" and how does a covering index avoid it?
  A: When a secondary index finds the rowid but the query needs columns not in the
     index, the engine does a second hop into the clustered table to fetch them.
     A covering index contains every column the query reads, so it answers from
     the index alone — no second hop.

## Day 10 — B+-Tree Internals: storage layout & the LSM alternative (deepened)
- Q: Heap storage vs clustered storage — how are rows laid out, and the insert
     trade-off?
  A: HEAP: rows dumped wherever there's free space, each with a physical address
     `(file, page, slot)`; inserts are cheap appends but range scans/ORDER BY must
     sort. CLUSTERED: the table IS the leaf level of the PK B+-tree, physically
     sorted by key, so range scans are sequential — but random-key inserts cause
     page splits, so a monotonic PK is the friendly case.
- Q: What does a secondary index leaf point AT in Postgres vs InnoDB, and why the
     difference?
  A: Postgres (heap) stores the row's physical address, the `ctid`. InnoDB
     (clustered) stores the PRIMARY KEY VALUE, because rows move as pages split, so
     a physical pointer would need fixing up on every move — the PK stays valid and
     reaches the row via a second descent of the clustered tree.
- Q: Consequence of InnoDB putting the PK in every secondary index?
  A: The PK value is duplicated into EVERY secondary index, so a wide PK bloats all
     of them. A `UUIDv4` is doubly bad — wide AND random, so it also causes constant
     page splits — hence prefer a narrow, monotonic `BIGINT` id.
- Q: B+-tree vs LSM tree — the write-path difference and the three amplifications?
  A: B+-tree updates pages IN PLACE (random I/O, page splits): low read amp (one
     root-to-leaf path) and low space amp, higher per-write cost. LSM buffers
     writes in a memtable and flushes immutable sorted SSTables compacted in the
     background (sequential appends): low write amp but higher READ amp (check
     memtable + N SSTables) and higher SPACE amp (old versions live until
     compaction).
- Q: An LSM never updates in place — how does it read fast, and how does it delete?
  A: Reads check the memtable then SSTables newest-first; each SSTable carries a
     BLOOM FILTER ("definitely absent / maybe present") to skip SSTables lacking
     the key. Deletes write a TOMBSTONE marker that shadows older values and is
     reclaimed only at compaction.

## Day 11 — Composite Indexes & the Leftmost-Prefix Rule
- Q: State the leftmost-prefix rule for a composite index (a, b, c).
  A: The index is sorted by a, then b within equal a, then c within equal (a,b).
     It's usable only for a query constraining a LEFTMOST PREFIX: {a}, {a,b},
     {a,b,c}. Skip the leading column and there's no usable prefix -> full scan.
- Q: Why does a range predicate "stop the prefix"?
  A: The index is only sorted on later columns WITHIN an equality-pinned block.
     Once you use a column with a range (>, <, BETWEEN, LIKE 'x%'), columns to its
     right can't be seek keys. So put equality columns first, the range/sort
     column last.
- Q: What is a partial index and when can a query use it?
  A: An index built with a WHERE predicate (`... WHERE status='open'`) that
     indexes only the matching rows — smaller and cheaper to maintain. A query can
     use it only when its WHERE implies the index's predicate. (SQLite/Postgres
     support it; MySQL does not.)
- Q: Why does adding a non-indexed column to the SELECT lose the covering
     property?
  A: A covering index answers only from columns it stores. Selecting a column not
     in the index forces a bookmark lookup into the table to fetch it, so EXPLAIN
     drops "USING COVERING INDEX" back to a plain index search plus table access.

## Day 12 — Reading EXPLAIN QUERY PLAN
- Q: Distinguish SEARCH from SCAN in a query plan.
  A: SCAN reads every row, O(n). SEARCH is a B+-tree seek to matching rows,
     O(log n). Variants: SEARCH USING COVERING INDEX (answered from the index),
     SEARCH USING PRIMARY KEY (via the clustered key).
- Q: Why is a SCAN not always a bug — and when will the planner ignore your index?
  A: For an UNSELECTIVE predicate that keeps most rows, a sequential scan beats
     millions of random index bookmark lookups, so the planner correctly skips the
     index. Indexing a low-cardinality column (e.g. a boolean) is usually wasted.
- Q: Define selectivity and cardinality and how they drive the index decision.
  A: CARDINALITY = number of distinct values in a column. SELECTIVITY = fraction
     of rows a predicate keeps. An index pays off on HIGH selectivity / high
     cardinality; a predicate keeping ~half the table is better served by a scan.
- Q: Why does the planner need ANALYZE, and what's the failure mode?
  A: The planner reasons from STATISTICS (SQLite's sqlite_stat1 / Postgres's
     pg_statistic). Run ANALYZE (or rely on autovacuum) to keep them fresh. STALE
     stats produce wrong cardinality estimates and therefore bad plans — a classic
     production incident.

## Day 12b — Physical JOIN Algorithms
- Q: Give the cost and best-case for nested-loop, hash, and sort-merge joins.
  A: Nested-loop O(M*N): universal fallback, any predicate, no setup — index
     nested-loop is O(M log N) with a tiny outer + indexed inner. Hash O(M+N):
     build on the smaller side, probe with the larger; equality-only, best for
     big x big. Sort-merge O(M logM + N logN): wins when inputs are already sorted
     or the output must be sorted.
- Q: When does the planner pick each join algorithm?
  A: Tiny outer + indexed inner -> INDEX NESTED-LOOP. Big x big equality, no order
     needed -> HASH. Inputs already sorted / output must be sorted -> SORT-MERGE.
     Non-equi predicate or anything else -> plain NESTED-LOOP.
- Q: Which join algorithms does SQLite actually have, and what's its hash-join
     stand-in?
  A: Essentially only nested-loop. It leans on indexes and will build an
     "automatic (transient) index" mid-query to turn an inner SCAN into a SEARCH —
     a poor-man's hash join. Postgres has all three; MySQL 8 added hash but no
     merge.
- Q: The join TYPE and the join ALGORITHM answer two different questions — which?
  A: The TYPE (INNER/LEFT/...) decides which rows survive (logical). The ALGORITHM
     decides HOW matching pairs are found (physical). All algorithms return the
     identical result set — the choice is pure performance.

## Day 12c — The Cost-Based Optimizer
- Q: What three things does a cost-based optimizer estimate, in order?
  A: SELECTIVITY (fraction of rows each predicate keeps) -> CARDINALITY (rows in
     each intermediate result) -> COST of candidate plans. It picks the cheapest.
     It descends from Selinger's System R optimizer (SIGMOD 1979).
- Q: Give the textbook estimators for equality and equi-join selectivity.
  A: Equality `col = ?` -> 1 / NDV(col). Equi-join `a.x = b.x` -> 1 /
     max(NDV_a, NDV_b), so |A join B| ≈ |A||B| / max(NDV_a, NDV_b). Both assume a
     uniform value distribution.
- Q: Why does join ORDER dominate cost, and what's the heuristic?
  A: Cost is driven by the size of each join's inputs; a bad order materializes a
     huge intermediate a good order never builds. Heuristic: filter/join the small
     (dimension) side first so every intermediate stays small; never build a giant
     cross-ish intermediate you must re-probe.
- Q: How does Selinger's DP keep enumeration tractable, and where does it break
     down?
  A: It restricts to LEFT-DEEP trees and uses subset DP (best[S] = min over t of
     best[S-{t}] join t), giving O(2^n · n) instead of O(n!). Beyond ~12 tables
     even DP explodes, so Postgres falls back to a genetic algorithm (GEQO).
- Q: What does the toy estimator omit that real optimizers add, and why name it?
  A: No histograms/MCVs (assumes uniform, ignores skew), assumes column
     independence (ignores correlation like city/zip), and costs by intermediate
     rows only (no CPU/IO/memory model, no bushy trees). Naming where the estimate
     "lies" is the senior signal — bad estimates cause bad plans.

## Day 13 — Index Design Pitfalls
- Q: Why is over-indexing harmful on a write-heavy table?
  A: Every INSERT/UPDATE/DELETE must update EVERY affected index B-tree (write
     amplification) plus consume storage and buffer cache. Ten indexes ≈ up to 10x
     the write work. Index for real queries; drop unused ones; write-heavy tables
     want FEW indexes.
- Q: What does "SARGable" mean, and why does lower(email) = ? kill the index?
  A: SARGable = Search-ARGument-able: the predicate can seek the index. An index
     stores the RAW column values sorted; wrapping the column in a function
     (lower, strftime, col+0) means the stored order no longer matches what you
     compare, so the seek is impossible -> full scan.
- Q: Give two fixes for a non-SARGable function-on-column predicate.
  A: (1) Transform the CONSTANT instead of the column, or store the data already
     normalized (e.g. keep email lowercased on write). (2) Build an EXPRESSION
     INDEX on the exact expression: `CREATE INDEX ... ON t(lower(email))`.
- Q: What is the N+1 query pattern and why can't an index fix it?
  A: You fetch a list (1 query) then loop and fetch each item's children one by
     one (N queries) — 1+N round trips. The cost is round-trip count, not per-query
     speed, so an index doesn't help; the fix is issuing FEWER queries via a JOIN
     or `WHERE id IN (...)`.
- Q: Besides functions, name two other silent index-killers.
  A: A LEADING wildcard `LIKE '%foo'` can't seek (unknown prefix) while
     `LIKE 'foo%'` can; and implicit type coercion (`WHERE phone = 5551234` on a
     TEXT column) can defeat the index too.

## Day 13b — Spatial Indexes: the R-Tree
- Q: Why can't a B+-tree answer "points inside this 2-D box," and what does an
     R-tree index instead?
  A: A B+-tree totally orders keys on ONE axis; a 2-D box constrains two axes at
     once and no ordering makes both contiguous, so you seek one axis into a strip
     and filter the rest — O(n) worst case. An R-tree indexes REGIONS: every entry
     is (MBR → subtree/object), so a box query prunes subtrees by rectangle
     overlap.
- Q: The one structural property that separates an R-tree from a quadtree/k-d
     tree, and its cost?
  A: Sibling MBRs may OVERLAP — it's an object grouping, not a space partition. A
     point can fall inside two sibling MBRs, so the search may descend SEVERAL
     subtrees (unlike a B+-tree, where one child holds a key). With long/skewed
     geometry a query over an EMPTY region can be forced to visit the whole tree.
- Q: On insert, how does ChooseLeaf pick a subtree, and why that metric?
  A: It descends into the child whose MBR needs the LEAST ENLARGEMENT to swallow
     the new rectangle, tie-broken by smallest area. Least enlargement keeps MBRs
     tight (less future overlap); smallest-area stops one big rectangle becoming
     everyone's favourite parent.
- Q: On delete, what happens on underflow and why reinsert instead of merging with
     a sibling?
  A: CondenseTree evicts any node left with < m entries, holds its leaf entries as
     ORPHANS, and RE-INSERTS them from the root. Reinsertion lets them re-cluster
     into tight MBRs; a 1-D B+-tree can merge because siblings are genuinely
     adjacent, but an R-tree's orphans may now belong under a different parent, so
     merging would cement bad grouping.
- Q: How does best-first k-NN work, and why does popping an object prove it's
     nearest?
  A: A priority queue of nodes and objects keyed by MINDIST (the closest any point
     in an MBR could be; 0 if inside). Pop the head; internal nodes push children,
     and a popped OBJECT is the next-nearest because every remaining entry's MINDIST
     lower bound is ≥ its real distance — nothing left can be closer.
- Q: Uber wants nearby drivers — R-tree or something else, and why?
  A: Not an R-tree — for high-churn moving POINTS each update is a delete+reinsert
     with contention on shared upper nodes. Snap positions to a geohash/S2/H3 CELL
     ID (a 1-D sortable key in any B+-tree/LSM/sorted set); "nearby" is the cell
     plus its neighbour ring. Keep the R-tree for static SHAPES (geofences) and
     mixed range/containment/k-NN queries.
