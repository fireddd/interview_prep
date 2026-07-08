"""
Day 9: Continuous Distributions & the Central Limit Theorem
===========================================================

Continuous distributions describe quantities that vary smoothly — waiting times,
prices, returns. Probability lives in the *density* f(x); actual probabilities
come from integrating (areas under the curve), and P(X = exact value) = 0.

UNIFORM(a, b) — every value in [a,b] equally likely.
    density: f(x) = 1/(b-a) on [a,b], else 0.
    mean = (a+b)/2, var = (b-a)^2 / 12.
    The workhorse building block: a random.random() draw is Uniform(0,1), and you
    transform it to build every other distribution.

EXPONENTIAL(λ) — waiting time until the next event of a Poisson(λ) process.
    density: f(x) = λ e^(-λx), x ≥ 0.  CDF: P(X ≤ x) = 1 - e^(-λx).
    mean = 1/λ, var = 1/λ^2.
    MEMORYLESSNESS — the defining property:
        P(X > s + t | X > s) = P(X > t).
    Having already waited s tells you nothing about the remaining wait; the
    process "forgets." A component that has run for an hour is as good as new.
    Trading: time between trades/arrivals; the continuous partner of Poisson.

NORMAL(μ, σ²) — the bell curve, the attractor of averages.
    density: f(x) = (1/(σ√(2π))) e^(-(x-μ)²/(2σ²)).
    mean = μ, var = σ².
    68-95-99.7 RULE — fraction of mass within k standard deviations of the mean:
        ±1σ ≈ 68%,  ±2σ ≈ 95%,  ±3σ ≈ 99.7%.
    STANDARDIZATION: z = (x - μ) / σ converts any normal to the standard N(0,1),
    letting you read one table for all of them. "How many sigmas out is this?" is
    the trader's instinct for how surprising a move is.

CENTRAL LIMIT THEOREM — why the normal is everywhere.
    If X_1..X_n are iid with mean μ and finite variance σ², then as n grows the
    sample mean X̄ is approximately Normal(μ, σ²/n), REGARDLESS of the original
    distribution's shape. Equivalently the sum has std σ√n and the mean has std
    σ/√n. Averaging many independent shocks produces a bell curve; this is why
    aggregate returns, measurement errors, and poll averages look normal.
    The √n law: to halve the standard error of an estimate you need 4× the data.

Interview checkpoints:
    - "State the memorylessness of the exponential."  P(X>s+t|X>s)=P(X>t).
    - "What does the CLT say?"  Mean/sum of many iid → normal; mean std = σ/√n.
    - "68-95-99.7?"  Mass within ±1/±2/±3 sigma of a normal.
    - "A move is 3σ out — how surprising?"  ~0.3% of mass beyond ±3σ (two-tailed).
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Densities / CDFs
# ─────────────────────────────────────────────────────────────────────

def uniform_pdf(x, a, b):
    return 1.0 / (b - a) if a <= x <= b else 0.0


def exponential_cdf(x, lam):
    """P(X <= x) = 1 - e^(-lam x)."""
    return 0.0 if x < 0 else 1 - math.exp(-lam * x)


def exponential_sf(x, lam):
    """Survival P(X > x) = e^(-lam x)."""
    return 1.0 if x < 0 else math.exp(-lam * x)


def normal_pdf(x, mu=0.0, sigma=1.0):
    return math.exp(-((x - mu) ** 2) / (2 * sigma ** 2)) / (sigma * math.sqrt(2 * math.pi))


def normal_cdf(x, mu=0.0, sigma=1.0):
    """Standard-normal CDF via the error function."""
    return 0.5 * (1 + math.erf((x - mu) / (sigma * math.sqrt(2))))


# ─────────────────────────────────────────────────────────────────────
# DEMOS — self-verifying (print OK / WRONG)
# ─────────────────────────────────────────────────────────────────────

def _ok(label, approx, target, tol):
    status = "OK" if abs(approx - target) < tol else "WRONG"
    print(f"    [{status}] {label}: got {approx:.4f}, expected {target:.4f}")


def demo_uniform():
    print("Demo 1: Uniform(0,1) — mean 1/2, var 1/12")
    rng = random.Random(1)
    n = 500_000
    xs = [rng.random() for _ in range(n)]
    mean = sum(xs) / n
    var = sum((x - mean) ** 2 for x in xs) / n
    _ok("mean", mean, 0.5, 0.005)
    _ok("var", var, 1 / 12, 0.005)


def demo_exponential_memoryless():
    print("Demo 2: Exponential(λ) memorylessness — P(X>s+t | X>s) = P(X>t)")
    lam = 0.5
    s, t = 3.0, 2.0
    # Analytic: conditional survival equals unconditional survival at t.
    cond = exponential_sf(s + t, lam) / exponential_sf(s, lam)
    uncond = exponential_sf(t, lam)
    _ok("analytic conditional vs unconditional", cond, uncond, 1e-12)
    # Monte-Carlo confirmation: among samples that survived past s, what fraction
    # survive past s+t? Should match P(X>t).
    rng = random.Random(5)
    n = 500_000
    survived_s = 0
    survived_st = 0
    for _ in range(n):
        x = rng.expovariate(lam)
        if x > s:
            survived_s += 1
            if x > s + t:
                survived_st += 1
    mc_cond = survived_st / survived_s
    _ok("Monte-Carlo P(X>s+t | X>s)", mc_cond, uncond, 0.01)


def demo_normal_rule():
    print("Demo 3: Normal — the 68-95-99.7 rule via the CDF")
    within_1 = normal_cdf(1) - normal_cdf(-1)
    within_2 = normal_cdf(2) - normal_cdf(-2)
    within_3 = normal_cdf(3) - normal_cdf(-3)
    _ok("mass within ±1σ", within_1, 0.68, 0.005)
    _ok("mass within ±2σ", within_2, 0.95, 0.005)
    _ok("mass within ±3σ", within_3, 0.997, 0.001)
    # Standardization: z = (x-μ)/σ maps N(μ,σ²) onto N(0,1).
    mu, sigma, x = 100.0, 15.0, 130.0
    z = (x - mu) / sigma
    _ok("z-score of x=130 (μ=100, σ=15)", z, 2.0, 1e-12)


def demo_clt():
    print("Demo 4: CLT — mean of many Uniform(0,1) draws is ~Normal(1/2, 1/(12n))")
    rng = random.Random(2025)
    n = 30                     # draws per sample mean
    trials = 100_000           # number of sample means
    means = []
    for _ in range(trials):
        s = 0.0
        for _ in range(n):
            s += rng.random()
        means.append(s / n)
    emp_mean = sum(means) / trials
    emp_std = math.sqrt(sum((m - emp_mean) ** 2 for m in means) / trials)
    # Theory: sample-mean std = σ/√n, with σ² = 1/12 for Uniform(0,1).
    sigma = math.sqrt(1 / 12)
    theory_std = sigma / math.sqrt(n)
    _ok("sample-mean center", emp_mean, 0.5, 0.005)
    _ok("empirical std vs σ/√n", emp_std, theory_std, 0.002)
    # And the ±1σ mass of the sample means should be ~68% (bell shape emerged).
    within_1 = sum(1 for m in means if abs(m - emp_mean) < emp_std) / trials
    _ok("fraction of sample means within ±1σ (bell shape)", within_1, 0.68, 0.01)


if __name__ == "__main__":
    print("Day 9: Continuous Distributions & the CLT")
    print("=" * 72)
    demo_uniform(); print()
    demo_exponential_memoryless(); print()
    demo_normal_rule(); print()
    demo_clt()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Uniform(a,b): flat density 1/(b-a); mean (a+b)/2, var (b-a)²/12. The
     random.random() building block.
  2. Exponential(λ): waiting time for a Poisson process, mean 1/λ; MEMORYLESS —
     P(X>s+t | X>s) = P(X>t), the past doesn't matter.
  3. Normal(μ,σ²): 68-95-99.7 within ±1/±2/±3σ; standardize with z=(x−μ)/σ to
     measure "how many sigmas out."
  4. CLT: the mean of n iid draws → Normal(μ, σ²/n) whatever the shape; the
     sample-mean std shrinks like σ/√n (4× data to halve the error).""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Central limit theorem" — mean/sum of many iid draws -> normal,
#   with the sigma/sqrt(n) rate —
#   https://en.wikipedia.org/wiki/Central_limit_theorem
# - Wikipedia, "Exponential distribution" — waiting time for a Poisson process
#   and the memorylessness property —
#   https://en.wikipedia.org/wiki/Exponential_distribution
# - Wikipedia, "68-95-99.7 rule" — normal mass within +/-1, 2, 3 sigma —
#   https://en.wikipedia.org/wiki/68%E2%80%9395%E2%80%9399.7_rule
# =============================================================================
