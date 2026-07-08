"""
Day 21: Black-Scholes, Properly — Replication, the PDE, Risk-Neutral Pricing
============================================================================

Day 17 gave you the FORMULA and its intuition — enough for a trading seat.
A quant-researcher loop (HRT, Jump, Citadel GQS, Cubist, DE Shaw) asks for the
DERIVATION: "derive the Black-Scholes PDE", "why does the drift mu disappear?",
"what does risk-neutral mean, precisely?", "what does a delta hedger's P&L look
like?". This lesson is that gate. (We rebuild the closed form locally — same
math as Day 17 — so this file stands alone.)

SETUP. Stock dS = mu*S dt + sigma*S dW under the REAL measure P; riskless rate
r (bank account B_t = e^{rt}); European option value V(t, S).

THE HEDGING / SELF-FINANCING REPLICATION ARGUMENT. Form the portfolio
    Pi = V - Delta * S            (long the option, short Delta shares)
"Self-financing" means every rebalance is paid for by the portfolio itself —
no external cash in or out — so dPi = dV - Delta dS (no d(Delta) term charges
us; we trade at the margin). Apply Ito's lemma (Day 20) to V(t, S):

    dV = (V_t + mu S V_S + (1/2) sigma^2 S^2 V_SS) dt + sigma S V_S dW

    dPi = dV - Delta dS
        = (V_t + mu S V_S + (1/2) s^2 S^2 V_SS - Delta mu S) dt
          + sigma S (V_S - Delta) dW

Choose Delta = V_S: the dW term VANISHES — the portfolio is riskless over dt.
Notice mu multiplies (V_S - Delta) and dies with it: the drift is hedged away.
A riskless portfolio must earn r (else arbitrage: borrow at r, hold Pi):

    dPi = r Pi dt = r (V - S V_S) dt

Equate the two dt terms  =>  THE BLACK-SCHOLES PDE:

    V_t + (1/2) sigma^2 S^2 V_SS + r S V_S - r V = 0

with terminal condition V(T,S) = payoff. mu appears NOWHERE — two people who
disagree wildly about the drift must still agree on the option price, because
the hedge removes direction. This is the deepest fact in the subject.

RISK-NEUTRAL MEASURE (Girsanov, at intuition level). The PDE above is (by
Feynman-Kac) the same as computing a discounted expectation under a measure Q
where the stock drifts at r instead of mu:

    under Q:  dS = r S dt + sigma S dW^Q,     V = e^{-rT} E_Q[payoff(S_T)]

Girsanov's theorem is the license: W^Q_t = W_t + ((mu - r)/sigma) * t is a
Brownian motion under an equivalent measure Q built by reweighting paths (the
likelihood ratio dQ/dP tilts probability toward down-paths just enough to
erase the excess drift). What changes is the DRIFT only — the volatility, and
which events are possible, do not change. Q is not a belief about the world;
it is the bookkeeping measure under which discounted traded assets are
martingales, i.e. under which "price = expected discounted payoff" is
arbitrage-free. We VERIFY: simulate under P and under Q and watch which one
prices the option and which one grows at mu.

DELTA-HEDGED P&L: GAMMA vs THETA. A discrete hedger (short call, long Delta
shares, rebalancing every dt) earns per step approximately

    dPi_hedged ~ Theta dt + (1/2) Gamma (dS)^2         (the dW term is hedged)

E[(dS)^2] = sigma^2 S^2 dt, and the PDE says (with r=0) Theta = -(1/2) sigma^2
S^2 Gamma: expected gamma gains exactly pay the theta bill. Realized (dS)^2
fluctuates around its mean, so discrete hedging leaves a RESIDUAL P&L with
mean ~0 and standard deviation ~ 1/sqrt(N_rebalance): hedge twice as often,
variance halves. We verify both facts by simulation.

What you will be able to do after this lesson:
    - Derive the BS PDE from self-financing + Ito in ~3 minutes on a whiteboard.
    - Explain precisely why mu drops out and what Q is (and is not).
    - Verify risk-neutral MC pricing against the closed form, and parity.
    - Describe (and simulate) a delta hedger's P&L: theta bleed vs gamma gains,
      residual variance ~ 1/N.

Interview checkpoints:
    - "Derive Black-Scholes." (Pi = V - V_S S; Ito; dW cancels; riskless earns r)
    - "Why doesn't mu appear?" (hedged away with the dW term; replication)
    - "What is the risk-neutral measure?" (drift->r reweighting; discounted
      assets are Q-martingales; a pricing device, not a forecast)
    - "You're short a call, delta-hedged. Where does your P&L come from?"
      (short gamma vs collected theta; residual variance ~ 1/N_rebalance)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Local Black-Scholes closed form (rebuilt here; no cross-phase imports)
# ─────────────────────────────────────────────────────────────────────

def norm_cdf(x):
    """Standard normal CDF via math.erf."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _d1_d2(S, K, r, sigma, T):
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    return d1, d1 - sigma * math.sqrt(T)


def bs_call(S, K, r, sigma, T):
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    return S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)


def bs_put(S, K, r, sigma, T):
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    return K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)


def bs_call_delta(S, K, r, sigma, T):
    return norm_cdf(_d1_d2(S, K, r, sigma, T)[0])


def bs_gamma(S, K, r, sigma, T):
    d1, _ = _d1_d2(S, K, r, sigma, T)
    return norm_pdf(d1) / (S * sigma * math.sqrt(T))


def bs_call_theta(S, K, r, sigma, T):
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    return (-(S * norm_pdf(d1) * sigma) / (2.0 * math.sqrt(T))
            - r * K * math.exp(-r * T) * norm_cdf(d2))


# ─────────────────────────────────────────────────────────────────────
# Simulation under P and under Q
# ─────────────────────────────────────────────────────────────────────

def gbm_terminal(s0, drift, sigma, T, rng):
    """Exact GBM terminal draw with the given drift (P uses mu, Q uses r)."""
    w = rng.gauss(0.0, math.sqrt(T))
    return s0 * math.exp((drift - 0.5 * sigma * sigma) * T + sigma * w)


def mc_call_price(s0, K, r, sigma, T, n_paths, rng):
    """Risk-neutral Monte-Carlo call price: e^{-rT} * mean payoff under Q.

    Returns (price, standard_error).
    """
    disc = math.exp(-r * T)
    payoffs = []
    for _ in range(n_paths):
        s_t = gbm_terminal(s0, r, sigma, T, rng)     # drift = r  <-- Q
        payoffs.append(disc * max(s_t - K, 0.0))
    mean = sum(payoffs) / n_paths
    var = sum((p - mean) ** 2 for p in payoffs) / (n_paths - 1)
    return mean, math.sqrt(var / n_paths)


def delta_hedge_pnl(s0, K, r, sigma, T, mu, n_rebalance, rng):
    """P&L of one SHORT-CALL, delta-hedged-to-expiry path (real drift mu).

    Sell the call at the BS price, hold Delta = N(d1) shares, rebalance
    n_rebalance times, settle the payoff at T. Perfect continuous hedging
    would return exactly 0; discrete hedging leaves a residual.
    """
    dt = T / n_rebalance
    s = s0
    cash = bs_call(s0, K, r, sigma, T)               # premium received
    delta = bs_call_delta(s0, K, r, sigma, T)
    cash -= delta * s                                 # buy the hedge
    for i in range(1, n_rebalance + 1):
        s = s * math.exp((mu - 0.5 * sigma * sigma) * dt
                         + sigma * rng.gauss(0.0, math.sqrt(dt)))
        cash *= math.exp(r * dt)                      # cash earns r
        t_left = T - i * dt
        new_delta = bs_call_delta(s, K, r, sigma, t_left) if t_left > 1e-12 \
            else (1.0 if s > K else 0.0)
        cash -= (new_delta - delta) * s               # rebalance at market
        delta = new_delta
    cash += delta * s                                 # unwind hedge
    cash -= max(s - K, 0.0)                           # pay the option off
    return cash


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_p_vs_q(seed=40):
    print("Demo 1: P vs Q — same vol, different drift; only Q prices assets")
    rng = random.Random(seed)
    s0, mu, r, sigma, T, M = 100.0, 0.12, 0.03, 0.25, 1.0, 40_000
    mean_p = sum(gbm_terminal(s0, mu, sigma, T, rng) for _ in range(M)) / M
    mean_q = sum(gbm_terminal(s0, r, sigma, T, rng) for _ in range(M)) / M
    print(f"    E_P[S_T] = {mean_p:7.2f}   theory S0 e^(mu T) = {s0 * math.exp(mu * T):7.2f}")
    print(f"    E_Q[S_T] = {mean_q:7.2f}   theory S0 e^(r T)  = {s0 * math.exp(r * T):7.2f}")
    disc_q = math.exp(-r * T) * mean_q
    print(f"    e^(-rT) E_Q[S_T] = {disc_q:.2f}  -> discounted stock is a Q-martingale (=S0)")
    assert abs(mean_p - s0 * math.exp(mu * T)) < 0.8
    assert abs(mean_q - s0 * math.exp(r * T)) < 0.8
    assert abs(disc_q - s0) < 0.8
    print("  -> Girsanov changed the drift (mu -> r) and NOTHING else: same sigma,")
    print("     same reachable paths, reweighted probabilities. Q is the measure")
    print("     in which 'price = discounted expectation' carries no free money.")


def demo_mc_converges_to_closed_form(seed=41):
    print("Demo 2: risk-neutral MC converges to the Black-Scholes closed form")
    rng = random.Random(seed)
    s0, K, r, sigma, T = 100.0, 105.0, 0.05, 0.20, 1.0
    exact = bs_call(s0, K, r, sigma, T)
    print(f"    closed form call = {exact:.4f}")
    last_err, last_se = None, None
    for n in (1_000, 10_000, 100_000):
        px, se = mc_call_price(s0, K, r, sigma, T, n, rng)
        print(f"    MC n={n:>7,}: {px:.4f} +- {se:.4f}   |err| = {abs(px - exact):.4f}")
        last_err, last_se = abs(px - exact), se
    assert last_err < 3.5 * last_se, "MC must agree with closed form within ~3 SE"
    # The wrong measure gives the wrong price: simulate under P instead.
    rng2 = random.Random(seed + 1)
    disc = math.exp(-r * T)
    mu = 0.12
    wrong = sum(disc * max(gbm_terminal(s0, mu, sigma, T, rng2) - K, 0.0)
                for _ in range(100_000)) / 100_000
    print(f"    MC under P (drift mu={mu}): {wrong:.4f}  <- NOT the price")
    assert wrong > exact + 10 * last_se, "P-expectation overprices a call (mu > r)"
    print("  -> discounting real-world expectations is not pricing; the hedge")
    print("     argument forces drift r. (Feynman-Kac: PDE <=> Q-expectation.)")


def demo_put_call_parity(seed=42):
    print("Demo 3: put-call parity — the no-arbitrage cross-check")
    s0, K, r, sigma, T = 100.0, 95.0, 0.04, 0.30, 0.75
    c, p = bs_call(s0, K, r, sigma, T), bs_put(s0, K, r, sigma, T)
    gap = (c - p) - (s0 - K * math.exp(-r * T))
    print(f"    C = {c:.4f}, P = {p:.4f}, (C-P)-(S-Ke^-rT) = {gap:.2e}")
    assert abs(gap) < 1e-10, "any pricer that breaks parity is wrong, full stop"
    print("  -> parity is model-free (long call + short put = forward). It must")
    print("     hold for ANY correct pricer — the first sanity check to run.")


def demo_hedged_pnl_variance(seed=43):
    print("Demo 4: discrete delta hedging — mean ~0, sd shrinks like 1/sqrt(N)")
    s0, K, r, sigma, T, mu = 100.0, 100.0, 0.0, 0.20, 0.25, 0.15
    M = 400
    stats = {}
    for n_reb in (4, 16, 64):
        rng = random.Random(seed)        # same seed: same market paths coarse/fine
        pnls = [delta_hedge_pnl(s0, K, r, sigma, T, mu, n_reb, rng)
                for _ in range(M)]
        mean = sum(pnls) / M
        sd = math.sqrt(sum((x - mean) ** 2 for x in pnls) / M)
        stats[n_reb] = (mean, sd)
        print(f"    rebalances={n_reb:3d}: mean P&L = {mean:+.4f}  sd = {sd:.4f}")
    assert abs(stats[64][0]) < 0.15, "hedged mean P&L must be ~0 (even with mu>0!)"
    assert stats[64][1] < stats[16][1] < stats[4][1], "sd must fall with N"
    assert stats[64][1] < 0.55 * stats[4][1], "16x rebalancing ~ 4x smaller sd"
    print("  -> the hedger neutralizes mu (mean ~0 despite drift 15%) and is left")
    print("     with discretization noise whose sd ~ 1/sqrt(N). Continuous limit:")
    print("     exact replication — which is exactly why the PDE argument works.")


def demo_gamma_theta_balance():
    print("Demo 5: why the hedger bleeds theta — Theta = -(1/2) sigma^2 S^2 Gamma (r=0)")
    s0, K, r, sigma, T = 100.0, 100.0, 0.0, 0.20, 0.25
    theta = bs_call_theta(s0, K, r, sigma, T)
    gamma = bs_gamma(s0, K, r, sigma, T)
    gamma_income = 0.5 * sigma * sigma * s0 * s0 * gamma
    print(f"    Theta               = {theta:+.4f} per year")
    print(f"    (1/2) s^2 S^2 Gamma = {gamma_income:+.4f} per year")
    print(f"    sum                 = {theta + gamma_income:+.2e}")
    assert abs(theta + gamma_income) < 1e-10, "the BS PDE at r=0, restated"
    print("  -> long option: you PAY theta and RECEIVE E[gamma gains] = half*")
    print("     sigma^2 S^2 Gamma — a fair trade iff realized vol = implied vol.")
    print("     Realized > implied: the long-gamma hedger wins. That inequality")
    print("     is the whole vol-trading business, and this identity is its P&L.")


if __name__ == "__main__":
    print("Day 21: Black-Scholes, Properly")
    print("=" * 72)
    demo_p_vs_q(); print()
    demo_mc_converges_to_closed_form(); print()
    demo_put_call_parity(); print()
    demo_hedged_pnl_variance(); print()
    demo_gamma_theta_balance()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Derivation: Pi = V - Delta S, self-financing => dPi = dV - Delta dS;
     Ito on V; Delta = V_S kills the dW term (and mu with it); riskless
     portfolio earns r  =>  V_t + s^2 S^2 V_SS/2 + r S V_S - r V = 0.
  2. mu is unhedgeable-direction-free: replication makes the price a hedging
     cost, not a forecast. Disagree on mu, agree on the price.
  3. Risk-neutral measure Q (Girsanov): reweight paths so drift becomes r;
     sigma unchanged; discounted traded assets become martingales;
     V = e^{-rT} E_Q[payoff]. Q is bookkeeping, not belief.
  4. MC under Q converges to the closed form (~3 SE); MC under P does not
     price anything. Put-call parity is the model-free cross-check.
  5. Discrete delta hedging: mean P&L ~ 0 regardless of mu; residual sd
     ~ 1/sqrt(N_rebalance). Per step: dPi ~ Theta dt + Gamma (dS)^2 / 2,
     and at r=0, Theta = -sigma^2 S^2 Gamma/2: theta is the rent on gamma.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Black & Scholes (1973), "The Pricing of Options and Corporate
#   Liabilities," Journal of Political Economy 81 — the hedged-portfolio
#   PDE derivation.
#   https://www.cs.princeton.edu/courses/archive/fall09/cos323/papers/black_scholes73.pdf
# - Merton (1973), "Theory of Rational Option Pricing," Bell Journal of
#   Economics 4 — the rigorous companion derivation and no-arbitrage bounds.
#   https://www.jstor.org/stable/3003143
# - Shreve, "Stochastic Calculus for Finance II" — Ch. 4-6: risk-neutral
#   pricing, Girsanov's theorem, and the Black-Scholes PDE (book).
# =============================================================================
