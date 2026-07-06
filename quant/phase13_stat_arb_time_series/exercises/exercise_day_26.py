"""
Exercise -- Phase 13: Stat-Arb & Time Series (Day 26)
=====================================================

Study content/day_26_linear_algebra_quant.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_26.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual.

QUIZ (5 MCQs)
--------------
Q1: Partial pivoting in Gaussian elimination exists to:
    a) speed the algorithm up          b) avoid dividing by tiny pivots that
                                          amplify rounding error
    c) make the matrix symmetric       d) reduce memory use

Q2: The OLS normal equations are:
    a) X b = y   b) X'X b = X'y   c) X X' b = y   d) b = X'y
    (residual orthogonal to every column of X.)

Q3: kappa(X'X) relates to kappa(X) as:
    a) equal   b) square root   c) square   d) unrelated
    (forming the Gram matrix squares the condition number.)

Q4: Two regressors are 99.9% collinear. Their fitted coefficients:
    a) are both near the truth         b) swing wildly in opposite directions
                                          (only their sum is identified)
    c) are both zero                   d) cannot be computed at all

Q5: For C = [[2,1],[1,2]], power iteration converges to eigenvalue:
    a) 1   b) 2   c) 3   d) 4
    (with eigenvector (1,1)/sqrt2.)

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=c


EXERCISES
---------
1. exercise_solve_linear(A, b): Gaussian elimination WITH partial pivoting;
   A is a list of rows. Return x with Ax = b.

2. exercise_ols_beta(X, y): OLS coefficients by forming X'X and X'y and
   solving the normal equations with your solver.

3. exercise_power_iteration(A, iters=500, seed=0): dominant eigenpair of a
   symmetric matrix: start from a seeded random vector, repeatedly apply A
   and normalize; return (eigenvalue via Rayleigh quotient, unit vector).

4. exercise_pca(cov, k): top-k eigenpairs by power iteration + deflation
   (A <- A - lam v v' after each). Return [(lam, v), ...].

5. exercise_variance_explained(eigvals): [lam_i / sum(lam)].
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 45 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_solve_linear(A, b):
    """TODO: augment, partial-pivot, eliminate, back-substitute."""
    pass


def exercise_ols_beta(X, y):
    """TODO: solve (X'X) b = X'y with exercise_solve_linear."""
    pass


def exercise_power_iteration(A, iters=500, seed=0):
    """TODO: normalize A v repeatedly; Rayleigh quotient v'Av for lambda."""
    pass


def exercise_pca(cov, k):
    """TODO: power-iterate, record, deflate, repeat k times."""
    pass


def exercise_variance_explained(eigvals):
    """TODO: [lam / sum(eigvals) for lam in eigvals]."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_26.py (python3 that file runs its tests).")
