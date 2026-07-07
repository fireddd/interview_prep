# Interview Questions — phase4_expected_value

_Firm-attributed expected-value & variance questions. Decompose with linearity, condition with the tower law, and most of these collapse to one line. Days 6 & 7 prepare these._

- "What's the expected value of one roll of a fair six-sided die?" — Common across all firms (Day 6)
- "You roll a die; you may keep it or reroll once and must keep the second. What's the game worth, and what's your strategy?" — Optiver (Day 7)
- "Shuffle a deck of 52 cards. What's the expected number of cards in their original position?" — Jane Street (Day 6)
- "n people throw their hats in a pile and each grabs one at random. Expected number who get their own hat back?" — SIG (Day 6)
- "Roll two dice. What's the expected value of the sum? Prove it without enumerating 36 outcomes." — IMC (Day 6)
- "What's the variance of a single fair die roll?" — Akuna (Day 7)
- "If Var(X) = 4, what is Var(3X − 7)?" — Five Rings (Day 7)
- "Expected number of rolls of a fair die to see your first 6?" — DRW (Day 7)
- "Explain the St. Petersburg paradox: a fair coin is flipped until the first head on flip k, paying $2^k. What's the fair price? Why won't anyone pay it?" — Jane Street (Day 6)
- "Expected number of coin flips to get HH, and to get HT — are they the same? Why not?" — Citadel Securities (Day 7)
- "You draw cards one at a time from a shuffled deck until the first ace. Expected position of that first ace?" — Jump (Day 6)
- "A stick of length 1 is broken at two uniform random points. Expected length of the middle piece?" — Flow Traders (Day 7)
- "You pay \$1 to roll a die and receive the face value in dollars. What's your expected profit per play?" — Optiver (Day 6)
- "Roll a die repeatedly and sum the values; you stop whenever you like. What stopping rule maximizes expected total, and what's the EV?" — Five Rings (Day 7)
- "Roll a fair die; you may reroll up to twice, keeping the last roll. What's the game worth now?" — IMC (Day 7)
- "In a group of 30 people, what's the expected number of shared-birthday pairs?" — DRW (Day 6)
- "What's the variance of the sum of two fair dice? Why can you add the variances?" — Optiver (Day 7) (independent, so Var adds: 2 · 35/12 = 35/6 ≈ 5.83)
- "Expected number of rolls of a fair die until you've seen all six faces?" — Two Sigma (Day 7) (coupon collector: 6·H₆ = 6(1+½+…+⅙) = 14.7)
- "You roll a die; if it shows k, you then flip k fair coins. Expected number of heads?" — HRT (Day 7) (tower law / Wald: E[N]·½ = 3.5·½ = 1.75)
- "Roll two dice. What's the expected value of the maximum of the two?" — SIG (Day 6) (Σ k·P(max=k) = 161/36 ≈ 4.47)
- "You're paid the square of a single die roll, in dollars. What's the fair price?" — Akuna (Day 7) (LOTUS: E[X²] = 91/6 ≈ 15.17)
- "Let X be the first die and Y the sum of two dice. What's Cov(X, Y)?" — QRT (Day 7) (Y = X + Z, Z independent → Cov = Var(X) = 35/12)
- "Expected number of rolls of a fair die to get two consecutive sixes?" — DRW (Day 7) (condition on state: E = 42)
- "Two envelopes, one holds twice the other. You open one; should you switch to 'double or half my money'? Where's the flaw?" — Jane Street (Day 6) (the naive ½·2X + ½·(X/2) misuses a single X across two different priors)

**Habit to build:** before computing, ask "can I write this as a sum and use linearity (no independence needed)?" and "can I condition on the first step and let the tower law recurse?" Those two moves solve the vast majority of EV puzzles.
