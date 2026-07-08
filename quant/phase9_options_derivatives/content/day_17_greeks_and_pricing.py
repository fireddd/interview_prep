"""
Day 17: The Greeks, Binomial Pricing & Black-Scholes Intuition
==============================================================

Once payoffs and parity (Day 16) are second nature, the next thing an interviewer
probes is: how does an option's *value* move, and how do you price it? Two tools —
the GREEKS (sensitivities) and two PRICING models (binomial, Black-Scholes).

THE GREEKS — partial derivatives of the option price:

    delta = dV/dS   How much the option moves per $1 of underlying. For a call it
                    runs 0 -> 1; for a put -1 -> 0. Two readings you must have:
                    (1) the HEDGE RATIO — hold `delta` shares to be locally
                    neutral; (2) roughly the RISK-NEUTRAL P(finish in-the-money):
                    call delta = N(d1) ~ N(d2) = P(S_T > K). Deep ITM call: delta
                    ~ 1 (moves like stock). Deep OTM: delta ~ 0.

    gamma = d^2V/dS^2   Curvature of value in S — how fast delta itself changes.
                    Highest at-the-money and near expiry. Long options => long
                    gamma => you get "longer" as it rallies, "shorter" as it
                    falls (buy low / sell high when you re-hedge). Gamma is the
                    price you pay theta for.

    vega  = dV/dsigma   Sensitivity to VOLATILITY. Always positive for a long
                    call OR put — more vol => fatter tails => the capped-downside
                    optionality is worth more. Peaks at-the-money.

    theta = dV/dt   TIME DECAY. Usually negative for long options: all else equal
                    the option is worth less tomorrow as time value bleeds out.
                    Long gamma is financed by paying theta.

IMPLIED VOLATILITY. Black-Scholes maps (S,K,r,T,sigma) -> price monotonically in
sigma. Invert it: given the market PRICE, the sigma that reproduces it is the
IMPLIED VOL. It is the market's forward-looking volatility forecast — the number
traders actually quote and trade. Because price is strictly increasing in sigma,
the inversion is unique (solve by bisection / Newton).

ONE-PERIOD BINOMIAL. The cleanest pricing argument. Over one step the stock goes
up to S*u or down to S*d. Replicate the option with `shares` stock + `bond` cash
so the portfolio matches the option in both states; no-arbitrage forces the
option to equal that portfolio. The algebra collapses to a RISK-NEUTRAL
expectation:

    q = (e^(r*dt) - d) / (u - d)          (risk-neutral "up" probability)
    price = e^(-r*dt) * ( q*V_up + (1-q)*V_down )

q is NOT the real-world probability — it is the probability that makes the
discounted stock a martingale. Chain many steps and the tree converges to
Black-Scholes.

BLACK-SCHOLES (European, no dividends). You don't need the PDE derivation, but
know the formula and what drives it:

    d1 = [ln(S/K) + (r + sigma^2/2) T] / (sigma*sqrt(T))
    d2 = d1 - sigma*sqrt(T)
    Call = S*N(d1) - K*e^(-rT)*N(d2)
    Put  = K*e^(-rT)*N(-d2) - S*N(-d1)

    - N is the standard normal CDF (we build it from math.erf).
    - call DELTA = N(d1); put delta = N(d1) - 1.
    - Price RISES with sigma (vega > 0) and, for a call, with S and r.
    - N(d2) = risk-neutral P(call finishes ITM); N(d1) is the delta.
    - BS and binomial both satisfy put-call parity by construction.

What you will be able to do after this lesson:
    - Explain each Greek with its intuition and sign.
    - Price a one-period option two ways (replication and risk-neutral q).
    - Compute Black-Scholes prices/Greeks and reason about implied vol.

Interview checkpoints:
    - "What are delta/gamma/vega/theta?" (dV/dS, d2V/dS2, dV/dsigma, dV/dt)
    - "Vol goes up — what happens to the call?" (rises; vega > 0)
    - "Price this one-period binomial." (q=(e^rdt-d)/(u-d); discount the q-mean)
    - "What is implied vol?" (the sigma that reprices the market quote)
"""

import math


# ─────────────────────────────────────────────────────────────────────
# Normal CDF / PDF from math.erf (no SciPy dependency)
# ─────────────────────────────────────────────────────────────────────

def norm_cdf(x):
    """Standard normal CDF via the error function: 0.5*(1+erf(x/sqrt2))."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x):
    """Standard normal PDF."""
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


# ─────────────────────────────────────────────────────────────────────
# Black-Scholes price & Greeks (European, no dividends)
# ─────────────────────────────────────────────────────────────────────

def _d1_d2(S, K, r, sigma, T):
    if sigma <= 0 or T <= 0:
        raise ValueError("sigma and T must be positive")
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    return d1, d2


def bs_price(S, K, r, sigma, T, kind="call"):
    """Black-Scholes European option price."""
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    disc_K = K * math.exp(-r * T)
    if kind == "call":
        return S * norm_cdf(d1) - disc_K * norm_cdf(d2)
    elif kind == "put":
        return disc_K * norm_cdf(-d2) - S * norm_cdf(-d1)
    raise ValueError("kind must be 'call' or 'put'")


def bs_delta(S, K, r, sigma, T, kind="call"):
    """dV/dS. Call = N(d1) in (0,1); put = N(d1)-1 in (-1,0)."""
    d1, _ = _d1_d2(S, K, r, sigma, T)
    return norm_cdf(d1) if kind == "call" else norm_cdf(d1) - 1.0


def bs_gamma(S, K, r, sigma, T):
    """d2V/dS2 = N'(d1) / (S*sigma*sqrt(T)). Same for calls and puts."""
    d1, _ = _d1_d2(S, K, r, sigma, T)
    return norm_pdf(d1) / (S * sigma * math.sqrt(T))


def bs_vega(S, K, r, sigma, T):
    """dV/dsigma = S*N'(d1)*sqrt(T). Per 1.00 change in sigma; same call/put."""
    d1, _ = _d1_d2(S, K, r, sigma, T)
    return S * norm_pdf(d1) * math.sqrt(T)


def bs_theta(S, K, r, sigma, T, kind="call"):
    """dV/dt (per year). Usually negative for long options."""
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    disc_K = K * math.exp(-r * T)
    term1 = -(S * norm_pdf(d1) * sigma) / (2.0 * math.sqrt(T))
    if kind == "call":
        return term1 - r * disc_K * norm_cdf(d2)
    return term1 + r * disc_K * norm_cdf(-d2)


def implied_vol(price, S, K, r, T, kind="call", tol=1e-8, iters=100):
    """Invert Black-Scholes for sigma by bisection (price is monotone in sigma)."""
    lo, hi = 1e-6, 5.0
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        if bs_price(S, K, r, mid, T, kind) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < tol:
            break
    return 0.5 * (lo + hi)


# ─────────────────────────────────────────────────────────────────────
# Binomial pricing
# ─────────────────────────────────────────────────────────────────────

def risk_neutral_q(u, d, r, dt):
    """q = (e^(r*dt) - d) / (u - d)."""
    return (math.exp(r * dt) - d) / (u - d)


def binomial_one_period_call(S, K, u, d, r, dt=1.0):
    """One-period risk-neutral European call price."""
    q = risk_neutral_q(u, d, r, dt)
    up = max(S * u - K, 0.0)
    down = max(S * d - K, 0.0)
    return math.exp(-r * dt) * (q * up + (1 - q) * down)


def binomial_price(S, K, r, sigma, T, steps, kind="call"):
    """N-step CRR binomial European price; converges to Black-Scholes."""
    dt = T / steps
    u = math.exp(sigma * math.sqrt(dt))
    d = 1.0 / u
    q = risk_neutral_q(u, d, r, dt)
    disc = math.exp(-r * dt)
    # Terminal payoffs.
    values = []
    for i in range(steps + 1):
        ST = S * (u ** i) * (d ** (steps - i))
        values.append(max(ST - K, 0.0) if kind == "call" else max(K - ST, 0.0))
    # Backward induction.
    for _ in range(steps):
        values = [disc * (q * values[i + 1] + (1 - q) * values[i])
                  for i in range(len(values) - 1)]
    return values[0]


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_bs_parity():
    print("Demo 1: Black-Scholes call & put satisfy put-call parity")
    S, K, r, sigma, T = 100.0, 100.0, 0.05, 0.2, 1.0
    call = bs_price(S, K, r, sigma, T, "call")
    put = bs_price(S, K, r, sigma, T, "put")
    print(f"  S={S},K={K},r={r},sigma={sigma},T={T}")
    print(f"  call = {call:.4f}, put = {put:.4f}")
    gap = (call - put) - (S - K * math.exp(-r * T))
    print(f"  (C-P) - (S - K*e^-rT) = {gap:.2e}")
    print(f"  CHECK parity gap ~ 0: {'OK' if abs(gap) < 1e-9 else 'FAIL'}")


def demo_delta_intuition():
    print("Demo 2: delta ~ P(finish ITM); deep-ITM call delta ~ 1, deep-OTM ~ 0")
    K, r, sigma, T = 100.0, 0.05, 0.2, 1.0
    atm = bs_delta(100, K, r, sigma, T, "call")
    deep_itm = bs_delta(300, K, r, sigma, T, "call")
    deep_otm = bs_delta(30, K, r, sigma, T, "call")
    print(f"  ATM  (S=100) call delta = {atm:.3f}   (~0.5-0.6)")
    print(f"  deep ITM (S=300) delta  = {deep_itm:.4f}  (~1)")
    print(f"  deep OTM (S=30)  delta  = {deep_otm:.4f}  (~0)")
    ok = deep_itm > 0.99 and deep_otm < 0.01 and 0.3 < atm < 0.8
    print(f"  CHECK delta limits: {'OK' if ok else 'FAIL'}")
    # Put-call delta relation: call_delta - put_delta == 1.
    pd = bs_delta(100, K, r, sigma, T, "put")
    print(f"  call_delta - put_delta = {atm - pd:.4f}  (should be 1)")
    print(f"  CHECK: {'OK' if abs((atm - pd) - 1.0) < 1e-9 else 'FAIL'}")


def demo_vega_positive():
    print("Demo 3: increasing volatility raises the option price (vega > 0)")
    S, K, r, T = 100.0, 100.0, 0.05, 1.0
    lo = bs_price(S, K, r, 0.10, T, "call")
    hi = bs_price(S, K, r, 0.40, T, "call")
    v = bs_vega(S, K, r, 0.20, T)
    print(f"  call(sigma=0.10) = {lo:.4f}")
    print(f"  call(sigma=0.40) = {hi:.4f}")
    print(f"  vega at sigma=0.20 = {v:.4f} (> 0)")
    ok = hi > lo and v > 0
    print(f"  CHECK price rises with vol and vega>0: {'OK' if ok else 'FAIL'}")
    # Long put vega is also positive.
    plo = bs_price(S, K, r, 0.10, T, "put")
    phi = bs_price(S, K, r, 0.40, T, "put")
    print(f"  CHECK put also rises with vol: {'OK' if phi > plo else 'FAIL'}")


def demo_theta_decay():
    print("Demo 4: theta — an ATM option loses time value as expiry nears")
    S, K, r, sigma = 100.0, 100.0, 0.05, 0.2
    far = bs_price(S, K, r, sigma, 1.0, "call")
    near = bs_price(S, K, r, sigma, 0.1, "call")
    th = bs_theta(S, K, r, sigma, 1.0, "call")
    print(f"  call(T=1.0) = {far:.4f}")
    print(f"  call(T=0.1) = {near:.4f}  (less time value)")
    print(f"  theta (per year) = {th:.4f}  (negative)")
    ok = near < far and th < 0
    print(f"  CHECK shorter T -> cheaper, theta<0: {'OK' if ok else 'FAIL'}")


def demo_implied_vol():
    print("Demo 5: implied vol inverts Black-Scholes back to sigma")
    S, K, r, T, true_sigma = 100.0, 105.0, 0.03, 0.5, 0.27
    price = bs_price(S, K, r, true_sigma, T, "call")
    iv = implied_vol(price, S, K, r, T, "call")
    print(f"  priced with sigma={true_sigma}, market price={price:.4f}")
    print(f"  recovered implied vol = {iv:.6f}")
    ok = abs(iv - true_sigma) < 1e-4
    print(f"  CHECK recovered ~ true sigma: {'OK' if ok else 'FAIL'}")


def demo_binomial():
    print("Demo 6: one-period binomial and convergence to Black-Scholes")
    # Textbook one-period: S=100,K=100,u=1.2,d=0.8,r=0 -> q=0.5, price=10.
    price1 = binomial_one_period_call(100, 100, 1.2, 0.8, 0.0)
    q = risk_neutral_q(1.2, 0.8, 0.0, 1.0)
    print(f"  one-period: q={q:.2f}, call price = {price1:.4f}  (expect 10.0)")
    print(f"  CHECK: {'OK' if abs(price1 - 10.0) < 1e-9 else 'FAIL'}")
    # Convergence: N-step CRR tree -> BS as steps grow.
    S, K, r, sigma, T = 100.0, 100.0, 0.05, 0.2, 1.0
    bs = bs_price(S, K, r, sigma, T, "call")
    print(f"  Black-Scholes call = {bs:.4f}")
    prev_err = None
    for n in (1, 5, 25, 100, 500):
        b = binomial_price(S, K, r, sigma, T, n, "call")
        print(f"    steps={n:4d}: binomial = {b:.4f}  |err| = {abs(b - bs):.4f}")
        prev_err = abs(b - bs)
    ok = prev_err < 1e-2
    print(f"  CHECK 500-step tree within 0.01 of BS: {'OK' if ok else 'FAIL'}")


if __name__ == "__main__":
    print("Day 17: Greeks, Binomial & Black-Scholes")
    print("=" * 72)
    demo_bs_parity(); print()
    demo_delta_intuition(); print()
    demo_vega_positive(); print()
    demo_theta_decay(); print()
    demo_implied_vol(); print()
    demo_binomial()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. delta=dV/dS (hedge ratio; call delta=N(d1)~P(ITM)); gamma=d2V/dS2
     (curvature, max ATM); vega=dV/dsigma (>0, max ATM); theta=dV/dt (decay, <0).
  2. Long gamma is financed by paying theta; both peak at-the-money.
  3. One-period binomial: q=(e^(r*dt)-d)/(u-d), price=e^(-r*dt)*E_q[payoff]. q is
     risk-neutral, NOT the real probability. Chain steps -> Black-Scholes.
  4. Black-Scholes: Call=S*N(d1)-K*e^-rT*N(d2); delta=N(d1); N(d2)=P(ITM). Build
     N from math.erf. Price is strictly increasing in sigma.
  5. Implied vol = the sigma that reprices the market quote; unique because price
     is monotone in sigma. It's the number traders actually quote.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Black & Scholes (1973), "The Pricing of Options and Corporate
#   Liabilities," Journal of Political Economy 81 — the closed-form call
#   price with N(d1) and N(d2).
#   https://www.cs.princeton.edu/courses/archive/fall09/cos323/papers/black_scholes73.pdf
# - Cox, Ross & Rubinstein (1979), "Option Pricing: A Simplified Approach,"
#   Journal of Financial Economics 7 — the binomial tree and risk-neutral q.
#   https://static.stevereads.com/papers_to_read/option_pricing_a_simplified_approach.pdf
# - Hull, "Options, Futures, and Other Derivatives" — Ch. 15 (Black-
#   Scholes-Merton) and Ch. 19 "The Greeks" (book).
# =============================================================================
