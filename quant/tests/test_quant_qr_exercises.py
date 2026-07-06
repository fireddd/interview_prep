"""Pytest harness for the quant-researcher layer (phases 11-13) — imports each
phase's reference solutions and checks the load-bearing values. Companion to
test_quant_exercises.py (phases 1-9)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phase11_stochastic_calculus.solutions.solution_day_19 import (
    solution_brownian_path, solution_quadratic_variation,
    solution_brownian_covariance, solution_reflection_max_prob,
)
from phase11_stochastic_calculus.solutions.solution_day_20 import (
    solution_ito_log_drift, solution_gbm_exact_terminal,
    solution_euler_maruyama_gbm, solution_ou_exact_step,
    solution_ou_stationary_var,
)
from phase11_stochastic_calculus.solutions.solution_day_21 import (
    solution_norm_cdf, solution_bs_call, solution_bs_put,
    solution_mc_call_price, solution_parity_gap,
)
from phase12_microstructure_models.solutions.solution_day_22 import (
    solution_gm_posterior, solution_gm_quotes, solution_gm_spread_half_prior,
    solution_kyle_lambda, solution_kyle_beta,
)
from phase12_microstructure_models.solutions.solution_day_23 import (
    solution_reservation_price, solution_as_total_spread, solution_as_quotes,
    solution_fill_probability, solution_optimal_half_spread,
)
from phase13_stat_arb_time_series.solutions.solution_day_24 import (
    solution_estimate_ou, solution_half_life, solution_hedge_ratio,
    solution_adf_tstat, solution_zscore,
)
from phase13_stat_arb_time_series.solutions.solution_day_25 import (
    solution_acf, solution_fit_ar1, solution_ar1_forecast,
    solution_garch_variance_path, solution_garch_uncond_var,
)
from phase13_stat_arb_time_series.solutions.solution_day_26 import (
    solution_solve_linear, solution_ols_beta, solution_power_iteration,
    solution_pca, solution_variance_explained,
)


# ---- Phase 11 / Day 19: Brownian motion ---------------------------------------

def test_brownian_path_shape_and_determinism():
    p = solution_brownian_path(1.0, 100, seed=7)
    assert len(p) == 101 and p[0] == 0.0
    assert p == solution_brownian_path(1.0, 100, seed=7)

def test_quadratic_variation_of_bm_is_t():
    p = solution_brownian_path(1.0, 100_000, seed=1)
    assert abs(solution_quadratic_variation(p) - 1.0) < 0.02

def test_quadratic_variation_smooth_vanishes():
    smooth = [math.sin(2 * math.pi * i / 1000) for i in range(1001)]
    assert solution_quadratic_variation(smooth) < 0.05

def test_brownian_covariance_is_min():
    assert solution_brownian_covariance(2, 5) == 2
    assert solution_brownian_covariance(5, 2) == 2

def test_reflection_principle_value():
    # 2*(1 - Phi(1)) = 0.317310...
    assert abs(solution_reflection_max_prob(1.0, 1.0) - 0.3173105) < 1e-6
    # depends only on a/sqrt(t)
    assert abs(solution_reflection_max_prob(2.0, 4.0)
               - solution_reflection_max_prob(1.0, 1.0)) < 1e-12


# ---- Phase 11 / Day 20: Ito calculus & SDEs -----------------------------------

def test_ito_log_drift():
    assert abs(solution_ito_log_drift(0.10, 0.40) - 0.02) < 1e-12

def test_gbm_exact_terminal():
    s = solution_gbm_exact_terminal(100.0, 0.10, 0.40, 1.0, 0.0)
    assert abs(s - 100.0 * math.exp(0.02)) < 1e-9

def test_euler_maruyama_mean_matches_gbm():
    vals = [solution_euler_maruyama_gbm(100.0, 0.05, 0.2, 1.0, 64, seed)
            for seed in range(300)]
    assert abs(sum(vals) / len(vals) - 100.0 * math.exp(0.05)) < 2.0

def test_ou_exact_step_decay_and_stationary_var():
    x1 = solution_ou_exact_step(10.0, 2.0, 5.0, 0.5, 1.0, 0.0)
    assert abs(x1 - (5.0 + 5.0 * math.exp(-2.0))) < 1e-12
    assert abs(solution_ou_stationary_var(0.5, 2.0) - 0.0625) < 1e-12


# ---- Phase 11 / Day 21: Black-Scholes -----------------------------------------

def test_norm_cdf_anchors():
    assert abs(solution_norm_cdf(0.0) - 0.5) < 1e-12
    assert abs(solution_norm_cdf(1.0) - 0.8413447) < 1e-6

def test_bs_closed_forms():
    c = solution_bs_call(100, 100, 0.05, 0.2, 1.0)
    p = solution_bs_put(100, 100, 0.05, 0.2, 1.0)
    assert abs(c - 10.4506) < 1e-3
    assert abs(p - 5.5735) < 1e-3

def test_parity_gap_zero_for_bs():
    c = solution_bs_call(100, 95, 0.04, 0.3, 0.75)
    p = solution_bs_put(100, 95, 0.04, 0.3, 0.75)
    assert abs(solution_parity_gap(c, p, 100, 95, 0.04, 0.75)) < 1e-10

def test_mc_price_converges_to_closed_form():
    c = solution_bs_call(100, 100, 0.05, 0.2, 1.0)
    mc = solution_mc_call_price(100, 100, 0.05, 0.2, 1.0, 60_000, seed=11)
    assert abs(mc - c) < 0.15


# ---- Phase 12 / Day 22: Glosten-Milgrom & Kyle --------------------------------

def test_gm_posterior_half_prior():
    # p=1/2, alpha=0.3 => P(H|buy) = (1+alpha)/2
    assert abs(solution_gm_posterior(0.5, 0.3, +1) - 0.65) < 1e-12
    assert abs(solution_gm_posterior(0.5, 0.3, -1) - 0.35) < 1e-12

def test_gm_quotes_and_spread():
    bid, ask = solution_gm_quotes(0.5, 0.2, 90.0, 110.0)
    assert abs(bid - 98.0) < 1e-9 and abs(ask - 102.0) < 1e-9
    assert abs(solution_gm_spread_half_prior(0.2, 90.0, 110.0) - 4.0) < 1e-12

def test_gm_limits():
    b0, a0 = solution_gm_quotes(0.5, 0.0, 90.0, 110.0)
    assert abs(a0 - b0) < 1e-12                       # no informed => no spread
    b1, a1 = solution_gm_quotes(0.5, 1.0, 90.0, 110.0)
    assert abs(b1 - 90.0) < 1e-12 and abs(a1 - 110.0) < 1e-12

def test_kyle_equilibrium():
    assert abs(solution_kyle_lambda(4.0, 2.0) - 1.0) < 1e-12
    assert abs(solution_kyle_beta(4.0, 2.0) - 0.5) < 1e-12
    # equilibrium identity lambda*beta = 1/2
    assert abs(solution_kyle_lambda(3.0, 7.0) * solution_kyle_beta(3.0, 7.0)
               - 0.5) < 1e-12


# ---- Phase 12 / Day 23: Avellaneda-Stoikov ------------------------------------

def test_reservation_price_skew():
    assert abs(solution_reservation_price(100.0, 5, 0.1, 2.0, 1.0) - 98.0) < 1e-12
    assert abs(solution_reservation_price(100.0, -5, 0.1, 2.0, 1.0) - 102.0) < 1e-12

def test_as_total_spread_formula():
    spread = solution_as_total_spread(0.1, 2.0, 1.0, 1.5)
    assert abs(spread - (0.4 + 20.0 * math.log(1.0 + 0.1 / 1.5))) < 1e-12

def test_as_quotes_bracket_reservation_price():
    bid, ask = solution_as_quotes(100.0, 5, 0.1, 2.0, 1.0, 1.5)
    assert abs((bid + ask) / 2.0 - 98.0) < 1e-12

def test_fill_probability():
    assert abs(solution_fill_probability(140.0, 1.5, 0.0, 0.005) - 0.7) < 1e-12
    assert solution_fill_probability(1000.0, 1.5, 0.0, 1.0) == 1.0

def test_optimal_half_spread_limits():
    assert abs(solution_optimal_half_spread(1e-9, 1.5) - 1.0 / 1.5) < 1e-6
    d = solution_optimal_half_spread(0.1, 1.5)
    assert abs(1.5 * (math.exp(0.1 * d) - 1.0) - 0.1) < 1e-12   # FOC holds


# ---- Phase 13 / Day 24: mean reversion & pairs --------------------------------

def _simulate_ou(x0, kappa, mu, sigma, dt, n, rng):
    e = math.exp(-kappa * dt)
    sd = sigma * math.sqrt((1.0 - e * e) / (2.0 * kappa))
    path = [x0]
    for _ in range(n):
        path.append(mu + (path[-1] - mu) * e + sd * rng.gauss(0.0, 1.0))
    return path

def test_ou_estimation_recovers_parameters():
    rng = random.Random(24)
    path = _simulate_ou(10.0, 0.2, 10.0, 1.0, 1.0, 20_000, rng)
    kappa, mu, sigma = solution_estimate_ou(path, 1.0)
    assert abs(kappa - 0.2) < 0.03
    assert abs(mu - 10.0) < 0.15
    assert abs(sigma - 1.0) < 0.05

def test_half_life():
    assert abs(solution_half_life(0.2) - math.log(2) / 0.2) < 1e-12

def test_hedge_ratio_exact():
    xs = [float(i) for i in range(100)]
    ys = [3.0 + 1.5 * x for x in xs]
    assert abs(solution_hedge_ratio(xs, ys) - 1.5) < 1e-9

def test_adf_separates_stationary_from_walk():
    rng = random.Random(42)
    stationary = _simulate_ou(0.0, 0.3, 0.0, 1.0, 1.0, 2_000, rng)
    assert solution_adf_tstat(stationary) < -3.34
    w, walk = 0.0, []
    for _ in range(2_000):
        w += rng.gauss(0.0, 1.0)
        walk.append(w)
    assert solution_adf_tstat(walk) > -3.34

def test_zscore():
    assert solution_zscore(12.0, 10.0, 1.0) == 2.0


# ---- Phase 13 / Day 25: time series & GARCH -----------------------------------

def test_acf_of_ar1():
    rng = random.Random(25)
    x = 0.0
    xs = []
    for i in range(20_200):
        x = 0.7 * x + rng.gauss(0.0, 1.0)
        if i >= 200:
            xs.append(x)
    rho = solution_acf(xs, 2)
    assert abs(rho[0] - 0.7) < 0.03 and abs(rho[1] - 0.49) < 0.03

def test_fit_ar1_and_forecast():
    rng = random.Random(26)
    x = 2.5
    xs = []
    for i in range(20_200):
        x = 0.5 + 0.8 * x + rng.gauss(0.0, 1.0)
        if i >= 200:
            xs.append(x)
    c, phi, s2 = solution_fit_ar1(xs)
    assert abs(c - 0.5) < 0.06 and abs(phi - 0.8) < 0.02 and abs(s2 - 1.0) < 0.05
    assert solution_ar1_forecast(2.0, 0.5, 0.8) == 2.1

def test_garch_variance_path_hand_values():
    path = solution_garch_variance_path([1.0, 2.0, 0.5], 0.1, 0.1, 0.8)
    assert abs(path[0] - 1.0) < 1e-12
    assert abs(path[1] - 1.0) < 1e-12
    assert abs(path[2] - 1.3) < 1e-12

def test_garch_uncond_var():
    assert abs(solution_garch_uncond_var(0.1, 0.1, 0.8) - 1.0) < 1e-12


# ---- Phase 13 / Day 26: linear algebra ----------------------------------------

def test_solve_linear_textbook_and_pivoting():
    x = solution_solve_linear([[2.0, 1.0, -1.0], [-3.0, -1.0, 2.0],
                               [-2.0, 1.0, 2.0]], [8.0, -11.0, -3.0])
    assert all(abs(a - e) < 1e-9 for a, e in zip(x, [2.0, 3.0, -1.0]))
    x2 = solution_solve_linear([[1e-14, 1.0], [1.0, 1.0]], [1.0, 2.0])
    assert abs(x2[0] - 1.0) < 1e-6 and abs(x2[1] - 1.0) < 1e-6

def test_ols_beta_exact_recovery():
    X = [[1.0, 1.0], [1.0, 2.0], [1.0, 3.0], [1.0, 4.0]]
    y = [3.0 + 2.0 * row[1] for row in X]
    beta = solution_ols_beta(X, y)
    assert abs(beta[0] - 3.0) < 1e-9 and abs(beta[1] - 2.0) < 1e-9

def test_power_iteration_2x2():
    lam, v = solution_power_iteration([[2.0, 1.0], [1.0, 2.0]])
    assert abs(lam - 3.0) < 1e-9
    s = 1.0 / math.sqrt(2.0)
    assert abs(abs(v[0]) - s) < 1e-6 and abs(abs(v[1]) - s) < 1e-6

def test_pca_with_deflation():
    pairs = solution_pca([[2.0, 1.0], [1.0, 2.0]], 2)
    assert abs(pairs[0][0] - 3.0) < 1e-9 and abs(pairs[1][0] - 1.0) < 1e-9
    dot = sum(a * b for a, b in zip(pairs[0][1], pairs[1][1]))
    assert abs(dot) < 1e-6

def test_variance_explained():
    ve = solution_variance_explained([3.0, 1.0])
    assert abs(ve[0] - 0.75) < 1e-12 and abs(sum(ve) - 1.0) < 1e-12
