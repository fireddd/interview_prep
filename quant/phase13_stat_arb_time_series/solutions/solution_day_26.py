"""
Solutions -- Phase 13: Stat-Arb & Time Series (Day 26)
======================================================

Reference implementations for exercises/exercise_day_26.py. The shared test
harness imports these solution_* names — signatures are contractual.
"""

import math
import random


def solution_solve_linear(A, b):
    """Solve Ax = b by Gaussian elimination with partial pivoting."""
    n = len(A)
    M = [row[:] + [bv] for row, bv in zip(A, b)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise ValueError("matrix is singular to working precision")
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, n):
            f = M[r][col] / M[col][col]
            for c in range(col, n + 1):
                M[r][c] -= f * M[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = M[r][n] - sum(M[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / M[r][r]
    return x


def solution_ols_beta(X, y):
    """OLS coefficients via the normal equations (X'X) b = X'y."""
    p = len(X[0])
    xtx = [[sum(row[i] * row[j] for row in X) for j in range(p)] for i in range(p)]
    xty = [sum(row[i] * yv for row, yv in zip(X, y)) for i in range(p)]
    return solution_solve_linear(xtx, xty)


def _mat_vec(A, v):
    return [sum(a * x for a, x in zip(row, v)) for row in A]


def solution_power_iteration(A, iters=500, seed=0):
    """Dominant eigenpair of symmetric A: (eigenvalue, unit eigenvector)."""
    rng = random.Random(seed)
    v = [rng.gauss(0.0, 1.0) for _ in A]
    for _ in range(iters):
        w = _mat_vec(A, v)
        norm = math.sqrt(sum(x * x for x in w))
        if norm < 1e-15:
            return 0.0, v
        v = [x / norm for x in w]
    lam = sum(a * b for a, b in zip(v, _mat_vec(A, v)))
    return lam, v


def solution_pca(cov, k, iters=500):
    """Top-k eigenpairs by power iteration + deflation (A -= lam v v')."""
    A = [row[:] for row in cov]
    out = []
    for j in range(k):
        lam, v = solution_power_iteration(A, iters=iters, seed=j)
        out.append((lam, v))
        for r in range(len(A)):
            for c in range(len(A)):
                A[r][c] -= lam * v[r] * v[c]
    return out


def solution_variance_explained(eigvals):
    """Fraction of total variance per eigenvalue."""
    total = sum(eigvals)
    return [lam / total for lam in eigvals]


def _tests():
    # Textbook 3x3 solve.
    x = solution_solve_linear([[2.0, 1.0, -1.0], [-3.0, -1.0, 2.0],
                               [-2.0, 1.0, 2.0]], [8.0, -11.0, -3.0])
    assert all(abs(a - e) < 1e-9 for a, e in zip(x, [2.0, 3.0, -1.0]))
    # Pivoting: tiny leading pivot must still give ~(1, 1).
    x2 = solution_solve_linear([[1e-14, 1.0], [1.0, 1.0]], [1.0, 2.0])
    assert abs(x2[0] - 1.0) < 1e-6 and abs(x2[1] - 1.0) < 1e-6

    # OLS on exact data recovers the coefficients exactly.
    X = [[1.0, 1.0], [1.0, 2.0], [1.0, 3.0], [1.0, 4.0]]
    y = [3.0 + 2.0 * row[1] for row in X]
    beta = solution_ols_beta(X, y)
    assert abs(beta[0] - 3.0) < 1e-9 and abs(beta[1] - 2.0) < 1e-9

    # Power iteration on the hand-computable 2x2.
    lam, v = solution_power_iteration([[2.0, 1.0], [1.0, 2.0]])
    s = 1.0 / math.sqrt(2.0)
    assert abs(lam - 3.0) < 1e-9
    assert abs(abs(v[0]) - s) < 1e-6 and abs(abs(v[1]) - s) < 1e-6

    # Full PCA with deflation: eigenvalues 3 and 1; orthogonal vectors.
    pairs = solution_pca([[2.0, 1.0], [1.0, 2.0]], 2)
    assert abs(pairs[0][0] - 3.0) < 1e-9 and abs(pairs[1][0] - 1.0) < 1e-9
    dot = sum(a * b for a, b in zip(pairs[0][1], pairs[1][1]))
    assert abs(dot) < 1e-6
    # Diagonal case: eigenvalues are the diagonal, in order.
    pairs_d = solution_pca([[5.0, 0.0], [0.0, 2.0]], 2)
    assert abs(pairs_d[0][0] - 5.0) < 1e-9 and abs(pairs_d[1][0] - 2.0) < 1e-9

    # Variance explained sums to 1 and preserves proportions.
    ve = solution_variance_explained([3.0, 1.0])
    assert abs(ve[0] - 0.75) < 1e-12 and abs(sum(ve) - 1.0) < 1e-12

    print("All tests passed.")


if __name__ == "__main__":
    _tests()
