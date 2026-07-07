# Recall — Phase 4: Expected Value

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase4_expected_value`.

## Day 06 — Expected Value: Definition, Linearity, and Indicators
- Q: Define E[X] and what it represents on a desk.
  A: E[X] = Σ x·p(x), the probability-weighted average of outcomes — the
     "fair price"/long-run average of a random payoff.

- Q: State linearity of expectation and the crucial condition on it.
  A: E[X+Y] = E[X] + E[Y] — ALWAYS, for any X,Y, dependent or not. No joint
     distribution or independence needed. The weapon: split a total, then add.

- Q: What's an indicator random variable and its expectation?
  A: 1_A = 1 if event A occurs else 0; E[1_A] = P(A). So the expected count of
     events that occur = Σ P(Aᵢ), even when events overlap or depend.

- Q: Shuffle n cards — expected number in their original position? Method?
  A: Exactly 1, for every n. Indicator Aᵢ = "card i is fixed," P(Aᵢ) = 1/n by
     symmetry, so E[fixed] = n·(1/n) = 1. No inclusion-exclusion.

- Q: Roll two dice — expected value of the sum, the fast way?
  A: Linearity: E[X₁+X₂] = 3.5 + 3.5 = 7. No need to touch the 36-outcome
     joint law.

- Q: E[X] for a single fair d6, and how it generalizes to n hats/matches problems?
  A: (1+…+6)/6 = 3.5. The hat-check / two-deck-matches problems all give
     expected count = n·(1/n) = 1 by the same indicator argument.

## Day 07 — Variance, LOTUS, and Conditional Expectation
- Q: State the workhorse formula for variance and what σ is.
  A: Var(X) = E[X²] − E[X]² (mean of the square minus square of the mean).
     σ = √Var(X) puts spread back in X's units — desks call it "vol."

- Q: What is Var(aX + b) in terms of Var(X)?
  A: a²·Var(X). The shift b drops out (slides without spreading); scaling by a
     hits variance as a². So Var(2X+5) = 4·Var(X).

- Q: When do variances add, and what's the catch vs expectation?
  A: Var(X+Y) = Var(X) + Var(Y) only if X,Y are independent (else +2Cov term).
     Expectation always adds; variance needs independence.

- Q: What is LOTUS and what do you use it for?
  A: Law Of The Unconscious Statistician: E[g(X)] = Σ g(x)p(x) — take E of a
     function of X without finding its distribution. That's how you get E[X²].

- Q: State the tower law and what kind of puzzle it cracks.
  A: E[X] = E[E[X|Y]] — average over the conditional averages. It prices any
     "you may choose / then something random happens" (reroll/retry) game.

- Q: Roll a d6, may reroll once — value under optimal play? And Var of a d6?
  A: Keep iff first > 3.5 (i.e. 4,5,6): EV = ½·(4+5+6)/3 + ½·3.5 = 4.25.
     Var(d6) = 35/12 ≈ 2.9167. Expected rolls to a 6 = 1/p = 6.
