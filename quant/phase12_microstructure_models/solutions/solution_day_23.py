"""
Solutions -- Phase 12: Microstructure Models (Day 23)
=====================================================

Reference implementations for exercises/exercise_day_23.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math


def solution_reservation_price(s, q, gamma, sigma, t_left):
    """A-S reservation price: s - q * gamma * sigma^2 * (T - t)."""
    return s - q * gamma * sigma * sigma * t_left


def solution_as_total_spread(gamma, sigma, t_left, k):
    """A-S total spread: gamma sigma^2 (T-t) + (2/gamma) ln(1 + gamma/k)."""
    return gamma * sigma * sigma * t_left + (2.0 / gamma) * math.log(1.0 + gamma / k)


def solution_as_quotes(s, q, gamma, sigma, t_left, k):
    """(bid, ask): reservation price -+ half the optimal total spread."""
    r = solution_reservation_price(s, q, gamma, sigma, t_left)
    half = 0.5 * solution_as_total_spread(gamma, sigma, t_left, k)
    return r - half, r + half


def solution_fill_probability(A, k, delta, dt):
    """P(fill in dt) at distance delta from mid: min(1, A e^{-k delta} dt)."""
    return min(1.0, A * math.exp(-k * max(delta, 0.0)) * dt)


def solution_optimal_half_spread(gamma, k):
    """Utility-optimal distance from the reservation price:
    (1/gamma) ln(1 + gamma/k)."""
    return (1.0 / gamma) * math.log(1.0 + gamma / k)


def _tests():
    # Reservation price: long 5 units, gamma=0.1, sigma=2, T-t=1 => 98.
    assert abs(solution_reservation_price(100.0, 5, 0.1, 2.0, 1.0) - 98.0) < 1e-12
    assert abs(solution_reservation_price(100.0, -5, 0.1, 2.0, 1.0) - 102.0) < 1e-12
    assert solution_reservation_price(100.0, 0, 0.1, 2.0, 1.0) == 100.0
    # Skew dies at the close.
    assert abs(solution_reservation_price(100.0, 5, 0.1, 2.0, 0.0) - 100.0) < 1e-12

    # Total spread: paper parameters gamma=0.1, sigma=2, k=1.5, T-t=1.
    spread = solution_as_total_spread(0.1, 2.0, 1.0, 1.5)
    expect = 0.4 + 20.0 * math.log(1.0 + 0.1 / 1.5)
    assert abs(spread - expect) < 1e-12
    # Narrows toward the pure liquidity term as T-t -> 0.
    late = solution_as_total_spread(0.1, 2.0, 0.0, 1.5)
    assert abs(late - 20.0 * math.log(1.0 + 0.1 / 1.5)) < 1e-12
    assert late < spread

    # Quotes: bracket the reservation price symmetrically.
    bid, ask = solution_as_quotes(100.0, 5, 0.1, 2.0, 1.0, 1.5)
    assert abs((bid + ask) / 2.0 - 98.0) < 1e-12
    assert abs((ask - bid) - spread) < 1e-12
    # Long inventory shifts BOTH quotes down vs flat.
    bid0, ask0 = solution_as_quotes(100.0, 0, 0.1, 2.0, 1.0, 1.5)
    assert bid < bid0 and ask < ask0

    # Fill probability: decays with distance, capped at 1, floor at delta<=0.
    assert abs(solution_fill_probability(140.0, 1.5, 0.0, 0.005) - 0.7) < 1e-12
    assert solution_fill_probability(140.0, 1.5, 1.0, 0.005) < \
        solution_fill_probability(140.0, 1.5, 0.5, 0.005)
    assert solution_fill_probability(1000.0, 1.5, 0.0, 1.0) == 1.0
    assert solution_fill_probability(140.0, 1.5, -3.0, 0.005) == \
        solution_fill_probability(140.0, 1.5, 0.0, 0.005)

    # Optimal half-spread: gamma -> 0 recovers 1/k; matches FOC value.
    assert abs(solution_optimal_half_spread(1e-9, 1.5) - 1.0 / 1.5) < 1e-6
    d = solution_optimal_half_spread(0.1, 1.5)
    assert abs(d - 10.0 * math.log(1.0 + 0.1 / 1.5)) < 1e-12
    # FOC check: k (e^{gamma d} - 1) = gamma at the optimum.
    assert abs(1.5 * (math.exp(0.1 * d) - 1.0) - 0.1) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
