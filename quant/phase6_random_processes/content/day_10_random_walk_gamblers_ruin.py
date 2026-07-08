"""
Day 10: Random Walks & Gambler's Ruin
======================================

A **1D random walk** starts at position 0 and, each step, moves +1 with
probability p and −1 with probability q = 1 − p. When p = 1/2 the walk is
*symmetric* (fair); otherwise it is *biased* and drifts in the direction of the
larger probability. Almost every trading-desk brain-teaser about "betting until
you go broke" is a random walk with two absorbing walls.

**Gambler's ruin.** You start with i dollars and repeatedly bet $1 on a game you
win with probability p. You stop when you hit $0 (ruin) or $N (target). The
question: what is P(reach N before 0), and how long does it take?

  - **Fair game (p = 1/2):** the success probability is just your fraction of the
    total stake,
        P(hit N before 0) = i / N.
    Symmetry does all the work — with no drift, your money is a martingale and
    where you land is proportional to where you start.

  - **Biased game (p != 1/2):** let r = q/p = (1 − p)/p. Then
        P(hit N before 0) = (1 − r^i) / (1 − r^N).
    If p < 1/2 (the house edge case) r > 1 and this probability collapses fast
    as N grows — the classic reason you cannot beat a negative-edge game by
    "playing long enough". If p > 1/2, r < 1 and the odds move in your favor.

  - **Expected duration (fair case):** the expected number of bets until
    absorption is
        E[steps] = i · (N − i).
    Maximal in the middle (i = N/2) and zero at the walls. For the biased case
    the duration has a messier closed form we won't need here.

Why the formulas are shaped this way is the subject of Day 11 (the optional
stopping theorem): position is a martingale in the fair game, and a cleverly
tilted version r^{position} is a martingale in the biased game, so the boundary
values pin down the hitting probabilities exactly.

What you will be able to do after this lesson:
    - Write down the ruin/success probability for fair and biased games instantly.
    - Recall E[steps] = i(N−i) for the fair game and reason about where it peaks.
    - Sanity-check any such formula with a quick Monte-Carlo simulation.

Interview checkpoints:
    - "Start with $50, bet $1 on a fair coin, target $100. P(reach 100)?" (1/2)
    - "Same but the coin pays p = 0.49. Now what?" (tiny — the edge compounds)
    - "Expected number of flips until you hit $0 or $100 from $50?" (2500)
    - "A drunkard one step from a cliff, steps toward/away w.p. 1/2. P(falls)?" (1)
"""

import random


def ruin_success_prob(p, i, N):
    """
    P(reach N before 0), starting at i, +1 w.p. p and -1 w.p. 1-p.

    Fair game (p == 0.5): i / N.
    Biased game: with r = (1-p)/p,  (1 - r^i) / (1 - r^N).
    """
    if p == 0.5:
        return i / N
    r = (1 - p) / p
    return (1 - r ** i) / (1 - r ** N)


def expected_steps_fair(i, N):
    """Expected number of steps to absorption in the fair game = i*(N-i)."""
    return i * (N - i)


def simulate_ruin(p, i, N, trials, seed=0):
    """Monte-Carlo: fraction of runs that hit N before 0, and mean duration."""
    rng = random.Random(seed)
    successes = 0
    total_steps = 0
    for _ in range(trials):
        pos = i
        steps = 0
        while 0 < pos < N:
            pos += 1 if rng.random() < p else -1
            steps += 1
        total_steps += steps
        if pos == N:
            successes += 1
    return successes / trials, total_steps / trials


def demo_fair_game():
    print("Demo 1: fair game (p = 1/2) — success probability is i/N")
    for i, N in [(50, 100), (30, 100), (3, 10)]:
        exact = ruin_success_prob(0.5, i, N)
        sim, _ = simulate_ruin(0.5, i, N, trials=20000, seed=1)
        ok = "OK" if abs(exact - sim) < 0.02 else "WRONG"
        print(f"  i={i:3d} N={N:3d}: formula i/N = {exact:.3f}   "
              f"MC = {sim:.3f}   [{ok}]")


def demo_biased_game():
    print("Demo 2: biased game — the house edge crushes the long-shot")
    # p = 0.49 (1% house edge), start halfway, target N.
    for i, N, p in [(50, 100, 0.49), (5, 10, 0.49), (5, 10, 0.55)]:
        exact = ruin_success_prob(p, i, N)
        sim, _ = simulate_ruin(p, i, N, trials=20000, seed=2)
        ok = "OK" if abs(exact - sim) < 0.02 else "WRONG"
        print(f"  p={p} i={i:3d} N={N:3d}: (1-r^i)/(1-r^N) = {exact:.4f}   "
              f"MC = {sim:.4f}   [{ok}]")


def demo_expected_duration():
    print("Demo 3: expected duration in the fair game = i*(N-i)")
    for i, N in [(50, 100), (25, 100), (3, 10)]:
        exact = expected_steps_fair(i, N)
        _, sim = simulate_ruin(0.5, i, N, trials=20000, seed=3)
        # Relative tolerance — duration has high variance.
        ok = "OK" if abs(exact - sim) / exact < 0.06 else "WRONG"
        print(f"  i={i:3d} N={N:3d}: i(N-i) = {exact:5d}   "
              f"MC = {sim:8.1f}   [{ok}]")


def demo_drunkard_on_cliff():
    print("Demo 4: drunkard one step from a cliff (fair walk, no far wall)")
    # One step from the edge (i=1), target very far away (N large): P(escape)->0,
    # so P(falls off the cliff) -> 1. A symmetric walk is recurrent in 1D.
    for N in [10, 100, 1000]:
        p_escape = ruin_success_prob(0.5, 1, N)
        print(f"  target N={N:5d}: P(escape) = 1/N = {p_escape:.4f}  "
              f"=> P(falls) = {1 - p_escape:.4f}")
    print("  As N->infinity P(falls)->1: the fair 1D walk hits 0 with certainty.")


if __name__ == "__main__":
    print("Day 10: Random Walks & Gambler's Ruin")
    print("=" * 72)
    demo_fair_game(); print()
    demo_biased_game(); print()
    demo_expected_duration(); print()
    demo_drunkard_on_cliff()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Fair game: P(hit N before 0) = i/N. Land where you start, scaled.
  2. Biased game: with r=(1-p)/p, P = (1-r^i)/(1-r^N). Edge compounds in N.
  3. A negative edge cannot be out-waited: r>1 makes big wins exponentially rare.
  4. Fair-game expected duration = i(N-i); maximal in the middle, 0 at the walls.
  5. The 1D symmetric walk is recurrent: from the cliff's edge, you fall w.p. 1.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Feller, "An Introduction to Probability Theory and Its Applications,
#   Vol. 1" — Ch. XIV "Random Walk and Ruin Problems": the classic
#   derivation of ruin probability i/N and expected duration i(N-i) (book).
# - Grinstead & Snell, "Introduction to Probability" — Ch. 12 "Random
#   Walks": recurrence of the symmetric 1D walk (fall w.p. 1), the arcsine
#   law, and worked gambler's-ruin problems.
#   https://math.dartmouth.edu/~prob/prob/prob.pdf
# =============================================================================
