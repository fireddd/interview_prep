# Interview Questions — phase3_indexing

_DBMS curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that gets you ready for each question._

- "Why is a B+-tree the default index structure instead of a binary tree or a hash map? Walk me through the I/O argument." — Google (Day 10)
- "What's the difference between a clustered and a secondary index? How many clustered indexes can a table have, and why?" — Amazon (Day 10)
- "In a secondary index, what happens when I SELECT a column that isn't in the index? Explain the bookmark lookup." — Uber (Day 10)
- "When would you use a WITHOUT ROWID table in SQLite (or a non-default clustered key in InnoDB)? What changes physically?" — DE Shaw (Day 10)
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
