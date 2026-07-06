"""
Solutions -- Phase 13: Stat-Arb & Time Series (Day 25)
======================================================

Reference implementations for exercises/exercise_day_25.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math
import random


def solution_acf(xs, max_lag):
    """Sample autocorrelations [rho_1 .. rho_max_lag] (biased estimator)."""
    n = len(xs)
    m = sum(xs) / n
    c0 = sum((x - m) ** 2 for x in xs) / n
    out = []
    for k in range(1, max_lag + 1):
        ck = sum((xs[i] - m) * (xs[i - k] - m) for i in range(k, n)) / n
        out.append(ck / c0)
    return out


def solution_fit_ar1(xs):
    """OLS of x_t on x_{t-1}. Returns (c, phi, sigma2_resid)."""
    n = len(xs) - 1
    x0, x1 = xs[:-1], xs[1:]
    mx, my = sum(x0) / n, sum(x1) / n
    sxx = sum((a - mx) ** 2 for a in x0)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x0, x1))
    phi = sxy / sxx
    c = my - phi * mx
    resid = [b - (c + phi * a) for a, b in zip(x0, x1)]
    sigma2 = sum(r * r for r in resid) / (n - 2)
    return c, phi, sigma2


def solution_ar1_forecast(x_t, c, phi):
    """One-step-ahead conditional mean: c + phi * x_t."""
    return c + phi * x_t


def solution_garch_variance_path(eps, omega, alpha, beta):
    """Forward-filtered sigma_t^2 path, seeded at the unconditional variance."""
    var = omega / (1.0 - alpha - beta)
    path = []
    for i in range(len(eps)):
        if i > 0:
            var = omega + alpha * eps[i - 1] * eps[i - 1] + beta * var
        path.append(var)
    return path


def solution_garch_uncond_var(omega, alpha, beta):
    """Unconditional GARCH(1,1) variance: omega / (1 - alpha - beta)."""
    return omega / (1.0 - alpha - beta)


def _simulate_ar1(c, phi, sigma, n, rng, burn=200):
    x = c / (1 - phi)
    out = []
    for i in range(n + burn):
        x = c + phi * x + rng.gauss(0.0, sigma)
        if i >= burn:
            out.append(x)
    return out


def _tests():
    rng = random.Random(25)

    # ACF of AR(1): rho_k ~ phi^k; of white noise: ~0.
    ar = _simulate_ar1(0.0, 0.7, 1.0, 20_000, rng)
    rho = solution_acf(ar, 3)
    assert abs(rho[0] - 0.7) < 0.03 and abs(rho[1] - 0.49) < 0.03
    wn = [rng.gauss(0.0, 1.0) for _ in range(10_000)]
    assert all(abs(r) < 0.05 for r in solution_acf(wn, 3))

    # AR(1) fit recovers (c, phi, sigma2).
    xs = _simulate_ar1(0.5, 0.8, 1.0, 20_000, rng)
    c, phi, s2 = solution_fit_ar1(xs)
    assert abs(c - 0.5) < 0.06 and abs(phi - 0.8) < 0.02
    assert abs(s2 - 1.0) < 0.05

    # Forecast: plain arithmetic, and mean-reversion toward c/(1-phi).
    assert solution_ar1_forecast(2.0, 0.5, 0.8) == 2.1
    long_run = 0.5 / (1 - 0.8)
    assert abs(solution_ar1_forecast(long_run, 0.5, 0.8) - long_run) < 1e-12

    # GARCH variance path: hand-checkable filter.
    path = solution_garch_variance_path([1.0, 2.0, 0.5], 0.1, 0.1, 0.8)
    assert abs(path[0] - 1.0) < 1e-12                       # 0.1/(1-0.9)
    assert abs(path[1] - (0.1 + 0.1 * 1.0 + 0.8 * 1.0)) < 1e-12    # = 1.0
    assert abs(path[2] - (0.1 + 0.1 * 4.0 + 0.8 * 1.0)) < 1e-12    # = 1.3
    # Big shock => variance rises: clustering in one line.
    assert path[2] > path[1]

    # Unconditional variance.
    assert abs(solution_garch_uncond_var(0.1, 0.1, 0.8) - 1.0) < 1e-12
    assert abs(solution_garch_uncond_var(0.2, 0.05, 0.9) - 4.0) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
