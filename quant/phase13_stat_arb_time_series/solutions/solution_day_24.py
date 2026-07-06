"""
Solutions -- Phase 13: Stat-Arb & Time Series (Day 24)
======================================================

Reference implementations for exercises/exercise_day_24.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math
import random


def _ols(xs, ys):
    """OLS of y on x with intercept: (intercept, slope, residuals)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    resid = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    return intercept, slope, resid


def solution_estimate_ou(path, dt):
    """AR(1)-regression OU estimator: (kappa, mu, sigma)."""
    a, b, resid = _ols(path[:-1], path[1:])
    if not (0.0 < b < 1.0):
        raise ValueError("series does not look mean-reverting (b outside (0,1))")
    kappa = -math.log(b) / dt
    mu = a / (1.0 - b)
    var_eps = sum(r * r for r in resid) / (len(resid) - 2)
    sigma = math.sqrt(var_eps * 2.0 * kappa / (1.0 - b * b))
    return kappa, mu, sigma


def solution_half_life(kappa):
    """Half-life of an OU deviation: ln(2)/kappa."""
    return math.log(2.0) / kappa


def solution_hedge_ratio(path_a, path_b):
    """Engle-Granger step 1: OLS slope of B on A."""
    _, slope, _ = _ols(path_a, path_b)
    return slope


def solution_adf_tstat(series):
    """Dickey-Fuller t-stat of rho in dz = alpha + rho z_{t-1} + err.

    Compare against DF critical values (~ -3.34 at 5% for Engle-Granger
    residuals), never +-1.96.
    """
    z_lag = series[:-1]
    dz = [series[i + 1] - series[i] for i in range(len(series) - 1)]
    alpha, rho, resid = _ols(z_lag, dz)
    n = len(dz)
    s2 = sum(r * r for r in resid) / (n - 2)
    mx = sum(z_lag) / n
    sxx = sum((x - mx) ** 2 for x in z_lag)
    return rho / math.sqrt(s2 / sxx)


def solution_zscore(x, mean, sd):
    """Standardized deviation: (x - mean) / sd."""
    return (x - mean) / sd


def _simulate_ou(x0, kappa, mu, sigma, dt, n, rng):
    e = math.exp(-kappa * dt)
    sd = sigma * math.sqrt((1.0 - e * e) / (2.0 * kappa))
    path = [x0]
    for _ in range(n):
        path.append(mu + (path[-1] - mu) * e + sd * rng.gauss(0.0, 1.0))
    return path


def _tests():
    rng = random.Random(24)

    # OU parameter recovery on a simulated series.
    path = _simulate_ou(10.0, 0.2, 10.0, 1.0, 1.0, 20_000, rng)
    kappa, mu, sigma = solution_estimate_ou(path, 1.0)
    assert abs(kappa - 0.2) < 0.03
    assert abs(mu - 10.0) < 0.15
    assert abs(sigma - 1.0) < 0.05

    # Half-life.
    assert abs(solution_half_life(0.2) - math.log(2) / 0.2) < 1e-12
    assert abs(solution_half_life(math.log(2))) - 1.0 < 1e-12

    # Hedge ratio: exact linear relationship recovered exactly.
    xs = [float(i) for i in range(100)]
    ys = [3.0 + 1.5 * x for x in xs]
    assert abs(solution_hedge_ratio(xs, ys) - 1.5) < 1e-9

    # ADF: strongly mean-reverting series rejects; random walk does not.
    stat_series = _simulate_ou(0.0, 0.3, 0.0, 1.0, 1.0, 2_000, rng)
    t_stat = solution_adf_tstat(stat_series)
    assert t_stat < -3.34, f"stationary OU must reject the unit root ({t_stat})"
    w, rw = 0.0, []
    for _ in range(2_000):
        w += rng.gauss(0.0, 1.0)
        rw.append(w)
    t_rw = solution_adf_tstat(rw)
    assert t_rw > -3.34, f"random walk must fail to reject ({t_rw})"

    # z-score.
    assert solution_zscore(12.0, 10.0, 1.0) == 2.0
    assert solution_zscore(8.0, 10.0, 2.0) == -1.0

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
