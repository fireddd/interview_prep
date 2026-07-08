"""
Day 11: Markov Chains & Martingales
===================================

Two ideas power most "what happens over time" questions on a trading desk.

**Markov chains.** A process is *Markov* (memoryless) when the next state depends
only on the current state, not the path taken to reach it: the future is
conditionally independent of the past given the present. A finite Markov chain is
described by a **transition matrix** P where P[i][j] = P(go to j | now in i).
Each row sums to 1 (from any state you go *somewhere*).

  - **n-step transitions.** The probability of going from i to j in exactly n
    steps is the (i, j) entry of P^n — matrix powers *are* multi-step dynamics.
    Row i of P^n is the distribution of where you are after n steps starting at i.
  - **Stationary distribution.** A row vector π (nonnegative, summing to 1) with
        π P = π
    is stationary: start distributed as π and you stay distributed as π forever.
    For a well-behaved (irreducible, aperiodic) chain, P^n converges so every row
    approaches π, and π is the long-run fraction of time spent in each state.
    You can find it by **power iteration**: push any starting distribution through
    P repeatedly until it stops moving.

**Martingales.** A sequence X_0, X_1, ... is a *martingale* if, given everything
so far, the expected next value equals the current value:
        E[X_{n+1} | X_0..X_n] = X_n.
This is the mathematical definition of a *fair game* — no drift up or down. A
symmetric random walk is the canonical martingale: each step has mean 0, so your
expected position never changes.

  - **Optional stopping theorem (intuition).** For a martingale stopped at a
    reasonable stopping time τ, E[X_τ] = E[X_0]. You cannot change your expected
    fortune by any clever stopping rule on a fair game. This is *why* gambler's
    ruin comes out the way it does: position is a martingale, so
        E[position at absorption] = starting position i.
    The walk ends at 0 or N, so 0·(1−w) + N·w = i, giving w = i/N — the fair-game
    win probability, derived in one line from "the game is fair".

What you will be able to do after this lesson:
    - State the Markov property and read a transition matrix.
    - Compute n-step behavior via P^n and a stationary π by power iteration.
    - Recognize a martingale and use optional stopping to shortcut a hitting prob.

Interview checkpoints:
    - "Stationary distribution of [[0.9,0.1],[0.5,0.5]]?" (5/6, 1/6)
    - "Is a fair random walk a martingale? What about its square?" (yes; no)
    - "Weather: sunny->rainy 0.3, rainy->sunny 0.4. Long-run % sunny?"
    - "Derive gambler's ruin i/N from optional stopping." (one line above)
"""

import random


def mat_vec(row, P):
    """Row-vector times matrix: (row @ P). Returns a new list."""
    n = len(P)
    return [sum(row[i] * P[i][j] for i in range(n)) for j in range(len(P[0]))]


def stationary_by_power_iteration(P, iters=1000, tol=1e-15):
    """
    Stationary distribution via power iteration: push a uniform start through P
    until it stops moving, then normalize to sum 1.
    """
    n = len(P)
    dist = [1.0 / n] * n
    for _ in range(iters):
        nxt = mat_vec(dist, P)
        s = sum(nxt)
        nxt = [x / s for x in nxt]
        if max(abs(a - b) for a, b in zip(nxt, dist)) < tol:
            dist = nxt
            break
        dist = nxt
    return dist


def mat_pow(P, n):
    """P raised to the n-th power (naive repeated multiplication)."""
    size = len(P)
    # Identity matrix.
    result = [[1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    for _ in range(n):
        result = [[sum(result[i][k] * P[k][j] for k in range(size))
                   for j in range(size)] for i in range(size)]
    return result


def demo_markov_stationary():
    print("Demo 1: stationary distribution via power iteration (pi P = pi)")
    P = [[0.9, 0.1],
         [0.5, 0.5]]
    pi = stationary_by_power_iteration(P)
    pushed = mat_vec(pi, P)  # should equal pi
    residual = max(abs(a - b) for a, b in zip(pi, pushed))
    ok = "OK" if residual < 1e-9 else "WRONG"
    print(f"  pi        = [{pi[0]:.6f}, {pi[1]:.6f}]   (exact 5/6, 1/6)")
    print(f"  pi P      = [{pushed[0]:.6f}, {pushed[1]:.6f}]")
    print(f"  |piP - pi| = {residual:.2e}   [{ok}]")


def demo_nstep_transitions():
    print("Demo 2: n-step transitions via matrix powers; rows -> pi")
    P = [[0.9, 0.1],
         [0.5, 0.5]]
    pi = stationary_by_power_iteration(P)
    for n in [1, 5, 25]:
        Pn = mat_pow(P, n)
        print(f"  P^{n:<2d} row0 = [{Pn[0][0]:.4f}, {Pn[0][1]:.4f}]   "
              f"row1 = [{Pn[1][0]:.4f}, {Pn[1][1]:.4f}]")
    r0 = mat_pow(P, 100)[0]
    ok = "OK" if max(abs(a - b) for a, b in zip(r0, pi)) < 1e-6 else "WRONG"
    print(f"  P^100 row0 -> pi = [{r0[0]:.4f}, {r0[1]:.4f}]   [{ok}] "
          f"(every row converges to pi)")


def demo_walk_is_martingale():
    print("Demo 3: a symmetric random walk is a martingale (E[X_n] = X_0 = 0)")
    rng = random.Random(7)
    trials = 40000
    for n in [10, 100, 1000]:
        total = 0
        for _ in range(trials):
            pos = 0
            for _ in range(n):
                pos += 1 if rng.random() < 0.5 else -1
            total += pos
        mean = total / trials
        # Mean should hover near 0; std of the mean ~ sqrt(n)/sqrt(trials).
        ok = "OK" if abs(mean) < 4 * (n ** 0.5) / (trials ** 0.5) else "WRONG"
        print(f"  n={n:5d}: E[X_n] ~ {mean:+.4f}   (target 0)   [{ok}]")


def demo_optional_stopping():
    print("Demo 4: optional stopping gives gambler's ruin i/N in one line")
    # E[position at absorption] = i  =>  0*(1-w) + N*w = i  =>  w = i/N.
    for i, N in [(3, 10), (50, 100), (1, 4)]:
        w = i / N
        # Cross-check by simulating the fair walk to absorption.
        rng = random.Random(11)
        hits = 0
        trials = 20000
        for _ in range(trials):
            pos = i
            while 0 < pos < N:
                pos += 1 if rng.random() < 0.5 else -1
            if pos == N:
                hits += 1
        sim = hits / trials
        ok = "OK" if abs(w - sim) < 0.02 else "WRONG"
        print(f"  i={i:3d} N={N:3d}: w = i/N = {w:.3f}   MC = {sim:.3f}   [{ok}]")


if __name__ == "__main__":
    print("Day 11: Markov Chains & Martingales")
    print("=" * 72)
    demo_markov_stationary(); print()
    demo_nstep_transitions(); print()
    demo_walk_is_martingale(); print()
    demo_optional_stopping()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Markov = memoryless: next state depends only on the current state.
  2. P^n holds n-step transition probabilities; its rows converge to pi.
  3. Stationary pi solves piP=pi; find it by power iteration, read it as long-run
     time fractions.
  4. Martingale: E[X_{n+1}|past]=X_n — a fair game with no drift.
  5. Optional stopping (E[X_tau]=E[X_0]) derives gambler's ruin i/N in one line.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Grinstead & Snell, "Introduction to Probability" — Ch. 11 "Markov
#   Chains": transition matrices, P^n, and stationary distributions piP=pi.
#   https://math.dartmouth.edu/~prob/prob/prob.pdf
# - Norris, "Markov Chains" — the standard rigorous treatment of chain
#   classification, stationarity, and long-run convergence (book).
# - Williams, "Probability with Martingales" — martingales and the
#   optional-stopping theorem that yields gambler's ruin in one line (book).
# =============================================================================
