"""
Exercise — Day 38: Catalyst — pushdown routing, constant folding, join choice

Asked (in various forms) at: Databricks, Snowflake, Google.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the three decisions the optimizer makes, as pure functions:
  1. push_side(pred_cols, left_cols, right_cols) — where a conjunct of
     `Filter(Join(L, R))` can be pushed.
  2. fold(expr) — constant-fold an expression tree given as nested tuples.
  3. choose_join_strategy(left_bytes, right_bytes, threshold, partitions,
     hash_budget) — broadcast vs shuffle-hash vs sort-merge.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is a plan tree + rewrite rules a better optimizer design than
    hand-optimizing each query shape?
Q2. Pushdown and pruning never change results. What DO they change (name the
    two counters Day 38 measured)?
Q3. Why is sort-merge the DEFAULT for two big tables instead of shuffle-hash?
Q4. Your stats say 10M rows but the filtered input is really 200 rows. What
    goes wrong statically, and where does AQE get the truth from?
Q5. AQE splits a skewed partition of a join's left side. What must it do with
    the right side for correctness?

--- ANSWERS ---
A1. Rules compose: each rewrite is a small pattern-match on the tree, applied
    to fixed point; any query shape benefits from every rule. (Also testable
    in isolation — same argument as compiler passes.)
A2. Records crossing the shuffle (pushdown shrinks it) and cells read at the
    scan (pruning shrinks it) — same answer, less data in flight.
A3. Sort-merge degrades gracefully: sorts spill to disk; a shuffle-hash build
    table that outgrows memory OOMs or thrashes. Robustness beats peak speed.
A4. The planner picks sort-merge (or refuses to broadcast) based on the lie;
    AQE reads TRUE map-output sizes at the stage barrier and re-plans —
    e.g. flips to broadcast.
A5. Duplicate the right side's matching bucket to every sub-task (fine for
    joins; not for aggregations, which need all values of a key together).

=============================================================================
YOUR TASK
=============================================================================
1. push_side(pred_cols, left_cols, right_cols) -> "left" | "right" | "stay":
   push to the side containing ALL referenced columns; if neither, "stay".
   (Sets; assume no ambiguous overlap for pushable predicates.)
2. fold(expr): expr is ("lit", v) | ("col", name) | (op, l, r) with op in
   {"+", "*"}. Return ("lit", value) when a subtree has no cols; otherwise
   the same shape with folded children. fold(("+",("lit",1),("lit",2)))
   == ("lit", 3);  fold(("*",("col","x"),("+",("lit",2),("lit",3)))) ==
   ("*", ("col","x"), ("lit",5)).
3. choose_join_strategy(l, r, threshold, partitions, budget):
   min side <= threshold -> "broadcast_hash"; elif min side / partitions <=
   budget -> "shuffle_hash"; else "sort_merge".
"""

from __future__ import annotations


def push_side(pred_cols: set, left_cols: set, right_cols: set) -> str:
    # TODO(you)
    raise NotImplementedError


def fold(expr: tuple) -> tuple:
    # TODO(you)
    raise NotImplementedError


def choose_join_strategy(left_bytes: int, right_bytes: int, threshold: int,
                         partitions: int, hash_budget: int) -> str:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_push_side(pred_cols, left_cols, right_cols):
    if pred_cols <= left_cols:
        return "left"
    if pred_cols <= right_cols:
        return "right"
    return "stay"


def _ref_fold(expr):
    tag = expr[0]
    if tag in ("lit", "col"):
        return expr
    op, l, r = expr
    l, r = _ref_fold(l), _ref_fold(r)
    if l[0] == "lit" and r[0] == "lit":
        return ("lit", l[1] + r[1] if op == "+" else l[1] * r[1])
    return (op, l, r)


def _ref_choose_join_strategy(left_bytes, right_bytes, threshold, partitions,
                              hash_budget):
    small = min(left_bytes, right_bytes)
    if small <= threshold:
        return "broadcast_hash"
    if small / partitions <= hash_budget:
        return "shuffle_hash"
    return "sort_merge"


# =============================================================================
# TESTS
# =============================================================================

def _run(push_fn, fold_fn, join_fn) -> None:
    sales = {"sale_id", "user_id", "amount"}
    users = {"user_id", "region"}
    assert push_fn({"amount"}, sales, users) == "left"
    assert push_fn({"region"}, sales, users) == "right"
    assert push_fn({"amount", "region"}, sales, users) == "stay"  # crosses sides

    assert fold_fn(("+", ("lit", 1), ("lit", 2))) == ("lit", 3)
    assert fold_fn(("*", ("col", "x"), ("+", ("lit", 2), ("lit", 3)))) == \
        ("*", ("col", "x"), ("lit", 5))
    assert fold_fn(("col", "x")) == ("col", "x")
    # folds nested all-literal trees completely
    assert fold_fn(("*", ("+", ("lit", 2), ("lit", 3)), ("lit", 4))) == ("lit", 20)

    # thresholds like Day 38: broadcast under 10KB, 200KB per-partition budget
    assert join_fn(480_000, 8_000, 10_000, 4, 200_000) == "broadcast_hash"
    assert join_fn(480_000, 480_000, 10_000, 4, 200_000) == "shuffle_hash"
    assert join_fn(120_000_000, 120_000_000, 10_000, 4, 200_000) == "sort_merge"
    # boundary: exactly the threshold still broadcasts
    assert join_fn(999_999, 10_000, 10_000, 4, 200_000) == "broadcast_hash"


def tests() -> None:
    _run(_ref_push_side, _ref_fold, _ref_choose_join_strategy)
    try:
        _run(push_side, fold, choose_join_strategy)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
