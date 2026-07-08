"""
Day 20: Ito Calculus — dW^2 = dt, Ito's Lemma, SDEs (GBM & OU)
==============================================================

Day 19 established the one non-classical fact: Brownian increments scale like
sqrt(dt), so squared increments sum to something FINITE (<W>_t = t). Today that
fact becomes a calculus. This is the core of the HRT/Jump/Citadel/Cubist QR
screen: "derive Ito's lemma", "solve the GBM SDE", "what process mean-reverts
and what is its stationary variance?" are all standard, and the interviewer
wants the DERIVATION, not the formula.

WHY dW^2 = dt (and why ordinary calculus breaks). Over a step dt, dW ~ N(0,dt):
    E[dW^2] = dt,   Var(dW^2) = 2*dt^2.
Sum n = t/dt of these: the means add to t, the variances add to 2*t*dt -> 0.
So the SUM of dW^2 terms is deterministic in the limit — squared noise behaves
like TIME. Meanwhile dW*dt ~ dt^{3/2} and dt^2 vanish faster than dt. Rules:
    dW^2 = dt,    dW*dt = 0,    dt^2 = 0.

ITO'S LEMMA — Taylor plus the rules above. For smooth f(t, x) and X with
dX = a dt + b dW:

    df = f_t dt + f_x dX + (1/2) f_xx (dX)^2 + (higher order -> 0)
    (dX)^2 = (a dt + b dW)^2 = b^2 dW^2 + O(dt^{3/2}) = b^2 dt

    =>  df = (f_t + a f_x + (1/2) b^2 f_xx) dt + b f_x dW

The extra "(1/2) f_xx b^2 dt" is the ITO CORRECTION — it exists because dW^2
is order dt, not dt^2. In ordinary calculus the second-order Taylor term dies;
here it survives. That's the entire difference.

WORKED APPLICATIONS (do these on paper until automatic):

1) f(W) = W^2:  df = 2W dW + (1/2)(2) dW^2 = 2W dW + dt.
   Integrate: W_t^2 = 2*int W dW + t, i.e. int_0^t W dW = (W_t^2 - t)/2.
   Consequence: W_t^2 - t is a martingale (the dW integral has mean 0).

2) log-price. GBM: dS = mu*S dt + sigma*S dW. Let f = ln S:
   f_x = 1/S, f_xx = -1/S^2, so
   d(ln S) = (1/S)(mu S dt + sigma S dW) + (1/2)(-1/S^2)(sigma^2 S^2 dt)
           = (mu - sigma^2/2) dt + sigma dW.
   Log-price is a BM with drift mu - sigma^2/2 — NOT mu. The -sigma^2/2 is
   the Ito correction; it is why "average log return" < "average return"
   (volatility drag), a favorite interview probe.

3) GBM solved exactly. Integrate 2):
   S_t = S_0 * exp((mu - sigma^2/2) t + sigma W_t).
   E[S_t] = S_0 e^{mu t} (the lognormal mean restores the sigma^2/2).

SIMULATING SDEs — Euler-Maruyama discretizes dX = a dt + b dW as
    X_{k+1} = X_k + a(X_k) dt + b(X_k) sqrt(dt) Z_k.
For multiplicative noise (like GBM) its STRONG error (pathwise, vs the exact
solution driven by the SAME noise) is order sqrt(dt): halving dt shrinks the
error by ~sqrt(2). We verify that convergence rate numerically. When an exact
transition exists (GBM, OU) always prefer it — zero discretization error.

ORNSTEIN-UHLENBECK — the mean-reversion workhorse (rates, spreads, vol, and
the stat-arb model of Day 24):
    dX = kappa (mu - X) dt + sigma dW      (pull toward mu at speed kappa)
Solve by Ito on f = e^{kappa t} X:  df = kappa e^{kt} mu dt + e^{kt} sigma dW,
which integrates to the EXACT transition (s -> s+dt):
    X_{t+dt} = mu + (X_t - mu) e^{-kappa dt} + sigma * sqrt((1 - e^{-2 kappa dt})
               / (2 kappa)) * Z
Stationary distribution: N(mu, sigma^2 / (2 kappa)). Half-life of a deviation:
ln(2)/kappa. We verify the stationary variance by simulation.

What you will be able to do after this lesson:
    - Derive Ito's lemma from Taylor + dW^2 = dt, in under two minutes.
    - Apply it: d(W^2), d(ln S), solve GBM exactly.
    - Simulate SDEs and KNOW the discretization error order you carry.
    - Recognize OU as the mean-reversion SDE; state its stationary variance.

Interview checkpoints:
    - "Why is d(ln S) drift mu - sigma^2/2?" (Ito correction, f_xx term)
    - "Prove W_t^2 - t is a martingale." (d(W^2) = 2W dW + dt)
    - "Euler-Maruyama error order for GBM?" (strong order 1/2)
    - "Stationary variance of OU?" (sigma^2 / (2 kappa); balance noise vs pull)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# dW^2 = dt: the quadratic-variation limit, quantified
# ─────────────────────────────────────────────────────────────────────

def qv_of_brownian(t, n, rng):
    """Quadratic variation of one BM path on [0,t] with n steps."""
    sd = math.sqrt(t / n)
    return sum(rng.gauss(0.0, sd) ** 2 for _ in range(n))


# ─────────────────────────────────────────────────────────────────────
# SDE simulators
# ─────────────────────────────────────────────────────────────────────

def gbm_exact_terminal(s0, mu, sigma, t, w_t):
    """Exact GBM solution S_t = S_0 exp((mu - sigma^2/2) t + sigma W_t)."""
    return s0 * math.exp((mu - 0.5 * sigma * sigma) * t + sigma * w_t)


def gbm_paths_euler_vs_exact(s0, mu, sigma, t, n, rng):
    """One path simulated BOTH ways from the SAME Brownian increments.

    Returns (euler_terminal, exact_terminal). The gap is pure discretization
    error — the noise is identical, so this isolates the scheme's error.
    """
    dt = t / n
    sqdt = math.sqrt(dt)
    s_euler, w = s0, 0.0
    for _ in range(n):
        z = rng.gauss(0.0, 1.0)
        dw = sqdt * z
        s_euler += mu * s_euler * dt + sigma * s_euler * dw
        w += dw
    return s_euler, gbm_exact_terminal(s0, mu, sigma, t, w)


def ou_exact_step(x, kappa, mu, sigma, dt, z):
    """Exact OU transition over dt given a standard normal draw z."""
    e = math.exp(-kappa * dt)
    sd = sigma * math.sqrt((1.0 - e * e) / (2.0 * kappa))
    return mu + (x - mu) * e + sd * z


def ou_stationary_var(sigma, kappa):
    """Stationary variance of OU: sigma^2 / (2*kappa)."""
    return sigma * sigma / (2.0 * kappa)


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_dw_squared_is_dt(seed=30):
    print("Demo 1: dW^2 = dt — the sum of squared increments concentrates on t")
    rng = random.Random(seed)
    t, M = 1.0, 800
    stds = {}
    for n in (16, 256):
        qvs = [qv_of_brownian(t, n, rng) for _ in range(M)]
        mean = sum(qvs) / M
        sd = math.sqrt(sum((q - mean) ** 2 for q in qvs) / M)
        stds[n] = sd
        print(f"    n={n:4d}: E[QV] = {mean:.4f}  sd(QV) = {sd:.4f} "
              f"(theory sd = sqrt(2/n) = {math.sqrt(2.0 / n):.4f})")
        assert abs(mean - t) < 0.03, "mean QV must equal t at every n"
    ratio = stds[16] / stds[256]
    print(f"    sd ratio (n 16 -> 256, 16x finer) = {ratio:.2f}  (theory 4)")
    assert 3.0 < ratio < 5.5, "sd of QV must shrink like 1/sqrt(n)"
    print("  -> mean t, variance -> 0: dW^2 aggregates to TIME. dW*dt and dt^2")
    print("     die faster. Those three rules make Ito's lemma a Taylor exercise.")


def demo_ito_on_w_squared(seed=31):
    print("Demo 2: Ito on f=W^2 — d(W^2) = 2W dW + dt, so W_t^2 - t is a martingale")
    rng = random.Random(seed)
    # Pathwise identity: W_T^2 = sum 2*W_i*dW_i + sum dW_i^2  (exact algebra);
    # Ito replaces sum dW^2 with T, and the replacement error -> 0 with n.
    t, n = 1.0, 50_000
    sd = math.sqrt(t / n)
    w, ito_integral, qv = 0.0, 0.0, 0.0
    for _ in range(n):
        dw = rng.gauss(0.0, sd)
        ito_integral += 2.0 * w * dw
        qv += dw * dw
        w += dw
    lhs = w * w
    rhs_exact = ito_integral + qv       # exact telescoping identity
    rhs_ito = ito_integral + t          # Ito's replacement dW^2 -> dt
    print(f"    W_T^2                    = {lhs:.5f}")
    print(f"    sum(2W dW) + sum(dW^2)   = {rhs_exact:.5f}   (exact identity)")
    print(f"    sum(2W dW) + t           = {rhs_ito:.5f}   (Ito)")
    assert abs(lhs - rhs_exact) < 1e-9, "telescoping identity is exact algebra"
    assert abs(lhs - rhs_ito) < 0.05, "Ito's dW^2 -> dt is accurate at fine mesh"
    # Martingale check: E[W_t^2 - t] = 0 across paths.
    M, n2 = 4000, 64
    vals = []
    for _ in range(M):
        w2 = sum(rng.gauss(0.0, math.sqrt(t / n2)) for _ in range(n2))
        vals.append(w2 * w2 - t)
    mean = sum(vals) / M
    se = math.sqrt(sum((v - mean) ** 2 for v in vals) / M / M)
    print(f"    E[W_1^2 - 1] = {mean:+.4f} +- {se:.4f}  (0 within ~3 SE)")
    assert abs(mean) < 3.5 * se
    print("  -> the dt term in d(W^2) exactly accounts for E[W_t^2]=t; what's")
    print("     left (the dW integral) has mean zero: W^2 - t is a martingale.")


def demo_log_price_drift(seed=32):
    print("Demo 3: d(ln S) = (mu - sigma^2/2) dt + sigma dW — volatility drag")
    rng = random.Random(seed)
    s0, mu, sigma, t, M = 100.0, 0.10, 0.40, 1.0, 20_000
    logs, prices = [], []
    for _ in range(M):
        w_t = rng.gauss(0.0, math.sqrt(t))
        s_t = gbm_exact_terminal(s0, mu, sigma, t, w_t)
        logs.append(math.log(s_t / s0))
        prices.append(s_t)
    mlog = sum(logs) / M
    se = math.sqrt(sum((x - mlog) ** 2 for x in logs) / M / M)
    theo = (mu - 0.5 * sigma * sigma) * t
    mprice = sum(prices) / M
    print(f"    E[ln(S_T/S_0)] = {mlog:+.4f} +- {se:.4f}   theory mu - s^2/2 = {theo:+.4f}")
    print(f"    E[S_T] = {mprice:.2f}                       theory S_0 e^(mu T) = "
          f"{s0 * math.exp(mu * t):.2f}")
    assert abs(mlog - theo) < 3.5 * se, "log drift must show the -sigma^2/2 drag"
    assert abs(mprice - s0 * math.exp(mu * t)) < 1.5, "lognormal mean restores it"
    print("  -> mu=10% but average LOG growth is only 2%: the Ito correction is")
    print("     real money (volatility drag). E[S_T] still grows at mu — the")
    print("     lognormal's convexity (Jensen) gives the sigma^2/2 back.")


def demo_euler_convergence(seed=33):
    print("Demo 4: Euler-Maruyama strong error ~ sqrt(dt) (order 1/2 for GBM)")
    rng = random.Random(seed)
    s0, mu, sigma, t, M = 100.0, 0.05, 0.30, 1.0, 800
    errs = {}
    for n in (32, 128, 512):
        tot = 0.0
        for _ in range(M):
            e, x = gbm_paths_euler_vs_exact(s0, mu, sigma, t, n, rng)
            tot += abs(e - x)
        errs[n] = tot / M
        print(f"    steps={n:4d}: E|S_euler - S_exact| = {errs[n]:.4f}")
    r1, r2 = errs[32] / errs[128], errs[128] / errs[512]
    print(f"    error ratios per 4x refinement: {r1:.2f}, {r2:.2f}  "
          f"(strong order 1/2 => sqrt(4) = 2)")
    assert errs[32] > errs[128] > errs[512], "error must fall as dt shrinks"
    assert 1.5 < r1 < 3.0 and 1.5 < r2 < 3.0, "ratio ~2 per 4x steps = order 1/2"
    print("  -> pathwise accuracy improves only like sqrt(dt). Exact transitions")
    print("     (GBM, OU) have NO discretization error — use them when they exist.")


def demo_ou_stationary(seed=34):
    print("Demo 5: OU mean reversion — stationary variance sigma^2/(2 kappa)")
    rng = random.Random(seed)
    kappa, mu, sigma, dt = 2.0, 5.0, 0.5, 0.01
    n, burn = 400_000, 2_000
    x, samples = 0.0, []                # start far from mu to SEE the pull
    for i in range(n):
        x = ou_exact_step(x, kappa, mu, sigma, dt, rng.gauss(0.0, 1.0))
        if i >= burn:
            samples.append(x)
    m = sum(samples) / len(samples)
    var = sum((s - m) ** 2 for s in samples) / len(samples)
    theo = ou_stationary_var(sigma, kappa)
    print(f"    kappa={kappa}, mu={mu}, sigma={sigma}")
    print(f"    long-run mean = {m:.3f}   (theory mu = {mu})")
    print(f"    long-run var  = {var:.5f} (theory sigma^2/2kappa = {theo:.5f})")
    print(f"    half-life of a deviation = ln2/kappa = {math.log(2) / kappa:.3f}")
    assert abs(m - mu) < 0.05
    assert abs(var - theo) < 0.15 * theo, "stationary variance must match sigma^2/2k"
    # Autocorrelation decays like e^{-kappa * lag}: check one lag.
    lag = int(0.5 / dt)                 # lag of 0.5 time units
    xs, ys = samples[:-lag], samples[lag:]
    mx = sum(xs) / len(xs); my = sum(ys) / len(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / len(xs)
    ac = cov / var
    print(f"    autocorr(lag 0.5) = {ac:.3f}   (theory e^-kappa*0.5 = "
          f"{math.exp(-kappa * 0.5):.3f})")
    assert abs(ac - math.exp(-kappa * 0.5)) < 0.06
    print("  -> pull kappa fights noise sigma; they balance at var sigma^2/(2k).")
    print("     OU is the model behind every 'spread mean-reverts' trade (Day 24).")


if __name__ == "__main__":
    print("Day 20: Ito Calculus — dW^2 = dt, Ito's Lemma, SDEs")
    print("=" * 72)
    demo_dw_squared_is_dt(); print()
    demo_ito_on_w_squared(); print()
    demo_log_price_drift(); print()
    demo_euler_convergence(); print()
    demo_ou_stationary()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Rules: dW^2 = dt (mean dt, vanishing variance), dW*dt = 0, dt^2 = 0.
  2. Ito's lemma = Taylor to 2nd order + those rules:
     df = (f_t + a f_x + b^2 f_xx / 2) dt + b f_x dW. The f_xx term is the
     Ito correction — it survives because dW^2 is order dt.
  3. d(W^2) = 2W dW + dt  =>  W_t^2 - t is a martingale.
  4. d(ln S) = (mu - sigma^2/2) dt + sigma dW: volatility drag. GBM exactly:
     S_t = S_0 exp((mu - sigma^2/2)t + sigma W_t); E[S_t] = S_0 e^(mu t).
  5. Euler-Maruyama carries strong error O(sqrt(dt)); exact transitions (GBM,
     OU) carry none. Know which error you're holding.
  6. OU: dX = kappa(mu - X)dt + sigma dW; stationary N(mu, sigma^2/(2 kappa));
     half-life ln2/kappa; autocorr e^(-kappa lag). THE mean-reversion SDE.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Øksendal, "Stochastic Differential Equations: An Introduction with
#   Applications" — Ch. 4 builds the Itô integral and Itô's lemma; later
#   chapters cover the OU process (book).
# - Shreve, "Stochastic Calculus for Finance II" — Ch. 4 "Stochastic
#   Calculus": the Itô-Doeblin formula, dW^2 = dt, and GBM (book).
# =============================================================================
