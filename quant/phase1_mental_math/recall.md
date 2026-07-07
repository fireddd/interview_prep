# Recall — Phase 1: Mental Math

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase1_mental_math`.

## Day 01 — The Mental-Arithmetic Toolkit
- Q: What's the fast way to multiply a symmetric pair like 47 × 53?
  A: Difference of squares: a·b = (avg)² − (half-diff)². 47×53 =
     50² − 3² = 2500 − 9 = 2491. Needs a,b same parity so the halves
     are integers.

- Q: How do you square a two-digit number near 50, e.g. 57²?
  A: (50 + d)² = 2500 + 100d + d². 57² = 2500 + 700 + 49 = 3249.
     Works for d negative too (43² = 2500 − 700 + 9 = 1849).

- Q: How do you square a number ending in 5, e.g. 85²?
  A: (10a + 5)² = 100·a·(a+1) + 25 — prefix is a(a+1), suffix always 25.
     85² = 100·8·9 + 25 = 7225. Instant for any *5.

- Q: What's the square-near-100 formula, e.g. 97²?
  A: (100 + d)² = 10000 + 200d + d². 97² = 10000 − 600 + 9 = 9409.

- Q: Give the quick rules for ×5, ×9, ×11, ×25.
  A: ×5 = ×10 ÷ 2; ×9 = ×10 − n; ×11 = ×10 + n (2-digit ab → middle digit a+b
     with carry); ×25 = ×100 ÷ 4. E.g. 36×25 = 3600/4 = 900.

- Q: What's the base/anchor method for products near a round number, e.g. 98×97?
  A: a·b = anchor·(a + (b−anchor)) + (a−anchor)(b−anchor).
     98×97 = 100·(98−3) + (−2)(−3) = 9500 + 6 = 9506.

## Day 02 — Estimation & Trading Number Sense
- Q: What identity turns a hard percentage like 16% of 25 into an easy one?
  A: x% of y = y% of x. Flip to the easy side: 16% of 25 = 25% of 16 = 4.

- Q: How do you take any percentage of a number in your head, e.g. 17% of 300?
  A: Build it from 10% / 5% / 1% pieces (anchor + adjust). 17% of 300 =
     10%→30, 5%→15, 2%→6 ⇒ 51.

- Q: What's the trick to convert 7/16 to a decimal fast?
  A: Halve a known eighth: 7/16 = half of 7/8 = half of 0.875 = 0.4375.
     Know the fraction table (halves..sixteenths, thirds) cold.

- Q: How do you compute the dollar value of one tick, and PnL from a move?
  A: Tick value = tick size × contract multiplier (ES: 0.25 × $50 = $12.50).
     PnL = (ticks moved) × tick value × qty.

- Q: How many basis points is a move from 100.00 to 100.05?
  A: 1 bp = 0.01% = 1/10000, so bps = (change/base)·10000 =
     (0.05/100)·10000 = 5 bps.

- Q: What's the disciplined method for a Fermi estimate?
  A: Break the quantity into a product of factors you can each guess to one
     significant figure, multiply, and trust that over/under errors cancel.
     Defend the order of magnitude, not the last digit.
