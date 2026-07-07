# Recall — Phase 7: Brainteasers & Games

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase7_brainteasers_games`.

## Day 12 — Brainteasers: The Techniques That Crack Them
- Q: Name the five reusable brainteaser techniques.
  A: (1) Invariants — a quantity the process can't change; (2) Symmetry —
     equal-by-symmetry outcomes; (3) Casework — disjoint exhaustive cases;
     (4) Working backwards — reason from the goal (DP/minimax); (5) Parity —
     track odd/even or mod k.

- Q: Three ants on a triangle each walk a random edge — P(no collision)? Technique?
  A: 1/4. Symmetry: they avoid all collisions iff all go clockwise or all
     counter-clockwise → 2 of 2³ = 8 direction assignments.

- Q: Break a stick at two random points — P(the pieces form a triangle)? Technique?
  A: 1/4. Casework/geometry: a triangle exists iff no piece exceeds 1/2; the
     favorable region on the unit square has area 1/4.

- Q: 100 lockers toggled by each person's divisors — which stay open? Technique?
  A: The perfect squares (1,4,9,…,100 → 10 lockers). Invariant/divisor parity:
     a locker ends open iff it has an ODD number of divisors, which happens
     only for perfect squares (the middle divisor √L is unpaired).

- Q: Two eggs, 100 floors — worst-case drops to find the breaking floor? Technique?
  A: 14. Working backwards with decreasing gaps: first drop at floor d, then
     +（d−1), +(d−2)… Cover once d(d+1)/2 ≥ 100 ⇒ d = 14 (14·15/2 = 105).

- Q: 12 coins, one fake of unknown heavy/light — why exactly 3 weighings? Technique?
  A: Information counting: each weighing has 3 outcomes (3^w signals); n coins
     give 2n hypotheses. Need 3^w ≥ 2n; for w=3, 27 ≥ 2·12 = 24, so 12 fit.

## Day 13 — The Kelly Criterion & Betting / Game Theory
- Q: State the Kelly fraction and how to read its parts.
  A: f* = (p·b − q)/b = p − (1−p)/b, where b = net odds, p = win prob,
     q = 1−p. The numerator (p·b − q) is the EDGE; dividing by odds b turns
     edge into the growth-optimal stake fraction.

- Q: 60% edge on an even-money bet — what fraction of bankroll do you wager?
  A: f* = 0.6 − 0.4/1 = 0.20 → bet 20% of bankroll.

- Q: What does Kelly actually maximize, and why not just maximize expected wealth?
  A: It maximizes long-run exponential growth = E[log(wealth)], i.e. the
     median/typical outcome — robust to the fat right tail that inflates mean
     wealth on a few lucky paths.

- Q: Why is over-betting punished, and what happens at 2× Kelly?
  A: g(f) is concave with one peak at f*. Over-betting lowers growth and
     sharply raises drawdowns/ruin; at f = 2f* growth falls back to ZERO —
     huge risk for no gain. The over-betting penalty ≫ under-betting penalty.

- Q: What is half-Kelly and why is fractional Kelly standard practice?
  A: Bet f*/2. Because g is flat near its peak, it captures ~3/4 of the growth
     for ~1/2 the volatility. Real edges are estimated, not known, so desks
     under-bet deliberately.

- Q: In a 2-player zero-sum game, what is the "value," and Matching Pennies' value?
  A: Value = maximin = minimax (von Neumann): what each side guarantees under
     optimal mixed play. Matching Pennies = 0 with 50/50 mixing; any deviation
     is punished, just like over-betting.
