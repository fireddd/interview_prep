"""
Day 13: The Kelly Criterion & Betting / Game Theory
===================================================

If a market maker gives you an edge, the next question is always "how much do you
bet?" Bet too little and you leave growth on the table; bet too much and you go
broke even with a winning strategy. The Kelly criterion answers this precisely:
it is the bet size that maximizes the *long-run exponential growth rate* of your
bankroll — equivalently, the growth of E[log(wealth)].

SETUP. You repeatedly bet a fraction f of your bankroll on a favorable outcome
that pays net odds b (you win b per 1 staked) with probability p, and lose your
stake with probability q = 1 - p. After a win your bankroll multiplies by
(1 + f*b); after a loss by (1 - f). Over n bets:

    log(W_n / W_0) = (# wins)*log(1+f*b) + (# losses)*log(1-f)

Maximize the expected per-bet log-growth g(f) = p*log(1+f*b) + q*log(1-f).
Set g'(f) = 0:

    p*b/(1+f*b) - q/(1-f) = 0   =>   f* = (p*b - q) / b = p - q/b.

    KELLY FRACTION:   f* = (p*b - q) / b = p - (1-p)/b.

Intuition: numerator (p*b - q) is your EDGE — expected profit per unit staked;
dividing by b (the odds/variance) turns edge into the right fraction. Even-money
(b = 1) with a 60% edge: f* = 0.6 - 0.4/1 = 0.20 — bet 20% of your bankroll.

WHY NOT BET MORE. g(f) is concave with a single peak at f*. Betting above f*
(over-betting) LOWERS growth and sharply raises drawdowns and ruin risk; at
f = 2*f* the growth rate falls back to ZERO (you gain nothing for wild swings),
and beyond that it goes negative — you go broke almost surely despite a positive
edge. This is the single most important practical lesson: the penalty for
over-betting is far worse than for under-betting.

HALF-KELLY IN PRACTICE. Real edges are estimated, not known. Because g is flat
near its peak, betting f*/2 (half-Kelly) captures about 3/4 of the maximum growth
rate while roughly HALVING volatility and drawdowns — a trade almost every desk
takes. Fractional Kelly is the norm; "full Kelly" is a theoretical ceiling.

GAME THEORY BRIDGE. Sizing is only half of it; sometimes the "edge" depends on an
adversary. In a 2-player zero-sum game, the VALUE is what each side can guarantee:
the row player maximizes its worst-case (maximin), the column player minimizes the
row's best case (minimax), and von Neumann's theorem says these coincide under
mixed strategies. Matching Pennies has value 0 with each side playing 50/50 —
any deviation is punished, exactly like over-betting is punished in Kelly.

What you will be able to do after this lesson:
    - Derive and apply f* = p - q/b for any edge and odds.
    - Explain why over-betting destroys growth and half-Kelly is used in practice.
    - Compute expected log-growth and the value of a simple zero-sum game.

Interview checkpoints:
    - "60% edge on an even-money bet — what fraction do you wager?" (20%)
    - "Why not bet more than Kelly if your edge is real?" (growth falls, ruin rises)
    - "What's half-Kelly and why is it popular?" (~3/4 growth, ~1/2 variance)
    - "Value of Matching Pennies?" (0, with 50/50 mixed strategies)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# KELLY CRITERION
# ─────────────────────────────────────────────────────────────────────

def kelly_fraction(p, b):
    """
    Optimal fraction of bankroll to stake. b = net decimal odds (win b per 1
    staked), p = win probability, q = 1 - p.

        f* = (p*b - q) / b = p - (1-p)/b.

    Returns f*; may be negative (no edge -> don't bet, or bet the other side).
    """
    q = 1 - p
    return (p * b - q) / b


def expected_log_growth(f, p, b):
    """
    Expected per-bet log-growth g(f) = p*log(1+f*b) + q*log(1-f).
    Returns -inf if the bet can bankrupt you (f>=1 => log of nonpositive).
    """
    q = 1 - p
    if f >= 1 or 1 + f * b <= 0 or 1 - f <= 0:
        return float("-inf")
    return p * math.log(1 + f * b) + q * math.log(1 - f)


def edge(p, b):
    """Expected profit per unit staked = p*b - q. Positive => favorable bet."""
    return p * b - (1 - p)


# ─────────────────────────────────────────────────────────────────────
# BANKROLL SIMULATION (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def simulate_bankroll_log_growth(f, p, b, n_bets, n_paths, seed=21):
    """
    Simulate n_paths independent bankroll trajectories over n_bets, each staking
    fraction f. Return the MEDIAN of the realized per-bet log-growth rate
    (1/n)*log(W_n/W_0). Median (not mean) is the right lens: Kelly maximizes the
    typical/median outcome, and it is robust to the fat right tail of a few lucky
    paths. A ruined path (W_n -> ~0) contributes a large negative growth.
    """
    rng = random.Random(seed)
    growth_rates = []
    for _ in range(n_paths):
        log_wealth = 0.0
        for _ in range(n_bets):
            if rng.random() < p:
                log_wealth += math.log(1 + f * b)
            else:
                if 1 - f <= 0:
                    log_wealth = float("-inf")
                    break
                log_wealth += math.log(1 - f)
        growth_rates.append(log_wealth / n_bets)
    growth_rates.sort()
    mid = len(growth_rates) // 2
    if len(growth_rates) % 2:
        return growth_rates[mid]
    return (growth_rates[mid - 1] + growth_rates[mid]) / 2


# ─────────────────────────────────────────────────────────────────────
# 2-PLAYER ZERO-SUM GAME (minimax) — Matching Pennies
# ─────────────────────────────────────────────────────────────────────

def matching_pennies_value():
    """
    Payoff to the row player: +1 if the two chosen faces match, -1 if they differ.
        Payoff matrix (rows = row player H/T, cols = col player H/T):
            [[ +1, -1],
             [ -1, +1]]
    No pure strategy is safe (the opponent exploits any tell). The unique mixed
    equilibrium is 50/50 for both; the game VALUE is 0 — neither side can
    guarantee better than break-even against optimal play.
    """
    return 0.0


def game_value_2x2(matrix):
    """
    Value of a 2x2 zero-sum game (payoffs to the row/maximizing player) via mixed
    strategies. If a saddle point (pure equilibrium) exists, return it; otherwise
    use the closed form for the fully-mixed value:

        v = (a*d - b*c) / (a - b - c + d),   matrix = [[a,b],[c,d]].
    """
    (a, b), (c, d) = matrix
    # Pure-strategy saddle point: max over rows of the row-min equals
    # min over cols of the col-max.
    row_mins = [min(a, b), min(c, d)]
    col_maxs = [max(a, c), max(b, d)]
    maximin = max(row_mins)
    minimax = min(col_maxs)
    if maximin == minimax:
        return float(maximin)
    denom = a - b - c + d
    return (a * d - b * c) / denom


# ─────────────────────────────────────────────────────────────────────
# DEMOS
# ─────────────────────────────────────────────────────────────────────

def demo_kelly_basics():
    print("Demo 1: Kelly fraction for a 60% even-money edge")
    p, b = 0.6, 1.0
    f = kelly_fraction(p, b)
    print(f"  p=0.60, b=1 (even money): edge = p*b-q = {edge(p, b):.2f}")
    print(f"  f* = p - q/b = {f:.4f}  -> bet 20% of bankroll")
    assert abs(f - 0.20) < 1e-12
    print("  OK.")


def demo_over_betting():
    print("Demo 2: Growth curve g(f) peaks at Kelly; 2*Kelly -> growth 0")
    p, b = 0.6, 1.0
    f_star = kelly_fraction(p, b)
    for f in (0.5 * f_star, f_star, 1.5 * f_star, 2 * f_star):
        g = expected_log_growth(f, p, b)
        tag = " <- FULL KELLY (max)" if abs(f - f_star) < 1e-12 else ""
        print(f"    f={f:5.3f}  g(f)={g:+.6f}{tag}")
    g_star = expected_log_growth(f_star, p, b)
    g_double = expected_log_growth(2 * f_star, p, b)
    print(f"  g(Kelly)   = {g_star:+.6f}")
    print(f"  g(2*Kelly) = {g_double:+.6f}  (~0: over-betting erases the edge)")
    # g(f) is concave and peaks at f*; growth collapses toward/below zero at 2*f*.
    # In the continuous (log-normal) approximation g(2*f*) is exactly 0; the
    # discrete even-money case lands just below it.
    assert g_star > expected_log_growth(1.5 * f_star, p, b) > 0
    assert g_double <= 0 and abs(g_double) < 0.05, "growth at twice Kelly ~ 0"
    print("  OK: over-betting lowers growth; near 2*Kelly it vanishes.")


def demo_half_kelly():
    print("Demo 3: Half-Kelly keeps most of the growth for less risk")
    p, b = 0.6, 1.0
    f_star = kelly_fraction(p, b)
    g_full = expected_log_growth(f_star, p, b)
    g_half = expected_log_growth(f_star / 2, p, b)
    print(f"  g(full Kelly) = {g_full:.6f}")
    print(f"  g(half Kelly) = {g_half:.6f}  ({g_half / g_full:.0%} of full growth)")
    print("  Half-Kelly ~ 3/4 of the growth rate with ~1/2 the volatility.")
    print("  OK.")


def demo_kelly_simulation():
    print("Demo 4: Monte-Carlo — full Kelly maximizes MEDIAN log-growth")
    p, b = 0.6, 1.0
    f_star = kelly_fraction(p, b)
    fractions = {
        "quarter": 0.25 * f_star,
        "half":    0.50 * f_star,
        "full":    f_star,
        "1.5x":    1.50 * f_star,
        "double":  2.00 * f_star,
    }
    results = {}
    for name, f in fractions.items():
        med = simulate_bankroll_log_growth(f, p, b, n_bets=1000, n_paths=2000)
        results[name] = med
        theo = expected_log_growth(f, p, b)
        print(f"    {name:7s} f={f:5.3f}  median g={med:+.5f}  (theory {theo:+.5f})")
    best = max(results, key=results.get)
    print(f"  Highest median growth: '{best}' fraction.")
    assert best == "full", "full Kelly should maximize median log-growth"
    assert results["full"] > results["double"], "over-betting must be worse"
    print("  OK: simulation confirms full Kelly is the growth-optimal size.")


def demo_game_value():
    print("Demo 5: Zero-sum game value (minimax) — Matching Pennies")
    payoff = [[1, -1], [-1, 1]]
    v = game_value_2x2(payoff)
    print(f"  Matching Pennies value = {v:+.4f} (50/50 mixed, no pure strategy)")
    assert abs(v - matching_pennies_value()) < 1e-12
    # A game with a pure saddle point for contrast.
    saddle = [[4, 3], [2, 1]]   # row picks top, col picks right -> value 3
    print(f"  Saddle-point game [[4,3],[2,1]] value = {game_value_2x2(saddle):.1f}")
    assert game_value_2x2(saddle) == 3.0
    print("  OK: minimax = maximin, matching von Neumann's theorem.")


if __name__ == "__main__":
    print("Day 13: The Kelly Criterion & Betting / Game Theory")
    print("=" * 72)
    demo_kelly_basics(); print()
    demo_over_betting(); print()
    demo_half_kelly(); print()
    demo_kelly_simulation(); print()
    demo_game_value()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. KELLY: f* = (p*b - q)/b = p - q/b maximizes long-run log-growth. Edge
     (p*b - q) divided by odds b gives the fraction to stake.
  2. 60% edge, even money -> bet 20% of bankroll.
  3. OVER-BETTING is punished asymmetrically: g(f) is concave, peaks at f*, and
     hits ZERO growth at 2*f* — you take huge risk for no gain.
  4. HALF-KELLY captures ~3/4 of the growth for ~1/2 the volatility; fractional
     Kelly is standard practice because real edges are uncertain.
  5. Median (typical) log-growth, not mean wealth, is the right objective —
     Kelly maximizes it, as the Monte-Carlo confirms.
  6. ZERO-SUM GAMES: value = maximin = minimax; Matching Pennies = 0 at 50/50.
     Deviating from the optimal mix is punished, just like over-betting.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kelly (1956), "A New Interpretation of Information Rate," Bell System
#   Technical Journal — the original f* = p - q/b log-growth argument.
#   https://www.princeton.edu/~wbialek/rome/refs/kelly_56.pdf
# - Thorp, "The Kelly Criterion in Blackjack, Sports Betting, and the Stock
#   Market" — over-betting, fractional Kelly, and log-growth in practice.
#   https://www.gwern.net/docs/statistics/decision/2006-thorp.pdf
# - Thorp, "Beat the Dealer" — where Kelly sizing first met a real edge
#   (book).
# =============================================================================
