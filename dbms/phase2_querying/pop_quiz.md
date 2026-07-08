# Pop Quiz — Databases, Phase 2: Querying

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech joins`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## SELECT / WHERE & Three-Valued Logic — `day_05_select_where_null.py`
1. SELECT vs WHERE — what does each do in relational terms?
2. Give the logical (not written) evaluation order of a SELECT statement.
3. Why can you use a SELECT alias in ORDER BY but not (portably) in WHERE?
4. SQL is three-valued — name the values, and what does NULL actually mean?
5. Why does `salary = NULL` never match, and what's the only correct NULL test?
6. What does WHERE do with a predicate that evaluates to UNKNOWN?
7. Why don't `col > x` and `col <= x` together cover every row?
8. The `NOT IN (subquery)` landmine — what goes wrong and what are the two fixes?
9. What's the difference between NULL, `0`, and `''`?

## JOINs — `day_06_joins.py`
1. What does the join TYPE actually decide (the one thing that varies)?
2. INNER, LEFT, RIGHT, FULL, CROSS — one line each on what happens to unmatched rows.
3. How do you emulate a RIGHT JOIN with only LEFT JOIN?
4. How do you emulate a FULL OUTER JOIN portably?
5. What is a CROSS JOIN, and how does an INNER JOIN relate to it?
6. What is a SELF JOIN and when do you need one?
7. Semi-join vs anti-join — define each and how you spell them in SQL.
8. `LEFT JOIN ... WHERE right IS NULL` — what pattern is this, and why prefer it (or NOT EXISTS) over NOT IN?
9. Why does a semi-join (EXISTS) not multiply rows the way an INNER JOIN can?

## Aggregation: GROUP BY & HAVING — `day_07_aggregation.py`
1. What does an aggregate function do, and what does GROUP BY do before it?
2. WHERE vs HAVING — the precise distinction, and the rule of thumb for which to use?
3. Why can't an aggregate condition go in WHERE?
4. For performance, where should a non-aggregate filter go, and why?
5. What happens to a NULL value in the grouping column?
6. `COUNT(*)` vs `COUNT(col)` vs `COUNT(DISTINCT col)` — the difference?
7. How do SUM/AVG/MIN/MAX treat NULLs, and what does that do to AVG specifically?
8. If you want NULLs to count as zero in an average, what do you do?
9. The "bare column" GROUP BY caveat — what does standard SQL require, and how do SQLite/old-MySQL differ?

## Subqueries & CTEs — `day_08_subqueries_ctes.py`
1. Name the three shapes of subquery by what they return, and how each is used.
2. Correlated vs uncorrelated subquery — the difference and the perf implication?
3. Give the canonical correlated-subquery interview question and why it's correlated.
4. What is a CTE (`WITH`), and what does it mainly buy you?
5. Is a CTE a performance feature? What is it really?
6. What are the two parts of a recursive CTE, and how does evaluation proceed?
7. What does a recursive CTE let you compute? Give two use cases.
8. How do you stop a recursive CTE from looping forever on a cyclic graph?

## Window Functions — `day_09_window_functions.py`
1. The core difference between a window function and GROUP BY?
2. Break down the anatomy of an `OVER (...)` clause — the three parts.
3. ROW_NUMBER vs RANK vs DENSE_RANK — the tie behavior of each (use 100, 90, 90, 80).
4. How do you get "top-N per group", and why can't you filter the window function in WHERE?
5. What do LAG and LEAD do, and what are they perfect for?
6. How do you write a running total, and which frame clause do you use?
7. The ROWS-vs-RANGE gotcha — what does an ordered aggregate with NO explicit frame default to, and why does that bite you?
8. Where do window functions sit in the evaluation order relative to WHERE and ORDER BY?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## SELECT / WHERE & Three-Valued Logic
1. SELECT is PROJECTION — it picks which columns (and computed expressions) come out. WHERE is SELECTION — it picks which rows survive, by a predicate.
2. `FROM → WHERE → GROUP BY → HAVING → SELECT → DISTINCT → ORDER BY → LIMIT/OFFSET`. (Written order is different; this logical order explains alias visibility.)
3. WHERE runs BEFORE SELECT, so the alias doesn't exist yet when WHERE evaluates — standard SQL rejects it. ORDER BY runs AFTER SELECT, so the alias is already defined. (SQLite is lenient and allows the alias in WHERE anyway — a portability trap.)
4. TRUE, FALSE, and UNKNOWN. NULL means "unknown / not applicable" — NOT zero and NOT empty string. Any comparison or arithmetic involving NULL yields UNKNOWN/NULL.
5. `= NULL` compares against an unknown, so the result is UNKNOWN for every row (two unknowns aren't "equal"), and WHERE keeps only TRUE rows — so it matches nothing. The only correct test is `IS NULL` / `IS NOT NULL`.
6. It DISCARDS the row — WHERE keeps a row only when its predicate is TRUE, so UNKNOWN is dropped exactly like FALSE.
7. For a NULL value, both `col > x` and `col <= x` are UNKNOWN, so a NULL row falls out of BOTH halves. A predicate and its apparent complement are not complementary under NULL, so `kept + complement < total`.
8. `id NOT IN (a, b, NULL)` expands to `id <> a AND id <> b AND id <> NULL`; that last term is UNKNOWN, so the whole AND can never be TRUE and the query returns ZERO rows — silently breaking anti-joins. Fixes: filter the NULLs out of the subquery (`WHERE col IS NOT NULL`), or use `NOT EXISTS`, which is immune.
9. NULL = "unknown/absent" and propagates UNKNOWN through comparisons; `0` is a known numeric value; `''` is a known empty string. They are three distinct things — treating NULL as 0 or '' is a classic bug.

## JOINs
1. Only what happens to rows that find NO match on the other side. The matched pairs are the same across all join types; the type decides whether unmatched rows are dropped or kept (with NULLs filling the missing side).
2. INNER: keep only matched pairs. LEFT: all left rows, right columns NULL where no match. RIGHT: all right rows, left columns NULL where no match (LEFT flipped). FULL: all rows from both sides, NULLs on whichever side is missing. CROSS: cartesian product — every left row × every right row, no predicate.
3. `RIGHT JOIN a b` == `b LEFT JOIN a` — just swap the two tables.
4. `(a LEFT JOIN b) UNION (b LEFT JOIN a WHERE a-side key IS NULL)` — the LEFT JOIN gives all left rows plus matches; the UNIONed half adds the right-only (unmatched) rows.
5. CROSS JOIN is the cartesian product: N×M rows, the join with no ON predicate. An INNER JOIN is conceptually a CROSS JOIN then filtered by the ON condition.
6. A table joined to itself (aliased twice) to relate a row to another row in the SAME table — e.g. employee → manager, or an event → its prior event.
7. Semi-join: rows of A that HAVE a match in B, returned ONCE (no B columns, no row multiplication) — spelled `WHERE EXISTS (...)`. Anti-join: rows of A that have NO match in B — spelled `WHERE NOT EXISTS (...)`.
8. It's an ANTI-JOIN: keep all left rows, then keep only the ones where the right side came back NULL (i.e. had no match). Prefer it (or NOT EXISTS) over NOT IN because NOT IN silently returns nothing when the subquery contains a NULL; the LEFT-JOIN/NOT-EXISTS forms are NULL-safe.
9. EXISTS is a boolean test on the outer row — it stops at the first matching inner row and returns the outer row once. An INNER JOIN emits one output row per matching pair, so an outer row with K matches appears K times.

## Aggregation: GROUP BY & HAVING
1. An aggregate (COUNT, SUM, AVG, MIN, MAX) collapses many rows into ONE value. GROUP BY first splits the table into groups by the grouping key(s), then the aggregate is computed per group (one output row per group).
2. WHERE filters ROWS before grouping and cannot see aggregates; HAVING filters GROUPS after aggregation and can reference aggregates. Rule of thumb: if the condition mentions an aggregate, it MUST go in HAVING; everything else goes in WHERE.
3. Because WHERE runs before grouping — at that point no groups (and no aggregates) exist yet. Using an aggregate in WHERE is a misuse-of-aggregate error.
4. In WHERE — it shrinks the input BEFORE the expensive grouping/aggregation step, so fewer rows are grouped. Only genuinely aggregate conditions need HAVING.
5. NULL forms its OWN single group (all NULL-keyed rows land together as one group).
6. `COUNT(*)` counts all ROWS in the group including NULLs. `COUNT(col)` counts only NON-NULL values of col (NULLs skipped). `COUNT(DISTINCT col)` counts distinct non-null values.
7. They all IGNORE NULLs. For AVG this matters: it divides the SUM by the count of NON-NULL values, not by the row count — so `AVG([99, NULL]) = 99`, not 49.5.
8. `COALESCE(col, 0)` (or IFNULL) before aggregating, so the NULLs become real zeros that participate in the count and sum — e.g. `AVG(COALESCE(amount, 0))`.
9. Standard SQL requires every non-aggregated column in SELECT to appear in GROUP BY. SQLite and old MySQL let you select a bare column not in GROUP BY and return an ARBITRARY row's value for it (silently wrong); Postgres rejects it. Don't rely on the leniency.

## Subqueries & CTEs
1. SCALAR: returns one row/one column, usable like a value (e.g. `WHERE salary > (SELECT AVG(salary) ...)`). IN/ANY: returns a column, used as a membership set (e.g. `WHERE dept_id IN (SELECT ...)`). EXISTS: returns rows-or-not as a boolean — the semi/anti-join tool.
2. Uncorrelated: the inner query references nothing from the outer row, so it can be evaluated ONCE and reused. Correlated: the inner query references a column of the OUTER row, so conceptually it re-runs per outer row (the optimizer often rewrites it to a join). "Above your OWN dept average" is correlated.
3. "Find employees earning above their OWN department's average." It's correlated because the inner AVG is computed per outer row's department (`WHERE m.dept = e.dept` references the outer `e`).
4. A CTE (Common Table Expression, the `WITH` clause) names a subquery so you can reference it — possibly several times — and read the query top-to-bottom instead of inside-out. It mainly buys READABILITY.
5. Not inherently — it's a named, query-scoped view (a readability/reuse construct), not an optimization. Whether it's materialized or inlined is up to the engine.
6. The ANCHOR (base case) that produces the initial rows, then `UNION [ALL]` a RECURSIVE term that joins back to the CTE. Evaluation: run the anchor, then repeatedly run the recursive term against the rows produced in the last iteration, UNION-ing results, until an iteration adds no new rows.
7. Walking hierarchies/graphs and generating series. Use cases: printing an org chart / category tree / bill-of-materials, and generating number or date series without a numbers table.
8. Use a depth/termination guard predicate (e.g. `WHERE lvl < N` or `WHERE n < 5`), or use `UNION` (which dedups) instead of `UNION ALL` so already-seen rows don't re-enter the recursion.

## Window Functions
1. A window function computes a per-row value over a "window" of related rows WITHOUT collapsing rows — every input row survives, each annotated with its computed value. GROUP BY collapses each group to a single row.
2. `func(...) OVER ( PARTITION BY <cols> — split rows into independent groups; ORDER BY <cols> — order within each partition; <frame> — which rows around the current one count )`. Without PARTITION BY the whole result is one partition; the OVER's ORDER BY is independent of the query's final ORDER BY.
3. On 100, 90, 90, 80 DESC — ROW_NUMBER: 1, 2, 3, 4 (always distinct 1..N). RANK: 1, 2, 2, 4 (ties share, then SKIPS). DENSE_RANK: 1, 2, 2, 3 (ties share, NO gap). Use ROW_NUMBER for "exactly one / the Nth row", DENSE_RANK for "top 3 distinct levels".
4. Compute `ROW_NUMBER() OVER (PARTITION BY group ORDER BY metric DESC)` in a subquery/CTE, then filter `WHERE rn <= N` in the outer query. You can't filter it in WHERE directly because window functions are computed AFTER WHERE runs, so you wrap the query.
5. `LAG(col, k, default)` reads the value k rows BEFORE the current row in partition order; `LEAD(col, k, default)` reads k rows AFTER. Perfect for deltas ("change vs previous day") and gaps ("time since last event") with zero self-joins.
6. `SUM(x) OVER (ORDER BY d ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)` — the FRAME clause defines the moving band. Use `ROWS` for a true per-row running total.
7. An ordered aggregate with no explicit frame defaults to `RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`. With RANGE, PEER rows (equal ORDER BY value) are all summed into each peer's total instead of accumulating row-by-row — so ties get lumped together. Say `ROWS` to get strict per-row accumulation.
8. Window functions run AFTER WHERE / GROUP BY / HAVING and BEFORE the final ORDER BY. That's why filtering on a window function's output requires wrapping it in a subquery or CTE.
