"""Pytest harness for the quant track — imports each phase's reference solutions
and checks the load-bearing values. Mirrors os/tests and networks/tests."""
import os
import sys
from fractions import Fraction
from math import comb, exp

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase1_mental_math.exercises.exercise_day_01 import (
    solution_fast_square, solution_percent_of, solution_grade_test,
)
from phase2_combinatorics.exercises.exercise_day_03 import (
    solution_distinct_arrangements, solution_stars_and_bars,
    solution_at_least_one_prob,
)
from phase3_probability_foundations.exercises.exercise_day_04 import (
    solution_conditional, solution_bayes, solution_two_child_both_boys,
)
from phase4_expected_value.exercises.exercise_day_06 import (
    solution_expected_value, solution_variance, solution_reroll_die_ev,
)
from phase5_distributions.exercises.exercise_day_08 import (
    solution_binomial_pmf, solution_poisson_pmf, solution_geometric_expected_trials,
)
from phase6_random_processes.exercises.exercise_day_10 import (
    solution_gamblers_ruin, solution_expected_steps_symmetric,
    solution_stationary_distribution,
)
from phase7_brainteasers_games.exercises.exercise_day_12 import (
    solution_kelly_fraction, solution_ants_triangle_no_collision,
    solution_coupon_collector_ev,
)
from phase8_market_making.exercises.exercise_day_14 import (
    solution_fair_value, solution_spread_capture, solution_adverse_selection_ev,
)
from phase9_options_derivatives.exercises.exercise_day_16 import (
    solution_call_payoff, solution_put_payoff, solution_put_call_parity_gap,
    solution_binomial_one_period_call,
)


# ---- Phase 1: mental math ----------------------------------------------------

def test_fast_square_matches_exact():
    for n in [45, 55, 47, 53, 85, 97, 103, 23, 8, 19]:
        assert solution_fast_square(n) == n * n

def test_percent_of():
    assert solution_percent_of(16, 25) == 4
    assert solution_percent_of(17, 300) == 51

def test_grade_test():
    r = solution_grade_test([1, 2, 3, None, 5], [1, 2, 9, 4, 5])
    assert r["correct"] == 3 and r["passed"] is False


# ---- Phase 2: combinatorics --------------------------------------------------

def test_distinct_arrangements():
    assert solution_distinct_arrangements("LEVEL") == 30
    assert solution_distinct_arrangements("MISSISSIPPI") == 34650

def test_stars_and_bars():
    assert solution_stars_and_bars(7, 3) == comb(9, 2) == 36

def test_at_least_one():
    assert abs(solution_at_least_one_prob(1 / 6, 4) - (1 - (5 / 6) ** 4)) < 1e-12


# ---- Phase 3: probability ----------------------------------------------------

def test_conditional():
    assert solution_conditional(Fraction(1, 8), Fraction(1, 2)) == Fraction(1, 4)

def test_bayes_base_rate():
    assert abs(solution_bayes(0.001, 0.99, 0.01) - 0.09016393) < 1e-6

def test_two_child():
    assert Fraction(solution_two_child_both_boys()) == Fraction(1, 3)


# ---- Phase 4: expected value -------------------------------------------------

def test_expected_value_and_variance():
    outcomes = [(1, 0.5), (3, 0.5)]
    assert abs(solution_expected_value(outcomes) - 2.0) < 1e-12
    assert abs(solution_variance(outcomes) - 1.0) < 1e-12

def test_reroll_die_ev():
    assert abs(solution_reroll_die_ev() - 4.25) < 1e-9


# ---- Phase 5: distributions --------------------------------------------------

def test_binomial_pmf():
    assert abs(solution_binomial_pmf(2, 1, 0.5) - 0.5) < 1e-12
    total = sum(solution_binomial_pmf(10, k, 0.3) for k in range(11))
    assert abs(total - 1.0) < 1e-9

def test_poisson_pmf():
    assert abs(solution_poisson_pmf(0, 1) - exp(-1)) < 1e-12

def test_geometric_expected_trials():
    assert abs(solution_geometric_expected_trials(1 / 6) - 6.0) < 1e-9


# ---- Phase 6: random processes -----------------------------------------------

def test_gamblers_ruin():
    assert abs(solution_gamblers_ruin(0.5, 3, 10) - 0.3) < 1e-9
    assert abs(solution_gamblers_ruin(0.5, 1, 4) - 0.25) < 1e-9

def test_expected_steps():
    assert solution_expected_steps_symmetric(3, 10) == 21

def test_stationary_distribution():
    pi = solution_stationary_distribution([[0.9, 0.1], [0.5, 0.5]])
    assert abs(pi[0] - 5 / 6) < 1e-6 and abs(pi[1] - 1 / 6) < 1e-6
    assert abs(sum(pi) - 1.0) < 1e-9


# ---- Phase 7: brainteasers & Kelly -------------------------------------------

def test_kelly_fraction():
    assert abs(solution_kelly_fraction(0.6, 1) - 0.2) < 1e-9

def test_ants_triangle():
    assert abs(solution_ants_triangle_no_collision() - 0.25) < 1e-9

def test_coupon_collector():
    assert abs(solution_coupon_collector_ev(1) - 1.0) < 1e-9
    assert abs(solution_coupon_collector_ev(2) - 3.0) < 1e-9


# ---- Phase 8: market making --------------------------------------------------

def test_fair_value():
    assert abs(solution_fair_value([(2, 0.5), (12, 0.5)]) - 7.0) < 1e-12

def test_spread_capture():
    assert abs(solution_spread_capture(6.9, 7.1) - 0.1) < 1e-9

def test_adverse_selection_ev():
    # (1-0.2)*0.1 - 0.2*0.5 = 0.08 - 0.10 = -0.02  (informed flow is a net loss)
    assert abs(solution_adverse_selection_ev(0.1, 0.2, 0.5) - (-0.02)) < 1e-9


# ---- Phase 9: options --------------------------------------------------------

def test_option_payoffs():
    assert solution_call_payoff(110, 100) == 10
    assert solution_call_payoff(90, 100) == 0
    assert solution_put_payoff(90, 100) == 10
    assert solution_put_payoff(110, 100) == 0

def test_put_call_parity_gap_zero():
    # Consistent set: with r=0,T=1, C-P should equal S-K. Pick C,P satisfying it.
    S, K, r, T = 100.0, 100.0, 0.0, 1.0
    call, put = 10.0, 10.0        # C - P = 0 = S - K
    assert abs(solution_put_call_parity_gap(call, put, S, K, r, T)) < 1e-9

def test_binomial_one_period_call():
    # S=100,K=100,u=1.2,d=0.8,r=0 -> q=0.5 -> price=0.5*20=10
    assert abs(solution_binomial_one_period_call(100, 100, 1.2, 0.8, 0.0) - 10.0) < 1e-9
