"""
Solutions -- Phase 12: Microstructure Models (Day 22)
=====================================================

Reference implementations for exercises/exercise_day_22.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""


def solution_gm_posterior(p, alpha, side):
    """P(V=V_H | trade side): Bayes with informed share alpha; side +1/-1."""
    if side == +1:
        num = p * (alpha + (1 - alpha) / 2.0)
        den = num + (1 - p) * (1 - alpha) / 2.0
    else:
        num = p * (1 - alpha) / 2.0
        den = num + (1 - p) * (alpha + (1 - alpha) / 2.0)
    return num / den


def solution_gm_quotes(p, alpha, v_l, v_h):
    """(bid, ask) = conditional expectations E[V|sell], E[V|buy]."""
    ask = v_l + (v_h - v_l) * solution_gm_posterior(p, alpha, +1)
    bid = v_l + (v_h - v_l) * solution_gm_posterior(p, alpha, -1)
    return bid, ask


def solution_gm_spread_half_prior(alpha, v_l, v_h):
    """GM spread at prior 1/2: alpha * (V_H - V_L)."""
    return alpha * (v_h - v_l)


def solution_kyle_lambda(sigma_v, sigma_u):
    """Kyle price impact: lambda = sqrt(Sigma0) / (2 sigma_u)."""
    return 0.5 * sigma_v / sigma_u


def solution_kyle_beta(sigma_v, sigma_u):
    """Informed intensity: beta = sigma_u / sqrt(Sigma0)."""
    return sigma_u / sigma_v


def _tests():
    # Posterior sanity: a buy raises P(V_H), a sell lowers it.
    assert solution_gm_posterior(0.5, 0.3, +1) > 0.5
    assert solution_gm_posterior(0.5, 0.3, -1) < 0.5
    # alpha=0: trades carry no information.
    assert abs(solution_gm_posterior(0.5, 0.0, +1) - 0.5) < 1e-12
    # Symmetry at p=1/2: P(H|buy) + P(H|sell) = 1.
    assert abs(solution_gm_posterior(0.5, 0.3, +1)
               + solution_gm_posterior(0.5, 0.3, -1) - 1.0) < 1e-12
    # Exact value: p=1/2, alpha=0.3 => P(H|buy) = (1+alpha)/2 = 0.65.
    assert abs(solution_gm_posterior(0.5, 0.3, +1) - 0.65) < 1e-12

    # Quotes and spread: v in {90,110}, alpha=0.2, p=1/2 => bid 98, ask 102.
    bid, ask = solution_gm_quotes(0.5, 0.2, 90.0, 110.0)
    assert abs(bid - 98.0) < 1e-9 and abs(ask - 102.0) < 1e-9
    assert abs((ask - bid) - solution_gm_spread_half_prior(0.2, 90.0, 110.0)) < 1e-9
    # Limits: alpha=0 => zero spread; alpha=1 => quotes at the extremes.
    b0, a0 = solution_gm_quotes(0.5, 0.0, 90.0, 110.0)
    assert abs(a0 - b0) < 1e-12
    b1, a1 = solution_gm_quotes(0.5, 1.0, 90.0, 110.0)
    assert abs(b1 - 90.0) < 1e-12 and abs(a1 - 110.0) < 1e-12

    # Kyle equilibrium numbers: sigma_v=4, sigma_u=2 => lambda=1, beta=0.5.
    assert abs(solution_kyle_lambda(4.0, 2.0) - 1.0) < 1e-12
    assert abs(solution_kyle_beta(4.0, 2.0) - 0.5) < 1e-12
    # Comparative statics: lambda doubles with info, halves with noise.
    assert abs(solution_kyle_lambda(8.0, 2.0) - 2.0) < 1e-12
    assert abs(solution_kyle_lambda(4.0, 4.0) - 0.5) < 1e-12
    # lambda * beta = 1/2 always (the equilibrium identity).
    assert abs(solution_kyle_lambda(4.0, 2.0) * solution_kyle_beta(4.0, 2.0)
               - 0.5) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
