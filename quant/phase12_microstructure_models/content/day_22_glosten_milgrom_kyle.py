"""
Day 22: Glosten-Milgrom & Kyle — Adverse Selection, Formalized
==============================================================

Phase 8 (content/day_14_making_markets.py) gave the trader's intuition: quotes
get picked off by informed flow, so you widen. Market-making firms (Citadel
Securities, Optiver, IMC, SIG, Jane Street, HRT) probe whether you can turn
that intuition into a MODEL: "why is there a bid-ask spread even with zero
costs and a risk-neutral market maker?" The canonical answer is
GLOSTEN-MILGROM (1985); the canonical price-impact answer is KYLE (1985).
Named models are QR-round currency — you are expected to derive both.

GLOSTEN-MILGROM SETUP. An asset is worth V in {V_L, V_H}; the market maker's
prior is p = P(V = V_H). Traders arrive one at a time and trade ONE unit:
    - fraction alpha are INFORMED: they know V; buy if V=V_H, sell if V=V_L.
    - fraction 1-alpha are UNINFORMED: they buy/sell 50/50 (liquidity needs).
Competition (or risk-neutral zero profit) forces the MM to quote REGRET-FREE
prices — conditional expectations GIVEN the trade's direction:

    ask = E[V | next trade is a buy],     bid = E[V | next trade is a sell]

Bayes for a buy:  P(buy | V_H) = alpha + (1-alpha)/2,  P(buy | V_L) = (1-alpha)/2
    p_buy := P(V_H | buy) = p (alpha + (1-alpha)/2) /
             [ p (alpha + (1-alpha)/2) + (1-p) (1-alpha)/2 ]
and symmetrically p_sell with the roles flipped. Then
    ask = V_L + (V_H - V_L) * p_buy,   bid = V_L + (V_H - V_L) * p_sell.

THE SPREAD IS PURE ADVERSE SELECTION. At p = 1/2 the algebra collapses to
    ask - bid = alpha * (V_H - V_L).
No inventory cost, no fees, no risk aversion — the spread exists ONLY because
a buy is evidence the asset is good. alpha=0 => spread 0; alpha=1 => the MM
quotes V_H/V_L and no informed profit survives. Each trade updates p (the MM
sets its NEXT quotes from the posterior), so quotes are a Bayesian learning
machine: prices converge to the true value as trades accumulate — this is
"price discovery", and we verify it by simulation. Zero-profit also means the
MM's per-trade expected P&L at its own quotes is exactly 0: it loses to
informed traders and wins that exact amount back from uninformed ones.

KYLE (1985), one period, at intuition + simulation level. Now the informed
trader chooses SIZE. True value v ~ N(p0, Sigma0); noise traders submit
u ~ N(0, sigma_u^2); the informed submits x; the MM sees only total flow
y = x + u and sets the price competitively: p = E[v | y]. With linear
conjectures x = beta (v - p0) and p = p0 + lambda y, solving both sides'
optimization gives the famous equilibrium:

    lambda = (1/2) * sqrt(Sigma0) / sigma_u        (price impact per unit flow)
    beta   = sigma_u / sqrt(Sigma0)                (informed trades harder in
                                                    deeper noise)

Reading lambda: price impact is LINEAR in order flow; it scales UP with how
much private information there is (sqrt(Sigma0)) and DOWN with how much noise
there is to hide in (sigma_u). "Kyle's lambda" is the standard measure of
market illiquidity/impact — expect the phrase in any microstructure interview.
The informed trader's expected profit is (1/2) sqrt(Sigma0) sigma_u, which is
exactly what noise traders lose: the MM breaks even, again by zero profit.

What you will be able to do after this lesson:
    - Derive GM bid/ask as conditional expectations and the alpha*(VH-VL)
      spread at p=1/2.
    - Explain and simulate Bayesian price discovery and the zero-profit MM.
    - State Kyle's lambda, what moves it, and recover it from simulated data
      by regressing price changes on order flow.

Interview checkpoints:
    - "Why is there a spread with no fees and risk-neutral MMs?" (adverse
      selection: quotes are conditional expectations; GM)
    - "Derive the GM spread at a 50/50 prior." (alpha * (V_H - V_L))
    - "What is Kyle's lambda?" (dP/d(flow) = sqrt(Sigma0)/(2 sigma_u);
      impact linear in flow, rising in information, falling in noise)
    - "How would you MEASURE adverse selection on a desk?" (regress price
      moves on signed flow -> empirical lambda; or markouts, Phase 8)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Glosten-Milgrom: posteriors, quotes, spread
# ─────────────────────────────────────────────────────────────────────

def gm_posterior(p, alpha, side):
    """Posterior P(V=V_H | trade side) from prior p and informed share alpha.

    side: +1 for a buy, -1 for a sell.
    """
    if side == +1:
        num = p * (alpha + (1 - alpha) / 2.0)
        den = num + (1 - p) * (1 - alpha) / 2.0
    else:
        num = p * (1 - alpha) / 2.0
        den = num + (1 - p) * (alpha + (1 - alpha) / 2.0)
    return num / den


def gm_quotes(p, alpha, v_l, v_h):
    """Zero-profit (regret-free) quotes: conditional expectations.

    Returns (bid, ask): bid = E[V|sell], ask = E[V|buy].
    """
    ask = v_l + (v_h - v_l) * gm_posterior(p, alpha, +1)
    bid = v_l + (v_h - v_l) * gm_posterior(p, alpha, -1)
    return bid, ask


def gm_spread_half_prior(alpha, v_l, v_h):
    """Closed-form GM spread at prior p = 1/2: alpha * (V_H - V_L)."""
    return alpha * (v_h - v_l)


def gm_simulate(true_is_high, alpha, v_l, v_h, n_trades, rng, p0=0.5):
    """Sequential GM market. Returns (posteriors, mm_pnl_per_trade).

    Each round: MM quotes from current posterior; a trader arrives (informed
    w.p. alpha, else coin-flip uninformed); MM fills at its quote, marks the
    trade against the TRUE value, and Bayes-updates.
    """
    v_true = v_h if true_is_high else v_l
    p = p0
    posteriors, pnls = [p], []
    for _ in range(n_trades):
        bid, ask = gm_quotes(p, alpha, v_l, v_h)
        if rng.random() < alpha:                      # informed
            side = +1 if true_is_high else -1
        else:                                         # uninformed coin flip
            side = +1 if rng.random() < 0.5 else -1
        if side == +1:
            pnls.append(ask - v_true)                 # MM sold at ask
        else:
            pnls.append(v_true - bid)                 # MM bought at bid
        p = gm_posterior(p, alpha, side)
        posteriors.append(p)
    return posteriors, pnls


# ─────────────────────────────────────────────────────────────────────
# Kyle (one period): equilibrium and simulation
# ─────────────────────────────────────────────────────────────────────

def kyle_lambda(sigma_v, sigma_u):
    """Kyle's lambda = (1/2) * sigma_v / sigma_u (sigma_v = sqrt(Sigma0))."""
    return 0.5 * sigma_v / sigma_u


def kyle_beta(sigma_v, sigma_u):
    """Informed trading intensity beta = sigma_u / sigma_v."""
    return sigma_u / sigma_v


def kyle_simulate(p0, sigma_v, sigma_u, n_rounds, rng):
    """Simulate one-period Kyle rounds. Returns (flows, values, informed_pnl).

    Each round: v ~ N(p0, sigma_v^2), u ~ N(0, sigma_u^2), x = beta (v - p0),
    y = x + u, p = p0 + lambda y. Informed P&L = (v - p) * x.
    """
    lam = kyle_lambda(sigma_v, sigma_u)
    beta = kyle_beta(sigma_v, sigma_u)
    flows, values, pnls = [], [], []
    for _ in range(n_rounds):
        v = rng.gauss(p0, sigma_v)
        u = rng.gauss(0.0, sigma_u)
        x = beta * (v - p0)
        y = x + u
        p = p0 + lam * y
        flows.append(y)
        values.append(v)
        pnls.append((v - p) * x)
    return flows, values, pnls


def _ols_slope_through_origin(xs, ys):
    """Regression slope of y on x (no intercept): sum(xy)/sum(x^2)."""
    return sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)


def _ols_slope(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    var = sum((x - mx) ** 2 for x in xs)
    return cov / var


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_spread_from_adverse_selection():
    print("Demo 1: the GM spread — conditional expectations, alpha*(VH-VL) at p=1/2")
    v_l, v_h = 90.0, 110.0
    print("    prior p=0.5; spread as informed share alpha rises:")
    prev = None
    for alpha in (0.0, 0.2, 0.5, 0.8, 1.0):
        bid, ask = gm_quotes(0.5, alpha, v_l, v_h)
        spread = ask - bid
        theo = gm_spread_half_prior(alpha, v_l, v_h)
        print(f"      alpha={alpha:.1f}: bid={bid:7.3f} ask={ask:7.3f} "
              f"spread={spread:6.3f}  (formula {theo:6.3f})")
        assert abs(spread - theo) < 1e-12, "closed form must match Bayes"
        if prev is not None:
            assert spread > prev - 1e-12, "spread must rise with alpha"
        prev = spread
    bid0, ask0 = gm_quotes(0.5, 0.0, v_l, v_h)
    assert abs(ask0 - bid0) < 1e-12, "no informed flow => zero spread"
    bid1, ask1 = gm_quotes(0.5, 1.0, v_l, v_h)
    assert abs(ask1 - v_h) < 1e-12 and abs(bid1 - v_l) < 1e-12
    print("  -> zero costs, zero risk aversion, zero inventory — the spread is")
    print("     ENTIRELY the price of trading against better-informed flow.")
    print("     (Phase 8 day_14 priced this by instinct; this is the theorem.)")


def demo_price_discovery(seed=50):
    print("Demo 2: sequential GM — quotes are Bayesian learning; price -> truth")
    rng = random.Random(seed)
    v_l, v_h, alpha, n = 90.0, 110.0, 0.3, 200
    posteriors, _ = gm_simulate(True, alpha, v_l, v_h, n, rng)   # truth = V_H
    marks = [0, 10, 50, 200]
    for k in marks:
        bid, ask = gm_quotes(posteriors[k], alpha, v_l, v_h)
        mid = (bid + ask) / 2
        print(f"      after {k:3d} trades: P(V=VH)={posteriors[k]:.4f}  mid={mid:7.3f}")
    assert posteriors[-1] > 0.999, "posterior must converge to the truth"
    final_mid = sum(gm_quotes(posteriors[-1], alpha, v_l, v_h)) / 2
    assert abs(final_mid - v_h) < 0.05, "mid must converge to V_H"
    # And when the truth is LOW it converges the other way (same machinery).
    post_low, _ = gm_simulate(False, alpha, v_l, v_h, n, random.Random(seed + 1))
    assert post_low[-1] < 0.001
    print("  -> each buy is evidence for V_H; the MM's posterior odds multiply by")
    print("     the likelihood ratio (1+alpha)/(1-alpha) per net buy. Informed")
    print("     trading leaks the information INTO the price: price discovery.")


def demo_zero_profit(seed=51):
    print("Demo 3: zero-profit MM — losses to informed = winnings from uninformed")
    rng = random.Random(seed)
    v_l, v_h, alpha = 90.0, 110.0, 0.3
    # Many independent 1-trade markets at prior 0.5, truth drawn 50/50:
    # at regret-free quotes the MM's UNCONDITIONAL expected P&L is exactly 0.
    M = 200_000
    total = 0.0
    for _ in range(M):
        high = rng.random() < 0.5
        _, pnls = gm_simulate(high, alpha, v_l, v_h, 1, rng)
        total += pnls[0]
    mean = total / M
    # rough SE: per-trade pnl is bounded by (v_h-v_l); sd ~ few dollars
    print(f"      mean MM P&L per trade over {M:,} markets = {mean:+.4f}")
    assert abs(mean) < 0.05, "conditional-expectation quotes => zero expected profit"
    print("  -> ask = E[V|buy] makes the MM indifferent to being lifted. It LOSES")
    print("     alpha-weighted money to informed flow and recovers exactly that")
    print("     from uninformed flow — the uninformed pay the information tax.")


def demo_kyle_lambda(seed=52):
    print("Demo 4: Kyle — price impact is linear; recover lambda from the data")
    rng = random.Random(seed)
    p0, sigma_v, sigma_u, M = 100.0, 4.0, 2.0, 50_000
    lam = kyle_lambda(sigma_v, sigma_u)
    beta = kyle_beta(sigma_v, sigma_u)
    flows, values, pnls = kyle_simulate(p0, sigma_v, sigma_u, M, rng)
    # The MM's rule p = p0 + lambda*y is EXACTLY the regression E[v|y]:
    # recover lambda statistically by regressing the true value on the flow.
    lam_hat = _ols_slope_through_origin(flows, [v - p0 for v in values])
    print(f"      theory: lambda = sqrt(Sigma0)/(2 sigma_u) = {lam:.4f},  beta = {beta:.4f}")
    print(f"      regression of true value on order flow: lambda_hat = {lam_hat:.4f}")
    assert abs(lam_hat - lam) < 0.02, "E[v|y] regression must recover lambda"
    mean_pnl = sum(pnls) / M
    theo_pnl = 0.5 * sigma_v * sigma_u
    se = math.sqrt(sum((x - mean_pnl) ** 2 for x in pnls) / M / M)
    print(f"      informed E[profit] = {mean_pnl:.4f} +- {se:.4f}   "
          f"(theory sigma_v*sigma_u/2 = {theo_pnl:.4f})")
    assert abs(mean_pnl - theo_pnl) < 3.5 * se
    print("  -> the competitive price p = E[v|flow] IS the value-on-flow regression;")
    print("     its slope is lambda. More private info (sigma_v) => steeper impact;")
    print("     more noise to hide in (sigma_u) => flatter impact, MORE informed")
    print("     profit. Noise traders fund it; the MM breaks even — GM logic again.")


def demo_lambda_comparative_statics():
    print("Demo 5: comparative statics — what moves lambda (deterministic)")
    base_v, base_u = 4.0, 2.0
    lam0 = kyle_lambda(base_v, base_u)
    lam_more_info = kyle_lambda(base_v * 2, base_u)
    lam_more_noise = kyle_lambda(base_v, base_u * 2)
    print(f"      base lambda                 = {lam0:.3f}")
    print(f"      2x information (sigma_v)    = {lam_more_info:.3f}  (doubles)")
    print(f"      2x noise volume (sigma_u)   = {lam_more_noise:.3f}  (halves)")
    assert abs(lam_more_info - 2 * lam0) < 1e-12
    assert abs(lam_more_noise - 0.5 * lam0) < 1e-12
    beta0, beta_deep = kyle_beta(base_v, base_u), kyle_beta(base_v, base_u * 2)
    assert abs(beta_deep - 2 * beta0) < 1e-12, "informed trade harder in deep noise"
    print("  -> 'how would liquidity change if retail flow doubled?' — Kyle gives")
    print("     the direction instantly: impact halves, informed size doubles,")
    print("     informed profit doubles. Have these statics on the tip of a pen.")


if __name__ == "__main__":
    print("Day 22: Glosten-Milgrom & Kyle — Adverse Selection, Formalized")
    print("=" * 72)
    demo_spread_from_adverse_selection(); print()
    demo_price_discovery(); print()
    demo_zero_profit(); print()
    demo_kyle_lambda(); print()
    demo_lambda_comparative_statics()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. GM: ask = E[V|buy], bid = E[V|sell]. The spread exists with zero costs
     and risk-neutral MMs — it is purely the adverse-selection premium.
  2. At p=1/2: spread = alpha (V_H - V_L). alpha=0 => 0; alpha=1 => VH/VL.
  3. Quotes Bayes-update trade by trade; the posterior (and mid) converges to
     the true value: informed trading IS price discovery.
  4. Zero-profit MM: expected losses to informed = expected gains from
     uninformed. The uninformed pay the information tax.
  5. Kyle: p = p0 + lambda*(x+u), lambda = sqrt(Sigma0)/(2 sigma_u), beta =
     sigma_u/sqrt(Sigma0). Impact linear in flow; measure it by regressing
     price moves on signed flow. Informed profit = sigma_v sigma_u / 2.
  6. Phase 8's widen-when-picked-off instinct is these two theorems run in
     reverse. Say the names: Glosten-Milgrom (spread), Kyle (impact).""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Glosten & Milgrom (1985), "Bid, Ask and Transaction Prices in a
#   Specialist Market with Heterogeneously Informed Traders," Journal of
#   Financial Economics 14 — the spread as a pure adverse-selection
#   premium (paper).
# - Kyle (1985), "Continuous Auctions and Insider Trading," Econometrica 53
#   — linear price impact lambda and the informed trader's optimal strategy.
#   https://www.jstor.org/stable/1913210
# - O'Hara, "Market Microstructure Theory" — Ch. 3-4 unify the Glosten-
#   Milgrom and Kyle models of informed trading (book).
# =============================================================================
