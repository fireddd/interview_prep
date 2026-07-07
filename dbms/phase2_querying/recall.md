# Recall — Phase 2: Querying

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase2_querying`.

## Day 05 — SELECT / WHERE, Three-Valued Logic & NULL Traps
- Q: State SQL's logical evaluation order and the practical consequence for
     aliases.
  A: FROM -> WHERE -> GROUP BY -> HAVING -> SELECT -> DISTINCT -> ORDER BY ->
     LIMIT. Because WHERE runs before SELECT, a SELECT alias is invisible to
     WHERE; because ORDER BY runs after SELECT, the alias IS usable there.
- Q: Why does `WHERE salary = NULL` return zero rows, and what's the only correct
     test?
  A: SQL is three-valued (TRUE/FALSE/UNKNOWN). Any comparison with NULL yields
     UNKNOWN, and WHERE keeps a row only when the predicate is TRUE (UNKNOWN is
     discarded like FALSE). The only correct null test is `IS NULL` /
     `IS NOT NULL`.
- Q: Why don't `col > x` and `col <= x` together cover every row?
  A: A row where col IS NULL yields UNKNOWN for BOTH predicates, so it falls out
     of each half. A predicate and its apparent "complement" are not complementary
     once NULLs are present.
- Q: Explain the `NOT IN (subquery)` landmine and two fixes.
  A: If the subquery yields a NULL, `id NOT IN (a, b, NULL)` expands to
     `id<>a AND id<>b AND id<>NULL`; the last term is UNKNOWN so the whole AND is
     never TRUE — zero rows. Fixes: filter NULLs out of the subquery, or use
     `NOT EXISTS` (immune to the trap).

## Day 06 — JOINs
- Q: The join TYPE only changes one thing — what?
  A: What happens to UNMATCHED rows. INNER drops them; LEFT keeps all left rows
     (NULL right side); RIGHT keeps all right; FULL keeps both sides, filling the
     missing side with NULLs. Matched rows are identical across all types.
- Q: How do you emulate RIGHT JOIN and FULL JOIN when the engine lacks them?
  A: `RIGHT JOIN a b` == `b LEFT JOIN a` (swap the tables). `FULL JOIN` ==
     `(a LEFT JOIN b)` UNION the right-only rows (`b LEFT JOIN a WHERE a-side IS
     NULL`). SQLite only got native RIGHT/FULL in 3.39.
- Q: Define semi-join and anti-join and the SQL that expresses each.
  A: SEMI-JOIN = rows of A that HAVE a match in B, returned ONCE with no row
     multiplication -> `WHERE EXISTS (...)`. ANTI-JOIN = rows of A with NO match
     -> `WHERE NOT EXISTS (...)`.
- Q: Why prefer NOT EXISTS over NOT IN for an anti-join?
  A: NOT IN silently returns nothing if the subquery contains a NULL (three-valued
     logic), whereas NOT EXISTS is null-safe. `LEFT JOIN ... WHERE right IS NULL`
     is another correct anti-join idiom.

## Day 07 — Aggregation: GROUP BY, HAVING, COUNT/NULL
- Q: Distinguish WHERE from HAVING and give the rule of thumb for placing a
     condition.
  A: WHERE filters ROWS before grouping and cannot mention aggregates; HAVING
     filters GROUPS after aggregation and is where aggregate conditions go. Rule:
     if the condition uses an aggregate it MUST be HAVING; everything else goes in
     WHERE (smaller input = cheaper group).
- Q: How do COUNT(*), COUNT(col), and COUNT(DISTINCT col) differ on NULLs?
  A: COUNT(*) counts all rows including NULLs. COUNT(col) counts only NON-NULL
     values. COUNT(DISTINCT col) counts distinct non-null values. NULL is never
     counted as a value.
- Q: Why can AVG(col) differ from AVG(COALESCE(col, 0))?
  A: SUM/AVG/MIN/MAX all IGNORE NULLs, so AVG divides the sum by the count of
     NON-NULL values, not the row count. COALESCE-ing to 0 first makes NULLs count
     as zeros, changing both the numerator's denominator and the result.
- Q: What happens to a NULL in the GROUP BY key, and what's the bare-column
     caveat?
  A: A NULL grouping key forms its OWN single group. Standard SQL also requires
     every non-aggregated SELECT column to be in GROUP BY; SQLite/old MySQL return
     an arbitrary row's value instead of erroring, while Postgres rejects it.

## Day 08 — Subqueries, CTEs & Recursive CTEs
- Q: Name the three subquery shapes by what they return.
  A: SCALAR (one row, one column — used like a constant value), IN/ANY (a column
     — a membership set), and EXISTS (a boolean — the semi/anti-join tool).
- Q: Correlated vs uncorrelated subquery — what's the difference and the
     performance implication?
  A: Uncorrelated references nothing outside and is evaluated ONCE. Correlated
     references a column from the outer row ("above your OWN dept average") so it
     conceptually re-runs per outer row — though the optimizer often rewrites it
     into a join.
- Q: What is a CTE and what does it actually buy you?
  A: A `WITH` clause names a subquery so the query reads top-to-bottom instead of
     inside-out and the named result can be referenced multiple times. It's mostly
     READABILITY — a query-scoped view.
- Q: Give the anatomy of a recursive CTE and how it terminates.
  A: An ANCHOR (base rows) UNION [ALL] a RECURSIVE term that joins back to the
     CTE. It runs the recursive term against the last iteration's rows repeatedly
     until no new rows appear. Guard cycles with a depth predicate or UNION (dedup)
     instead of UNION ALL.

## Day 09 — Window Functions
- Q: What is the defining difference between a window function and GROUP BY?
  A: A window function computes a per-row value over a "window" of related rows
     WITHOUT collapsing rows — every input row survives, annotated. GROUP BY
     collapses each group to a single row.
- Q: Contrast ROW_NUMBER, RANK, and DENSE_RANK on tied values.
  A: ROW_NUMBER is always 1..N distinct (arbitrary tie-break). RANK lets ties
     share a rank then SKIPS (2,2,4). DENSE_RANK lets ties share with NO gap
     (2,2,3). Use ROW_NUMBER for "exactly one/the Nth", DENSE_RANK for "top 3
     distinct levels".
- Q: How do you get top-N-per-group, and why can't you filter the window function
     directly?
  A: Window functions run AFTER WHERE/GROUP BY/HAVING, so you can't reference them
     in WHERE. Wrap the query: compute `ROW_NUMBER() OVER (PARTITION BY g ORDER BY
     ...)` in a subquery/CTE, then filter `WHERE rn <= N` outside it.
- Q: What is the RANGE-vs-ROWS gotcha for running totals?
  A: An ordered aggregate with no explicit frame defaults to `RANGE`, which lumps
     PEER rows (equal ORDER BY value) into one shared total. Use `ROWS BETWEEN
     UNBOUNDED PRECEDING AND CURRENT ROW` for a true strict per-row running total.
