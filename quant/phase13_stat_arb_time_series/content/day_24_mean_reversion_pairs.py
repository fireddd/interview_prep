"""
Day 24: Mean Reversion & Pairs — OU Estimation, Cointegration, Stat-Arb
=======================================================================

Phase 11 gave you the OU process as an SDE. Stat-arb desks (DE Shaw, Two
Sigma, Millennium/WorldQuant pods, Citadel GQS, Jump) live on its empirical
twin: "here's a spread — is it mean-reverting? estimate its half-life; when
do you trade it?" and the classic trap question "what's the difference
between correlation and cointegration?" This lesson builds the full chain:
estimate OU from data, test for cointegration honestly, then backtest a
pairs trade and see WHY cointegration (not correlation) is the license.

OU ESTIMATION FROM A DISCRETE SERIES. The exact OU transition (Day 20):
    X_{t+dt} = mu + (X_t - mu) e^{-kappa dt} + noise
is an AR(1) in disguise:  X_{t+1} = a + b X_t + eps,  with
    b = e^{-kappa dt},   a = mu (1 - b),   Var(eps) = sigma^2 (1-b^2)/(2 kappa)
So: OLS-regress X_{t+1} on X_t, then invert:
    kappa = -ln(b)/dt,   mu = a/(1-b),   sigma = sd(eps) * sqrt(2 kappa/(1-b^2))
    HALF-LIFE = ln(2)/kappa — the number desks actually quote ("this spread
    has a 3-day half-life"). We verify parameter recovery on simulated data.

CORRELATION vs COINTEGRATION — the interview classic. Correlation is about
RETURNS moving together today. Cointegration is about LEVELS being chained
together forever: A and B (each a random walk / I(1)) are cointegrated if
some combination A - h*B is STATIONARY (I(0)). Two series can be:
    - highly return-correlated yet NOT cointegrated: their spread is itself a
      random walk and drifts off to infinity — trading it has no anchor;
    - cointegrated: the spread is OU-like and every deviation is a trade.
Only cointegration gives mean reversion of the SPREAD. Correlation decides
your hedge's short-term variance; cointegration decides whether convergence
is a property of the pair or a hope.

ENGLE-GRANGER TWO-STEP (educational implementation):
    Step 1: OLS  B_t = c + h * A_t  ->  hedge ratio h, residual z_t.
    Step 2: unit-root (ADF-style) test on z_t: regress
                dz_t = alpha + rho * z_{t-1} + err
            and compute the t-statistic of rho. Under the null (unit root, no
            cointegration) rho ~ 0; a t-stat far enough below 0 rejects.
LIMITATIONS, honestly: (1) the t-stat is NOT Student-t under the null — it
follows the Dickey-Fuller distribution, so we compare to the TABULATED 5%
critical value ~ -3.34 for Engle-Granger with an estimated hedge ratio (more
negative than the plain ADF -2.86, because step 1's OLS makes residuals look
as stationary as possible); (2) we include no lagged dz terms, which assumes
AR(1) residual dynamics ("DF", not "augmented DF"); (3) small samples lose
power. Real desks use tabulated critical values and lag selection; the
mechanics below are the real mechanics.

PAIRS TRADING BACKTEST. Estimate h and the spread's mean/sd on an IN-SAMPLE
window; trade OUT-OF-SAMPLE on the z-score z = (spread - mean)/sd:
    enter short-spread at z > 2 (sell A, buy h*B), long-spread at z < -2,
    exit at |z| < 0.5. PnL per round trip ~ the z-distance you capture * sd.
We verify: positive expectancy on truly cointegrated pairs; ~zero (and wildly
dispersed) on merely-correlated pairs. Same code, same thresholds — the only
difference is whether the spread actually mean-reverts.

What you will be able to do after this lesson:
    - Map OU <-> AR(1) and estimate kappa/mu/sigma/half-life by regression.
    - Define cointegration precisely and contrast it with correlation.
    - Run Engle-Granger and state exactly what its caveats are.
    - Explain why a pairs trade needs cointegration, with backtest numbers.

Interview checkpoints:
    - "How do you estimate the half-life of a spread?" (AR(1) fit; -ln b/dt;
      ln2/kappa)
    - "Correlation vs cointegration?" (returns co-move vs levels co-chained;
      only the latter makes the spread stationary)
    - "How do you test for cointegration?" (Engle-Granger: OLS hedge, then
      unit-root test on residuals against DF critical values — not t-tables)
    - "Two stocks are 95% correlated — pairs-trade them?" (not sufficient:
      spread can still be a random walk; test the residual)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Small regression helpers (pure Python)
# ─────────────────────────────────────────────────────────────────────

def ols(xs, ys):
    """Simple OLS of y on x with intercept. Returns (intercept, slope, residuals)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    resid = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    return intercept, slope, resid


# ─────────────────────────────────────────────────────────────────────
# OU simulation & estimation
# ─────────────────────────────────────────────────────────────────────

def simulate_ou(x0, kappa, mu, sigma, dt, n, rng):
    """Exact-transition OU path of n+1 points (no discretization error)."""
    e = math.exp(-kappa * dt)
    sd = sigma * math.sqrt((1.0 - e * e) / (2.0 * kappa))
    path = [x0]
    for _ in range(n):
        path.append(mu + (path[-1] - mu) * e + sd * rng.gauss(0.0, 1.0))
    return path


def estimate_ou(path, dt):
    """AR(1)-regression OU estimator. Returns (kappa, mu, sigma).

    Regress X_{t+1} on X_t: b = e^{-kappa dt}, a = mu(1-b),
    Var(eps) = sigma^2 (1 - b^2) / (2 kappa).
    """
    xs, ys = path[:-1], path[1:]
    a, b, resid = ols(xs, ys)
    if not (0.0 < b < 1.0):
        raise ValueError("series does not look mean-reverting (b outside (0,1))")
    kappa = -math.log(b) / dt
    mu = a / (1.0 - b)
    var_eps = sum(r * r for r in resid) / (len(resid) - 2)
    sigma = math.sqrt(var_eps * 2.0 * kappa / (1.0 - b * b))
    return kappa, mu, sigma


def half_life(kappa):
    """Half-life of an OU deviation: ln(2)/kappa (in the units of kappa)."""
    return math.log(2.0) / kappa


# ─────────────────────────────────────────────────────────────────────
# Cointegration: pair generators + Engle-Granger
# ─────────────────────────────────────────────────────────────────────

def make_cointegrated_pair(n, rng, hedge=1.5, spread_kappa=0.15, spread_sigma=1.0):
    """(A, B) sharing ONE random-walk trend: B = hedge*A + OU spread.

    A is a random walk; B is chained to it, so B - hedge*A is stationary OU.
    """
    a, path_a = 100.0, []
    for _ in range(n):
        a += rng.gauss(0.0, 1.0)
        path_a.append(a)
    spread = simulate_ou(0.0, spread_kappa, 0.0, spread_sigma, 1.0, n - 1, rng)
    path_b = [hedge * x + s for x, s in zip(path_a, spread)]
    return path_a, path_b


def make_correlated_only_pair(n, rng, rho=0.9):
    """(A, B): random walks with correlated INCREMENTS but independent levels.

    Returns are rho-correlated, yet no combination of levels is stationary —
    the spread is itself a random walk (variance grows without bound).
    """
    a, b = 100.0, 150.0
    path_a, path_b = [], []
    c = math.sqrt(1.0 - rho * rho)
    for _ in range(n):
        z1, z2 = rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0)
        a += z1
        b += 1.5 * (rho * z1 + c * z2)      # same 1.5 'beta', shared shock rho
        path_a.append(a)
        path_b.append(b)
    return path_a, path_b


def adf_tstat(series):
    """Dickey-Fuller t-stat: regress dz_t on z_{t-1} (with intercept).

    Returns the t-statistic of rho in dz = alpha + rho*z_{t-1}. NOTE: under
    the unit-root null this is NOT Student-t distributed — compare against
    Dickey-Fuller critical values (~ -2.86 plain, ~ -3.34 for Engle-Granger
    residuals at 5%), never against +-1.96.
    """
    z_lag = series[:-1]
    dz = [series[i + 1] - series[i] for i in range(len(series) - 1)]
    alpha, rho, resid = ols(z_lag, dz)
    n = len(dz)
    s2 = sum(r * r for r in resid) / (n - 2)
    mx = sum(z_lag) / n
    sxx = sum((x - mx) ** 2 for x in z_lag)
    se_rho = math.sqrt(s2 / sxx)
    return rho / se_rho


def engle_granger(path_a, path_b):
    """Two-step Engle-Granger. Returns (hedge_ratio, tstat, residuals).

    Step 1: OLS B on A -> hedge ratio and residual spread.
    Step 2: DF t-stat on the residuals. Reject 'no cointegration' at 5% if
    tstat < -3.34 (tabulated EG critical value; estimated hedge ratio).
    """
    intercept, hedge, resid = ols(path_a, path_b)
    return hedge, adf_tstat(resid), resid


EG_CRIT_5PCT = -3.34


# ─────────────────────────────────────────────────────────────────────
# Pairs backtest
# ─────────────────────────────────────────────────────────────────────

def pairs_backtest(path_a, path_b, split=0.5, entry_z=2.0, exit_z=0.5):
    """In-sample: estimate hedge + spread mean/sd. Out-of-sample: trade z-scores.

    Position +1 = long spread (buy B, sell hedge*A) entered at z < -entry_z;
    -1 = short spread at z > +entry_z; flat when |z| < exit_z. PnL is marked
    on the spread B - h*A. Returns total out-of-sample PnL.
    """
    n_in = int(len(path_a) * split)
    _, hedge, resid_in = ols(path_a[:n_in], path_b[:n_in])
    m = sum(resid_in) / len(resid_in)
    sd = math.sqrt(sum((r - m) ** 2 for r in resid_in) / len(resid_in))
    spread = [b - hedge * a for a, b in zip(path_a[n_in:], path_b[n_in:])]
    pos, pnl = 0, 0.0
    for i in range(1, len(spread)):
        pnl += pos * (spread[i] - spread[i - 1])
        z = (spread[i] - m) / sd
        if pos == 0:
            if z > entry_z:
                pos = -1
            elif z < -entry_z:
                pos = +1
        elif abs(z) < exit_z:
            pos = 0
    return pnl


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_ou_estimation(seed=70):
    print("Demo 1: estimate OU (kappa, mu, sigma, half-life) by AR(1) regression")
    rng = random.Random(seed)
    kappa, mu, sigma, dt, n = 0.2, 10.0, 1.0, 1.0, 20_000
    path = simulate_ou(10.0, kappa, mu, sigma, dt, n, rng)
    k_hat, m_hat, s_hat = estimate_ou(path, dt)
    print(f"      true : kappa={kappa:.3f}  mu={mu:.3f}  sigma={sigma:.3f}  "
          f"half-life={half_life(kappa):.2f}")
    print(f"      est  : kappa={k_hat:.3f}  mu={m_hat:.3f}  sigma={s_hat:.3f}  "
          f"half-life={half_life(k_hat):.2f}")
    assert abs(k_hat - kappa) < 0.03, "kappa recovery"
    assert abs(m_hat - mu) < 0.15, "mu recovery"
    assert abs(s_hat - sigma) < 0.05, "sigma recovery"
    print("  -> X_{t+1} = a + bX_t + eps with b = e^-kappa*dt: OLS, then invert.")
    print("     Quote the HALF-LIFE (ln2/kappa) — it sets your holding period")
    print("     and whether the strategy's costs can possibly be paid.")


def demo_correlation_vs_cointegration(seed=71):
    print("Demo 2: correlated is NOT cointegrated — watch the spreads")
    rng = random.Random(seed)
    n = 2000
    a1, b1 = make_cointegrated_pair(n, rng)
    a2, b2 = make_correlated_only_pair(n, rng)

    def incr_corr(pa, pb):
        da = [pa[i + 1] - pa[i] for i in range(len(pa) - 1)]
        db = [pb[i + 1] - pb[i] for i in range(len(pb) - 1)]
        _, slope, _ = ols(da, db)
        sa = math.sqrt(sum(x * x for x in da))
        sb = math.sqrt(sum(x * x for x in db))
        return sum(x * y for x, y in zip(da, db)) / (sa * sb)

    def spread_var_growth(pa, pb):
        _, h, resid = ols(pa, pb)
        half = len(resid) // 2
        v1 = sum(r * r for r in resid[:half]) / half
        m2 = sum(resid[half:]) / half
        v2 = sum((r - m2) ** 2 for r in resid[half:]) / half
        return v1, v2

    c1, c2 = incr_corr(a1, b1), incr_corr(a2, b2)
    print(f"      cointegrated pair : return corr = {c1:.3f}")
    print(f"      correlated-only   : return corr = {c2:.3f}   <- looks similar!")
    assert c2 > 0.8, "the trap pair really is highly correlated"
    hedge1, t1, _ = engle_granger(a1, b1)
    hedge2, t2, _ = engle_granger(a2, b2)
    print(f"      Engle-Granger t-stat: cointegrated {t1:.2f}  vs  "
          f"correlated-only {t2:.2f}  (5% critical {EG_CRIT_5PCT})")
    assert t1 < EG_CRIT_5PCT, "true pair must reject the unit root"
    assert t2 > EG_CRIT_5PCT, "correlated-only must FAIL to reject"
    assert abs(hedge1 - 1.5) < 0.05, "step 1 recovers the true hedge ratio"
    print("  -> similar return correlations, opposite spread behavior. Levels,")
    print("     not returns, decide whether deviations must come back.")
    print("     (Caveats: DF critical values are tabulated, not Student-t; no")
    print("      lag terms here; small samples lose power. Know these.)")


def demo_pairs_backtest(seed=72):
    print("Demo 3: pairs backtest — expectancy needs cointegration")
    n, episodes = 2000, 40
    pnl_coint, pnl_corr = [], []
    for i in range(episodes):
        rng = random.Random(seed * 1000 + i)
        a, b = make_cointegrated_pair(n, rng)
        pnl_coint.append(pairs_backtest(a, b))
        a2, b2 = make_correlated_only_pair(n, rng)
        pnl_corr.append(pairs_backtest(a2, b2))
    m1 = sum(pnl_coint) / episodes
    m2 = sum(pnl_corr) / episodes
    sd1 = math.sqrt(sum((x - m1) ** 2 for x in pnl_coint) / episodes)
    sd2 = math.sqrt(sum((x - m2) ** 2 for x in pnl_corr) / episodes)
    se1, se2 = sd1 / math.sqrt(episodes), sd2 / math.sqrt(episodes)
    wins1 = sum(1 for x in pnl_coint if x > 0)
    wins2 = sum(1 for x in pnl_corr if x > 0)
    print(f"      cointegrated  : mean PnL = {m1:8.2f} +- {se1:.2f}   "
          f"({wins1}/{episodes} episodes positive)")
    print(f"      correlated-only: mean PnL = {m2:8.2f} +- {se2:.2f}   "
          f"({wins2}/{episodes} episodes positive)")
    assert m1 > 3.0 * se1, "cointegrated pairs must show clear positive expectancy"
    assert m1 > m2 + 2.0 * math.sqrt(se1 ** 2 + se2 ** 2)
    assert abs(m2) < 3.0 * se2, "correlated-only expectancy ~ 0 (no anchor)"
    assert wins1 > 0.8 * episodes
    print("  -> identical code, thresholds and costs (zero). The ONLY difference")
    print("     is whether the spread is stationary. Cointegration is the edge;")
    print("     the z-score machinery just harvests it.")


if __name__ == "__main__":
    print("Day 24: Mean Reversion & Pairs — OU, Cointegration, Stat-Arb")
    print("=" * 72)
    demo_ou_estimation(); print()
    demo_correlation_vs_cointegration(); print()
    demo_pairs_backtest()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Discrete OU is AR(1): b = e^(-kappa dt). Estimate by OLS; kappa =
     -ln(b)/dt; mu = a/(1-b); half-life = ln2/kappa. Quote the half-life.
  2. Correlation: returns co-move (short-horizon). Cointegration: some
     A - h*B of LEVELS is stationary. Only cointegration anchors a spread.
  3. Engle-Granger: (1) OLS hedge ratio, (2) unit-root test on residuals vs
     DICKEY-FULLER critical values (~ -3.34 at 5% for estimated hedge) —
     never +-1.96. Caveats: no lags here (DF not ADF), power in small samples.
  4. Pairs trade: in-sample h, mean, sd; out-of-sample z-score entries/exits.
     Positive expectancy on cointegrated pairs; noise on correlated-only.
  5. The interview one-liner: "correlation tells me my hedge is quiet today;
     cointegration tells me my spread has to come home." """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Engle & Granger (1987), "Co-Integration and Error Correction:
#   Representation, Estimation, and Testing," Econometrica 55 — the two-
#   step cointegration test with Dickey-Fuller residual critical values.
#   https://www.jstor.org/stable/1913236
# - Gatev, Goetzmann & Rouwenhorst, "Pairs Trading: Performance of a
#   Relative-Value Arbitrage Rule" — the canonical empirical pairs study.
#   https://www.nber.org/system/files/working_papers/w7032/w7032.pdf
# - Vidyamurthy, "Pairs Trading: Quantitative Methods and Analysis" —
#   cointegration-based spread construction and trading (book).
# =============================================================================
