"""
Exercise -- Phase 12: Microstructure Models (Day 23)
====================================================

Study content/day_23_avellaneda_stoikov.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_23.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual. Re-derive the reservation price (certainty-equivalent argument)
and the half-spread FOC on paper first — that is the question firms ask.

QUIZ (5 MCQs)
--------------
Q1: The A-S reservation price is r = s - q*gamma*sigma^2*(T-t). If you are
    LONG (q>0), your quotes move:
    a) both up   b) both down   c) bid up, ask down   d) unchanged
    (you shade to sell: eager ask, shy bid.)

Q2: The A-S total spread is gamma sigma^2 (T-t) + (2/gamma) ln(1+gamma/k).
    As the terminal time approaches (T-t -> 0), the spread:
    a) widens    b) narrows to the liquidity term   c) goes to zero
    d) explodes
    (the inventory-risk term dies; the liquidity term stays.)

Q3: With fill intensity lambda(delta) = A e^{-k delta} and NO risk aversion,
    the profit-maximizing quote distance is:
    a) 1/A   b) 1/k   c) k   d) ln(A/k)
    (maximize delta * e^{-k delta}.)

Q4: Raising gamma (risk aversion) does what to quotes?
    a) tighter spread, less skew    b) wider spread, more skew
    c) wider spread, less skew      d) tighter spread, more skew

Q5: Compared to symmetric quoting at the same spread, A-S skewing:
    a) raises mean P&L and variance     b) lowers both mean P&L and variance
    c) raises mean P&L, lowers variance d) changes nothing on average
    (you pay a little mean for a big variance cut.)

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. exercise_reservation_price(s, q, gamma, sigma, t_left):
   s - q * gamma * sigma^2 * t_left.

2. exercise_as_total_spread(gamma, sigma, t_left, k):
   gamma sigma^2 t_left + (2/gamma) ln(1 + gamma/k).

3. exercise_as_quotes(s, q, gamma, sigma, t_left, k): (bid, ask) =
   reservation price -+ half the total spread.

4. exercise_fill_probability(A, k, delta, dt): min(1, A e^{-k*max(delta,0)} dt).

5. exercise_optimal_half_spread(gamma, k): (1/gamma) ln(1 + gamma/k) — from
   the FOC of lambda(delta) * (1 - e^{-gamma delta}).
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium-Hard    Time limit: 30 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_reservation_price(s, q, gamma, sigma, t_left):
    """TODO: s - q * gamma * sigma**2 * t_left."""
    pass


def exercise_as_total_spread(gamma, sigma, t_left, k):
    """TODO: gamma*sigma^2*t_left + (2/gamma)*ln(1 + gamma/k)."""
    pass


def exercise_as_quotes(s, q, gamma, sigma, t_left, k):
    """TODO: r = reservation price; return (r - spread/2, r + spread/2)."""
    pass


def exercise_fill_probability(A, k, delta, dt):
    """TODO: min(1, A * exp(-k * max(delta, 0)) * dt)."""
    pass


def exercise_optimal_half_spread(gamma, k):
    """TODO: (1/gamma) * ln(1 + gamma/k)."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_23.py (python3 that file runs its tests).")
