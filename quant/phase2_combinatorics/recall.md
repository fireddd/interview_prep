# Recall — Phase 2: Combinatorics

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase2_combinatorics`.

## Day 03 — Counting: Permutations, Combinations, and the Big Four
- Q: How do you decide between a permutation and a combination?
  A: Does order matter? Yes → permutation P(n,k) = n!/(n−k)!. No →
     combination C(n,k) = n!/(k!(n−k)!). Combinations are the workhorse.

- Q: State the two C(n,k) identities you should use to simplify, and the value of C(52,5).
  A: Symmetry C(n,k) = C(n,n−k), and Pascal's rule
     C(n,k) = C(n−1,k−1) + C(n−1,k). C(52,5) = 2,598,960 (poker hands).

- Q: What's the go-to move when a problem says "at least one"?
  A: Complement: P(at least one) = 1 − P(none), and "none" is usually a clean
     product. Birthday paradox: 23 people → 1 − ∏(365−i)/365 ≈ 50.7%.

- Q: State inclusion-exclusion for two (and mention three) sets.
  A: |A∪B| = |A| + |B| − |A∩B|. For three sets, add the singles, subtract the
     pairwise overlaps, add back the triple intersection.

- Q: What's the stars-and-bars formula and what does it count?
  A: C(n+k−1, k−1) = number of ways to put n identical items into k distinct
     boxes = non-negative integer solutions of x₁+…+x_k = n.
     10 shares → 4 desks = C(13,3) = 286.

- Q: How many ways to seat 8 people at a round table, and why not 8!?
  A: (8−1)! = 5040. Fix one person to kill rotational symmetry; the rest
     arrange in (n−1)! ways.
