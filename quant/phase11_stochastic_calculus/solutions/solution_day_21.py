"""
Solutions -- Phase 11: Stochastic Calculus (Day 21)
===================================================

Reference implementations for exercises/exercise_day_21.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math
import random


def solution_norm_cdf(x):
    """Standard normal CDF via math.erf."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _d1_d2(S, K, r, sigma, T):
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    return d1, d1 - sigma * math.sqrt(T)


def solution_bs_call(S, K, r, sigma, T):
    """Black-Scholes European call."""
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    return S * solution_norm_cdf(d1) - K * math.exp(-r * T) * solution_norm_cdf(d2)


def solution_bs_put(S, K, r, sigma, T):
    """Black-Scholes European put."""
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    return K * math.exp(-r * T) * solution_norm_cdf(-d2) - S * solution_norm_cdf(-d1)


def solution_mc_call_price(S, K, r, sigma, T, n_paths, seed):
    """Risk-neutral MC call price: exact GBM terminal draws with drift r."""
    rng = random.Random(seed)
    disc = math.exp(-r * T)
    drift = (r - 0.5 * sigma * sigma) * T
    vol = sigma * math.sqrt(T)
    total = 0.0
    for _ in range(n_paths):
        s_t = S * math.exp(drift + vol * rng.gauss(0.0, 1.0))
        total += max(s_t - K, 0.0)
    return disc * total / n_paths


def solution_parity_gap(call, put, S, K, r, T):
    """(C - P) - (S - K e^{-rT}); zero under no-arbitrage."""
    return (call - put) - (S - K * math.exp(-r * T))


def _tests():
    # Normal CDF anchor points.
    assert abs(solution_norm_cdf(0.0) - 0.5) < 1e-12
    assert abs(solution_norm_cdf(1.0) - 0.8413447) < 1e-6

    # Textbook BS values: S=100,K=100,r=0.05,sigma=0.2,T=1.
    c = solution_bs_call(100, 100, 0.05, 0.2, 1.0)
    p = solution_bs_put(100, 100, 0.05, 0.2, 1.0)
    assert abs(c - 10.4506) < 1e-3, f"call {c}"
    assert abs(p - 5.5735) < 1e-3, f"put {p}"

    # Parity holds for the closed forms.
    assert abs(solution_parity_gap(c, p, 100, 100, 0.05, 1.0)) < 1e-10
    # A rich call opens a positive gap.
    assert solution_parity_gap(c + 1, p, 100, 100, 0.05, 1.0) > 0

    # Monotonicity: more vol => dearer option; lower strike => dearer call.
    assert solution_bs_call(100, 100, 0.05, 0.4, 1.0) > c
    assert solution_bs_call(100, 90, 0.05, 0.2, 1.0) > c

    # MC price converges to the closed form (seeded, deterministic).
    mc = solution_mc_call_price(100, 100, 0.05, 0.2, 1.0, 60_000, seed=11)
    assert abs(mc - c) < 0.15, f"MC {mc} vs closed form {c}"
    assert mc == solution_mc_call_price(100, 100, 0.05, 0.2, 1.0, 60_000, seed=11)

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
