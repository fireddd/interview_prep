# Interview Questions — phase3_indexing

_DBMS curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that gets you ready for each question._

- "Why is a B+-tree the default index structure instead of a binary tree or a hash map? Walk me through the I/O argument." — Google (Day 10)
- "What's the difference between a clustered and a secondary index? How many clustered indexes can a table have, and why?" — Amazon (Day 10)
- "In a secondary index, what happens when I SELECT a column that isn't in the index? Explain the bookmark lookup." — Uber (Day 10)
- "When would you use a WITHOUT ROWID table in SQLite (or a non-default clustered key in InnoDB)? What changes physically?" — DE Shaw (Day 10)
- "Heap vs clustered table storage: what does a secondary index leaf point AT in Postgres versus InnoDB, and why the difference?" — DE Shaw (Day 10)
  - **Answer.** In a Postgres HEAP the rows sit wherever there's free space with a physical address (`ctid` = file/page/slot), and secondary index leaves store that `ctid`. In InnoDB the table is CLUSTERED on the PK, so rows move as pages split; a physical pointer would need fixing up on every move, so secondary leaves store the PRIMARY KEY VALUE instead and reach the row via a second descent of the clustered B+-tree. Consequence chased in interviews: InnoDB copies the PK into *every* secondary index, so a wide PK (a `UUIDv4` string) bloats them all — and being random it also causes page splits — which is why you prefer a narrow, monotonic `BIGINT` id.
- "Compare a B+-tree storage engine with an LSM tree. When would you pick each, and what does each pay in read/write/space amplification?" — Databricks (Day 10)
  - **Answer.** A B+-tree updates pages IN PLACE (random I/O, read-modify-write, page splits) — low read amp (one root-to-leaf path) and low space amp, good for reads and balanced workloads (InnoDB, Postgres). An LSM buffers writes in an in-memory memtable + WAL, flushes immutable sorted SSTables, and compacts in the background, so writes are sequential appends — great for write-heavy ingest (logs, time series: RocksDB, Cassandra, HBase). It pays higher READ amp (a read may check the memtable + N SSTables, mitigated by a per-SSTable BLOOM FILTER) and higher SPACE amp (old versions + tombstones live until compaction; deletes are TOMBSTONE markers, not in-place erasures).
- "I have INDEX (a, b, c). Tell me for each query whether it can use the index: WHERE a=?, WHERE b=?, WHERE a=? AND c=?, WHERE a=? AND b=? AND c=?." — Amazon (Day 11)
- "Explain the leftmost-prefix rule. Why does skipping the leading column force a full scan even when every column is in the index?" — Meta (Day 11)
- "On INDEX (a, b), why does `a = ? AND b > ?` use both columns but `a > ? AND b = ?` only uses one?" — Stripe (Day 11)
- "What is a covering index and when is it worth the extra columns? Show how you'd verify one is covering." — Databricks (Day 11)
- "What's a partial index, when can a query use it, and which engines support it?" — Airbnb (Day 11)
- "Hash index vs B-tree index — when would you ever reach for a hash index, and what can't it do?" — Google (Day 11)
- "Here's a slow query and its EXPLAIN plan. It says SCAN — what does that mean and how would you turn it into a SEARCH?" — Stripe (Day 12)
- "You added an index but the planner still does a full scan. Give me two legitimate reasons why that's the correct choice." — Amazon (Day 12)
- "Define selectivity and cardinality. Which columns are worth indexing and which are a waste?" — Uber (Day 12)
- "The plan shows USE TEMP B-TREE FOR ORDER BY. What is that telling you and how do you eliminate the sort?" — Databricks (Day 12)
- "Why can stale statistics make a fast query suddenly slow, and what refreshes them in SQLite vs Postgres?" — Google (Day 12)
- "Read me this JOIN's query plan line by line. Which table drives the join and how is the other one reached?" — Meta (Day 12)
- "This query filters on `WHERE lower(email) = ?` and won't use the email index. Why, and give me two fixes." — Stripe (Day 13)
- "What does SARGable mean? Give three predicates that silently defeat an index." — Amazon (Day 13)
- "Why does `LIKE 'abc%'` use an index but `LIKE '%abc'` doesn't? How would you support suffix search?" — Uber (Day 13)
- "Explain write amplification. How do you decide a write-heavy table has too many indexes, and how do you find unused ones?" — Meta (Day 13)
- "Describe the N+1 query problem, show me the fix, and tell me whether adding an index helps." — Airbnb (Day 13)
- "You have a query `WHERE customer_id = ? AND created_at BETWEEN ? AND ? ORDER BY created_at`. Design the single best composite index for it and justify the column order." — Stripe (Day 11-13)
- "A dashboard endpoint got 10x slower after a data migration. Given only the EXPLAIN output, how do you diagnose and fix it?" — Databricks (Day 12-13)
- "Design the indexing strategy for a multi-tenant events table queried by tenant, by user within a tenant, and by time range. Which indexes, in what column order, and why?" — DE Shaw (Day 11-13)

---

## Join algorithms & the optimizer (Days 12b–12c)

- "Walk me through the three physical join algorithms and give the cost of each for two relations of size M and N." — DE Shaw (Day 12b)
  - **Answer.** *Nested-loop* (`for l in L: for r in R`): O(M·N) comparisons, no setup, works for *any* predicate. Its *index* variant (index on the inner join key) is O(M·log N) — one seek per outer row — and wins when the outer is tiny and the inner is indexed. *Hash join*: build a hash table on the **smaller** relation (build phase), stream the larger relation through it (probe phase) → O(M+N); equality-only and wants the build side to fit in memory. *Sort-merge*: sort both sides then merge with two pointers → O(M·logM + N·logN), dominated by the sorts; the merge itself is O(M+N).
- "When does the planner pick sort-merge over hash join, given hash is linear and merge has to sort?" — Google (Day 12b)
  - **Answer.** When the sort isn't wasted: (1) one or both inputs are **already sorted** (a clustered index, an earlier merge-join's output, an explicit prior sort) so the O(N logN) disappears and merge becomes a pure linear stream with no hash-table memory; (2) the query **needs the output ordered anyway** (`ORDER BY`/`GROUP BY` on the join key, or a downstream merge) so merge delivers the order for free; (3) the predicate is a **band/inequality** join (`a.x BETWEEN b.lo AND b.hi`) that hash join simply can't do. Hash wins the generic big×big equi-join with no useful order.
- "Which of hash/merge/nested-loop does SQLite actually implement, and how does that differ from Postgres and MySQL?" — Databricks (Day 12b)
  - **Answer.** SQLite has essentially **only nested-loop join**; it compensates by leaning on indexes and by building an *automatic transient index* (sometimes with a Bloom filter) on one side mid-query — a stand-in for a hash join. **PostgreSQL** has the full set: Nested Loop, Hash Join, Merge Join, chosen by cost. **MySQL/InnoDB** did nested-loop (block-nested-loop) only until **8.0.18**, which added a real **Hash Join** for equi-joins lacking a usable index; it still has no merge-join operator. So "which join algorithm?" is a Postgres/Spark-flavoured question — on SQLite the honest answer is "NLJ, and I make the inner side indexed."
- "How does an optimizer estimate the number of rows a join produces, and where does that estimate go wrong?" — DE Shaw (Day 12c)
  - **Answer.** With per-column stats (row count + NDV = number of distinct values) under a uniform-distribution assumption: an equality predicate `col = ?` has selectivity `1/NDV(col)`; an equi-join `a.x=b.x` has selectivity `1/max(NDV(a.x), NDV(b.x))`, so `|A⋈B| ≈ |A|·|B| / max(NDV_a, NDV_b)`. It goes wrong when reality breaks the assumptions: **skew** (a few hot values — fixed by histograms/MCVs), **correlated columns** (city & zip — fixed by multi-column/extended stats; independence makes the optimizer multiply selectivities and undercount), and **stale statistics** after a big data change. Bad cardinality estimates are the #1 cause of "why did the planner choose *that* plan?" incidents.
- "Why does join *order* matter so much, and how does a real optimizer search the space without trying all n! orders?" — Google (Day 12c)
  - **Answer.** Inner joins are associative/commutative, so the optimizer is free to reorder — and it matters because cost is driven by **intermediate cardinality**: a bad order (e.g. joining two big tables under a weak predicate first) materializes a giant intermediate that a good order — filter/join the small dimension first — never builds. Searching every permutation is O(n!). **Selinger (System R, 1979)** restricts to **left-deep** trees and uses **dynamic programming over subsets**: `best[S] = min over t of best[S−{t}] ⋈ t`, which is O(2ⁿ·n). Beyond ~12 tables even DP explodes, so Postgres falls back to a **genetic algorithm (GEQO)**.

---

## Spatial indexes: the R-tree (Day 13b)

- "Why can't a B+-tree answer `WHERE point IN this bounding box`, and what does an R-tree do differently?" — Uber (Day 13b)
  - **Answer.** A B+-tree totally orders keys on ONE axis; a 2-D box constrains two axes at once and no single ordering makes both contiguous, so the best a B+-tree can do is seek one axis into a vertical strip and then filter the rest by hand — O(n) in the worst case. An R-tree indexes REGIONS instead of points-on-a-line: every entry is `(MBR → subtree/object)` where the MBR is the minimum bounding rectangle, and a parent's MBR is the union of its children's, so a box query prunes whole subtrees by a cheap rectangle-overlap test. (Filter-and-refine: the MBR test is the cheap filter, the exact polygon test is the refinement.)
  - **Answer (structure gotcha).** The property that surprises people: sibling MBRs may OVERLAP — an R-tree groups OBJECTS, it does not partition SPACE the way a quadtree or k-d tree does. So a point can fall inside two sibling MBRs and the search must descend BOTH, unlike a B+-tree where exactly one child can contain a key. With long/skewed geometries the overlap explodes and a query over even an EMPTY region can be forced to visit the whole tree, which is why R*-trees work so hard to minimize overlap and why disjoint-cell structures win on skewed data.
- "How does k-nearest-neighbour work on an R-tree, and why is it optimal?" — Google (Day 13b)
  - **Answer.** Best-first branch-and-bound: a priority queue holding both nodes and objects, keyed by MINDIST — the shortest possible distance from the query point to anywhere inside that MBR (0 if the point is inside it). Pop the head; an internal node pushes its children, and when you pop an OBJECT it is the next-nearest neighbour, because every remaining queue entry has a MINDIST lower bound ≥ that object's real distance, so nothing left can be closer. It's Dijkstra's shape and provably visits only nodes whose MBR is nearer than the true answer.
- "We need to find drivers near a rider, updating positions every few seconds. R-tree?" — Uber (Day 13b)
  - **Answer.** No — for high-churn moving POINTS an R-tree is the wrong shape: every update is a delete+reinsert, and the writes contend on the shared upper nodes. Snap each position to a geohash/S2/H3 CELL ID — a plain 1-D sortable key you can put in any B+-tree, LSM tree, or Redis sorted set; "nearby" becomes the rider's cell plus its ring of neighbours, and you shard by cell prefix. Keep the R-tree for the static-ish SHAPES — geofences, delivery zones, polygons — and mixed range/containment/k-NN queries inside a database (PostGIS GiST).

---

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point._

- "Composite index on (customer_id, created_at): why does the column ORDER decide whether a range-scan-plus-sort is avoided, and would you ever flip it?" — Uber (Day 11)
  - ↳ Twist: equality column first, range/sort column second — (customer_id, created_at) serves `customer_id = ? ORDER BY created_at` with NO extra sort; flipping to (created_at, customer_id) forces a scan because a leading range breaks the leftmost-prefix seek for the equality.
- "Every index you add makes writes slower — quantify why, and tell me how you decide a hot write table has one too many." — DE Shaw (Day 13)
  - ↳ Twist: each index is a second structure to maintain per INSERT/UPDATE/DELETE (B-tree page splits and fsync, or extra SSTable write-amplification on an LSM); find the dead weight via `pg_stat_user_indexes` / `sys.dm_db_index_usage_stats` and drop indexes that never serve a scan.
- "B-tree vs LSM for THIS workload — ingest-heavy metrics vs read-mostly lookups. Pick one and defend the amplification tradeoff." — Databricks (Day 10)
  - ↳ Twist: LSM turns writes into sequential appends (wins ingest) but pays read + space amplification (memtable + N SSTables, tombstones until compaction, Bloom filters to mitigate); a B+-tree updates in place with low read amp — right for read-mostly and range scans.
