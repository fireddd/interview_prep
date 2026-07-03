"""
Exercise -- Phase 2: Combinatorics & Counting (Day 3)
=====================================================

Study content/day_03_counting.py first, then implement the reference functions.

QUIZ (5 MCQs)
--------------
Q1: You pick a 3-person committee from 10 people. Order does not matter. Count?
    a) P(10,3) = 720   b) C(10,3) = 120   c) 10^3 = 1000   d) 3! = 6

Q2: How many distinct arrangements of the letters in "LEVEL"?
    a) 120   b) 60   c) 30   d) 20
    (5 letters, L×2 and E×2: 5!/(2!2!).)

Q3: Ways to distribute 7 identical option lots among 3 traders (some may get 0)?
    a) C(7,3)=35   b) C(9,2)=36   c) 3^7   d) 7!/3!

Q4: In a room of 23 people, P(at least two share a birthday) is closest to:
    a) 6%   b) 23%   c) 50%   d) 89%

Q5: C(n,k) = C(n,n-k) because:
    a) it's a coincidence for small n
    b) choosing k to include is the same as choosing n-k to exclude
    c) factorials are symmetric
    d) it only holds when k = n/2

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=c, Q5=b


EXERCISES
---------
1. solution_distinct_arrangements(word): number of distinct orderings of the
   multiset of letters in `word` = len! / product(count_of_each_letter!).

2. solution_stars_and_bars(n, k): nonneg integer solutions of x_1+...+x_k = n.

3. solution_at_least_one_prob(p_single, trials): P(at least one success) across
   `trials` independent trials each with success prob p_single = 1-(1-p)^trials.
"""

from math import comb, factorial
from collections import Counter

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 15 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_distinct_arrangements(word):
    """TODO: len! / product of factorials of each letter's count."""
    pass


def exercise_stars_and_bars(n, k):
    """TODO: C(n+k-1, k-1)."""
    pass


def exercise_at_least_one_prob(p_single, trials):
    """TODO: 1 - (1 - p_single)**trials."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_distinct_arrangements(word):
    total = factorial(len(word))
    for count in Counter(word).values():
        total //= factorial(count)
    return total


def solution_stars_and_bars(n, k):
    return comb(n + k - 1, k - 1)


def solution_at_least_one_prob(p_single, trials):
    return 1 - (1 - p_single) ** trials


def _tests():
    assert solution_distinct_arrangements("LEVEL") == 30
    assert solution_distinct_arrangements("MISSISSIPPI") == 34650
    assert solution_distinct_arrangements("ABC") == 6

    assert solution_stars_and_bars(7, 3) == comb(9, 2) == 36
    assert solution_stars_and_bars(10, 4) == 286

    # 1 - (5/6)^4 chance of at least one six in four rolls
    p = solution_at_least_one_prob(1 / 6, 4)
    assert abs(p - (1 - (5 / 6) ** 4)) < 1e-12
    assert abs(p - 0.5177) < 1e-3
    print("All tests passed.")


if __name__ == "__main__":
    _tests()
