"""
Exercise -- Phase 5: Distributions (Day 8)
==========================================

Study content/day_08_discrete_distributions.py first, then implement the
reference functions.

QUIZ (5 MCQs)
--------------
Q1: You roll a fair die repeatedly. Expected number of rolls to see the first 6?
    a) 6    b) 36    c) 1/6    d) 3
    (Geometric with p=1/6: mean 1/p.)

Q2: The number of heads in 10 fair coin flips follows which distribution?
    a) Poisson(5)    b) Geometric(0.5)    c) Binomial(10, 0.5)    d) Uniform

Q3: For Binomial(n, p), the variance is:
    a) np    b) np(1-p)    c) n p²    d) p(1-p)

Q4: When is Poisson(λ) a good approximation to Binomial(n, p)?
    a) n small, p large             b) n large, p small, with np = λ fixed
    c) whenever p = 0.5             d) never — they are unrelated

Q5: A Poisson random variable has mean 4. Its variance is:
    a) 2    b) 4    c) 16    d) cannot be determined
    (For Poisson, variance = mean = λ.)

ANSWERS: Q1=a, Q2=c, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. solution_binomial_pmf(n, k, p): C(n,k)·p^k·(1-p)^(n-k) as a float (math.comb).

2. solution_poisson_pmf(k, lam): e^(-lam)·lam^k / k! as a float.

3. solution_geometric_expected_trials(p): 1/p, the expected number of trials
   until (and including) the first success.
"""

import math

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 15 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_binomial_pmf(n, k, p):
    """TODO: math.comb(n, k) * p**k * (1 - p)**(n - k)."""
    pass


def exercise_poisson_pmf(k, lam):
    """TODO: math.exp(-lam) * lam**k / math.factorial(k)."""
    pass


def exercise_geometric_expected_trials(p):
    """TODO: 1 / p."""
    pass


# #####################################################################
# ##########################  SOLUTIONS BELOW  ########################
# #####################################################################


def solution_binomial_pmf(n, k, p):
    return float(math.comb(n, k) * p ** k * (1 - p) ** (n - k))


def solution_poisson_pmf(k, lam):
    return float(math.exp(-lam) * lam ** k / math.factorial(k))


def solution_geometric_expected_trials(p):
    return 1 / p


def _tests():
    # Binomial: exactly one head in two fair flips = 2 * 0.5 * 0.5 = 0.5.
    assert abs(solution_binomial_pmf(2, 1, 0.5) - 0.5) < 1e-12
    # All heads in 3 fair flips = 0.125; symmetric with all tails.
    assert abs(solution_binomial_pmf(3, 3, 0.5) - 0.125) < 1e-12
    assert abs(solution_binomial_pmf(3, 0, 0.5) - 0.125) < 1e-12
    # Binomial pmf sums to 1 over k = 0..n.
    for n, p in [(10, 0.5), (7, 0.3), (20, 0.9)]:
        total = sum(solution_binomial_pmf(n, k, p) for k in range(n + 1))
        assert abs(total - 1.0) < 1e-9

    # Poisson: P(0; λ) = e^(-λ).
    assert abs(solution_poisson_pmf(0, 2.0) - math.exp(-2.0)) < 1e-12
    # Poisson pmf sums to ~1 over a wide range.
    total = sum(solution_poisson_pmf(k, 3.0) for k in range(60))
    assert abs(total - 1.0) < 1e-9
    # Poisson mean equals λ (direct sum).
    lam = 4.0
    mean = sum(k * solution_poisson_pmf(k, lam) for k in range(80))
    assert abs(mean - lam) < 1e-6

    # Geometric expected trials = 1/p (mind float equality: use tolerance).
    assert abs(solution_geometric_expected_trials(1 / 6) - 6) < 1e-9
    assert abs(solution_geometric_expected_trials(0.5) - 2) < 1e-12
    assert abs(solution_geometric_expected_trials(0.1) - 10) < 1e-9

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
