# Interview Questions — phase2_querying (DBMS: SQL Querying)

_Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file._

- "What does `WHERE salary = NULL` return, and why is it almost always a bug?" — Amazon (Day 05)
- "Explain three-valued logic. Why can `col > x OR col <= x` still drop rows?" — Stripe (Day 05)
- "Your `NOT IN (subquery)` returns zero rows in production but worked in tests. What happened and how do you fix it?" — Meta (Day 05)
- "Where do NULLs sort in an ORDER BY, and how do you force them last portably?" — Uber (Day 05)
- "Why can you use a SELECT alias in ORDER BY but not (portably) in WHERE? Walk me through the logical evaluation order." — Airbnb (Day 05)
- "Given customers and orders, list every customer and their order count including customers with zero orders. Why COUNT(order_id) not COUNT(*)?" — Amazon (Day 06)
- "Explain INNER vs LEFT vs FULL OUTER JOIN by what happens to unmatched rows." — Uber (Day 06)
- "Your engine doesn't support RIGHT or FULL JOIN. How do you emulate them?" — DE Shaw (Day 06)
- "Difference between a semi-join and an inner join when the right side has multiple matches? Which one can inflate a downstream SUM?" — Meta (Day 06)
- "Find all products that were never ordered. Give me two ways and say which you'd ship." — Airbnb (Day 06)
- "Give me revenue per category but only categories over $10k. Which filter goes in WHERE vs HAVING and why?" — Databricks (Day 07)
- "Difference between COUNT(*), COUNT(col), and COUNT(DISTINCT col) when the column has NULLs?" — Stripe (Day 07)
- "AVG over a column with NULLs — does it divide by the row count? How do you make NULLs count as zero?" — Amazon (Day 07)
- "Why does `SELECT dept, name, SUM(sales) ... GROUP BY dept` behave differently on SQLite/MySQL than on Postgres?" — Google (Day 07)
- "Find employees earning more than the average of their OWN department. Is this correlated or uncorrelated, and why does that matter for performance?" — Meta (Day 08)
- "When would you reach for a CTE over a nested subquery? Does a CTE guarantee it's computed only once?" — DE Shaw (Day 08)
- "Print the full org chart under a given manager, with depth. Write the recursive CTE." — Airbnb (Day 08)
- "How do you protect a recursive CTE from infinite-looping on a cyclic graph?" — Stripe (Day 08)
- "Generate the numbers 1..100 without a numbers table." — Google (Day 08)
- "Give me the top 3 earners per department. Why can't you filter ROW_NUMBER() in the WHERE clause?" — Amazon (Day 09)
- "Explain ROW_NUMBER vs RANK vs DENSE_RANK on tied values. Which one for 'top 3 distinct salary bands'?" — Meta (Day 09)
- "Compute a 7-day running total of revenue per region. What's the difference between the ROWS and RANGE frame, and which is the correct running total?" — Stripe (Day 09)
- "For each user, find the time gap between consecutive logins without a self-join." — Uber (Day 09)
- "How does PARTITION BY differ from GROUP BY? Show a query that needs both a per-row window value and the raw rows." — DE Shaw (Day 09)
- "Find each customer's second purchase by date. Handle ties deterministically." — Airbnb (Day 09)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point. `↳ Src:` links the Medium article each item traces to._

- "This report query was fast in staging and crawls in prod — diagnose it live, in order." — Stripe
  - ↳ Twist: EXPLAIN (ANALYZE) first and compare ESTIMATED vs ACTUAL rows to catch a bad plan; then the access path (scan vs seek), then whether the predicates are SARGable, then stale statistics — reach for a brand-new index last, not first.
- "You wrote it as a correlated subquery that re-runs per row. Rewrite it as a join or window and tell me why the rewrite wins." — Uber (Day 08)
  - ↳ Twist: the correlated form is roughly O(rows × subquery); a single GROUP BY / derived table or a window function computes the aggregate once and lets the planner hash-join instead of looping — same result, one pass.
- "Write a query with joins and a GROUP BY." — DE Shaw (Day 06, 07)
  - ↳ Src: [DE Shaw Interview Experience — joins + GROUP BY](https://medium.com/@rishabhmendiratta9785/d-e-shaw-interview-experience-ad13be29c5)
  - ↳ Lesson: DE Shaw's technical rounds routinely fold a single SQL question (INNER JOIN + GROUP BY + aggregates, sometimes ROUND) into an otherwise DSA/OOP loop — plain, standard SQL, but you're expected to write it cleanly on the spot alongside the algorithms. Reported across multiple campus loops (also the QTE placement write-up).
