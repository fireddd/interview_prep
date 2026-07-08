"""
Day 3: Counting — Permutations, Combinations, and the Big Four
==============================================================

Every probability question is a counting question in disguise: probability =
(favorable outcomes) / (total outcomes), and both are counts. If you can count
cleanly, most "hard" probability puzzles collapse. Interviewers at Optiver, SIG,
and Jane Street lean on four tools:

  1. **Product rule / permutations.** k independent choices with n_i options each
     -> product of n_i. Arrangements of n distinct items = n!. Arrangements of k
     chosen from n where order matters = P(n,k) = n!/(n-k)!.
  2. **Combinations.** Choosing k from n where order does NOT matter =
     C(n,k) = n! / (k!(n-k)!). This is the workhorse. Know Pascal's rule
     C(n,k)=C(n-1,k-1)+C(n-1,k) and symmetry C(n,k)=C(n,n-k).
  3. **Inclusion-Exclusion.** |A ∪ B| = |A| + |B| − |A ∩ B|; for three sets add
     back the triple. Use it whenever "at least one" is easier via its complement
     or via overlaps.
  4. **Stars and bars.** The number of ways to put n identical balls into k
     distinct boxes is C(n+k-1, k-1). This counts non-negative integer solutions
     of x_1+...+x_k = n — surprisingly common ("how many ways to make change /
     distribute contracts").

Plus the **pigeonhole principle**: n items in m boxes with n>m forces some box to
hold ≥ ⌈n/m⌉ items — the tool for "prove two people must share..." puzzles.

The single most useful habit: **count the complement** when "at least one" appears.
P(at least one) = 1 − P(none), and "none" is usually a clean product.

What you will be able to do after this lesson:
    - Choose permutation vs combination correctly (does order matter?).
    - Compute C(n,k) fast and use symmetry to simplify.
    - Apply inclusion-exclusion and complement counting.
    - Recognize stars-and-bars problems.

Interview checkpoints:
    - "How many 5-card poker hands are there?"  (C(52,5) = 2,598,960)
    - "How many ways to seat 8 people at a round table?"  ((8-1)! = 5040)
    - "How many ways to distribute 10 identical shares among 4 desks?"
      (stars & bars: C(13,3) = 286)
    - "In a room of 23, probability two share a birthday?" (complement, ~50.7%)
"""

from itertools import permutations, combinations
from math import comb, factorial, perm


def n_permutations(n, k):
    """Ordered selections of k from n: n!/(n-k)!."""
    return perm(n, k)


def n_combinations(n, k):
    """Unordered selections of k from n: C(n,k)."""
    return comb(n, k)


def inclusion_exclusion_two(size_a, size_b, size_both):
    """|A ∪ B| = |A| + |B| − |A ∩ B|."""
    return size_a + size_b - size_both


def stars_and_bars(n, k):
    """Non-negative integer solutions of x_1+...+x_k = n: C(n+k-1, k-1)."""
    return comb(n + k - 1, k - 1)


def birthday_collision_prob(people, days=365):
    """P(at least two share a birthday) = 1 - P(all distinct)."""
    p_all_distinct = 1.0
    for i in range(people):
        p_all_distinct *= (days - i) / days
    return 1 - p_all_distinct


def demo_perm_vs_comb():
    print("Demo 1: order matters (permutation) vs not (combination)")
    # Verify formulas against brute-force enumeration on a small set.
    items = "ABCDE"
    k = 3
    brute_perm = len(list(permutations(items, k)))
    brute_comb = len(list(combinations(items, k)))
    print(f"  P(5,3) formula={n_permutations(5,3)} brute={brute_perm} "
          f"[{'OK' if n_permutations(5,3)==brute_perm else 'WRONG'}]")
    print(f"  C(5,3) formula={n_combinations(5,3)} brute={brute_comb} "
          f"[{'OK' if n_combinations(5,3)==brute_comb else 'WRONG'}]")
    print(f"  Poker hands C(52,5) = {n_combinations(52,5):,}")
    print(f"  Round table of 8 = (8-1)! = {factorial(7):,}")


def demo_symmetry_pascal():
    print("Demo 2: symmetry and Pascal's rule")
    print(f"  C(10,3)={comb(10,3)} == C(10,7)={comb(10,7)} "
          f"[{'OK' if comb(10,3)==comb(10,7) else 'WRONG'}]")
    lhs = comb(10, 3)
    rhs = comb(9, 2) + comb(9, 3)
    print(f"  Pascal: C(10,3)={lhs} == C(9,2)+C(9,3)={rhs} "
          f"[{'OK' if lhs==rhs else 'WRONG'}]")


def demo_inclusion_exclusion():
    print("Demo 3: inclusion-exclusion — multiples of 3 or 5 in 1..100")
    mult3 = 100 // 3
    mult5 = 100 // 5
    mult15 = 100 // 15
    got = inclusion_exclusion_two(mult3, mult5, mult15)
    brute = sum(1 for x in range(1, 101) if x % 3 == 0 or x % 5 == 0)
    print(f"  |div3|+|div5|-|div15| = {mult3}+{mult5}-{mult15} = {got}  "
          f"brute={brute} [{'OK' if got==brute else 'WRONG'}]")


def demo_stars_and_bars():
    print("Demo 4: stars & bars — distribute identical items into distinct boxes")
    n, k = 10, 4
    got = stars_and_bars(n, k)
    # brute: count nonneg integer solutions of x1+x2+x3+x4 = 10
    brute = sum(1 for a in range(n + 1) for b in range(n + 1 - a)
                for c in range(n + 1 - a - b))
    print(f"  10 identical shares -> 4 desks = C(13,3) = {got}  "
          f"brute={brute} [{'OK' if got==brute else 'WRONG'}]")


def demo_birthday():
    print("Demo 5: the birthday paradox (complement counting)")
    for ppl in [23, 30, 50]:
        print(f"  {ppl} people: P(some collision) = {birthday_collision_prob(ppl):.3f}")
    print("  Lesson: 'at least one' -> compute 1 - P(none).")


if __name__ == "__main__":
    print("Day 3: Counting — Permutations, Combinations, and the Big Four")
    print("=" * 72)
    demo_perm_vs_comb(); print()
    demo_symmetry_pascal(); print()
    demo_inclusion_exclusion(); print()
    demo_stars_and_bars(); print()
    demo_birthday()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Probability = favorable / total; both are counts. Count well, win.
  2. Order matters -> permutation P(n,k)=n!/(n-k)!; not -> combination C(n,k).
  3. Know C(n,k) symmetry and Pascal's rule; C(52,5)=2,598,960 by heart.
  4. 'At least one' -> complement: 1 - P(none). Birthday paradox: 23 -> ~50.7%.
  5. Inclusion-exclusion for overlaps; stars & bars C(n+k-1,k-1) for identical
     items into distinct boxes.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Stars and bars (combinatorics)" — the C(n+k-1, k-1) count for
#   identical items into distinct boxes, with proofs —
#   https://en.wikipedia.org/wiki/Stars_and_bars_(combinatorics)
# - Wikipedia, "Birthday problem" — complement counting behind the 23-people
#   ~50.7% result — https://en.wikipedia.org/wiki/Birthday_problem
# - Wikipedia, "Inclusion-exclusion principle" — the union-of-overlaps formula
#   and its n-set generalization —
#   https://en.wikipedia.org/wiki/Inclusion%E2%80%93exclusion_principle
# - Blitzstein & Hwang, "Introduction to Probability," ch. 1 (Probability and
#   counting) — free PDF — http://probabilitybook.net/
# =============================================================================
