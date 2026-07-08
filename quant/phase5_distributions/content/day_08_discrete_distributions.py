"""
Day 8: Discrete Distributions — Bernoulli, Binomial, Geometric, Poisson
=======================================================================

Four discrete distributions cover the overwhelming majority of "name the
distribution" questions at quant firms. Each answers a specific counting-in-time
question, and each has a mean/variance you must be able to recite cold.

BERNOULLI(p) — one trial, success or failure.
    pmf: P(X=1)=p, P(X=0)=1-p.
    mean = p, var = p(1-p).
    Var is maximized at p=0.5 (most uncertain coin) and zero at p∈{0,1}.
    Trading: a single fill happens or it doesn't; a single quote is hit or not.

BINOMIAL(n, p) — number of successes in n independent Bernoulli(p) trials.
    pmf: P(X=k) = C(n,k) p^k (1-p)^(n-k),  k = 0..n.
    mean = np, var = np(1-p)  (sum of n independent Bernoullis, so both add).
    Trading: number of fills out of n resting orders; number of up-ticks in n
    ticks; "distribution of number of heads in 10 flips" is Binomial(10, 0.5).

GEOMETRIC(p) — number of trials up to and including the first success.
    pmf: P(X=k) = (1-p)^(k-1) p,  k = 1, 2, 3, ...
    mean = 1/p  (expected trials to first success).
    This is the "expected rolls to see a 6" answer: p = 1/6, so E = 6.
    Memoryless (the discrete cousin of the exponential): past failures don't
    change the expected number of remaining trials.
    Trading: number of quotes until you first get lifted; attempts until a fill.

POISSON(λ) — count of rare events in a fixed window, given a rate λ.
    pmf: P(X=k) = e^(-λ) λ^k / k!,  k = 0, 1, 2, ...
    mean = λ, var = λ  (the diagnostic: mean equals variance).
    It is the limit of Binomial(n, p) as n→∞, p→0 with np=λ fixed — "many trials,
    each tiny probability." Use it when events are rare, independent, and arrive
    at a roughly constant rate.
    Trading: number of trades/arrivals in a time bucket; number of orders hitting
    a book per second; count of jumps in a session.

MENTAL MODEL:
    Bernoulli  = one shot.
    Binomial   = count of successes in a FIXED number of shots.
    Geometric  = number of shots until the FIRST success (mean 1/p).
    Poisson    = count of rare arrivals in a FIXED window (mean = var = λ).

Interview checkpoints:
    - "Expected number of rolls to see a 6?"  Geometric, 1/p = 6.
    - "Distribution of number of heads in 10 flips?"  Binomial(10, 0.5), mean 5.
    - "When does Poisson approximate Binomial?"  n large, p small, np = λ fixed.
    - "Variance of a Bernoulli, and where is it largest?"  p(1-p), max at 0.5.
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# PMFs
# ─────────────────────────────────────────────────────────────────────

def bernoulli_pmf(k, p):
    """P(X=k) for k in {0,1}."""
    return p if k == 1 else (1 - p)


def binomial_pmf(n, k, p):
    """C(n,k) p^k (1-p)^(n-k)."""
    return math.comb(n, k) * p ** k * (1 - p) ** (n - k)


def geometric_pmf(k, p):
    """(1-p)^(k-1) p, k = 1, 2, 3, ... (trials up to and including first success)."""
    return (1 - p) ** (k - 1) * p


def poisson_pmf(k, lam):
    """e^(-lam) lam^k / k!."""
    return math.exp(-lam) * lam ** k / math.factorial(k)


# ─────────────────────────────────────────────────────────────────────
# DEMOS — each SELF-VERIFIES: pmf sums to ~1, formula mean vs direct sum,
# and a Monte-Carlo estimate matches.
# ─────────────────────────────────────────────────────────────────────

def _ok(label, approx, target, tol):
    status = "OK" if abs(approx - target) < tol else "WRONG"
    print(f"    [{status}] {label}: got {approx:.4f}, expected {target:.4f}")


def demo_bernoulli():
    print("Demo 1: Bernoulli(p) — one trial, mean p, var p(1-p)")
    p = 0.3
    total = bernoulli_pmf(0, p) + bernoulli_pmf(1, p)
    _ok("pmf sums to 1", total, 1.0, 1e-12)
    mean_formula = p
    mean_direct = 0 * bernoulli_pmf(0, p) + 1 * bernoulli_pmf(1, p)
    _ok("mean: formula vs direct sum", mean_direct, mean_formula, 1e-12)
    var_formula = p * (1 - p)
    var_direct = (0 - mean_direct) ** 2 * bernoulli_pmf(0, p) + \
                 (1 - mean_direct) ** 2 * bernoulli_pmf(1, p)
    _ok("var: formula vs direct sum", var_direct, var_formula, 1e-12)
    rng = random.Random(8)
    n = 200_000
    samples = [1 if rng.random() < p else 0 for _ in range(n)]
    mc = sum(samples) / n
    _ok("Monte-Carlo mean", mc, p, 0.01)


def demo_binomial():
    print("Demo 2: Binomial(n,p) — successes in n trials, mean np, var np(1-p)")
    n, p = 10, 0.5
    total = sum(binomial_pmf(n, k, p) for k in range(n + 1))
    _ok("pmf sums to 1", total, 1.0, 1e-12)
    mean_formula = n * p
    mean_direct = sum(k * binomial_pmf(n, k, p) for k in range(n + 1))
    _ok("mean: formula vs direct sum", mean_direct, mean_formula, 1e-9)
    var_formula = n * p * (1 - p)
    var_direct = sum((k - mean_direct) ** 2 * binomial_pmf(n, k, p)
                     for k in range(n + 1))
    _ok("var: formula vs direct sum", var_direct, var_formula, 1e-9)
    rng = random.Random(42)
    trials = 100_000
    counts = [sum(1 for _ in range(n) if rng.random() < p) for _ in range(trials)]
    mc = sum(counts) / trials
    _ok("Monte-Carlo mean number of heads", mc, mean_formula, 0.05)


def demo_geometric():
    print("Demo 3: Geometric(p) — trials to first success, mean 1/p")
    p = 1 / 6                      # "expected rolls to see a 6"
    # Truncate the infinite sum; the tail past 400 is negligible for p=1/6.
    kmax = 400
    total = sum(geometric_pmf(k, p) for k in range(1, kmax + 1))
    _ok("pmf sums to 1", total, 1.0, 1e-9)
    mean_formula = 1 / p
    mean_direct = sum(k * geometric_pmf(k, p) for k in range(1, kmax + 1))
    _ok("mean: formula vs direct sum", mean_direct, mean_formula, 1e-6)
    rng = random.Random(7)
    trials = 200_000
    def rolls_to_six():
        c = 1
        while rng.randint(1, 6) != 6:
            c += 1
        return c
    mc = sum(rolls_to_six() for _ in range(trials)) / trials
    _ok("Monte-Carlo expected rolls to a 6", mc, mean_formula, 0.05)


def demo_poisson():
    print("Demo 4: Poisson(λ) — rare arrivals in a window, mean = var = λ")
    lam = 3.0
    kmax = 60
    total = sum(poisson_pmf(k, lam) for k in range(kmax + 1))
    _ok("pmf sums to 1", total, 1.0, 1e-9)
    mean_direct = sum(k * poisson_pmf(k, lam) for k in range(kmax + 1))
    _ok("mean: formula vs direct sum", mean_direct, lam, 1e-6)
    var_direct = sum((k - lam) ** 2 * poisson_pmf(k, lam) for k in range(kmax + 1))
    _ok("var = λ (mean = variance)", var_direct, lam, 1e-6)
    # Poisson is the limit of Binomial(n, λ/n): check the approximation is close.
    n = 1000
    approx = binomial_pmf(n, 3, lam / n)
    exact = poisson_pmf(3, lam)
    _ok("Binomial(1000, λ/n) ≈ Poisson at k=3", approx, exact, 1e-3)
    rng = random.Random(99)
    trials = 100_000
    # Sum of n=1000 tiny Bernoullis with p=λ/n is ~Poisson(λ).
    def one_window():
        return sum(1 for _ in range(n) if rng.random() < lam / n)
    mc = sum(one_window() for _ in range(trials)) / trials
    _ok("Monte-Carlo mean count", mc, lam, 0.05)


if __name__ == "__main__":
    print("Day 8: Discrete Distributions")
    print("=" * 72)
    demo_bernoulli(); print()
    demo_binomial(); print()
    demo_geometric(); print()
    demo_poisson()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Bernoulli(p): one trial, mean p, var p(1-p) (max at p=0.5).
  2. Binomial(n,p): successes in n trials, mean np, var np(1-p); it's a sum of
     n independent Bernoullis so both mean and variance add.
  3. Geometric(p): trials to first success, mean 1/p — the "expected rolls to a
     6" is 1/(1/6) = 6. Memoryless.
  4. Poisson(λ): rare-event count in a window, mean = var = λ. It's the limit of
     Binomial(n,p) with n→∞, p→0, np=λ fixed — use for arrivals/fills per unit
     time.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Binomial distribution" — pmf, mean np, var np(1-p) as a sum of
#   Bernoullis — https://en.wikipedia.org/wiki/Binomial_distribution
# - Wikipedia, "Geometric distribution" — trials-to-first-success, mean 1/p,
#   and memorylessness — https://en.wikipedia.org/wiki/Geometric_distribution
# - Wikipedia, "Poisson distribution" — rare-event count, mean = var = lambda —
#   https://en.wikipedia.org/wiki/Poisson_distribution
# - Wikipedia, "Poisson limit theorem" — the exact Binomial->Poisson limit
#   (n->inf, p->0, np fixed) —
#   https://en.wikipedia.org/wiki/Poisson_limit_theorem
# =============================================================================
