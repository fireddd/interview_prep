# Recall — Phase 6: Random Processes

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase6_random_processes`.

## Day 10 — Random Walks & Gambler's Ruin
- Q: Fair gambler's ruin — start at i, target N — P(hit N before 0)?
  A: i / N. With no drift your money is a martingale, so where you land is
     proportional to where you start.

- Q: Biased gambler's ruin — the formula and why a house edge can't be out-waited.
  A: With r = q/p = (1−p)/p, P(hit N before 0) = (1 − r^i)/(1 − r^N).
     If p < 1/2, r > 1 and the probability collapses fast as N grows — the
     negative edge compounds; big wins get exponentially rare.

- Q: Expected duration of the fair game to absorption, and where does it peak?
  A: E[steps] = i·(N − i). Maximal in the middle (i = N/2), zero at the walls.
     From $50 to $0-or-$100: 50·50 = 2500 flips.

- Q: A drunkard one step from a cliff, fair steps — P(he eventually falls)?
  A: 1. P(escape) = 1/N → 0 as N→∞, so P(falls) → 1. The 1D symmetric walk is
     recurrent — it hits 0 with certainty.

## Day 11 — Markov Chains & Martingales
- Q: State the Markov property and what a transition matrix is.
  A: The next state depends only on the current state, not the path
     (memoryless). P[i][j] = P(go to j | now in i); each row sums to 1.

- Q: How do you get n-step transition probabilities, and where do the rows go?
  A: They're the entries of P^n — matrix powers ARE multi-step dynamics. For a
     nice (irreducible, aperiodic) chain every row of P^n converges to π.

- Q: What defines the stationary distribution and how do you find it?
  A: A row vector π ≥ 0 summing to 1 with πP = π. Find it by power iteration
     (push any start through P until it stops moving); read it as long-run time
     fractions in each state.

- Q: Define a martingale.
  A: E[X_{n+1} | X₀..Xₙ] = Xₙ — a fair game with no drift. A symmetric random
     walk is the canonical martingale.

- Q: State the optional stopping theorem and use it to derive gambler's ruin i/N.
  A: E[X_τ] = E[X₀] for a martingale at a reasonable stopping time τ. Position
     is a martingale, so E[position at absorption] = i ⇒ 0·(1−w) + N·w = i ⇒
     w = i/N.
