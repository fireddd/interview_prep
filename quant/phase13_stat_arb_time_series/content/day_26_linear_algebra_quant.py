"""
Day 26: Linear Algebra for Quant — Least Squares, Conditioning, PCA
===================================================================

The QR data round (DE Shaw, Two Sigma, Citadel, Cubist, Jane Street's quant
side, WorldQuant) leans on exactly three pieces of linear algebra: solving
linear systems (and knowing when you shouldn't trust the solution), least
squares (every alpha is a regression), and PCA (every risk model is an
eigendecomposition). This lesson builds all three from scratch — no NumPy —
because "what does your library call actually do?" is itself an interview
question.

SOLVING Ax = b: GAUSSIAN ELIMINATION WITH PARTIAL PIVOTING. Forward-eliminate
to upper-triangular, back-substitute. PARTIAL PIVOTING (swap in the largest
|pivot| from the rows below) is not an optimization — without it, a small
pivot amplifies rounding error catastrophically. O(n^3/3) flops.

LEAST SQUARES VIA THE NORMAL EQUATIONS. min ||y - X b||^2 has gradient
-2 X'(y - Xb) = 0  =>  (X'X) b = X'y. Geometrically: the residual must be
orthogonal to every column of X (projection). We solve the normal equations
with our own eliminator.

WHY THE NORMAL EQUATIONS ARE ILL-CONDITIONED — the numerics question. The
condition number kappa(A) = lambda_max/lambda_min (for symmetric PD A) bounds
error amplification: relative output error <= kappa * relative input error.
Forming X'X SQUARES the conditioning: kappa(X'X) = kappa(X)^2. Two nearly
collinear factors (think: two momentum signals 99.9% alike) make kappa(X'X)
astronomical — tiny data noise then swings the coefficients wildly, with the
two collinear betas exploding in OPPOSITE directions (their difference is
unidentified; only their sum is pinned down). We measure this: perturb y by
1e-6 and watch betas move ~1e-9 in the well-conditioned case vs ~1e-3 in the
collinear case. Cures: orthogonalize/QR, drop or combine collinear factors,
ridge (add lambda*I to X'X — directly lifts lambda_min).

PCA VIA POWER ITERATION + DEFLATION. The covariance matrix C is symmetric
PSD; repeatedly applying C to any vector rotates it toward the eigenvector
with the largest eigenvalue (each application multiplies component i by
lambda_i, so the biggest lambda wins geometrically fast — the same idea
behind Google's PageRank). Normalize each step; the Rayleigh quotient
v'Cv gives lambda. DEFLATE: C <- C - lambda v v' removes that component;
iterate for the next eigenpair. Verify against the hand-computable 2x2

    C = [[2, 1], [1, 2]]:  eigenvalues 3 and 1,
    eigenvectors (1,1)/sqrt2 and (1,-1)/sqrt2
    (check: C(1,1)' = (3,3)' = 3*(1,1)'.)

INTERPRETATION — what PCA is FOR on a desk:
    - eigenvector = a PORTFOLIO (weights); eigenvalue = that portfolio's
      variance. First component of rates = "level", second = "slope"; first
      component of an equity book = "the market".
    - variance explained = lambda_i / sum(lambda): how much of the book's
      risk is one factor in disguise.
    - PCA vs regression (classic QR question): regression needs a LABELED y
      and finds the combination of X that predicts it (supervised, minimizes
      residual in y only); PCA has no y and finds directions of maximal
      VARIANCE in X itself (unsupervised, treats all coordinates alike).
      Related nuance: total-least-squares/orthogonal regression is PCA-like;
      OLS minimizes vertical distances, PCA minimizes perpendicular ones.

What you will be able to do after this lesson:
    - Solve a linear system by hand-rolled elimination and say why pivoting.
    - Derive the normal equations and explain kappa(X'X) = kappa(X)^2.
    - Run PCA with power iteration + deflation and interpret the output.
    - Answer "PCA vs regression?" like someone who has used both.

Interview checkpoints:
    - "Why partial pivoting?" (small pivots amplify rounding error)
    - "Derive OLS." (orthogonality: X'(y - Xb) = 0)
    - "Two factors are 99% correlated — what happens to your betas?"
      (huge opposite-sign swings; only their sum is identified; ridge/drop)
    - "First principal component of a stock universe?" (the market factor)
    - "PCA vs regression?" (unsupervised variance directions vs supervised
      prediction of a label; perpendicular vs vertical residuals)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Gaussian elimination with partial pivoting
# ─────────────────────────────────────────────────────────────────────

def solve_linear(A, b):
    """Solve Ax = b by Gaussian elimination with partial pivoting.

    A: list of rows (n x n), b: length-n list. Returns x. Raises on a
    (numerically) singular matrix.
    """
    n = len(A)
    M = [row[:] + [bv] for row, bv in zip(A, b)]         # augmented copy
    for col in range(n):
        # partial pivot: bring the largest |entry| in this column up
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


# ─────────────────────────────────────────────────────────────────────
# Least squares via the normal equations
# ─────────────────────────────────────────────────────────────────────

def transpose_times_self(X):
    """X'X for X given as a list of rows."""
    p = len(X[0])
    return [[sum(row[i] * row[j] for row in X) for j in range(p)] for i in range(p)]


def transpose_times_vec(X, y):
    """X'y."""
    p = len(X[0])
    return [sum(row[i] * yv for row, yv in zip(X, y)) for i in range(p)]


def ols_beta(X, y):
    """OLS coefficients by solving the normal equations (X'X) b = X'y."""
    return solve_linear(transpose_times_self(X), transpose_times_vec(X, y))


# ─────────────────────────────────────────────────────────────────────
# PCA: power iteration + deflation
# ─────────────────────────────────────────────────────────────────────

def mat_vec(A, v):
    return [sum(a * x for a, x in zip(row, v)) for row in A]


def power_iteration(A, iters=500, seed=0):
    """Dominant eigenpair of symmetric A. Returns (eigenvalue, unit eigenvector)."""
    rng = random.Random(seed)
    v = [rng.gauss(0.0, 1.0) for _ in A]
    for _ in range(iters):
        w = mat_vec(A, v)
        norm = math.sqrt(sum(x * x for x in w))
        if norm < 1e-15:
            return 0.0, v                      # A annihilated v: eigenvalue 0
        v = [x / norm for x in w]
    lam = sum(a * b for a, b in zip(v, mat_vec(A, v)))     # Rayleigh quotient
    return lam, v


def pca(cov, k, iters=500):
    """Top-k eigenpairs of a symmetric PSD matrix by power iteration + deflation."""
    A = [row[:] for row in cov]
    out = []
    for j in range(k):
        lam, v = power_iteration(A, iters=iters, seed=j)
        out.append((lam, v))
        for r in range(len(A)):                # deflate: A -= lam * v v'
            for c in range(len(A)):
                A[r][c] -= lam * v[r] * v[c]
    return out


def variance_explained(eigvals):
    """Fraction of total variance carried by each eigenvalue."""
    total = sum(eigvals)
    return [lam / total for lam in eigvals]


def sample_cov(rows):
    """Sample covariance matrix (rows = observations, columns = variables)."""
    n, p = len(rows), len(rows[0])
    means = [sum(r[j] for r in rows) / n for j in range(p)]
    C = [[0.0] * p for _ in range(p)]
    for r in rows:
        d = [r[j] - means[j] for j in range(p)]
        for i in range(p):
            for j in range(p):
                C[i][j] += d[i] * d[j]
    return [[C[i][j] / (n - 1) for j in range(p)] for i in range(p)]


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_solver_and_pivoting():
    print("Demo 1: Gaussian elimination — and why partial pivoting is not optional")
    A = [[2.0, 1.0, -1.0], [-3.0, -1.0, 2.0], [-2.0, 1.0, 2.0]]
    b = [8.0, -11.0, -3.0]
    x = solve_linear(A, b)
    print(f"      solve 3x3 textbook system: x = {[f'{v:.6f}' for v in x]} "
          f"(known answer 2, 3, -1)")
    assert all(abs(a - e) < 1e-9 for a, e in zip(x, [2.0, 3.0, -1.0]))
    # The classic pivoting stress case: a tiny leading pivot.
    eps = 1e-14
    A2 = [[eps, 1.0], [1.0, 1.0]]
    b2 = [1.0, 2.0]
    x2 = solve_linear(A2, b2)                   # exact: x ~ (1.0000.., 0.9999..)
    print(f"      tiny-pivot system ([[1e-14,1],[1,1]]): x = "
          f"({x2[0]:.6f}, {x2[1]:.6f})  (true ~ (1, 1))")
    assert abs(x2[0] - 1.0) < 1e-6 and abs(x2[1] - 1.0) < 1e-6, \
        "pivoting must rescue the tiny-pivot system"
    print("  -> without the row swap, dividing by 1e-14 amplifies float error")
    print("     into a garbage answer; the swap costs nothing and fixes it.")


def demo_regression_recovery(seed=90):
    print("Demo 2: multiple regression on simulated factor data — recover beta")
    rng = random.Random(seed)
    true_beta = [0.5, -1.2, 2.0, 0.8]                    # intercept + 3 factors
    n = 5_000
    X, y = [], []
    for _ in range(n):
        f = [1.0] + [rng.gauss(0.0, 1.0) for _ in range(3)]
        X.append(f)
        y.append(sum(b * x for b, x in zip(true_beta, f)) + rng.gauss(0.0, 0.5))
    beta = ols_beta(X, y)
    print(f"      true beta = {true_beta}")
    print(f"      est  beta = {[f'{b:.4f}' for b in beta]}")
    # SE per coefficient ~ sigma/sqrt(n) = 0.5/70 ~ 0.007
    assert all(abs(b - t) < 0.03 for b, t in zip(beta, true_beta))
    # Orthogonality of residuals to every regressor — the defining property.
    resid = [yv - sum(b * x for b, x in zip(beta, row)) for row, yv in zip(X, y)]
    for j in range(4):
        dot = sum(r * row[j] for r, row in zip(resid, X))
        assert abs(dot) < 1e-6, "residual must be orthogonal to each column"
    print("      residual'X = 0 for every column (projection geometry): OK")
    print("  -> OLS IS orthogonal projection of y onto span(X); the normal")
    print("     equations are just that geometry written as algebra.")


def demo_ill_conditioning(seed=91):
    print("Demo 3: collinearity — the normal equations square the trouble")
    rng = random.Random(seed)
    n = 2_000
    # GOOD design: two independent factors. BAD: second factor = first + 1e-4 noise.
    f1 = [rng.gauss(0.0, 1.0) for _ in range(n)]
    f2_good = [rng.gauss(0.0, 1.0) for _ in range(n)]
    f2_bad = [a + 1e-4 * rng.gauss(0.0, 1.0) for a in f1]
    noise = [rng.gauss(0.0, 0.1) for _ in range(n)]
    results = {}
    for name, f2 in (("independent", f2_good), ("collinear", f2_bad)):
        X = [[a, b] for a, b in zip(f1, f2)]
        y = [1.0 * a + 1.0 * b + e for (a, b), e in zip(X, noise)]
        beta0 = ols_beta(X, y)
        y_pert = [v + 1e-6 * rng.gauss(0.0, 1.0) for v in y]     # tiny data change
        beta1 = ols_beta(X, y_pert)
        move = math.sqrt(sum((a - b) ** 2 for a, b in zip(beta0, beta1)))
        # conditioning of X'X via its eigenvalues (2x2, exact by PCA)
        eig = [lam for lam, _ in pca(transpose_times_self(X), 2)]
        kappa = eig[0] / eig[1]
        results[name] = (beta0, move, kappa)
        print(f"      {name:11s}: beta = ({beta0[0]:8.4f}, {beta0[1]:8.4f})  "
              f"kappa(X'X) = {kappa:9.2e}  |dbeta| for 1e-6 dy = {move:.2e}")
    assert results["collinear"][2] > 1e6 * results["independent"][2]
    assert results["collinear"][1] > 1e3 * results["independent"][1], \
        "collinear betas must be violently more sensitive"
    b_bad = results["collinear"][0]
    assert abs((b_bad[0] + b_bad[1]) - 2.0) < 0.05, \
        "the SUM of collinear betas stays identified even when each one is junk"
    print("  -> the two collinear betas are individually meaningless (only their")
    print("     sum is pinned down): same fit, wild coefficients. Cures: drop or")
    print("     combine factors, orthogonalize (QR), or ridge (lift lambda_min).")


def demo_pca_hand_check():
    print("Demo 4: PCA by power iteration — verified on the hand-computable 2x2")
    C = [[2.0, 1.0], [1.0, 2.0]]
    pairs = pca(C, 2)
    (l1, v1), (l2, v2) = pairs
    s = 1.0 / math.sqrt(2.0)
    print(f"      C = [[2,1],[1,2]]: eigenvalues = {l1:.6f}, {l2:.6f} (theory 3, 1)")
    print(f"      v1 = ({v1[0]:+.4f}, {v1[1]:+.4f})  theory +-(0.7071, 0.7071)")
    print(f"      v2 = ({v2[0]:+.4f}, {v2[1]:+.4f})  theory +-(0.7071, -0.7071)")
    assert abs(l1 - 3.0) < 1e-9 and abs(l2 - 1.0) < 1e-9
    assert abs(abs(v1[0]) - s) < 1e-6 and abs(abs(v1[1]) - s) < 1e-6
    assert abs(v1[0] * v2[0] + v1[1] * v2[1]) < 1e-6, "eigenvectors orthogonal"
    # eigen-equation check: C v = lambda v
    Cv = mat_vec(C, v1)
    assert all(abs(a - l1 * b) < 1e-9 for a, b in zip(Cv, v1))
    print("      C v1 = 3 v1 verified; v1 . v2 = 0 verified")
    print("  -> power iteration: C^k v turns toward the top eigenvector because")
    print("     each application scales component i by lambda_i. Deflation")
    print("     (C - lam v v') deletes the winner; repeat for the next.")


def demo_pca_factor_model(seed=92):
    print("Demo 5: PCA on simulated returns — find the market factor")
    rng = random.Random(seed)
    # 6 assets, one MARKET factor (vol 2, all betas 1) + one SECTOR factor
    # (vol 1, first 3 assets only) + idiosyncratic noise (vol 0.3).
    n_obs, n_assets = 4_000, 6
    rows = []
    for _ in range(n_obs):
        mkt = rng.gauss(0.0, 2.0)
        sec = rng.gauss(0.0, 1.0)
        rows.append([mkt + (sec if j < 3 else 0.0) + rng.gauss(0.0, 0.3)
                     for j in range(n_assets)])
    C = sample_cov(rows)
    pairs = pca(C, 3)
    ve = variance_explained([lam for lam, _ in pca(C, n_assets)])
    l1, v1 = pairs[0]
    l2, v2 = pairs[1]
    print(f"      top eigenvalues: {pairs[0][0]:.2f}, {pairs[1][0]:.2f}, "
          f"{pairs[2][0]:.2f}")
    print(f"      variance explained: PC1 {ve[0] * 100:.1f}%  PC2 {ve[1] * 100:.1f}%  "
          f"PC3 {ve[2] * 100:.1f}%")
    print(f"      PC1 weights: {[f'{x:+.3f}' for x in v1]}")
    print(f"      PC2 weights: {[f'{x:+.3f}' for x in v2]}")
    # PC1 = market: all weights same sign and similar size.
    signs = set(1 if x > 0 else -1 for x in v1)
    assert len(signs) == 1, "market factor loads every asset the same way"
    assert max(abs(x) for x in v1) / min(abs(x) for x in v1) < 1.6
    # PC2 = sector-vs-rest: opposite signs on the two blocks (orthogonality to
    # PC1 forces the non-sector block to offset the sector block).
    front = sum(v2[:3]) / 3
    back = sum(v2[3:]) / 3
    assert front * back < 0, "PC2 must load the sector block AGAINST the rest"
    assert abs(front) > 0.2 and abs(back) > 0.2
    assert ve[0] > 0.6, "market carries most of the variance"
    # Sanity: eigenvalues near theory (market portfolio variance ~ 6*4 + ...).
    assert l1 > l2 > pairs[2][0] > 0
    print("  -> PC1: every weight ~equal, same sign — 'the market'. PC2 loads the")
    print("     sector block against the rest (a long-short sector spread).")
    print("     Eigenvalue/total = variance share: this 'diversified' 6-asset")
    print("     book is >90% ONE factor. Regression would need the factor as a")
    print("     label; PCA discovered it unsupervised.")


if __name__ == "__main__":
    print("Day 26: Linear Algebra for Quant — Least Squares, Conditioning, PCA")
    print("=" * 72)
    demo_solver_and_pivoting(); print()
    demo_regression_recovery(); print()
    demo_ill_conditioning(); print()
    demo_pca_hand_check(); print()
    demo_pca_factor_model()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Gaussian elimination + partial pivoting: swap up the largest pivot or
     rounding error explodes; O(n^3) and exact in exact arithmetic.
  2. OLS: (X'X)b = X'y from residual-orthogonal-to-columns (projection).
  3. kappa(X'X) = kappa(X)^2: collinear factors => huge condition number =>
     tiny data noise swings betas wildly (only their SUM is identified).
     Cures: drop/combine, orthogonalize, ridge.
  4. PCA: power iteration finds the top eigenpair (Rayleigh quotient for
     lambda), deflation C - lam v v' peels it off; verify on [[2,1],[1,2]]
     -> 3 & 1 with (1,1),(1,-1)/sqrt2.
  5. Interpretation: eigenvector = portfolio, eigenvalue = its variance,
     lambda_i/sum = variance explained; PC1 of equities = the market.
  6. PCA vs regression: unsupervised max-variance directions in X vs
     supervised prediction of a label y; perpendicular vs vertical errors.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Shlens (2014), "A Tutorial on Principal Component Analysis," arXiv —
#   PCA via the eigen-decomposition of the covariance matrix and variance
#   explained.
#   https://arxiv.org/pdf/1404.1100
# - Trefethen & Bau, "Numerical Linear Algebra" — condition number
#   kappa(X), Gaussian elimination with pivoting, and least squares (book).
# - Golub & Van Loan, "Matrix Computations" — the definitive reference on
#   stable factorizations and the power / eigenvalue methods (book).
# =============================================================================
