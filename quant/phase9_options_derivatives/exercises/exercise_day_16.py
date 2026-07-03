"""
Exercise -- Phase 9: Options & Derivatives (Day 16)
===================================================

Study content/day_16_payoffs_and_parity.py first, then implement the reference
functions. The shared test harness imports the solution_* names below, so their
signatures are contractual — do not rename them.

QUIZ (5 MCQs)
--------------
Q1: A European call has strike K=100. The stock finishes at S=90 at expiry. The
    payoff of a LONG call is:
    a) 10   b) 0   c) -10   d) 90
    (max(S-K,0) = max(-10,0) = 0.)

Q2: Put-call parity states:
    a) C + P = S       b) C - P = S - K*e^(-rT)
    c) C - P = K - S   d) C * P = S * K

Q3: You are long a STRADDLE (long call + long put, same strike K). Your view is:
    a) the stock goes up
    b) the stock goes down
    c) the stock makes a big move, direction unknown
    d) the stock stays pinned at K

Q4: r=0, S=K=100, u=1.2, d=0.8. The one-period risk-neutral probability q is:
    a) 0.2   b) 0.5   c) 0.6   d) 0.8
    (q = (1+r-d)/(u-d) = (1-0.8)/(1.2-0.8) = 0.2/0.4.)

Q5: You observe C - P > S - K*e^(-rT) (the call is rich). The arbitrage is to:
    a) buy the call, sell the put, short the stock, lend the strike PV
    b) sell the call, buy the put, buy the stock, borrow the strike PV
    c) buy both the call and the put
    d) do nothing — parity can be violated

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=b


EXERCISES
---------
1. solution_call_payoff(S, K): long-call payoff at expiry, max(S-K, 0).

2. solution_put_payoff(S, K): long-put payoff at expiry, max(K-S, 0).

3. solution_put_call_parity_gap(call, put, S, K, r, T):
   (call - put) - (S - K*e^(-rT)); ~0 under no-arbitrage.

4. solution_binomial_one_period_call(S, K, u, d, r): one-period risk-neutral
   European call. q=(1+r-d)/(u-d); price=(q*max(S*u-K,0)+(1-q)*max(S*d-K,0))/(1+r).
"""

import math

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_call_payoff(S, K):
    """TODO: max(S - K, 0.0)."""
    pass


def exercise_put_payoff(S, K):
    """TODO: max(K - S, 0.0)."""
    pass


def exercise_put_call_parity_gap(call, put, S, K, r, T):
    """TODO: (call - put) - (S - K*math.exp(-r*T))."""
    pass


def exercise_binomial_one_period_call(S, K, u, d, r):
    """TODO: q=(1+r-d)/(u-d); (q*up + (1-q)*down)/(1+r) with up/down payoffs."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_call_payoff(S, K):
    return max(S - K, 0.0)


def solution_put_payoff(S, K):
    return max(K - S, 0.0)


def solution_put_call_parity_gap(call, put, S, K, r, T):
    return (call - put) - (S - K * math.exp(-r * T))


def solution_binomial_one_period_call(S, K, u, d, r):
    q = (1 + r - d) / (u - d)
    up = max(S * u - K, 0.0)
    down = max(S * d - K, 0.0)
    return (q * up + (1 - q) * down) / (1 + r)


def _tests():
    # Payoffs.
    assert solution_call_payoff(110, 100) == 10
    assert solution_call_payoff(90, 100) == 0
    assert solution_put_payoff(90, 100) == 10
    assert solution_put_payoff(110, 100) == 0

    # Parity gap ~ 0 for a consistent set: derive the fair call from a put.
    S, K, r, T = 100.0, 100.0, 0.05, 1.0
    put = 5.57
    call = put + S - K * math.exp(-r * T)      # parity-consistent call
    gap = solution_put_call_parity_gap(call, put, S, K, r, T)
    assert abs(gap) < 1e-6

    # A rich call opens a positive gap (arbitrage signal).
    assert solution_put_call_parity_gap(call + 3, put, S, K, r, T) > 0

    # Known one-period binomial: S=100,K=100,u=1.2,d=0.8,r=0 -> q=0.5, price=10.
    price = solution_binomial_one_period_call(100, 100, 1.2, 0.8, 0.0)
    assert abs(price - 10.0) < 1e-6

    # Another: with r=0, q=0.5 always when u,d symmetric; check a down-only case.
    #  S=100,K=130,u=1.2,d=0.8,r=0 -> up payoff max(120-130,0)=0 -> price 0.
    assert abs(solution_binomial_one_period_call(100, 130, 1.2, 0.8, 0.0)) < 1e-6

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
