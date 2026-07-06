"""
Exercise -- Phase 12: Microstructure Models (Day 22)
====================================================

Study content/day_22_glosten_milgrom_kyle.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_22.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual. Derive the GM spread at p=1/2 on paper before coding it.

QUIZ (5 MCQs)
--------------
Q1: In Glosten-Milgrom, the bid-ask spread exists because:
    a) the MM must cover exchange fees
    b) the MM is risk averse
    c) a trade's direction carries information about the true value
    d) inventory is costly to hold
    (zero-profit + adverse selection; no costs or risk aversion needed.)

Q2: With prior p=1/2, informed share alpha, values V_L/V_H, the GM spread is:
    a) (V_H - V_L)/2   b) alpha (V_H - V_L)   c) alpha^2 (V_H - V_L)
    d) (1-alpha)(V_H - V_L)

Q3: The GM ask price equals:
    a) V_H              b) E[V] + fixed margin
    c) E[V | next trade is a buy]   d) E[V] * (1 + alpha)
    (regret-free = conditional expectation.)

Q4: Kyle's lambda = (1/2) sqrt(Sigma0)/sigma_u. If noise-trader volume
    doubles (sigma_u x2), price impact:
    a) doubles   b) halves   c) is unchanged   d) quadruples

Q5: In Kyle's model the informed trader's expected profit comes from:
    a) the market maker's pocket    b) the noise traders' pocket
    c) the exchange rebate          d) nowhere — it is zero
    (the MM breaks even; noise traders pay.)

ANSWERS: Q1=c, Q2=b, Q3=c, Q4=b, Q5=b


EXERCISES
---------
1. exercise_gm_posterior(p, alpha, side): P(V=V_H | trade side) by Bayes;
   side=+1 buy, -1 sell. P(buy|VH)=alpha+(1-alpha)/2, P(buy|VL)=(1-alpha)/2.

2. exercise_gm_quotes(p, alpha, v_l, v_h): (bid, ask) as conditional
   expectations: v_l + (v_h - v_l) * posterior.

3. exercise_gm_spread_half_prior(alpha, v_l, v_h): the closed form at p=1/2.

4. exercise_kyle_lambda(sigma_v, sigma_u) and
5. exercise_kyle_beta(sigma_v, sigma_u): the one-period Kyle equilibrium.
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium-Hard    Time limit: 30 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_gm_posterior(p, alpha, side):
    """TODO: Bayes with the buy/sell likelihoods above."""
    pass


def exercise_gm_quotes(p, alpha, v_l, v_h):
    """TODO: bid = E[V|sell], ask = E[V|buy]; return (bid, ask)."""
    pass


def exercise_gm_spread_half_prior(alpha, v_l, v_h):
    """TODO: alpha * (v_h - v_l)."""
    pass


def exercise_kyle_lambda(sigma_v, sigma_u):
    """TODO: 0.5 * sigma_v / sigma_u."""
    pass


def exercise_kyle_beta(sigma_v, sigma_u):
    """TODO: sigma_u / sigma_v."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_22.py (python3 that file runs its tests).")
