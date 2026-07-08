"""
Day 25: Time Series — AR/MA, ACF/PACF, Stationarity, GARCH(1,1)
===============================================================

Every QR loop with a data round (DE Shaw, Two Sigma, Citadel, Cubist, Jump,
WorldQuant) assumes you can look at a series and reason: is it stationary?
AR or MA? what do the ACF/PACF signatures say? and — the volatility question —
"returns are uncorrelated, so why is vol forecastable?" This lesson builds
each tool from scratch and closes with a GARCH(1,1) you simulate AND fit by
maximum likelihood with a hand-rolled optimizer, verifying parameter recovery.

THE MODELS.
    AR(1):  x_t = c + phi * x_{t-1} + eps_t        (today remembers yesterday)
    MA(1):  x_t = mu + eps_t + theta * eps_{t-1}   (today remembers yesterday's
                                                    SHOCK, nothing older)
    ARMA(p,q) combines both; AR(1) is OU in discrete time (Day 24).

STATIONARITY. AR(1) is (covariance-)stationary iff |phi| < 1: the mean
c/(1-phi) and variance sigma^2/(1-phi^2) exist and shocks decay like phi^k.
At phi = 1 (unit root / random walk) variance grows linearly in t — moments
of the level are meaningless, so you difference first. Everything you fit and
forecast assumes stationarity; that's why Day 24's unit-root test matters.

ACF / PACF — the identification fingerprints (computed from scratch below):
    ACF(k)  = Corr(x_t, x_{t-k}).
    PACF(k) = correlation of x_t with x_{t-k} AFTER regressing away the lags
              in between (Durbin-Levinson recursion gives it from the ACF).
    AR(1):  ACF decays geometrically (phi^k);  PACF CUTS OFF after lag 1.
    MA(1):  ACF cuts off after lag 1 (rho_1 = theta/(1+theta^2), rho_{k>1}=0);
            PACF decays.
    The duality (AR: ACF decays/PACF cuts; MA: ACF cuts/PACF decays) is the
    single most quotable time-series fact in interviews.

FITTING AR(1) = OLS of x_t on x_{t-1}; the one-step forecast is
E[x_{t+1}|x_t] = c + phi x_t with irreducible MSE sigma^2 — versus the
unconditional forecaster's MSE sigma^2/(1-phi^2). The gap IS the alpha.

VOLATILITY CLUSTERING & GARCH(1,1). Real returns: ~zero autocorrelation in
returns, strong positive autocorrelation in SQUARED returns ("large moves
follow large moves, of either sign" — Mandelbrot). The minimal model:

    eps_t = sigma_t * z_t,   z_t ~ N(0,1) iid
    sigma_t^2 = omega + alpha * eps_{t-1}^2 + beta * sigma_{t-1}^2

    - alpha: reaction to yesterday's shock;  beta: persistence of variance;
    - alpha + beta < 1 for stationarity; unconditional var = omega/(1-a-b);
    - eps_t is white noise (uncorrelated!) yet eps_t^2 is autocorrelated —
      exactly the stylized facts.

MLE: conditional on sigma_t^2, eps_t ~ N(0, sigma_t^2), so
    log L = sum_t [ -1/2 ( ln(2 pi sigma_t^2) + eps_t^2 / sigma_t^2 ) ]
with the sigma_t^2 recursion filtered forward from the unconditional variance.
No closed form — we MINIMIZE the negative log-likelihood with a from-scratch
Nelder-Mead simplex (reflect/expand/contract/shrink, constraint violations
penalized), and verify the true parameters are recovered within tolerance.

What you will be able to do after this lesson:
    - Identify AR vs MA from ACF/PACF signatures you computed yourself.
    - Explain stationarity and what breaks at phi=1.
    - Fit AR(1), forecast one step, and quantify the forecasting edge.
    - Write down GARCH(1,1), simulate it, and fit it by MLE from scratch.

Interview checkpoints:
    - "ACF decays, PACF cuts at 1 — what's the model?" (AR(1); duality)
    - "Returns are uncorrelated. Are they independent?" (no — squares
      correlate; volatility clusters; that's GARCH's whole point)
    - "What do alpha and beta mean in GARCH? What must their sum satisfy?"
      (shock reaction vs persistence; alpha+beta<1; uncond var w/(1-a-b))
    - "How would you fit GARCH without a library?" (filter sigma_t^2
      forward, Gaussian log-likelihood, numerical optimizer)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# ACF / PACF from scratch
# ─────────────────────────────────────────────────────────────────────

def acf(xs, max_lag):
    """Sample autocorrelations [rho_1 .. rho_max_lag] (biased estimator)."""
    n = len(xs)
    m = sum(xs) / n
    c0 = sum((x - m) ** 2 for x in xs) / n
    out = []
    for k in range(1, max_lag + 1):
        ck = sum((xs[i] - m) * (xs[i - k] - m) for i in range(k, n)) / n
        out.append(ck / c0)
    return out


def pacf(xs, max_lag):
    """Partial autocorrelations via the Durbin-Levinson recursion on the ACF."""
    rho = [1.0] + acf(xs, max_lag)
    phi_prev = {}                 # phi_{k-1, j}
    out = []
    for k in range(1, max_lag + 1):
        if k == 1:
            phi_kk = rho[1]
            phi_cur = {1: phi_kk}
        else:
            num = rho[k] - sum(phi_prev[j] * rho[k - j] for j in range(1, k))
            den = 1.0 - sum(phi_prev[j] * rho[j] for j in range(1, k))
            phi_kk = num / den
            phi_cur = {k: phi_kk}
            for j in range(1, k):
                phi_cur[j] = phi_prev[j] - phi_kk * phi_prev[k - j]
        out.append(phi_kk)
        phi_prev = phi_cur
    return out


# ─────────────────────────────────────────────────────────────────────
# AR(1) / MA(1): simulate, fit, forecast
# ─────────────────────────────────────────────────────────────────────

def simulate_ar1(c, phi, sigma, n, rng, burn=200):
    x = c / (1 - phi) if abs(phi) < 1 else 0.0
    out = []
    for i in range(n + burn):
        x = c + phi * x + rng.gauss(0.0, sigma)
        if i >= burn:
            out.append(x)
    return out


def simulate_ma1(mu, theta, sigma, n, rng):
    out, e_prev = [], rng.gauss(0.0, sigma)
    for _ in range(n):
        e = rng.gauss(0.0, sigma)
        out.append(mu + e + theta * e_prev)
        e_prev = e
    return out


def fit_ar1(xs):
    """OLS of x_t on x_{t-1}. Returns (c, phi, sigma2_resid)."""
    n = len(xs) - 1
    x0, x1 = xs[:-1], xs[1:]
    mx, my = sum(x0) / n, sum(x1) / n
    sxx = sum((a - mx) ** 2 for a in x0)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x0, x1))
    phi = sxy / sxx
    c = my - phi * mx
    resid = [b - (c + phi * a) for a, b in zip(x0, x1)]
    sigma2 = sum(r * r for r in resid) / (n - 2)
    return c, phi, sigma2


def ar1_forecast(x_t, c, phi):
    """One-step-ahead conditional mean: E[x_{t+1} | x_t] = c + phi x_t."""
    return c + phi * x_t


# ─────────────────────────────────────────────────────────────────────
# GARCH(1,1): simulate, likelihood, Nelder-Mead MLE
# ─────────────────────────────────────────────────────────────────────

def simulate_garch(omega, alpha, beta, n, rng, burn=500):
    """Return eps_1..eps_n from a GARCH(1,1) with Gaussian innovations."""
    var = omega / (1.0 - alpha - beta)          # start at unconditional var
    eps_prev, out = 0.0, []
    for i in range(n + burn):
        var = omega + alpha * eps_prev * eps_prev + beta * var
        eps = math.sqrt(var) * rng.gauss(0.0, 1.0)
        if i >= burn:
            out.append(eps)
        eps_prev = eps
    return out


def garch_variance_path(eps, omega, alpha, beta):
    """Filter sigma_t^2 forward (seeded at the unconditional variance)."""
    var = omega / (1.0 - alpha - beta)
    path = []
    for i, e in enumerate(eps):
        if i > 0:
            var = omega + alpha * eps[i - 1] * eps[i - 1] + beta * var
        path.append(var)
    return path


def garch_neg_loglik(params, eps):
    """Negative Gaussian log-likelihood; +inf outside the valid region."""
    omega, alpha, beta = params
    if omega <= 1e-8 or alpha < 0 or beta < 0 or alpha + beta >= 0.999:
        return float("inf")
    nll = 0.0
    var = omega / (1.0 - alpha - beta)
    for i, e in enumerate(eps):
        if i > 0:
            var = omega + alpha * eps[i - 1] * eps[i - 1] + beta * var
        nll += 0.5 * (math.log(2.0 * math.pi * var) + e * e / var)
    return nll


def nelder_mead(f, x0, step=0.05, iters=400):
    """Minimal Nelder-Mead simplex minimizer (reflect/expand/contract/shrink)."""
    dim = len(x0)
    simplex = [list(x0)]
    for i in range(dim):
        p = list(x0)
        p[i] += step
        simplex.append(p)
    fs = [f(p) for p in simplex]
    for _ in range(iters):
        order = sorted(range(dim + 1), key=lambda i: fs[i])
        simplex = [simplex[i] for i in order]
        fs = [fs[i] for i in order]
        centroid = [sum(p[j] for p in simplex[:-1]) / dim for j in range(dim)]
        worst = simplex[-1]
        refl = [centroid[j] + (centroid[j] - worst[j]) for j in range(dim)]
        f_r = f(refl)
        if f_r < fs[0]:
            expa = [centroid[j] + 2.0 * (centroid[j] - worst[j]) for j in range(dim)]
            f_e = f(expa)
            simplex[-1], fs[-1] = (expa, f_e) if f_e < f_r else (refl, f_r)
        elif f_r < fs[-2]:
            simplex[-1], fs[-1] = refl, f_r
        else:
            contr = [centroid[j] + 0.5 * (worst[j] - centroid[j]) for j in range(dim)]
            f_c = f(contr)
            if f_c < fs[-1]:
                simplex[-1], fs[-1] = contr, f_c
            else:                                # shrink toward the best point
                for i in range(1, dim + 1):
                    simplex[i] = [simplex[0][j] + 0.5 * (simplex[i][j] - simplex[0][j])
                                  for j in range(dim)]
                    fs[i] = f(simplex[i])
    best = min(range(dim + 1), key=lambda i: fs[i])
    return simplex[best], fs[best]


def fit_garch(eps, start=(0.2, 0.2, 0.6)):
    """MLE for GARCH(1,1). Returns (omega, alpha, beta)."""
    params, _ = nelder_mead(lambda p: garch_neg_loglik(p, eps), list(start))
    return tuple(params)


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_acf_pacf_signatures(seed=80):
    print("Demo 1: ACF/PACF fingerprints — AR decays/cuts, MA cuts/decays")
    rng = random.Random(seed)
    n, phi, theta = 20_000, 0.7, 0.6
    ar = simulate_ar1(0.0, phi, 1.0, n, rng)
    ma = simulate_ma1(0.0, theta, 1.0, n, rng)
    a_acf, a_pacf = acf(ar, 3), pacf(ar, 3)
    m_acf, m_pacf = acf(ma, 3), pacf(ma, 3)
    rho1_ma = theta / (1 + theta * theta)
    print(f"      AR(1) phi=0.7 : ACF  = {[f'{v:+.3f}' for v in a_acf]}  "
          f"(theory phi^k: +0.700 +0.490 +0.343)")
    print(f"                      PACF = {[f'{v:+.3f}' for v in a_pacf]}  (cuts after lag 1)")
    print(f"      MA(1) th=0.6  : ACF  = {[f'{v:+.3f}' for v in m_acf]}  "
          f"(theory {rho1_ma:+.3f} then 0)")
    print(f"                      PACF = {[f'{v:+.3f}' for v in m_pacf]}  (decays)")
    band = 2.0 / math.sqrt(n)                    # ~95% band for a zero acf
    assert abs(a_acf[0] - phi) < 0.03 and abs(a_acf[1] - phi ** 2) < 0.03
    assert abs(a_pacf[0] - phi) < 0.03 and abs(a_pacf[1]) < 3 * band, "AR PACF cut"
    assert abs(m_acf[0] - rho1_ma) < 0.03 and abs(m_acf[1]) < 3 * band, "MA ACF cut"
    assert abs(m_pacf[1]) > 5 * band, "MA PACF must NOT cut off (it decays)"
    print("  -> the duality is the identification tool: where the CUT is tells")
    print("     you which family; where the DECAY is tells you it's the other.")


def demo_stationarity(seed=81):
    print("Demo 2: stationarity — |phi|<1 variance settles; phi=1 variance grows")
    rng = random.Random(seed)
    phi, sigma, M = 0.7, 1.0, 400
    # AR(1): variance across paths at t=500 vs t=2000 both ~ sigma^2/(1-phi^2)
    # Random walk: variance at t grows like t.
    var_ar, var_rw = {}, {}
    for t_check in (500, 2000):
        ar_vals, rw_vals = [], []
        for _ in range(M):
            x, w = 0.0, 0.0
            for _ in range(t_check):
                x = phi * x + rng.gauss(0.0, sigma)
                w += rng.gauss(0.0, sigma)
            ar_vals.append(x)
            rw_vals.append(w)
        var_ar[t_check] = sum(v * v for v in ar_vals) / M
        var_rw[t_check] = sum(v * v for v in rw_vals) / M
    theo = sigma ** 2 / (1 - phi ** 2)
    print(f"      AR(1): Var(x_500) = {var_ar[500]:6.2f}, Var(x_2000) = "
          f"{var_ar[2000]:6.2f}   (theory {theo:.2f} both)")
    print(f"      RW   : Var(x_500) = {var_rw[500]:6.1f}, Var(x_2000) = "
          f"{var_rw[2000]:6.1f}   (theory 500 and 2000)")
    assert abs(var_ar[500] - theo) < 0.35 and abs(var_ar[2000] - theo) < 0.35
    ratio = var_rw[2000] / var_rw[500]
    assert 3.0 < ratio < 5.2, "random-walk variance must scale ~linearly in t"
    print("  -> at phi=1 the level has no stationary distribution: don't model")
    print("     it, DIFFERENCE it. (This is Day 24's unit-root test, from the")
    print("     other side.)")


def demo_ar1_fit_forecast(seed=82):
    print("Demo 3: fit AR(1) by OLS; the conditional forecast beats the mean")
    rng = random.Random(seed)
    c, phi, sigma, n = 0.5, 0.8, 1.0, 20_000
    xs = simulate_ar1(c, phi, sigma, n, rng)
    c_hat, phi_hat, s2_hat = fit_ar1(xs)
    print(f"      true (c, phi, sigma2) = ({c}, {phi}, {sigma ** 2})")
    print(f"      est  (c, phi, sigma2) = ({c_hat:.3f}, {phi_hat:.3f}, {s2_hat:.3f})")
    assert abs(phi_hat - phi) < 0.02 and abs(c_hat - c) < 0.06
    assert abs(s2_hat - sigma * sigma) < 0.05
    # Out-of-sample: forecast x_{t+1} with the model vs with the sample mean.
    test = simulate_ar1(c, phi, sigma, 5_000, rng)
    mean_x = sum(test) / len(test)
    mse_model = sum((test[i + 1] - ar1_forecast(test[i], c_hat, phi_hat)) ** 2
                    for i in range(len(test) - 1)) / (len(test) - 1)
    mse_uncond = sum((test[i + 1] - mean_x) ** 2
                     for i in range(len(test) - 1)) / (len(test) - 1)
    theo_uncond = sigma ** 2 / (1 - phi ** 2)
    print(f"      one-step MSE: model = {mse_model:.3f} (theory sigma2 = 1.0)  "
          f"unconditional = {mse_uncond:.3f} (theory {theo_uncond:.2f})")
    assert abs(mse_model - sigma * sigma) < 0.08
    assert mse_model < 0.5 * mse_uncond, "phi=0.8 memory is a big forecasting edge"
    print("  -> the R^2 of predictability is phi^2 = 64% here. Real markets give")
    print("     you basis points of this, not percent — same machinery though.")


def demo_volatility_clustering(seed=83):
    print("Demo 4: GARCH returns are uncorrelated — their SQUARES are not")
    rng = random.Random(seed)
    omega, alpha, beta, n = 0.1, 0.15, 0.80, 20_000
    eps = simulate_garch(omega, alpha, beta, n, rng)
    band = 2.0 / math.sqrt(n)
    r_acf = acf(eps, 3)
    sq_acf = acf([e * e for e in eps], 3)
    print(f"      ACF(returns)  lags 1-3: {[f'{v:+.3f}' for v in r_acf]}   "
          f"(95% band +-{band:.3f})")
    print(f"      ACF(returns^2) lags 1-3: {[f'{v:+.3f}' for v in sq_acf]}")
    assert all(abs(v) < 4 * band for v in r_acf), "returns ~ white noise"
    assert sq_acf[0] > 0.1 and sq_acf[1] > 0.08, "squares strongly autocorrelated"
    print("  -> uncorrelated is NOT independent. The sign is unpredictable; the")
    print("     SIZE is not — that asymmetry is what a vol desk actually trades.")


def demo_garch_mle(seed=84):
    print("Demo 5: fit GARCH(1,1) by MLE with hand-rolled Nelder-Mead")
    rng = random.Random(seed)
    true_p = (0.10, 0.10, 0.80)
    eps = simulate_garch(*true_p, 4_000, rng)
    fit_p = fit_garch(eps)
    nll_fit = garch_neg_loglik(fit_p, eps)
    nll_true = garch_neg_loglik(true_p, eps)
    print(f"      true  (omega, alpha, beta) = {true_p}")
    print(f"      fitted                     = ({fit_p[0]:.4f}, {fit_p[1]:.4f}, "
          f"{fit_p[2]:.4f})")
    print(f"      neg-loglik: fitted {nll_fit:.2f} <= at-true {nll_true:.2f}")
    assert nll_fit <= nll_true + 1e-6, "MLE must beat the true params in-sample"
    assert abs(fit_p[1] - true_p[1]) < 0.05, "alpha recovered"
    assert abs(fit_p[2] - true_p[2]) < 0.10, "beta recovered"
    persistence_gap = abs((fit_p[1] + fit_p[2]) - (true_p[1] + true_p[2]))
    assert persistence_gap < 0.06, "persistence alpha+beta recovered tightly"
    uncond_true = true_p[0] / (1 - true_p[1] - true_p[2])
    uncond_fit = fit_p[0] / (1 - fit_p[1] - fit_p[2])
    print(f"      unconditional variance: true {uncond_true:.3f}, fitted "
          f"{uncond_fit:.3f}")
    assert abs(uncond_fit - uncond_true) < 0.15
    print("  -> filter sigma_t^2 forward, sum Gaussian log-densities, optimize.")
    print("     alpha+beta (persistence) pins down fastest; omega and the split")
    print("     between alpha/beta need more data — say that in the interview.")


if __name__ == "__main__":
    print("Day 25: Time Series — AR/MA, ACF/PACF, Stationarity, GARCH")
    print("=" * 72)
    demo_acf_pacf_signatures(); print()
    demo_stationarity(); print()
    demo_ar1_fit_forecast(); print()
    demo_volatility_clustering(); print()
    demo_garch_mle()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. AR(1): ACF decays phi^k, PACF cuts at 1. MA(1): ACF cuts at 1
     (rho1 = theta/(1+theta^2)), PACF decays. The duality identifies models.
  2. Stationarity needs |phi|<1: mean c/(1-phi), var sigma^2/(1-phi^2).
     phi=1 => variance grows in t => difference before you model.
  3. AR(1) fit is OLS on the lag; one-step MSE sigma^2 vs unconditional
     sigma^2/(1-phi^2): predictability R^2 = phi^2.
  4. Stylized facts: returns uncorrelated, squared returns autocorrelated —
     volatility clusters. Uncorrelated is not independent.
  5. GARCH(1,1): sig2_t = omega + alpha eps2_{t-1} + beta sig2_{t-1};
     alpha+beta<1; uncond var omega/(1-alpha-beta). MLE = filter variance
     forward + Gaussian loglik + any decent optimizer (Nelder-Mead here);
     parameters recover from ~4k points, persistence tightest.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Engle (1982), "Autoregressive Conditional Heteroscedasticity with
#   Estimates of the Variance of United Kingdom Inflation," Econometrica 50
#   — the original ARCH model of volatility clustering.
#   http://www.econ.uiuc.edu/~econ508/Papers/engle82.pdf
# - Bollerslev (1986), "Generalized Autoregressive Conditional
#   Heteroskedasticity," Journal of Econometrics 31 — GARCH(1,1), the
#   alpha+beta persistence, and the unconditional variance.
#   http://public.econ.duke.edu/~boller/Published_Papers/joe_86.pdf
# - Hamilton, "Time Series Analysis" — Ch. 3-5 (ARMA, stationarity, ACF/
#   PACF) and Ch. 21 (ARCH/GARCH), the standard reference (book).
# =============================================================================
