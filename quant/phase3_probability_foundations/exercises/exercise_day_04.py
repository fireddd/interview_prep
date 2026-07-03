"""
Exercise -- Phase 3: Probability Foundations (Days 4-5)
======================================================

Study content/day_04_probability_basics.py and content/day_05_bayes.py first,
then implement the reference functions.

QUIZ (5 MCQs)
--------------
Q1: P(A | B) is defined as:
    a) P(A) * P(B)   b) P(A ∩ B) / P(B)   c) P(A ∪ B) / P(B)   d) P(B) / P(A)

Q2: A family has two children; you're told at least one is a boy. P(both boys)?
    a) 1/2   b) 1/3   c) 1/4   d) 2/3
    (Sample space BB,BG,GB,GG; condition removes GG.)

Q3: Disease affects 1/1000. Test is 99% accurate both ways. You test positive.
    P(actually sick) is closest to:
    a) 99%   b) 50%   c) 9%   d) 1%

Q4: Events A and B are independent iff:
    a) P(A ∪ B) = P(A) + P(B)
    b) P(A ∩ B) = P(A) * P(B)
    c) P(A | B) = P(B | A)
    d) they cannot both occur

Q5: In Monty Hall (3 doors, host opens a goat, you may switch), switching wins:
    a) 1/2   b) 1/3   c) 2/3   d) 3/4

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=c


EXERCISES
---------
1. solution_conditional(p_a_and_b, p_b): return P(A|B) = P(A∩B)/P(B).

2. solution_bayes(prior, likelihood, false_positive_rate): posterior P(H|E) with
   evidence = likelihood*prior + false_positive_rate*(1-prior).

3. solution_two_child_both_boys(): return P(both boys | at least one boy) = 1/3,
   computed by enumerating the sample space {BB,BG,GB,GG} (do NOT hardcode 1/3;
   derive it by counting).
"""

from itertools import product
from fractions import Fraction

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 15 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_conditional(p_a_and_b, p_b):
    """TODO: P(A∩B)/P(B)."""
    pass


def exercise_bayes(prior, likelihood, false_positive_rate):
    """TODO: likelihood*prior / (likelihood*prior + fpr*(1-prior))."""
    pass


def exercise_two_child_both_boys():
    """TODO: enumerate {BB,BG,GB,GG}, condition on >=1 boy, count both-boys."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_conditional(p_a_and_b, p_b):
    return p_a_and_b / p_b


def solution_bayes(prior, likelihood, false_positive_rate):
    evidence = likelihood * prior + false_positive_rate * (1 - prior)
    return likelihood * prior / evidence


def solution_two_child_both_boys():
    space = list(product("BG", repeat=2))
    at_least_one_boy = [o for o in space if "B" in o]
    both = [o for o in at_least_one_boy if o == ("B", "B")]
    return Fraction(len(both), len(at_least_one_boy))


def _tests():
    assert solution_conditional(Fraction(1, 8), Fraction(1, 2)) == Fraction(1, 4)

    p = solution_bayes(0.001, 0.99, 0.01)
    assert abs(p - 0.09016393) < 1e-6, p

    assert solution_two_child_both_boys() == Fraction(1, 3)
    print("All tests passed.")


if __name__ == "__main__":
    _tests()
