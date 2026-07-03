"""
Exercise -- Phase 4: Expected Value & Variance (Day 6)
======================================================

Study content/day_06_expected_value.py and day_07_variance_conditional_ev.py
first, then implement the reference functions.

QUIZ (5 MCQs)
--------------
Q1: Expected value of one roll of a fair six-sided die?
    a) 3   b) 3.5   c) 4   d) 6

Q2: E[X + Y] = E[X] + E[Y] holds when:
    a) only if X and Y are independent
    b) only if X and Y are uncorrelated
    c) always, for any X and Y
    d) only for identically distributed X and Y

Q3: You shuffle a deck of n cards. Expected number of cards that end up in their
    original position is:
    a) 0   b) 1   c) n/2   d) it depends on n
    (Indicator per card has prob 1/n; sum = n·1/n = 1, for every n.)

Q4: Variance of a random variable X equals:
    a) E[X]² − E[X²]   b) E[X²] − E[X]²   c) E[X] − E[X²]   d) (E[X])²

Q5: You roll a fair die; you may keep it or reroll once (and must keep the
    second). Playing optimally, the game is worth:
    a) 3.5   b) 4.0   c) 4.25   d) 4.5
    (Reroll iff first < 3.5, i.e. keep 4/5/6; EV = ½·5 + ½·3.5 = 4.25.)

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=c


EXERCISES
---------
1. solution_expected_value(outcomes): outcomes is a list of (value, prob) tuples;
   return the float EV = Σ value·prob.

2. solution_variance(outcomes): same input; return Var = E[X²] − E[X]² as a float.

3. solution_reroll_die_ev(): return the EV (4.25) of "roll a fair d6; after seeing
   it you may keep it or reroll once and must keep the second roll," playing
   optimally (reroll iff the first roll < 3.5).
"""

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 15 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_expected_value(outcomes):
    """TODO: return sum(value * prob for value, prob in outcomes)."""
    pass


def exercise_variance(outcomes):
    """TODO: E[X²] − E[X]². Compute E[X] and E[X²], then subtract."""
    pass


def exercise_reroll_die_ev():
    """TODO: keep the first roll if it beats 3.5, else expect a fresh 3.5.
    EV = (3/6)·(mean of 4,5,6) + (3/6)·3.5 = 4.25."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_expected_value(outcomes):
    """E[X] = Σ value · prob."""
    return sum(value * prob for value, prob in outcomes)


def solution_variance(outcomes):
    """Var(X) = E[X²] − E[X]²."""
    ex = sum(value * prob for value, prob in outcomes)
    ex2 = sum(value * value * prob for value, prob in outcomes)
    return ex2 - ex * ex


def solution_reroll_die_ev():
    """
    Optimal play: keep the first roll iff it exceeds the reroll EV (3.5), so keep
    4, 5, 6 and reroll 1, 2, 3. Condition on the first roll.
    Integer arithmetic keeps this exact, then cast to float at the end.
    """
    fresh_times_6 = 1 + 2 + 3 + 4 + 5 + 6          # = 21, so fresh EV = 21/6 = 3.5
    total = 0                                       # accumulates 6·EV (kept values)
    for first in range(1, 7):
        if first * 6 > fresh_times_6:               # first > 3.5  ⇔  6·first > 21
            total += first * 6                      # keep: contributes first, scaled by 6
        else:
            total += fresh_times_6                  # reroll: contributes 3.5, scaled by 6
    # total = Σ over 6 equally-likely first rolls of (6 · kept_value); divide by 6·6.
    return total / 36


def _tests():
    # solution_expected_value
    assert solution_expected_value([(1, 0.5), (3, 0.5)]) == 2.0
    assert abs(solution_expected_value([(f, 1 / 6) for f in range(1, 7)]) - 3.5) < 1e-12
    assert solution_expected_value([(10, 1.0)]) == 10.0

    # solution_variance — fair die variance is 35/12 ≈ 2.916667
    die = [(f, 1 / 6) for f in range(1, 7)]
    assert abs(solution_variance(die) - 35 / 12) < 1e-9
    # Var of a constant is 0
    assert abs(solution_variance([(7, 1.0)])) < 1e-12
    # Two-point {1,3} each prob 1/2: mean 2, Var = E[X²]-4 = (1+9)/2 - 4 = 1
    assert abs(solution_variance([(1, 0.5), (3, 0.5)]) - 1.0) < 1e-12

    # solution_reroll_die_ev — exactly 4.25
    assert solution_reroll_die_ev() == 4.25

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
