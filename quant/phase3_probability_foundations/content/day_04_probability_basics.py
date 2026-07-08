"""
Day 4: Probability Basics — Sample Spaces, Independence, Conditioning
====================================================================

Probability is bookkeeping over a sample space Ω (the set of all equally-likely
outcomes). Get the sample space right and the rest is arithmetic. The rules you
need reflexively:

  - **Complement:** P(not A) = 1 − P(A). Reach for this whenever "at least one"
    appears — it is almost always the fast path.
  - **Union:** P(A ∪ B) = P(A) + P(B) − P(A ∩ B). Subtract the double-count.
  - **Independence:** A and B are independent iff P(A ∩ B) = P(A)·P(B).
    Independence is an *assumption you justify*, not a default — dependent events
    are the ones interviewers use to trap you.
  - **Conditional probability:** P(A | B) = P(A ∩ B) / P(B). "Given that B
    happened, how likely is A?" Conditioning *shrinks the sample space* to B.

The classic trap is confusing P(A|B) with P(B|A) — the prosecutor's fallacy. They
are related by Bayes (next lesson) but are not equal. A test that is "99%
accurate" does not mean a positive result is 99% likely to be a true positive;
that depends on the base rate.

The most useful problem-solving move after the complement is the **law of total
probability**: partition Ω into cases B_1..B_n and sum
P(A) = Σ P(A | B_i) P(B_i). This is how you handle "first something random
happens, then conditional on it, something else."

What you will be able to do after this lesson:
    - Build a correct sample space and compute probabilities by counting.
    - Apply complement, union, independence, and conditioning correctly.
    - Use the law of total probability to split a two-stage problem.

Interview checkpoints:
    - "Two dice. P(sum = 7)? P(sum ≥ 10)? P(at least one 6)?"
    - "P(A|B) vs P(B|A) — are they the same? When would they be?"
    - "A family has two children, at least one is a boy. P(both boys)?" (1/3)
    - "Draw 2 cards. P(both aces)?"  (4/52 · 3/51 = 1/221)
"""

from itertools import product
from fractions import Fraction


def dice_event_prob(predicate, sides=6, n=2):
    """Exact probability that `predicate(outcome_tuple)` holds for n fair dice."""
    space = list(product(range(1, sides + 1), repeat=n))
    favorable = sum(1 for o in space if predicate(o))
    return Fraction(favorable, len(space))


def prob_union(pa, pb, pab):
    """P(A ∪ B) = P(A) + P(B) − P(A ∩ B)."""
    return pa + pb - pab


def conditional(p_a_and_b, p_b):
    """P(A | B) = P(A ∩ B) / P(B)."""
    return p_a_and_b / p_b


def total_probability(cases):
    """
    Law of total probability. cases: list of (p_case, p_event_given_case).
    Returns Σ p_case * p_event_given_case.
    """
    return sum(pc * pe for pc, pe in cases)


def demo_dice():
    print("Demo 1: two fair dice — build the 36-outcome sample space")
    print(f"  P(sum = 7)  = {dice_event_prob(lambda o: sum(o)==7)}   (6/36)")
    print(f"  P(sum >= 10)= {dice_event_prob(lambda o: sum(o)>=10)}   (6/36)")
    p_at_least_6 = dice_event_prob(lambda o: 6 in o)
    print(f"  P(>=one 6)  = {p_at_least_6}  == 1 - (5/6)^2 = {1 - Fraction(25,36)}")


def demo_complement_union():
    print("Demo 2: complement and union")
    # P(at least one head in 3 flips) = 1 - P(no heads)
    p_no_heads = Fraction(1, 2) ** 3
    print(f"  P(>=1 head in 3 flips) = 1 - (1/2)^3 = {1 - p_no_heads}")
    # A = card is a heart (13/52), B = card is a King (4/52), A∩B = King of hearts
    pa, pb, pab = Fraction(13, 52), Fraction(4, 52), Fraction(1, 52)
    print(f"  P(heart or King) = 13/52 + 4/52 - 1/52 = {prob_union(pa, pb, pab)}")


def demo_conditioning_trap():
    print("Demo 3: conditioning shrinks the sample space (two-child problem)")
    # Two kids, each B/G equally likely: sample space BB, BG, GB, GG.
    space = list(product("BG", repeat=2))
    at_least_one_boy = [o for o in space if "B" in o]
    both_boys = [o for o in at_least_one_boy if o == ("B", "B")]
    print(f"  Given >=1 boy, P(both boys) = {Fraction(len(both_boys), len(at_least_one_boy))}"
          f"  (NOT 1/2 — the condition removes GG only)")
    print(f"  P(A|B) != P(B|A) in general; equal only when P(A)=P(B).")


def demo_total_probability():
    print("Demo 4: law of total probability — two-stage problem")
    # Bag 1 (prob 1/2): 3 red, 1 blue. Bag 2 (prob 1/2): 1 red, 3 blue.
    # Pick a bag at random, then a ball. P(red)?
    p_red = total_probability([
        (Fraction(1, 2), Fraction(3, 4)),   # bag 1 chosen, P(red|bag1)
        (Fraction(1, 2), Fraction(1, 4)),   # bag 2 chosen, P(red|bag2)
    ])
    print(f"  P(red) = 1/2*3/4 + 1/2*1/4 = {p_red}")


if __name__ == "__main__":
    print("Day 4: Probability Basics — Sample Spaces, Independence, Conditioning")
    print("=" * 72)
    demo_dice(); print()
    demo_complement_union(); print()
    demo_conditioning_trap(); print()
    demo_total_probability()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Nail the sample space; probability = favorable/total by counting.
  2. Complement (1 - P(none)) is the fast path for 'at least one'.
  3. Union subtracts the overlap: P(A∪B)=P(A)+P(B)-P(A∩B).
  4. Independence means P(A∩B)=P(A)P(B) — a claim to justify, not assume.
  5. Conditioning shrinks Ω to B: P(A|B)=P(A∩B)/P(B). P(A|B) != P(B|A).
     Two-child problem: given >=1 boy, P(both boys)=1/3, not 1/2.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Law of total probability" — partition Omega into cases and sum
#   P(A|B_i)P(B_i); the engine for two-stage problems —
#   https://en.wikipedia.org/wiki/Law_of_total_probability
# - Wikipedia, "Boy or Girl paradox" — the two-child 1/3-vs-1/2 conditioning
#   trap and why phrasing matters —
#   https://en.wikipedia.org/wiki/Boy_or_Girl_paradox
# - Wikipedia, "Conditional probability" — P(A|B)=P(A∩B)/P(B) and the common
#   fallacies — https://en.wikipedia.org/wiki/Conditional_probability
# - Blitzstein & Hwang, "Introduction to Probability," ch. 2 (Conditional
#   probability) — free PDF — http://probabilitybook.net/
# =============================================================================
