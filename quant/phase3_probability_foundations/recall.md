# Recall — Phase 3: Probability Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase3_probability_foundations`.

## Day 04 — Probability Basics: Sample Spaces, Independence, Conditioning
- Q: What's the first thing to nail on any probability question, and the base formula?
  A: Build a correct sample space Ω of equally-likely outcomes; then
     probability = favorable / total, i.e. just counting.

- Q: State the complement and union rules.
  A: P(not A) = 1 − P(A) (fast path for "at least one"). Union:
     P(A∪B) = P(A) + P(B) − P(A∩B) — subtract the double-count.

- Q: What exactly does independence require, and is it a default?
  A: A ⟂ B iff P(A∩B) = P(A)·P(B). It's an assumption you justify, not a
     default — dependent events are the trap.

- Q: Define conditional probability and what conditioning does to Ω.
  A: P(A|B) = P(A∩B)/P(B). Conditioning shrinks the sample space to B.
     Note P(A|B) ≠ P(B|A) in general (prosecutor's fallacy).

- Q: State the law of total probability and when you reach for it.
  A: Partition Ω into cases B₁..Bₙ: P(A) = Σ P(A|Bᵢ)P(Bᵢ). Use it for
     two-stage problems ("first something random, then conditional on it…").

- Q: Two children, at least one is a boy — P(both boys)? Why not 1/2?
  A: 1/3. Sample space {BB,BG,GB,GG}; the condition removes only GG, leaving
     3 equally-likely, 1 of which is BB.

## Day 05 — Bayes' Theorem: Updating Beliefs on Evidence
- Q: State Bayes' theorem in the posterior = likelihood·prior/evidence form.
  A: P(H|E) = P(E|H)·P(H) / P(E), where the evidence
     P(E) = P(E|H)P(H) + P(E|¬H)P(¬H) by total probability.

- Q: Disease in 1/1000, test 99% accurate, you test positive — roughly P(sick)? Why so low?
  A: ≈ 9%. The base-rate fallacy: the ~999 healthy people generate ~10 false
     positives that swamp the ~1 true positive. The prior dominates when rare.

- Q: What's the interview-friendly technique that sidesteps the Bayes formula and the intuition trap?
  A: Natural frequencies: imagine 100,000 people, flow them through the tree,
     and count true vs false positives. P(sick|+) = TP / (TP + FP).

- Q: Monty Hall — switch or stay, and what's the win probability? Why?
  A: Switch; win 2/3. The host's choice is EVIDENCE — not independent of where
     the car is — so it updates your belief on the unopened door.
