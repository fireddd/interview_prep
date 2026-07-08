"""
Day 7: Variance, LOTUS, and Conditional Expectation
===================================================

Expected value tells you the center; **variance** tells you the spread — how far
outcomes typically land from that center. It is the average squared deviation:

    Var(X) = E[(X − E[X])²] = E[X²] − E[X]²      (the second form is the workhorse)

The second identity ("mean of the square minus square of the mean") is how you
actually compute it: get E[X²] and E[X] separately, subtract. Variance has
squared units; the **standard deviation** σ = √Var(X) puts you back in the units
of X and is what desks quote as "vol."

Two scaling rules you must have reflexively:

  - **Affine shift:** Var(aX + b) = a² Var(X). Adding a constant b slides the
    distribution without changing its spread (so b drops out); scaling by a
    stretches deviations by a, and variance by a². Hence σ(aX+b) = |a|·σ(X).
  - **Independent sums add variance:** if X and Y are independent,
    Var(X + Y) = Var(X) + Var(Y). (Unlike expectation, this one *needs*
    independence — in general there is a +2·Cov(X,Y) cross term.)

**LOTUS** — the Law Of The Unconscious Statistician — lets you take the
expectation of a *function* of X without first finding the distribution of that
function:

    E[g(X)] = Σ g(x) · p(x).

That is exactly how you get E[X²] (use g(x) = x²) to feed the variance formula.

**Conditional expectation** E[X | Y] is the expected value of X once you know Y —
itself a random variable (it depends on which Y you got). The **tower law** (a.k.a.
law of total / iterated expectation) collapses it back:

    E[X] = E[ E[X | Y] ].

Read it as: average over all the conditional averages, weighted by how likely
each condition is. This is the engine behind almost every "you may choose / then
something random happens" puzzle. Two classics:

  - **Reroll a die once.** Roll a fair d6; after seeing it you may keep it or
    reroll and must keep the second roll. Optimal play: keep iff the first roll
    beats the EV of rerolling, which is 3.5 — so keep 4, 5, 6; reroll 1, 2, 3.
    Condition on the first roll:
        EV = P(keep)·E[kept] + P(reroll)·E[fresh roll]
           = (3/6)·(4+5+6)/3 + (3/6)·3.5 = (1/2)·5 + (1/2)·3.5 = **4.25**.
  - **Expected rolls to see a 6.** Each roll is a 6 with probability p = 1/6,
    independently. Let N be the number of rolls. Condition on the first roll:
    with prob 1/6 you are done in 1; with prob 5/6 you "waste" one roll and start
    over, so E[N] = 1 + (5/6)·E[N] ⇒ E[N] = 1/p = **6**. (A geometric variable
    with success prob p has mean 1/p.)

What you will be able to do after this lesson:
    - Compute Var(X) and σ via E[X²] − E[X]², and apply the a²/independence rules.
    - Use LOTUS to take E of a function of X.
    - Use the tower law to price "reroll / retry" games by conditioning.

Interview checkpoints:
    - "Variance of a single fair die roll?" (35/12 ≈ 2.9167)
    - "Roll a die; you may reroll once — what's it worth?" (4.25)
    - "Expected number of rolls to get a 6?" (6)
    - "Var(2X+5) in terms of Var(X)?" (4·Var(X))
"""

import random
from fractions import Fraction


def expected_value(outcomes):
    """E[X] = Σ value · prob.  outcomes: iterable of (value, prob) pairs."""
    return sum(v * p for v, p in outcomes)


def variance(outcomes):
    """Var(X) = E[X²] − E[X]², via LOTUS on g(x)=x². Exact with Fractions."""
    ex = expected_value(outcomes)
    ex2 = expected_value([(v * v, p) for v, p in outcomes])
    return ex2 - ex * ex


def die_distribution(sides=6):
    """Uniform (face, prob) list for a fair die."""
    return [(face, Fraction(1, sides)) for face in range(1, sides + 1)]


def reroll_die_ev():
    """
    Exact EV of the reroll-once game, playing optimally (reroll iff first < 3.5).
    Returns a Fraction (== 17/4 == 4.25).
    """
    fresh = expected_value(die_distribution(6))          # 7/2 = 3.5
    ev = Fraction(0)
    for first in range(1, 7):
        keep_value = max(Fraction(first), fresh)         # keep iff first > 3.5
        ev += Fraction(1, 6) * keep_value
    return ev


def demo_die_variance():
    print("Demo 1: variance of a fair die via E[X²] − E[X]²")
    dist = die_distribution(6)
    ex = expected_value(dist)
    ex2 = expected_value([(v * v, p) for v, p in dist])
    var = variance(dist)
    print(f"  E[X]  = {ex} = {float(ex)}")
    print(f"  E[X²] = {ex2} = {float(ex2)}")
    print(f"  Var   = E[X²] - E[X]² = {ex2} - {ex*ex} = {var} = {float(var):.4f}")
    status = "OK" if var == Fraction(35, 12) else "WRONG"
    print(f"  [{status}] equals 35/12 ≈ 2.9167")


def demo_scaling_rules():
    print("Demo 2: Var(aX+b) = a² Var(X)  (b shifts, so it drops out)")
    dist = die_distribution(6)
    base = variance(dist)
    a, b = 2, 5
    scaled = [(a * v + b, p) for v, p in dist]
    got = variance(scaled)
    expect = a * a * base
    print(f"  Var(X)      = {base}")
    print(f"  Var(2X+5)   = {got}  (built by transforming outcomes)")
    print(f"  a²·Var(X)   = {a*a}·{base} = {expect}")
    status = "OK" if got == expect else "WRONG"
    print(f"  [{status}] the +5 shift changed nothing; the ×2 gave a factor 4")


def demo_independent_sum_variance():
    print("Demo 3: independent sums add variance — Var(X+Y) = Var(X)+Var(Y)")
    dist = die_distribution(6)
    per_die = variance(dist)
    # Build the exact distribution of the sum of two independent dice (36 pairs).
    sum_dist = [(a + b, Fraction(1, 36)) for a in range(1, 7) for b in range(1, 7)]
    got = variance(sum_dist)
    expect = per_die + per_die
    print(f"  Var(one die)      = {per_die}")
    print(f"  Var(sum of two)   = {got}  (exact over 36 outcomes)")
    print(f"  Var(X)+Var(Y)     = {expect}")
    status = "OK" if got == expect else "WRONG"
    print(f"  [{status}] variances added because the dice are independent")


def demo_reroll_tower_law():
    print("Demo 4: reroll-once die via the tower law E[X]=E[E[X|first roll]]")
    exact = reroll_die_ev()
    print(f"  Condition on first roll; keep iff first > 3.5 (i.e. 4,5,6):")
    print(f"    EV = 1/2·(4+5+6)/3 + 1/2·3.5 = 1/2·5 + 1/2·3.5 = {exact} = {float(exact)}")
    # Monte Carlo cross-check with a seeded RNG for determinism.
    rng = random.Random(20240607)
    trials = 400_000
    total = 0
    for _ in range(trials):
        first = rng.randint(1, 6)
        result = first if first > 3.5 else rng.randint(1, 6)
        total += result
    mc = total / trials
    print(f"  Monte Carlo ({trials:,} plays, seeded): {mc:.4f}")
    ok_exact = exact == Fraction(17, 4)
    ok_mc = abs(mc - 4.25) < 0.02
    status = "OK" if ok_exact and ok_mc else "WRONG"
    print(f"  [{status}] exact = 4.25 and Monte Carlo agrees within tolerance")


def demo_expected_rolls_to_six():
    print("Demo 5: expected rolls to see a 6 — geometric mean 1/p = 6")
    print("  Tower law: E[N] = 1 + (5/6)·E[N]  ⇒  E[N] = 6.")
    rng = random.Random(19937)
    trials = 200_000
    total = 0
    for _ in range(trials):
        rolls = 1
        while rng.randint(1, 6) != 6:
            rolls += 1
        total += rolls
    mc = total / trials
    print(f"  Monte Carlo ({trials:,} runs, seeded): {mc:.4f}")
    status = "OK" if abs(mc - 6.0) < 0.05 else "WRONG"
    print(f"  [{status}] converges to 6")


if __name__ == "__main__":
    print("Day 7: Variance, LOTUS, and Conditional Expectation")
    print("=" * 72)
    demo_die_variance(); print()
    demo_scaling_rules(); print()
    demo_independent_sum_variance(); print()
    demo_reroll_tower_law(); print()
    demo_expected_rolls_to_six()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Var(X)=E[X²]−E[X]²; σ=√Var puts spread back in X's units ("vol").
  2. Var(aX+b)=a²Var(X): shifts don't matter, scale hits variance as a².
  3. Independent sums add variance (needs independence); expectation always adds.
  4. LOTUS: E[g(X)]=Σg(x)p(x) — that's how you get E[X²].
  5. Tower law E[X]=E[E[X|Y]] prices 'reroll/retry' games by conditioning.
     Reroll-once die = 4.25; expected rolls to a 6 = 1/p = 6.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Law of total expectation" — the tower law E[X]=E[E[X|Y]] that
#   prices reroll/retry games —
#   https://en.wikipedia.org/wiki/Law_of_total_expectation
# - Wikipedia, "Law of the unconscious statistician" — E[g(X)]=sum g(x)p(x),
#   how you get E[X^2] for variance —
#   https://en.wikipedia.org/wiki/Law_of_the_unconscious_statistician
# - Wikipedia, "Variance" — Var(X)=E[X^2]-E[X]^2, the a^2 scaling rule, and
#   independent-sum additivity — https://en.wikipedia.org/wiki/Variance
# =============================================================================
