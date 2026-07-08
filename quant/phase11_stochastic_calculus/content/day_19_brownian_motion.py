"""
Day 19: From Random Walk to Brownian Motion
===========================================

Phases 1-10 got you through the trader gate. This phase is the QUANT-RESEARCHER
gate: HRT, Jump, Citadel (GQS), Cubist and DE Shaw QR loops all probe stochastic
calculus directly, and it starts here. "What is Brownian motion, actually?" is a
real first question — and the follow-ups ("what is its quadratic variation?",
"why isn't it differentiable?", "what's the distribution of its running max?")
are exactly the ones that separate memorizers from people who can derive.

THE SCALING LIMIT — where W comes from. Take a symmetric random walk that makes
n steps of size ±sqrt(T/n) over [0, T] (step VARIANCE T/n, so the variance at
time T is n * T/n = T regardless of n). Let n -> infinity:

    W_t^(n) = sum of the first floor(n*t/T) steps  ==>  W_t   (Donsker/CLT)

The limit is BROWNIAN MOTION, characterized by four properties:
    1. W_0 = 0
    2. Independent increments: W_t - W_s indep. of everything up to s
    3. Gaussian increments:    W_t - W_s ~ N(0, t - s)
    4. Continuous paths.
From 2+3: Var(W_t) = t and Cov(W_s, W_t) = min(s, t)   [for s<t, W_t = W_s +
independent increment, so Cov = Var(W_s) = s].

QUADRATIC VARIATION — the single most important fact for Ito calculus. Chop
[0, t] into n pieces and sum SQUARED increments:

    QV_n = sum_i (W_{t_{i+1}} - W_{t_i})^2

Each term has mean dt = t/n and variance 2*dt^2, so E[QV_n] = t and
Var(QV_n) = n * 2*(t/n)^2 = 2*t^2/n -> 0. So QV_n -> t, a CONSTANT — the
randomness averages out. Notation: <W>_t = t, or "dW^2 = dt". A smooth
(differentiable) function has QV -> 0 like 1/n, because |df| ~ |f'| dt makes
each squared term O(dt^2). Brownian motion's |dW| ~ sqrt(dt) is *much* bigger
than dt — that is the whole reason Ito calculus differs from ordinary calculus
(Day 20).

NON-DIFFERENTIABILITY — the increment over dt has size ~ sqrt(dt), so the
difference quotient |dW/dt| ~ sqrt(dt)/dt = 1/sqrt(dt) -> infinity. The paths
are continuous everywhere, differentiable nowhere; "instantaneous velocity" of
a price does not exist, but "instantaneous variance" (QV per unit time) does.

REFLECTION PRINCIPLE — for the running max M_t = max_{s<=t} W_s and a > 0:

    P(M_t >= a) = 2 * P(W_t >= a) = 2 * (1 - Phi(a / sqrt(t)))

Why: every path that touches a before t either ends above a or below a. Reflect
the post-touch tail of each path about the level a: by symmetry of the
increments this is a bijection between {touch, end below a} and {end above a}.
So P(touch, end below) = P(end above), and P(M_t >= a) = 2*P(W_t > a). This is
the tool behind barrier options, drawdown questions, and "first time a price
hits X" interview problems.

What you will be able to do after this lesson:
    - State the definition of BM and derive Var/Cov from the increments.
    - Show (and simulate) that quadratic variation of BM over [0,t] equals t.
    - Explain non-differentiability via the sqrt(dt) increment scale.
    - Derive and verify the reflection principle for the running max.

Interview checkpoints:
    - "Define Brownian motion." (the 4 properties; increments N(0, t-s))
    - "What is Cov(W_s, W_t)?" (min(s,t) — split W_t at time s)
    - "What is sum of squared BM increments over [0,t] as the mesh -> 0?" (t)
    - "Why is a BM path not differentiable?" (|dW|~sqrt(dt), quotient blows up)
    - "P(BM hits +a by time t)?" (reflection: 2*(1 - Phi(a/sqrt t)))
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Normal CDF from math.erf (no SciPy dependency)
# ─────────────────────────────────────────────────────────────────────

def norm_cdf(x):
    """Standard normal CDF via the error function: 0.5*(1+erf(x/sqrt2))."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


# ─────────────────────────────────────────────────────────────────────
# Building blocks
# ─────────────────────────────────────────────────────────────────────

def scaled_walk_terminal(T, n, rng):
    """Terminal value of a symmetric random walk: n steps of +-sqrt(T/n).

    Step variance is T/n so Var(total) = T for every n; as n grows the
    terminal distribution converges to N(0, T) (CLT / Donsker).
    """
    step = math.sqrt(T / n)
    return sum(step if rng.random() < 0.5 else -step for _ in range(n))


def simulate_brownian_path(T, n, rng):
    """Brownian path on [0, T] sampled at n equal steps: list of n+1 points.

    Uses exact Gaussian increments N(0, T/n) — no discretization error at
    the sample times (BM increments are exactly Gaussian).
    """
    sd = math.sqrt(T / n)
    path = [0.0]
    for _ in range(n):
        path.append(path[-1] + rng.gauss(0.0, sd))
    return path


def quadratic_variation(path):
    """Sum of squared increments of a sampled path."""
    return sum((path[i + 1] - path[i]) ** 2 for i in range(len(path) - 1))


def running_max(path):
    """Max of the sampled path (discrete-monitoring proxy for M_t)."""
    return max(path)


def reflection_max_prob(a, t):
    """P(max_{s<=t} W_s >= a) = 2*(1 - Phi(a/sqrt(t))) by reflection, a>0."""
    if a <= 0:
        return 1.0
    return 2.0 * (1.0 - norm_cdf(a / math.sqrt(t)))


def _kurtosis(xs):
    """Standardized 4th moment (Gaussian => 3)."""
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m4 / (var * var)


def _corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    cxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / n
    vx = sum((x - mx) ** 2 for x in xs) / n
    vy = sum((y - my) ** 2 for y in ys) / n
    return cxy / math.sqrt(vx * vy)


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_scaling_limit(seed=19):
    print("Demo 1: scaled random walk -> Gaussian (Donsker / CLT)")
    rng = random.Random(seed)
    T, M = 1.0, 6000
    print(f"  n steps of +-sqrt(T/n): Var(W_T)=T for all n; shape -> Gaussian")
    stats = {}
    for n in (4, 400):
        terms = [scaled_walk_terminal(T, n, rng) for _ in range(M)]
        var = sum(x * x for x in terms) / M
        kurt = _kurtosis(terms)
        stats[n] = (var, kurt)
        # exact kurtosis of the scaled walk terminal is 3 - 2/n
        print(f"    n={n:4d}: Var = {var:.3f} (expect 1)   kurtosis = {kurt:.3f} "
              f"(exact 3 - 2/n = {3 - 2 / n:.3f})")
    assert abs(stats[4][0] - 1.0) < 0.08 and abs(stats[400][0] - 1.0) < 0.08, \
        "variance must be T at every n (steps sized to make it so)"
    assert abs(stats[400][1] - 3.0) < abs(stats[4][1] - 3.0), \
        "kurtosis must move toward the Gaussian 3 as n grows"
    print("  -> variance is fixed by the sqrt(T/n) scaling; only the SHAPE has")
    print("     to converge, and it does: kurtosis 2.5 (n=4) -> ~3 (n=400).")


def demo_increment_properties(seed=20):
    print("Demo 2: independent Gaussian increments; Cov(W_s, W_t) = min(s,t)")
    rng = random.Random(seed)
    M, n = 6000, 64                      # paths on [0,1], W_{1/2} at index 32
    w_half, w_incr, w_one = [], [], []
    for _ in range(M):
        p = simulate_brownian_path(1.0, n, rng)
        w_half.append(p[n // 2])
        w_incr.append(p[n] - p[n // 2])
        w_one.append(p[n])
    c_indep = _corr(w_half, w_incr)
    cov_st = sum(a * b for a, b in zip(w_half, w_one)) / M
    var_half = sum(x * x for x in w_half) / M
    print(f"  corr(W_1/2, W_1 - W_1/2) = {c_indep:+.4f}   (independent => 0)")
    print(f"  Var(W_1/2) = {var_half:.4f}                (expect s = 0.5)")
    print(f"  Cov(W_1/2, W_1) = {cov_st:.4f}             (expect min(s,t) = 0.5)")
    assert abs(c_indep) < 0.05, "disjoint increments must be uncorrelated"
    assert abs(var_half - 0.5) < 0.05
    assert abs(cov_st - 0.5) < 0.05, "Cov(W_s,W_t)=min(s,t): split W_t at s"
    print("  -> Cov(W_s,W_t)=E[W_s(W_s+indep incr)]=Var(W_s)=s=min(s,t).")


def demo_quadratic_variation(seed=21):
    print("Demo 3: quadratic variation — <W>_t = t; smooth functions have QV -> 0")
    rng = random.Random(seed)
    t = 1.0
    print("  BM: QV_n has mean t, sd sqrt(2/n)*t — it CONCENTRATES on t:")
    for n in (100, 10_000, 100_000):
        qv = quadratic_variation(simulate_brownian_path(t, n, rng))
        print(f"    n={n:>7,}: QV = {qv:.4f}   (sd ~ {math.sqrt(2.0 / n):.4f})")
        if n == 100_000:
            assert abs(qv - t) < 0.02, "QV of BM over [0,1] must be ~1"
    print("  smooth f(t)=sin(2*pi*t): QV_n ~ (integral f'^2) * dt -> 0 like 1/n:")
    prev = None
    for n in (1_000, 10_000):
        f = [math.sin(2 * math.pi * i / n) for i in range(n + 1)]
        qv = quadratic_variation(f)
        print(f"    n={n:>7,}: QV = {qv:.5f}")
        if prev is not None:
            assert qv < prev / 5, "smooth QV must vanish ~1/n"
        prev = qv
    assert prev < 0.01
    print("  -> |dW| ~ sqrt(dt) makes dW^2 ~ dt survive the sum; |df| ~ dt does not.")
    print("     This surviving second-order term IS Ito calculus (Day 20).")


def demo_nondifferentiability(seed=22):
    print("Demo 4: non-differentiability — E|dW/dt| ~ 1/sqrt(dt) blows up")
    rng = random.Random(seed)
    M = 20_000
    prev = None
    for dt in (0.01, 0.0025, 0.000625):
        # E|dW|/dt = sqrt(2*dt/pi)/dt = sqrt(2/(pi*dt))
        est = sum(abs(rng.gauss(0.0, math.sqrt(dt))) for _ in range(M)) / M / dt
        theo = math.sqrt(2.0 / (math.pi * dt))
        print(f"    dt={dt:<9g} E|dW/dt| = {est:8.2f}   (theory {theo:8.2f})")
        if prev is not None:
            ratio = est / prev
            assert 1.7 < ratio < 2.3, "quartering dt must ~double the quotient"
        prev = est
    print("  -> difference quotients diverge like 1/sqrt(dt): no derivative exists.")
    print("     Velocity of a price is meaningless; variance per unit time is not.")


def demo_reflection_principle(seed=23):
    print("Demo 5: reflection principle — P(max W <= t hits a) = 2*(1-Phi(a/sqrt t))")
    rng = random.Random(seed)
    M, n, t = 4000, 512, 1.0
    for a in (0.5, 1.0):
        hits = 0
        for _ in range(M):
            if running_max(simulate_brownian_path(t, n, rng)) >= a:
                hits += 1
        mc = hits / M
        theo = reflection_max_prob(a, t)
        print(f"    a={a}: MC = {mc:.4f}   formula = {theo:.4f}")
        # Discrete monitoring only checks n points, so it MISSES some crossings:
        # the MC estimate is biased LOW by O(1/sqrt(n)). Allow for that.
        assert theo - 0.06 < mc < theo + 0.03, "MC must sit just under the formula"
    print("  -> reflect the path after it first touches a: {touch, end below} <->")
    print("     {end above} pairs up, so P(hit) = 2*P(W_t > a). The small MC")
    print("     shortfall is discrete monitoring (finite n misses crossings) —")
    print("     the exact same bias desks correct for in barrier-option pricing.")


if __name__ == "__main__":
    print("Day 19: From Random Walk to Brownian Motion")
    print("=" * 72)
    demo_scaling_limit(); print()
    demo_increment_properties(); print()
    demo_quadratic_variation(); print()
    demo_nondifferentiability(); print()
    demo_reflection_principle()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. BM = scaling limit of a +-sqrt(dt) random walk: W_0=0, independent
     Gaussian increments W_t-W_s ~ N(0,t-s), continuous paths.
  2. Var(W_t)=t, Cov(W_s,W_t)=min(s,t) — derive by splitting W_t at time s.
  3. Quadratic variation: sum dW^2 over [0,t] -> t (mean t, variance ~2t^2/n).
     Smooth functions have QV=0. "dW^2 = dt" is the engine of Ito calculus.
  4. Paths are nowhere differentiable: |dW|~sqrt(dt) so |dW/dt|~1/sqrt(dt).
  5. Reflection principle: P(max_{s<=t} W_s >= a) = 2*(1-Phi(a/sqrt t)); the
     running max has the distribution of |W_t|. Discrete monitoring biases
     hit-probabilities low — a real barrier-pricing correction.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Shreve, "Stochastic Calculus for Finance II: Continuous-Time Models" —
#   Ch. 3 constructs Brownian motion, quadratic variation ([W]_t = t), and
#   the reflection principle (book).
# - Mörters & Peres, "Brownian Motion" — the modern graduate text on
#   sample-path properties (nowhere differentiability, the running max);
#   free book.
#   https://www.yuval-peres-books.com/brownian-motion/
# =============================================================================
