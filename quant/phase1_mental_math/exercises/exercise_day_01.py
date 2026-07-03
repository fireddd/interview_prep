"""
Exercise -- Phase 1: Mental Math (Days 1-2)
===========================================

Drill the arithmetic toolkit and the percentage/tick number sense. Study
content/day_01_arithmetic_toolkit.py and content/day_02_estimation_and_percentages.py
first, then implement the three reference functions below the fold.

QUIZ (5 MCQs)
--------------
Q1: The fastest way to compute 47 x 53 is:
    a) Long multiplication
    b) 50^2 - 3^2 = 2500 - 9 = 2491   (difference of squares)
    c) 47 x 50 + 47 x 3
    d) 53 x 40 + 53 x 7

Q2: 85^2 equals:
    a) 7025   b) 7125   c) 7225   d) 7025
    (Hint: (10a+5)^2 = 100*a*(a+1) + 25 with a=8.)

Q3: 16% of 25 is most easily found by:
    a) 25 x 0.16 longhand
    b) noticing 16% of 25 = 25% of 16 = 4
    c) 10% of 25 + 6% of 25
    d) dividing 25 by 16

Q4: One ES future tick is 0.25 index points with a $50 multiplier. One tick is worth:
    a) $6.25   b) $12.50   c) $25.00   d) $50.00

Q5: 17% of 300 via building blocks (10% + 5% + 2%) is:
    a) 45   b) 48   c) 51   d) 54

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=c


EXERCISES
---------
1. solution_fast_square(n): return n*n, but computed via the near-50 / near-100 /
   ends-in-5 decompositions (fall back to (a+b) split otherwise). Must equal n*n.

2. solution_percent_of(pct, y): return pct percent of y (i.e. pct/100 * y).

3. solution_grade_test(answers, key): grade a timed mental-math test. answers and
   key are equal-length lists; return a dict {correct, total, pct, passed} where
   passed is True iff pct >= 80.0 (Optiver-style bar). Unanswered entries are None
   in answers and count as wrong.
"""

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at the reference solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


def exercise_fast_square(n):
    """TODO: square n using the toolkit tricks; must return exactly n*n."""
    pass


def exercise_percent_of(pct, y):
    """TODO: return pct% of y."""
    pass


def exercise_grade_test(answers, key):
    """TODO: return {correct, total, pct, passed}; passed iff pct >= 80.0."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_fast_square(n):
    """
    Square via decomposition. All branches return the exact square; the point is
    that each mirrors a mental trick you'd actually use.
    """
    if n % 10 == 5:                      # ends in 5: 100*a*(a+1) + 25
        a = n // 10
        return 100 * a * (a + 1) + 25
    if 40 <= n <= 60:                    # near 50: 2500 + 100d + d^2
        d = n - 50
        return 2500 + 100 * d + d * d
    if 80 <= n <= 120:                   # near 100: 10000 + 200d + d^2
        d = n - 100
        return 10000 + 200 * d + d * d
    # general: (a+b)^2 with b the distance to the nearest 10
    base = round(n, -1)
    d = n - base
    return base * base + 2 * base * d + d * d


def solution_percent_of(pct, y):
    """pct% of y. (x% of y = y% of x — flip to whichever side is easier by hand.)
    Multiply before dividing so clean cases stay exact in float arithmetic."""
    return pct * y / 100


def solution_grade_test(answers, key):
    """Grade a timed test; Optiver-style pass bar is 80%."""
    if len(answers) != len(key):
        raise ValueError("answers and key must be the same length")
    total = len(key)
    correct = sum(1 for a, k in zip(answers, key) if a is not None and a == k)
    pct = 100.0 * correct / total if total else 0.0
    return {"correct": correct, "total": total, "pct": pct, "passed": pct >= 80.0}


def _tests():
    # fast_square must match exact squares across the tricky ranges
    for n in [45, 55, 47, 53, 62, 38, 85, 115, 97, 103, 23, 76, 8, 19]:
        assert solution_fast_square(n) == n * n, (n, solution_fast_square(n))

    assert solution_percent_of(17, 300) == 51
    assert solution_percent_of(16, 25) == 4
    assert abs(solution_percent_of(12, 340) - 40.8) < 1e-9

    key = [1, 2, 3, 4, 5]
    perfect = solution_grade_test([1, 2, 3, 4, 5], key)
    assert perfect == {"correct": 5, "total": 5, "pct": 100.0, "passed": True}
    partial = solution_grade_test([1, 2, 9, None, 5], key)
    assert partial["correct"] == 3 and partial["passed"] is False
    assert abs(partial["pct"] - 60.0) < 1e-9
    print("All tests passed.")


if __name__ == "__main__":
    _tests()
