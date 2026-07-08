# Pop Quiz — Databases, Phase 3: Indexing

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech indexing`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## B+-Tree Internals & Clustered vs Secondary Indexes — `day_10_btree_internals.py`
1. A table with no index is a HEAP. How does the engine find `WHERE x = 5`, and what's the complexity? What does an index change it to?
2. Why a B+-tree and not a balanced BINARY tree? Tie the answer to how disk/SSD I/O actually happens.
3. Why a B+-tree and not a HASH map, given the hash is O(1)?
4. Clustered vs secondary index — define each and where the row data lives in the leaves.
5. How many clustered indexes can a table have, and why exactly that many?
6. What is a "bookmark lookup" (second hop), and which kind of query forces it?
7. Where does the clustered key live in SQLite, MySQL/InnoDB, and Postgres? Name the Postgres caveat.
8. What does `WITHOUT ROWID` do in SQLite?

## Composite Indexes & the Leftmost-Prefix Rule — `day_11_index_types_leftmost_prefix.py`
1. How is a composite index on `(a, b, c)` physically ordered? Give the phone-book analogy.
2. State the leftmost-prefix rule: for index `(a, b, c)`, which of `a=?` / `a=? AND b=?` / `b=?` / `a=? AND c=?` can seek?
3. `WHERE b = ?` skips the leading column — all three columns are in the index, so why is it still a full SCAN?
4. How does a RANGE on a column (`>`, `<`, `BETWEEN`, `LIKE 'x%'`) affect the columns to its RIGHT?
5. Given the range rule, how should you ORDER the columns of a composite index?
6. What is a COVERING index and what does it let the engine skip?
7. What is a PARTIAL index, and when can a query use it?
8. HASH index vs B-TREE index — the trade-off, and which is the default?
9. What two jobs does a UNIQUE index do at once?

## Reading EXPLAIN: SEARCH vs SCAN, Selectivity — `day_12_explain_query_plans.py`
1. In a query plan, what do SEARCH and SCAN each mean, and their complexity?
2. Is a SCAN always a bug? When is a full scan the CORRECT choice?
3. Define SELECTIVITY and CARDINALITY.
4. Why might the planner (correctly) IGNORE your index on a low-cardinality column like a boolean?
5. So which columns are worth indexing?
6. What are STATISTICS, how do you refresh them, and what goes wrong when they're stale?
7. `USE TEMP B-TREE FOR ORDER BY` shows up in a plan — what does it mean and how do you make it disappear?
8. What does `USING COVERING INDEX` tell you about how the query ran?

## Physical Join Algorithms — `day_12b_join_algorithms.py`
1. What's the difference between a join TYPE (INNER/LEFT/…) and a join ALGORITHM?
2. Nested-loop join — the cost, and why is it the universal fallback?
3. Index nested-loop join — the cost, and when does it win?
4. Hash join — how do the build and probe phases work, the cost, and its two limitations?
5. Sort-merge join — the cost, and the two situations where it wins?
6. Give the one-line mental model the planner uses to pick among the four.
7. Which join algorithms does SQLite actually have? Postgres? MySQL 8?
8. What is SQLite's "automatic (transient) index," and what is it standing in for?

## The Cost-Based Optimizer — `day_12c_cost_based_optimizer.py`
1. What three quantities does a cost-based optimizer estimate to choose a plan?
2. Under the uniform assumption, what's the selectivity of an equality predicate `col = ?`?
3. What's the selectivity of an equi-join `a.x = b.x`, and the resulting cardinality `|A ⋈ B|`?
4. Why does JOIN ORDER dominate the cost of a multi-way join?
5. For a star schema (big fact, small filtered dimensions), what's the good order vs the bad order?
6. What is Selinger's left-deep DP, and its complexity versus brute force?
7. What happens beyond ~12 tables, where even the DP explodes?
8. Estimates are the weak link — name the things real optimizers model that the toy omits.

## Index Design Pitfalls — `day_13_index_design_pitfalls.py`
1. What is write amplification, and why does over-indexing hurt a write-heavy table?
2. What does SARGable mean, and why does wrapping a column in a function (`lower(email)`) kill the index?
3. Give the two fixes for a non-sargable function predicate.
4. `LIKE 'prefix%'` vs `LIKE '%suffix'` — which can seek and why?
5. What is the N+1 query pattern, its fix, and can an index save you from it?
6. Composite column order: which columns go first, which last?
7. How can implicit type coercion silently defeat an index?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## B+-Tree Internals & Clustered vs Secondary Indexes
1. With no index the engine must read EVERY row — a full table SCAN, O(n) (a disaster at 100M rows). An index gives O(log n) lookups by descending a tree instead.
2. I/O happens in PAGES (SQLite default 4KB), not single values. A binary tree stores one key per node → one page read per comparison → ~log2(n) page reads. A B+-tree packs HUNDREDS of keys per page, so fan-out is huge and height is tiny (3–4 levels index billions of rows) → far fewer page reads/seeks. It also stays balanced, so worst case == average case.
3. A hash only does EQUALITY (`= 5`). A B+-tree keeps keys SORTED, so it ALSO serves ranges (`BETWEEN`, `<`, `>`), prefix matches, `ORDER BY`, and `MIN/MAX` for free. That versatility makes B-tree the default everywhere.
4. CLUSTERED = the table's rows ARE the leaf pages, physically ordered by the key (the data itself is the index). SECONDARY = a separate B+-tree whose leaves hold `(indexed-column, rowid)` — a pointer back into the clustered structure, not the full row.
5. Exactly ONE per table — the data can only be physically laid out in one order.
6. Reading a secondary index gives you the rowid; fetching columns NOT in that index needs a second lookup into the clustered structure — the bookmark lookup. It happens when you SELECT columns the secondary index doesn't contain (a non-covering query).
7. SQLite: the hidden `rowid` (or your PK under `WITHOUT ROWID`). InnoDB: the PRIMARY KEY is always clustered. Postgres: heap tables are NOT clustered (rows live in an unordered heap) — name that difference.
8. `WITHOUT ROWID` drops the hidden rowid heap and makes YOUR declared PRIMARY KEY the clustered key, so rows are stored in PK order with no separate rowid table.

## Composite Indexes & the Leftmost-Prefix Rule
1. Sorted by `a`, then by `b` within equal `a`, then by `c` within equal `(a, b)` — like a phone book sorted by (last, first, middle).
2. Usable only for a LEFTMOST PREFIX: `a=?` → YES; `a=? AND b=?` → YES; `a=? AND b=? AND c=?` → YES (full key); `a=? AND c=?` → PARTIAL (seeks `a`, filters `c` as a residual); `b=?` → NO usable prefix → full SCAN.
3. The index is sorted by `a` first, so rows with a given `b` are scattered across every `a`-block (like finding everyone named "Alice" in a book sorted by last name). A gap on the LEFT means there's no contiguous range to seek — order is everything, not mere membership.
4. A range stops the prefix: columns to the RIGHT of a range column can no longer be seek keys, because the index is only sorted within an equality-pinned block. On `(a, b)`: `a=? AND b>?` uses both, but `a>? AND b=?` uses only `a`.
5. Equality (and most-selective) columns FIRST; the range or `ORDER BY` column LAST.
6. A COVERING index contains every column the query reads (SELECT + WHERE + ORDER BY), so the engine answers from the index alone — it skips the bookmark lookup into the table (`USING COVERING INDEX`). Adding one non-indexed column to the SELECT loses it.
7. A PARTIAL index (SQLite/Postgres, not MySQL) indexes only rows matching a predicate, e.g. `... WHERE status='open'` — smaller and cheaper to maintain. It's usable only when the query's WHERE implies the index's predicate.
8. HASH = O(1) equality only; CANNOT do ranges, `ORDER BY`, or prefixes, and degrades on collisions. B-TREE = equality AND ordered access, so it's the default. SQLite ships only B-trees; Postgres adds hash/GIN/GiST/BRIN.
9. It ENFORCES uniqueness (rejects duplicates) AND accelerates lookups — a PRIMARY KEY / UNIQUE constraint is backed by one.

## Reading EXPLAIN: SEARCH vs SCAN, Selectivity
1. SEARCH = a B+-tree index seek (jump to matching rows), O(log n) — good. SCAN = full table scan, read EVERY row, O(n) — bad on a big table when you wanted a few rows.
2. No. To read MOST of a table, a sequential scan beats millions of random bookmark lookups, so the planner deliberately chooses the SCAN. It weighs this using selectivity.
3. CARDINALITY = the number of DISTINCT values in a column. SELECTIVITY = the FRACTION of rows a predicate keeps (`id = 7` ≈ 1 row = highly selective; `is_active = 1` on a 50/50 column ≈ half the table = unselective).
4. An index only pays on a HIGHLY SELECTIVE predicate. Fetching half the rows via random index lookups is slower than reading them sequentially, so the planner correctly keeps the SCAN — "just add an index" doesn't always help.
5. High-cardinality / highly-selective columns (the ones that narrow to a few rows). A boolean/status column is usually a waste.
6. STATISTICS are per-column facts (row count, distinct values) the planner reasons with. Refresh via `ANALYZE` (SQLite, populates `sqlite_stat1`) or autovacuum/auto-analyze (Postgres). Stale stats → wrong estimates → bad plans, a classic production incident.
7. It means the engine had to materialize and sort rows in a temporary B-tree because no index provided the order. Add an index whose column order matches the `ORDER BY` so the engine READS in order and the sort disappears.
8. The query was answered ENTIRELY from the index — every column it needed was in the index, so the table was never touched (no second hop).

## Physical Join Algorithms
1. The join TYPE (Day 6) is the logical question of which rows survive (INNER/LEFT/…); the join ALGORITHM is the physical question of HOW the executor finds matching pairs. All algorithms return the identical result set — the choice is pure performance.
2. Nested-loop is O(M·N): for each outer row, rescan the whole inner. It's the universal fallback — works for ANY predicate (`<`, `BETWEEN`, functions, non-equi) and needs no preprocessing — but dies on big × big.
3. Index nested-loop is O(M·log N): pre-index the inner on the join key, so each outer row does ONE index probe instead of a full scan. Wins when the outer is TINY and the inner has an index on the join key.
4. Build a hash table `key → [rows]` from the SMALLER relation (build phase), then stream the larger relation, probing the hash and emitting matches (probe phase). O(M+N). Limits: EQUALITY-only, and it wants the build side to fit in memory (else it spills to disk).
5. Sort both sides on the key, then merge with two pointers: O(M log M + N log N), dominated by the sorts. Wins when the inputs are ALREADY sorted (clustered index / prior sort) or the output must be sorted anyway (`ORDER BY` / following merge) — the sort isn't wasted. Also handles band (non-equi) joins.
6. Tiny outer + indexed inner → INDEX NESTED-LOOP; big × big equality, no order needed → HASH; inputs already sorted / output must be sorted → SORT-MERGE; everything else / non-equi predicate → NESTED-LOOP (the fallback).
7. SQLite: essentially ONLY nested-loop (leans on indexes; builds transient indexes as a stand-in). Postgres: all three (nested-loop, hash, merge). MySQL 8.0.18+: nested-loop + a real hash join, but NO merge join.
8. When SQLite must join two unindexed columns it builds an on-the-fly transient index on one side mid-query (`USING AUTOMATIC ... INDEX`) — its poor-man's stand-in for a hash join.

## The Cost-Based Optimizer
1. SELECTIVITY (fraction of rows each predicate keeps) → CARDINALITY (rows in each intermediate result) → COST; it prices every candidate plan on estimated cardinalities and picks the cheapest.
2. `selectivity = 1 / NDV(col)` (each distinct value owns 1/NDV of the rows under the uniform assumption).
3. `selectivity = 1 / max(NDV(a.x), NDV(b.x))`, so `|A ⋈ B| ≈ |A| · |B| / max(NDV(a.x), NDV(b.x))` — the Selinger estimator.
4. The cost of a join is driven by its INPUT sizes, and a bad order materializes a huge intermediate result that a good order never builds. Inner joins are associative/commutative, so the optimizer is free to reorder to keep intermediates small.
5. GOOD: filter the tiny dimension FIRST and join the fact through the small side, so every intermediate stays small. BAD: join two big tables (or a weak-predicate pair) first, building a giant intermediate you then re-probe (the demo's bad order materializes ~100× more rows).
6. Selinger restricts the search to LEFT-DEEP trees and uses DP over subsets: `best[S] = min over t of best[S−{t}] ⋈ t`. That's O(2ⁿ·n) instead of O(n!) brute force — the reason optimizers can plan ~10-way joins.
7. Even the DP explodes, so Postgres switches to a genetic/randomized join-ordering algorithm (GEQO).
8. HISTOGRAMS/MCVs for skew (not just NDV), multi-column correlation / extended stats (the toy assumes independence and multiplies selectivities), bushy trees + physical properties ("interesting orders") + per-operator CPU/I/O cost, and GEQO. Stale stats also produce wrong cardinalities → wrong plans.

## Index Design Pitfalls
1. Every INSERT/UPDATE/DELETE must update EVERY index on the touched columns, so ten indexes ≈ up to ~10× the write work, plus storage and buffer-cache bloat. A write-heavy table wants FEW, well-chosen indexes; drop the ones nothing uses.
2. SARGable = Search-ARGument-able, i.e. the predicate can drive an index seek. An index stores the RAW values sorted; wrapping the column in a function (`lower(email)`, `strftime(created_at)`) means the stored order no longer matches what you compare, so a seek is impossible → full SCAN.
3. (a) Transform the CONSTANT instead of the column, or store the data already normalized (e.g. keep email lowercased on write); (b) build an EXPRESSION INDEX on the exact expression, `CREATE INDEX ... ON t(lower(email))`.
4. `LIKE 'prefix%'` can seek — the known prefix defines a contiguous range in the sorted index. `LIKE '%suffix'` (leading wildcard) cannot — the start is unknown, so there's no range to jump to → SCAN.
5. Fetch a list (1 query), then loop and fetch each item's children one-by-one (N queries) = 1 + N round trips. Fix: issue ONE query — a JOIN or `WHERE id IN (...)`. An index does NOT save you; the fix is FEWER queries, not faster ones.
6. Equality / most-selective columns FIRST, the range or `ORDER BY` column LAST (Day 11's rule applied). The wrong order silently degrades to a partial scan.
7. Comparing a TEXT column to a number (`WHERE phone = 5551234`) forces an implicit type conversion, which is effectively a function on the column — non-sargable, so the index is skipped and you get a SCAN.
