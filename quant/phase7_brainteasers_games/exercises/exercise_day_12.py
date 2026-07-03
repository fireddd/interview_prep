"""
Exercise -- Phase 7: Brainteasers & Betting / Game Theory (Day 12/13)
====================================================================

Study content/day_12_brainteasers.py and content/day_13_kelly_and_betting.py
first, then implement the reference functions.

QUIZ (5 MCQs)
--------------
Q1: Three ants on a triangle each walk to one adjacent vertex. P(no collision)?
    a) 1/8   b) 1/4   c) 1/3   d) 1/2
    (All must agree on a direction: 2 good outcomes / 8.)

Q2: You have a 60% edge on an even-money (b=1) bet. Full-Kelly stake?
    a) 10%   b) 20%   c) 40%   d) 60%
    (f* = p - q/b = 0.6 - 0.4/1 = 0.20.)

Q3: In the 100-locker puzzle, which lockers remain OPEN?
    a) the even-numbered ones   b) the primes
    c) the perfect squares      d) all of them
    (Open iff an odd number of divisors <=> perfect square.)

Q4: Betting at TWICE the Kelly fraction, your long-run growth rate is:
    a) double the Kelly growth   b) the same as Kelly
    c) about zero                d) still positive but smaller
    (g(f) is concave, back to 0 at 2*f*.)

Q5: Break a stick at two random points. P(the 3 pieces form a triangle)?
    a) 1/2   b) 1/3   c) 1/4   d) 1/8
    (Triangle iff every piece < 1/2; shaded area = 1/4.)

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=c, Q5=c


EXERCISES
---------
1. solution_kelly_fraction(p, b): optimal Kelly fraction = p - (1-p)/b, where b
   is net odds (win b per 1 staked). e.g. p=0.6, b=1 -> 0.20.

2. solution_ants_triangle_no_collision(): probability that 3 ants each walking to
   one of the 2 adjacent vertices of a triangle do NOT collide = 1/4.

3. solution_coupon_collector_ev(n): expected draws to collect all n coupons
   = n * (1 + 1/2 + ... + 1/n).
"""

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_kelly_fraction(p, b):
    """TODO: return p - (1 - p) / b."""
    pass


def exercise_ants_triangle_no_collision():
    """TODO: return 2/8 = 0.25 (all ants must agree on a direction)."""
    pass


def exercise_coupon_collector_ev(n):
    """TODO: return n * sum(1/k for k in 1..n)."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_kelly_fraction(p, b):
    """Optimal Kelly fraction f* = p - (1-p)/b = (p*b - q)/b."""
    return p - (1 - p) / b


def solution_ants_triangle_no_collision():
    """All three ants must pick the same rotational direction: 2/8 = 1/4."""
    return 2 / 8


def solution_coupon_collector_ev(n):
    """Expected draws to collect all n coupons = n * H_n."""
    return n * sum(1.0 / k for k in range(1, n + 1))


def _tests():
    # Kelly: p=0.6, b=1 -> 0.20 (float tolerance).
    assert abs(solution_kelly_fraction(0.6, 1) - 0.20) < 1e-12
    # A losing/no-edge bet gives f* <= 0.
    assert abs(solution_kelly_fraction(0.5, 1) - 0.0) < 1e-12
    # Better odds -> larger fraction.
    assert solution_kelly_fraction(0.6, 2) > solution_kelly_fraction(0.6, 1)

    # Ants on a triangle.
    assert abs(solution_ants_triangle_no_collision() - 0.25) < 1e-12

    # Coupon collector.
    assert abs(solution_coupon_collector_ev(1) - 1.0) < 1e-12
    assert abs(solution_coupon_collector_ev(2) - 3.0) < 1e-12   # 2*(1 + 1/2)
    # n=6 (a fair die): 6*H_6 = 14.7
    assert abs(solution_coupon_collector_ev(6) - 14.7) < 1e-1

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
