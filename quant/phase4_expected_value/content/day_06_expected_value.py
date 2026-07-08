"""
Day 6: Expected Value — Definition, Linearity, and Indicators
=============================================================

The expected value E[X] of a random variable is the probability-weighted average
of its outcomes:

    E[X] = Σ x · p(x)      (sum over every value x that X can take)

It is the "fair price" of a random payoff — the long-run average you converge to
if you play forever. On a trading desk this *is* the job: pay less than E[value],
sell for more, and repeat. Everything else is variance management.

The single most powerful fact in this entire phase:

  **Linearity of expectation:**  E[X + Y] = E[X] + E[Y].

This holds *always* — for any X and Y, dependent or independent, correlated or
not. You never need a joint distribution, never need independence, never need the
variables to be "nice." This is the interview weapon: when a problem asks for an
expected count or an expected total, decompose it into a sum of simpler pieces
and add up their expectations, ignoring all the messy dependence between them.

The cleanest way to exploit linearity is the **indicator random variable**. For
an event A, define 1_A = 1 if A happens, else 0. Then:

    E[1_A] = 1·P(A) + 0·(1 − P(A)) = P(A).

So the expected number of events that occur, out of A_1..A_n, is just the sum of
their probabilities — even when the events overlap or depend on each other:

    E[Σ 1_{A_i}] = Σ E[1_{A_i}] = Σ P(A_i).

Two classics fall straight out of this:

  - **Fixed points of a random permutation.** Shuffle n cards; how many land in
    their original position? Let A_i = "card i is fixed." P(A_i) = 1/n (by
    symmetry, card i is equally likely in any of n slots). Expected fixed points
    = n · (1/n) = **1**, for *every* n. No inclusion-exclusion needed.
  - **Expected matches.** Two shuffled decks dealt in parallel; expected number
    of positions where the cards agree = n · (1/n) = 1 by the identical argument.

Notice the dependence you got to ignore: whether card 1 is fixed changes the odds
for card 2, but linearity does not care. That is the whole trick.

What you will be able to do after this lesson:
    - Compute E[X] for a discrete payoff by weighting outcomes.
    - Price simple games and bets by their expected value.
    - Use linearity + indicators to get expected counts without a joint law.

Interview checkpoints:
    - "EV of one roll of a fair die?" (3.5)
    - "Shuffle a deck; expected number of cards in their original position?" (1)
    - "n people throw their hats in a pile and grab one at random; expected number
       who get their own hat back?" (1 — same indicator argument)
    - "Roll two dice; expected value of the sum?" (7, by linearity: 3.5 + 3.5)
"""

from fractions import Fraction
from itertools import permutations


def expected_value(outcomes):
    """
    E[X] = Σ value · prob.  outcomes: iterable of (value, prob) pairs.
    Works with floats or Fractions.
    """
    return sum(v * p for v, p in outcomes)


def die_ev(sides=6):
    """Expected value of one fair die with `sides` faces, exact as a Fraction."""
    return expected_value([(face, Fraction(1, sides)) for face in range(1, sides + 1)])


def expected_fixed_points_bruteforce(n):
    """
    Brute-force average number of fixed points over ALL n! permutations.
    A fixed point is a position i where perm[i] == i. Returns a Fraction.
    """
    total_fixed = 0
    count = 0
    for perm in permutations(range(n)):
        total_fixed += sum(1 for i, v in enumerate(perm) if v == i)
        count += 1
    return Fraction(total_fixed, count)


def demo_die_ev():
    print("Demo 1: expected value of a fair die = Σ face · (1/6)")
    ev = die_ev(6)
    print(f"  E[d6] = (1+2+3+4+5+6)/6 = {ev} = {float(ev)}")
    status = "OK" if ev == Fraction(7, 2) else "WRONG"
    print(f"  [{status}] equals 3.5")


def demo_linearity_sum_of_dice():
    print("Demo 2: linearity — E[sum of two dice] without touching the joint law")
    # E[X1 + X2] = E[X1] + E[X2] = 3.5 + 3.5 = 7, even though we could also
    # brute-force all 36 outcomes. Confirm the two routes agree.
    by_linearity = die_ev(6) + die_ev(6)
    # Brute force over the 36 equally-likely (a, b) pairs:
    brute = expected_value([(a + b, Fraction(1, 36))
                            for a in range(1, 7) for b in range(1, 7)])
    print(f"  linearity: 3.5 + 3.5 = {by_linearity} = {float(by_linearity)}")
    print(f"  brute 36 : {brute} = {float(brute)}")
    status = "OK" if by_linearity == brute == Fraction(7, 1) else "WRONG"
    print(f"  [{status}] both give 7")


def demo_indicator_fixed_points():
    print("Demo 3: indicators — expected fixed points of a random permutation = 1")
    print("  Claim: E[fixed points] = n · (1/n) = 1 for every n. Brute-force check:")
    all_ok = True
    for n in range(1, 8):
        avg = expected_fixed_points_bruteforce(n)
        ok = (avg == Fraction(1, 1))
        all_ok = all_ok and ok
        print(f"    n={n}: avg over {_fact(n):>5} perms = {avg}   "
              f"[{'OK' if ok else 'WRONG'}]")
    print(f"  [{'OK' if all_ok else 'WRONG'}] every n gives exactly 1")


def demo_indicator_matches():
    print("Demo 4: expected matches between two shuffled decks (hat-check problem)")
    # Deck A is fixed as 0..n-1; deck B is every permutation. A "match" at
    # position i means B[i] == i. Expected matches = Σ P(B[i]==i) = n·(1/n) = 1.
    n = 6
    total_matches = 0
    perms = 0
    for perm in permutations(range(n)):
        total_matches += sum(1 for i, v in enumerate(perm) if v == i)
        perms += 1
    avg = Fraction(total_matches, perms)
    print(f"  n={n}: E[matches] = {avg}  (theory: n·1/n = 1)")
    status = "OK" if avg == Fraction(1, 1) else "WRONG"
    print(f"  [{status}] equals 1 regardless of n")


def _fact(n):
    f = 1
    for k in range(2, n + 1):
        f *= k
    return f


if __name__ == "__main__":
    print("Day 6: Expected Value — Definition, Linearity, and Indicators")
    print("=" * 72)
    demo_die_ev(); print()
    demo_linearity_sum_of_dice(); print()
    demo_indicator_fixed_points(); print()
    demo_indicator_matches()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. E[X] = Σ x·p(x): the probability-weighted average, the fair price.
  2. Linearity E[X+Y]=E[X]+E[Y] ALWAYS holds — no independence required.
     This is the weapon: split an expected total into a sum, then add.
  3. Indicator 1_A has E[1_A]=P(A); so E[Σ1_{A_i}]=ΣP(A_i) even when the
     events overlap or depend on each other.
  4. Expected fixed points of a random permutation = n·(1/n) = 1, for all n.
     Same argument: expected matches / hats returned / coincidences = 1.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Brilliant, "Linearity of Expectation" — the indicator-variable technique
#   for expected counts without a joint law —
#   https://brilliant.org/wiki/linearity-of-expectation/
# - Wikipedia, "Expected value" — the definition E[X]=sum x*p(x) and its core
#   properties — https://en.wikipedia.org/wiki/Expected_value
# - Wikipedia, "Derangement" — the hat-check problem; expected fixed points = 1
#   for every n — https://en.wikipedia.org/wiki/Derangement
# =============================================================================
