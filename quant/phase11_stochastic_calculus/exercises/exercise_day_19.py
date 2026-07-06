"""
Exercise -- Phase 11: Stochastic Calculus (Day 19)
==================================================

Study content/day_19_brownian_motion.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_19.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual. Do the quiz on paper before running anything.

QUIZ (5 MCQs)
--------------
Q1: W is standard Brownian motion. Var(W_3 - W_1) is:
    a) 1   b) 2   c) 3   d) 4
    (increments are N(0, t-s).)

Q2: Cov(W_2, W_5) equals:
    a) 2   b) 5   c) 7   d) sqrt(10)
    (min(s,t): split W_5 = W_2 + independent increment.)

Q3: The quadratic variation of BM over [0, t], as the mesh -> 0, is:
    a) 0   b) t   c) t^2   d) a random variable with mean t and variance 2t
    (the variance of the SUM vanishes — the limit is the constant t.)

Q4: A smooth differentiable function's quadratic variation over [0,t] is:
    a) t   b) 0   c) infinite   d) depends on the function's slope
    (|df| ~ dt so squared terms sum to O(dt) -> 0.)

Q5: P(max_{s<=1} W_s >= 2) equals:
    a) 1 - Phi(2)   b) 2*(1 - Phi(2))   c) Phi(2)   d) 2*Phi(2) - 1
    (reflection principle.)

ANSWERS: Q1=b, Q2=a, Q3=b, Q4=b, Q5=b


EXERCISES
---------
1. exercise_brownian_path(T, n, seed): sample a BM path at n equal steps on
   [0,T] with exact N(0, T/n) Gaussian increments, using
   random.Random(seed).gauss. Return the list [W_0=0, W_1, ..., W_n].

2. exercise_quadratic_variation(path): sum of squared increments.

3. exercise_brownian_covariance(s, t): Cov(W_s, W_t) = min(s, t).

4. exercise_reflection_max_prob(a, t): P(max_{u<=t} W_u >= a) for a > 0,
   via the reflection principle and the erf-based normal CDF.
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 25 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_brownian_path(T, n, seed):
    """TODO: rng = random.Random(seed); increments rng.gauss(0, sqrt(T/n));
    cumulative sum starting at 0.0; return n+1 points."""
    pass


def exercise_quadratic_variation(path):
    """TODO: sum((path[i+1]-path[i])**2)."""
    pass


def exercise_brownian_covariance(s, t):
    """TODO: min(s, t)."""
    pass


def exercise_reflection_max_prob(a, t):
    """TODO: 2 * (1 - norm_cdf(a / sqrt(t))); norm_cdf from math.erf."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_19.py (python3 that file runs its tests).")
