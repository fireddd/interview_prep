"""
Exercise -- Phase 8: Market Making (Day 14)
===========================================

Study content/day_14_making_markets.py first, then implement the reference
functions. The shared harness imports the solution_* functions by these EXACT
signatures, so do not rename them.

QUIZ (5 MCQs)
--------------
Q1: You make a market on the sum of two fair dice. Your fair value should be:
    a) 6    b) 7    c) 8    d) depends on your inventory
    (EV = Σ v·p; the distribution is symmetric around 7.)

Q2: You quote a 6/8 market (bid 6, ask 8) centered on FV = 7. Against purely
    UNINFORMED flow that buys/sells 50/50, your expected profit per fill is:
    a) 0     b) 1 (the half-spread)   c) 2 (the full spread)   d) −1

Q3: An INFORMED trader who knows the true value will:
    a) trade randomly against you
    b) only hit your bid when the true value is below it, and lift your ask only
       when the true value is above it — picking you off
    c) always trade at your fair value
    d) never trade with a market maker

Q4: You are LONG 500 lots and want to reduce the position. You should:
    a) raise both bid and ask (skew up)
    b) lower both bid and ask (skew down) so you sell more and buy less
    c) widen symmetrically only
    d) pull your quotes entirely

Q5: Widening your spread (all else equal) primarily:
    a) increases fill volume
    b) increases edge per fill and protection from adverse selection, at the cost
       of fewer fills
    c) eliminates inventory risk
    d) guarantees a profit on every trade

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. solution_fair_value(outcomes): outcomes is a list of (value, prob).
   Return EV = Σ v·p as a float. This is the center of your market.

2. solution_spread_capture(bid, ask): expected profit per fill when you quote
   symmetrically around fair value and get filled equally on both sides =
   (ask − bid) / 2 (the half-spread). Return a float.

3. solution_adverse_selection_ev(edge, p_informed, informed_loss): EV per trade
   when a fraction p_informed of counterparties are informed. You earn `edge` on
   uninformed flow but lose `informed_loss` when picked off by an informed
   trader. EV = (1 − p_informed)·edge − p_informed·informed_loss. Return a float.
"""

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 15 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_fair_value(outcomes):
    """TODO: return sum(value * prob for value, prob in outcomes)."""
    pass


def exercise_spread_capture(bid, ask):
    """TODO: return (ask - bid) / 2."""
    pass


def exercise_adverse_selection_ev(edge, p_informed, informed_loss):
    """TODO: return (1 - p_informed) * edge - p_informed * informed_loss."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_fair_value(outcomes):
    return float(sum(value * prob for value, prob in outcomes))


def solution_spread_capture(bid, ask):
    return (ask - bid) / 2.0


def solution_adverse_selection_ev(edge, p_informed, informed_loss):
    return (1 - p_informed) * edge - p_informed * informed_loss


def _tests():
    # Fair value: a 50/50 bet on 2 or 12 has EV 7; symmetric dice sum is 7.
    assert solution_fair_value([(2, 0.5), (12, 0.5)]) == 7.0
    assert abs(solution_fair_value([(7, 1.0)]) - 7.0) < 1e-12
    # weighted example: 0 with 0.9, 10 with 0.1 -> EV 1.0
    assert abs(solution_fair_value([(0, 0.9), (10, 0.1)]) - 1.0) < 1e-12

    # Spread capture: a 6.9/7.1 market captures half the 0.2 spread = 0.1.
    assert abs(solution_spread_capture(6.9, 7.1) - 0.1) < 1e-9
    assert abs(solution_spread_capture(6.0, 8.0) - 1.0) < 1e-12

    # Adverse selection: edge 0.1, 20% informed, lose 0.5 when picked off.
    # EV = 0.8*0.1 - 0.2*0.5 = 0.08 - 0.10 = -0.02.
    assert abs(solution_adverse_selection_ev(0.1, 0.2, 0.5) - (-0.02)) < 1e-9
    # No informed flow -> you just earn the edge.
    assert abs(solution_adverse_selection_ev(0.1, 0.0, 0.5) - 0.1) < 1e-12
    # Break-even informed fraction check: 0.5*0.1 - 0.5*0.1 = 0.
    assert abs(solution_adverse_selection_ev(0.1, 0.5, 0.1) - 0.0) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
