"""
Exercise -- Phase 6: Random Processes (Day 10)
==============================================

Study content/day_10_random_walk_gamblers_ruin.py and
content/day_11_markov_martingales.py first, then implement the reference
functions.

QUIZ (5 MCQs)
--------------
Q1: You start with $40, bet $1 on a FAIR coin, and stop at $0 or $100.
    P(reach $100 before going broke)?
    a) 0.40   b) 0.50   c) 0.60   d) 0.16

Q2: Same setup but the coin now wins with p = 0.49 (a 1% house edge). Versus the
    fair case, P(reaching $100) becomes:
    a) unchanged   b) slightly higher   c) dramatically lower   d) exactly 0

Q3: Fair game, start at $30 with target $100. Expected number of $1 bets until
    you hit $0 or $100?
    a) 30     b) 100    c) 2100   d) 3000
    (E[steps] = i(N-i) = 30*70.)

Q4: A row vector pi is the stationary distribution of transition matrix P when:
    a) pi P = pi and pi sums to 1
    b) P pi = pi
    c) every entry of pi equals 1/n
    d) pi is the first row of P

Q5: A symmetric (p=1/2) 1D random walk starting at 0 is:
    a) not a martingale, it has positive drift
    b) a martingale: E[next | past] equals the current position
    c) a martingale only for the first step
    d) never a martingale because it can go negative

ANSWERS: Q1=a, Q2=c, Q3=c, Q4=a, Q5=b


EXERCISES
---------
1. solution_gamblers_ruin(p, i, N): P(reach N before 0) starting at i, each step
   +1 w.p. p else -1. Fair (p==0.5) -> i/N; else r=(1-p)/p, (1-r^i)/(1-r^N).

2. solution_expected_steps_symmetric(i, N): expected steps to absorption in the
   FAIR gambler's ruin = i*(N-i).

3. solution_stationary_distribution(P): stationary distribution of a square
   transition matrix (rows sum to 1), via power iteration, normalized to sum 1.
"""

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_gamblers_ruin(p, i, N):
    """TODO: i/N if p==0.5 else r=(1-p)/p; return (1-r**i)/(1-r**N)."""
    pass


def exercise_expected_steps_symmetric(i, N):
    """TODO: i * (N - i)."""
    pass


def exercise_stationary_distribution(P):
    """TODO: power-iterate a uniform vector through P, renormalize each step."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_gamblers_ruin(p, i, N):
    if p == 0.5:
        return i / N
    r = (1 - p) / p
    return (1 - r ** i) / (1 - r ** N)


def solution_expected_steps_symmetric(i, N):
    return i * (N - i)


def solution_stationary_distribution(P, iters=2000, tol=1e-15):
    n = len(P)
    dist = [1.0 / n] * n
    for _ in range(iters):
        nxt = [sum(dist[r] * P[r][c] for r in range(n)) for c in range(n)]
        s = sum(nxt)
        nxt = [x / s for x in nxt]
        if max(abs(a - b) for a, b in zip(nxt, dist)) < tol:
            return nxt
        dist = nxt
    return dist


def _tests():
    # Fair game: i/N.
    assert solution_gamblers_ruin(0.5, 3, 10) == 0.3
    assert solution_gamblers_ruin(0.5, 40, 100) == 0.4

    # Biased game: house edge crushes the long shot.
    r = (1 - 0.49) / 0.49
    expected = (1 - r ** 40) / (1 - r ** 100)
    assert abs(solution_gamblers_ruin(0.49, 40, 100) - expected) < 1e-12
    # p > 1/2 favors the player: prob should exceed the fair i/N.
    assert solution_gamblers_ruin(0.55, 5, 10) > 0.5

    # Expected duration, fair game.
    assert solution_expected_steps_symmetric(3, 10) == 21
    assert solution_expected_steps_symmetric(50, 100) == 2500

    # 2-state stationary distribution: [[0.9,0.1],[0.5,0.5]] -> (5/6, 1/6).
    pi = solution_stationary_distribution([[0.9, 0.1], [0.5, 0.5]])
    assert abs(pi[0] - 5 / 6) < 1e-9
    assert abs(pi[1] - 1 / 6) < 1e-9
    assert abs(sum(pi) - 1.0) < 1e-12

    # 3-state check: a doubly-stochastic chain has the uniform stationary dist.
    P3 = [[0.5, 0.25, 0.25],
          [0.25, 0.5, 0.25],
          [0.25, 0.25, 0.5]]
    pi3 = solution_stationary_distribution(P3)
    assert all(abs(x - 1 / 3) < 1e-9 for x in pi3)

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
