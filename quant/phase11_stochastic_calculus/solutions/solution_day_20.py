"""
Solutions -- Phase 11: Stochastic Calculus (Day 20)
===================================================

Reference implementations for exercises/exercise_day_20.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math
import random


def solution_ito_log_drift(mu, sigma):
    """Drift of ln S for GBM: mu - sigma^2/2 (the Ito correction)."""
    return mu - 0.5 * sigma * sigma


def solution_gbm_exact_terminal(s0, mu, sigma, t, w_t):
    """Exact GBM: S_t = S_0 exp((mu - sigma^2/2) t + sigma W_t)."""
    return s0 * math.exp(solution_ito_log_drift(mu, sigma) * t + sigma * w_t)


def solution_euler_maruyama_gbm(s0, mu, sigma, t, n, seed):
    """Euler-Maruyama terminal value for GBM with n steps (seeded noise)."""
    rng = random.Random(seed)
    dt = t / n
    sqdt = math.sqrt(dt)
    s = s0
    for _ in range(n):
        s += mu * s * dt + sigma * s * sqdt * rng.gauss(0.0, 1.0)
    return s


def solution_ou_exact_step(x, kappa, mu, sigma, dt, z):
    """Exact OU transition over dt given a standard normal draw z."""
    e = math.exp(-kappa * dt)
    sd = sigma * math.sqrt((1.0 - e * e) / (2.0 * kappa))
    return mu + (x - mu) * e + sd * z


def solution_ou_stationary_var(sigma, kappa):
    """Stationary variance of OU: sigma^2 / (2 kappa)."""
    return sigma * sigma / (2.0 * kappa)


def _tests():
    # Ito correction.
    assert abs(solution_ito_log_drift(0.10, 0.40) - 0.02) < 1e-12
    assert solution_ito_log_drift(0.05, 0.0) == 0.05

    # Exact GBM: w_t = 0 leaves the deterministic drift part.
    s = solution_gbm_exact_terminal(100.0, 0.10, 0.40, 1.0, 0.0)
    assert abs(s - 100.0 * math.exp(0.02)) < 1e-9
    # sigma = 0: pure exponential growth regardless of w_t handling.
    assert abs(solution_gbm_exact_terminal(100.0, 0.05, 1e-12, 2.0, 0.3)
               - 100.0 * math.exp(0.1)) < 1e-6

    # Euler-Maruyama: deterministic given the seed; converges to exact in
    # distribution — check the MEAN over seeds against S0 e^{mu t}.
    vals = [solution_euler_maruyama_gbm(100.0, 0.05, 0.2, 1.0, 64, seed)
            for seed in range(400)]
    mean = sum(vals) / len(vals)
    assert abs(mean - 100.0 * math.exp(0.05)) < 1.5
    assert solution_euler_maruyama_gbm(100.0, 0.05, 0.2, 1.0, 64, 1) == \
        solution_euler_maruyama_gbm(100.0, 0.05, 0.2, 1.0, 64, 1)

    # OU: z=0 decays toward mu at rate e^{-kappa dt}.
    x1 = solution_ou_exact_step(10.0, 2.0, 5.0, 0.5, 1.0, 0.0)
    assert abs(x1 - (5.0 + 5.0 * math.exp(-2.0))) < 1e-12
    # Long-run: iterating with z=0 converges to mu.
    x = 10.0
    for _ in range(100):
        x = solution_ou_exact_step(x, 2.0, 5.0, 0.5, 1.0, 0.0)
    assert abs(x - 5.0) < 1e-9
    # Stationary variance: simulate and compare.
    assert abs(solution_ou_stationary_var(0.5, 2.0) - 0.0625) < 1e-12
    rng = random.Random(3)
    x, acc, n = 5.0, [], 40_000
    for i in range(n):
        x = solution_ou_exact_step(x, 2.0, 5.0, 0.5, 0.05, rng.gauss(0, 1))
        if i > 500:
            acc.append(x)
    m = sum(acc) / len(acc)
    var = sum((v - m) ** 2 for v in acc) / len(acc)
    assert abs(var - 0.0625) < 0.008, "simulated stationary var ~ sigma^2/2k"

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
