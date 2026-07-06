"""
Solutions -- Phase 11: Stochastic Calculus (Day 19)
===================================================

Reference implementations for exercises/exercise_day_19.py. The shared test
harness (quant/tests/) imports these solution_* names — signatures are
contractual.
"""

import math
import random


def solution_brownian_path(T, n, seed):
    """BM path at n equal steps on [0,T]: exact Gaussian increments."""
    rng = random.Random(seed)
    sd = math.sqrt(T / n)
    path = [0.0]
    for _ in range(n):
        path.append(path[-1] + rng.gauss(0.0, sd))
    return path


def solution_quadratic_variation(path):
    """Sum of squared increments of a sampled path."""
    return sum((path[i + 1] - path[i]) ** 2 for i in range(len(path) - 1))


def solution_brownian_covariance(s, t):
    """Cov(W_s, W_t) = min(s, t)."""
    return min(s, t)


def solution_reflection_max_prob(a, t):
    """P(max_{u<=t} W_u >= a) = 2*(1 - Phi(a/sqrt(t))), a > 0."""
    if a <= 0:
        return 1.0
    phi = 0.5 * (1.0 + math.erf(a / math.sqrt(t) / math.sqrt(2.0)))
    return 2.0 * (1.0 - phi)


def _tests():
    # Path shape & determinism.
    p = solution_brownian_path(1.0, 100, seed=7)
    assert len(p) == 101 and p[0] == 0.0
    assert p == solution_brownian_path(1.0, 100, seed=7), "seeded => reproducible"

    # QV of a fine BM path over [0,1] concentrates on 1.
    fine = solution_brownian_path(1.0, 100_000, seed=1)
    assert abs(solution_quadratic_variation(fine) - 1.0) < 0.02

    # QV of a smooth path vanishes.
    smooth = [math.sin(2 * math.pi * i / 1000) for i in range(1001)]
    assert solution_quadratic_variation(smooth) < 0.05

    # Covariance structure.
    assert solution_brownian_covariance(2, 5) == 2
    assert solution_brownian_covariance(5, 2) == 2
    assert solution_brownian_covariance(3, 3) == 3

    # Reflection principle: known value 2*(1-Phi(1)) = 0.31731...
    assert abs(solution_reflection_max_prob(1.0, 1.0) - 0.3173105) < 1e-6
    # a -> 0+: probability -> 1; large a: -> 0.
    assert solution_reflection_max_prob(1e-12, 1.0) > 0.999
    assert solution_reflection_max_prob(10.0, 1.0) < 1e-8
    # Scaling: hitting a by time t depends only on a/sqrt(t).
    assert abs(solution_reflection_max_prob(2.0, 4.0)
               - solution_reflection_max_prob(1.0, 1.0)) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
