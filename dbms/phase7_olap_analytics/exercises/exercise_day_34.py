"""
Exercise — Day 34: Cloud Warehouses — the two pricing models

Asked (in various forms) at: Snowflake, Google, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Price the SAME query two ways and pick the cheaper behavior:
  1. snowflake_credits(size, seconds) -> credits (size x time).
  2. bigquery_cost(bytes_scanned, price_per_tb) -> dollars (bytes scanned).
  3. cheaper_bigquery(full_bytes, pruned_bytes, price_per_tb) -> which query
     (a "select_all" vs "projected_pruned") costs less, and by how many x.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What single architectural change defines the cloud warehouse?
Q2. Snowflake vs BigQuery — what does each BILL for?
Q3. On Snowflake, what's the biggest money leak and its fix?
Q4. On BigQuery, why is `SELECT *` expensive by design?
Q5. What is a micro-partition and how does pruning use it?

--- ANSWERS ---
A1. Separation of STORAGE and COMPUTE — data in cheap object storage, compute a
    stateless elastic tier; both scale and bill independently.
A2. Snowflake bills COMPUTE-TIME (credits = warehouse size x seconds running);
    BigQuery bills BYTES SCANNED (on-demand) or reserved slots.
A3. A large warehouse left running idle. Fix: right-size it and enable AUTO-SUSPEND
    so you stop paying when there's no query.
A4. You pay per byte read; `SELECT *` scans every column, so projecting only the
    needed columns (and pruning partitions) directly cuts the bill.
A5. An immutable ~50-500MB chunk with per-column min/max stats; a query prunes
    micro-partitions whose [min,max] can't satisfy the WHERE — automatically.

=============================================================================
YOUR TASK
=============================================================================
1. snowflake_credits(size, seconds): size * seconds / 3600.
2. bigquery_cost(bytes_scanned, price_per_tb): bytes/1e12 * price_per_tb.
3. cheaper_bigquery(full_bytes, pruned_bytes, price_per_tb):
   return (winner, ratio) where winner is "projected_pruned" if it costs less,
   and ratio = round(full_bytes / pruned_bytes) (>=1).
"""

from __future__ import annotations


def snowflake_credits(size: int, seconds: float) -> float:
    # TODO(you)
    raise NotImplementedError


def bigquery_cost(bytes_scanned: int, price_per_tb: float) -> float:
    # TODO(you)
    raise NotImplementedError


def cheaper_bigquery(full_bytes: int, pruned_bytes: int,
                     price_per_tb: float) -> tuple:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_snowflake_credits(size, seconds):
    return size * seconds / 3600.0


def _ref_bigquery_cost(bytes_scanned, price_per_tb):
    return bytes_scanned / 1e12 * price_per_tb


def _ref_cheaper_bigquery(full_bytes, pruned_bytes, price_per_tb):
    full = _ref_bigquery_cost(full_bytes, price_per_tb)
    pruned = _ref_bigquery_cost(pruned_bytes, price_per_tb)
    winner = "projected_pruned" if pruned < full else "select_all"
    return winner, round(full_bytes / pruned_bytes)


# =============================================================================
# TESTS
# =============================================================================

def _run(sf_fn, bq_fn, cheap_fn) -> None:
    # size-4 warehouse for 30 min = 4 * 1800/3600 = 2 credits.
    assert abs(sf_fn(4, 1800) - 2.0) < 1e-9
    # An idle size-8 for an hour costs 8; a size-2 for 10 min costs 1/3.
    assert sf_fn(8, 3600) == 8.0
    assert abs(sf_fn(2, 600) - (1.0 / 3.0)) < 1e-9

    # 2 TB scanned at $5/TB = $10.
    assert abs(bq_fn(2 * 10**12, 5.0) - 10.0) < 1e-9

    winner, ratio = cheap_fn(2_000_000, 8_000, 5.0)
    assert winner == "projected_pruned" and ratio == 250


def tests() -> None:
    _run(_ref_snowflake_credits, _ref_bigquery_cost, _ref_cheaper_bigquery)
    try:
        _run(snowflake_credits, bigquery_cost, cheaper_bigquery)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
