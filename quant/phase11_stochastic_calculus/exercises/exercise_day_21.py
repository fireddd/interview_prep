"""
Exercise -- Phase 11: Stochastic Calculus (Day 21)
==================================================

Study content/day_21_black_scholes_derivation.py first, then implement the
stubs. Reference implementations live in solutions/solution_day_21.py — the
shared test harness imports the solution_* names there, so their signatures
are contractual. Before coding: derive the BS PDE on paper, out loud, twice.

QUIZ (5 MCQs)
--------------
Q1: In the BS derivation, choosing Delta = dV/dS makes the portfolio
    Pi = V - Delta*S riskless because:
    a) it removes the dt term        b) it removes the dW term
    c) it maximizes expected return  d) gamma becomes zero
    (and mu dies with the dW term.)

Q2: The drift mu does not appear in the Black-Scholes price because:
    a) mu = r in equilibrium         b) the option doesn't depend on drift
    c) the hedge removes directional exposure, so no drift can be priced
    d) mu is too hard to estimate

Q3: Under the risk-neutral measure Q, which is a martingale?
    a) S_t   b) e^{-rt} S_t   c) ln S_t   d) S_t - K
    (discounted traded assets.)

Q4: A discrete delta hedger who doubles the rebalancing frequency cuts the
    P&L VARIANCE roughly by:
    a) 2x   b) 4x   c) sqrt(2)x   d) nothing changes
    (sd ~ 1/sqrt(N) => variance ~ 1/N.)

Q5: With r=0, the BS PDE says Theta equals:
    a) -(1/2) sigma^2 S^2 Gamma      b) +(1/2) sigma^2 S^2 Gamma
    c) -sigma S Gamma                 d) -Gamma
    (theta is the rent paid for gamma.)

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=a, Q5=a


EXERCISES
---------
1. exercise_norm_cdf(x): standard normal CDF from math.erf.

2. exercise_bs_call(S, K, r, sigma, T) and
3. exercise_bs_put(S, K, r, sigma, T): the closed forms via d1, d2.

4. exercise_mc_call_price(S, K, r, sigma, T, n_paths, seed): risk-neutral
   Monte-Carlo price: draw S_T from EXACT GBM with drift r (not mu!),
   discount the mean payoff.

5. exercise_parity_gap(call, put, S, K, r, T):
   (call - put) - (S - K e^{-rT}); ~0 for any arbitrage-free pricer.
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 35 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_norm_cdf(x):
    """TODO: 0.5 * (1 + erf(x / sqrt(2)))."""
    pass


def exercise_bs_call(S, K, r, sigma, T):
    """TODO: S*N(d1) - K e^{-rT} N(d2)."""
    pass


def exercise_bs_put(S, K, r, sigma, T):
    """TODO: K e^{-rT} N(-d2) - S N(-d1)."""
    pass


def exercise_mc_call_price(S, K, r, sigma, T, n_paths, seed):
    """TODO: rng=random.Random(seed); S_T = S*exp((r-sigma^2/2)T +
    sigma*sqrt(T)*z); return e^{-rT} * mean(max(S_T - K, 0))."""
    pass


def exercise_parity_gap(call, put, S, K, r, T):
    """TODO: (call - put) - (S - K*exp(-r*T))."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_21.py (python3 that file runs its tests).")
