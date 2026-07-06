"""
Exercise — Day 39: Vectorized Execution — selection vectors, dict filters,
late materialization

Asked (in various forms) at: Databricks (Photon), Snowflake, ClickHouse-style.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the three vectorized-kernel primitives:
  1. refine_selection(values, sel, pred) — a filter that emits INDICES.
  2. dict_filter(codes, dictionary, literal) — equality on a dictionary-
     encoded column: translate the literal ONCE, compare integer codes.
  3. late_sum(values, sel) — aggregate touching ONLY selected positions.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Volcano pays "a virtual call per row per operator". What replaces that
    cost in a vectorized engine, and what amortizes it?
Q2. What is a selection vector, and what two costs does it avoid vs copying
    the surviving rows?
Q3. What is late materialization? When do you finally build a row?
Q4. Why does dictionary encoding speed up EXECUTION, not just storage?
Q5. Tungsten already killed virtual calls with codegen. Give two reasons the
    Photon paper picked vectorization anyway.

--- ANSWERS ---
A1. One next() per BATCH (~4K values); the per-value work becomes a tight
    loop over a contiguous array (SIMD / C-speed) — cost amortized over the
    batch size.
A2. The indices of surviving rows within a batch. Avoids materializing/copying
    column data for survivors and the per-row branch of building outputs —
    downstream kernels just iterate the indices.
A3. Deferring row assembly until an operator truly needs row values (e.g. the
    aggregate/output); filters run on single columns and only shrink `sel`.
A4. The literal is translated to its code once; the per-row comparison becomes
    an integer compare on a dense array (SIMD-able, cache-friendly, no string
    hashing/compares).
A5. Comparable peak performance without per-query compilation; an interpreter
    of vectorized primitives is far easier to make adaptive, observable
    (profiling per operator), and memory-controlled than generated code.

=============================================================================
YOUR TASK
=============================================================================
1. refine_selection(values, sel, pred): return [i for i in sel if
   pred(values[i])] — never copy `values`.
2. dict_filter(codes, dictionary, literal): if literal not in dictionary,
   return [] WITHOUT scanning codes (a dictionary is also a set of distinct
   values — free short-circuit!). Else compare codes to its index.
3. late_sum(values, sel): sum of values[i] for i in sel.
"""

from __future__ import annotations


def refine_selection(values: list, sel: list[int], pred) -> list[int]:
    # TODO(you)
    raise NotImplementedError


def dict_filter(codes: list[int], dictionary: list, literal) -> list[int]:
    # TODO(you)
    raise NotImplementedError


def late_sum(values: list, sel: list[int]):
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_refine_selection(values, sel, pred):
    return [i for i in sel if pred(values[i])]


def _ref_dict_filter(codes, dictionary, literal):
    if literal not in dictionary:
        return []                       # no code exists -> zero rows, zero scans
    code = dictionary.index(literal)
    return [i for i in range(len(codes)) if codes[i] == code]


def _ref_late_sum(values, sel):
    return sum(values[i] for i in sel)


# =============================================================================
# TESTS
# =============================================================================

def _run(refine_fn, dict_fn, sum_fn) -> None:
    amounts = [10, 900, 20, 950, 30, 999]
    # start from a full selection, then refine twice (two stacked filters)
    sel = list(range(len(amounts)))
    sel = refine_fn(amounts, sel, lambda v: v > 100)
    assert sel == [1, 3, 5]
    sel = refine_fn(amounts, sel, lambda v: v < 990)
    assert sel == [1, 3], "refinement composes: filters only shrink sel"

    dictionary = ["US", "EU", "APAC"]
    codes = [0, 1, 0, 2, 0, 1]
    assert dict_fn(codes, dictionary, "US") == [0, 2, 4]
    assert dict_fn(codes, dictionary, "APAC") == [3]
    assert dict_fn(codes, dictionary, "MARS") == []   # short-circuit, no scan

    assert sum_fn(amounts, [1, 3]) == 1850
    assert sum_fn(amounts, []) == 0
    # the classic pipeline: dict filter -> range refine -> late sum
    regions = ["US", "EU", "US", "APAC", "US", "EU"]
    sel = dict_fn(codes, dictionary, "US")
    sel = refine_fn(amounts, sel, lambda v: v < 500)
    assert sel == [0, 2, 4]
    assert sum_fn(amounts, sel) == 60
    assert [regions[i] for i in sel] == ["US", "US", "US"]


def tests() -> None:
    _run(_ref_refine_selection, _ref_dict_filter, _ref_late_sum)
    try:
        _run(refine_selection, dict_filter, late_sum)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
