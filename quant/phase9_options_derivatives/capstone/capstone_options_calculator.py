"""
Capstone: Options Fair-Value & Greeks Calculator
================================================

A self-contained options toolkit that ties Phase 9 together:

  - Black-Scholes fair value for European CALLS and PUTS (normal CDF built from
    math.erf — no SciPy).
  - The GREEKS: delta, gamma, vega, theta.
  - A put-call PARITY checker (C - P vs S - K*e^(-rT)).
  - An N-step binomial TREE pricer that converges to Black-Scholes as steps grow.

Two modes:
  - demo()            : non-interactive; prices a sample option, prints the
                        Greeks, verifies parity, and shows binomial -> BS
                        convergence. Runs anywhere, self-verifies with OK/FAIL.
  - run_interactive() : prompts for S, K, r, sigma, T and prices live.

Everything a first-round options desk interview expects you to be able to build
from scratch in ~30 minutes.
"""

import math
import sys


# ─────────────────────────────────────────────────────────────────────
# Normal distribution helpers (from math.erf)
# ─────────────────────────────────────────────────────────────────────

def norm_cdf(x):
    """Standard normal CDF: 0.5*(1 + erf(x/sqrt(2)))."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x):
    """Standard normal PDF."""
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


# ─────────────────────────────────────────────────────────────────────
# Black-Scholes price & Greeks
# ─────────────────────────────────────────────────────────────────────

def _d1_d2(S, K, r, sigma, T):
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    return d1, d1 - sigma * math.sqrt(T)


def black_scholes(S, K, r, sigma, T, kind="call"):
    """European Black-Scholes price."""
    if sigma <= 0 or T <= 0:
        raise ValueError("sigma and T must be positive")
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    disc_K = K * math.exp(-r * T)
    if kind == "call":
        return S * norm_cdf(d1) - disc_K * norm_cdf(d2)
    if kind == "put":
        return disc_K * norm_cdf(-d2) - S * norm_cdf(-d1)
    raise ValueError("kind must be 'call' or 'put'")


def greeks(S, K, r, sigma, T, kind="call"):
    """Return {delta, gamma, vega, theta} for the option (theta per year)."""
    d1, d2 = _d1_d2(S, K, r, sigma, T)
    disc_K = K * math.exp(-r * T)
    sqrtT = math.sqrt(T)
    gamma = norm_pdf(d1) / (S * sigma * sqrtT)
    vega = S * norm_pdf(d1) * sqrtT
    term1 = -(S * norm_pdf(d1) * sigma) / (2.0 * sqrtT)
    if kind == "call":
        delta = norm_cdf(d1)
        theta = term1 - r * disc_K * norm_cdf(d2)
    else:
        delta = norm_cdf(d1) - 1.0
        theta = term1 + r * disc_K * norm_cdf(-d2)
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}


# ─────────────────────────────────────────────────────────────────────
# Put-call parity checker
# ─────────────────────────────────────────────────────────────────────

def parity_check(call, put, S, K, r, T, tol=1e-6):
    """Return (gap, holds) where gap=(C-P)-(S-K*e^-rT)."""
    gap = (call - put) - (S - K * math.exp(-r * T))
    return gap, abs(gap) < tol


# ─────────────────────────────────────────────────────────────────────
# N-step binomial tree (CRR), converges to Black-Scholes
# ─────────────────────────────────────────────────────────────────────

def binomial_tree(S, K, r, sigma, T, steps, kind="call"):
    """CRR N-step European price. u=e^(sigma*sqrt(dt)), d=1/u."""
    dt = T / steps
    u = math.exp(sigma * math.sqrt(dt))
    d = 1.0 / u
    q = (math.exp(r * dt) - d) / (u - d)
    disc = math.exp(-r * dt)
    values = []
    for i in range(steps + 1):
        ST = S * (u ** i) * (d ** (steps - i))
        values.append(max(ST - K, 0.0) if kind == "call" else max(K - ST, 0.0))
    for _ in range(steps):
        values = [disc * (q * values[i + 1] + (1 - q) * values[i])
                  for i in range(len(values) - 1)]
    return values[0]


# ─────────────────────────────────────────────────────────────────────
# Demo (non-interactive, self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo():
    print("Capstone: Options Fair-Value & Greeks Calculator (demo)")
    print("=" * 72)
    S, K, r, sigma, T = 100.0, 100.0, 0.05, 0.20, 1.0
    print(f"Sample option: S={S}, K={K}, r={r}, sigma={sigma}, T={T}\n")

    call = black_scholes(S, K, r, sigma, T, "call")
    put = black_scholes(S, K, r, sigma, T, "put")
    print(f"  Black-Scholes CALL = {call:.4f}")
    print(f"  Black-Scholes PUT  = {put:.4f}")

    print("\n  Greeks (call):")
    g = greeks(S, K, r, sigma, T, "call")
    print(f"    delta = {g['delta']:+.4f}   gamma = {g['gamma']:+.4f}")
    print(f"    vega  = {g['vega']:+.4f}   theta = {g['theta']:+.4f} (per year)")
    print("  Greeks (put):")
    gp = greeks(S, K, r, sigma, T, "put")
    print(f"    delta = {gp['delta']:+.4f}   gamma = {gp['gamma']:+.4f}")
    print(f"    vega  = {gp['vega']:+.4f}   theta = {gp['theta']:+.4f} (per year)")

    print("\n  Put-call parity check:")
    gap, holds = parity_check(call, put, S, K, r, T)
    print(f"    (C-P) - (S - K*e^-rT) = {gap:.2e}  -> {'OK' if holds else 'FAIL'}")

    print("\n  Binomial tree converging to Black-Scholes (call):")
    last = None
    for n in (1, 5, 25, 100, 500):
        b = binomial_tree(S, K, r, sigma, T, n, "call")
        print(f"    steps={n:4d}: {b:.4f}   |err| = {abs(b - call):.4f}")
        last = b
    conv_ok = abs(last - call) < 1e-2

    # Self-verification block.
    checks = {
        "parity holds": holds,
        "call delta in (0,1)": 0.0 < g["delta"] < 1.0,
        "put delta in (-1,0)": -1.0 < gp["delta"] < 0.0,
        "vega > 0": g["vega"] > 0,
        "call theta < 0": g["theta"] < 0,
        "deep-ITM call delta ~ 1":
            greeks(300, K, r, sigma, T, "call")["delta"] > 0.99,
        "higher vol -> pricier call":
            black_scholes(S, K, r, 0.40, T, "call") > call,
        "binomial(500) ~ BS": conv_ok,
    }
    print("\n  SELF-CHECK:")
    all_ok = True
    for name, ok in checks.items():
        all_ok = all_ok and ok
        print(f"    [{'OK' if ok else 'FAIL'}] {name}")
    print(f"\n  RESULT: {'ALL CHECKS PASSED' if all_ok else 'SOME CHECKS FAILED'}")
    print("\n  Run `python capstone_options_calculator.py --live` to price your own.")
    return all_ok


# ─────────────────────────────────────────────────────────────────────
# Interactive mode
# ─────────────────────────────────────────────────────────────────────

def run_interactive():
    print("Options calculator — enter parameters (blank uses the default).")

    def ask(prompt, default):
        try:
            raw = input(f"  {prompt} [{default}]: ").strip()
        except EOFError:
            return default
        return float(raw) if raw else default

    S = ask("Spot S", 100.0)
    K = ask("Strike K", 100.0)
    r = ask("Rate r", 0.05)
    sigma = ask("Vol sigma", 0.20)
    T = ask("Time T (yrs)", 1.0)

    call = black_scholes(S, K, r, sigma, T, "call")
    put = black_scholes(S, K, r, sigma, T, "put")
    gap, holds = parity_check(call, put, S, K, r, T)
    g = greeks(S, K, r, sigma, T, "call")
    print(f"\n  CALL = {call:.4f}   PUT = {put:.4f}")
    print(f"  call delta={g['delta']:.4f} gamma={g['gamma']:.4f} "
          f"vega={g['vega']:.4f} theta={g['theta']:.4f}")
    print(f"  parity gap = {gap:.2e} ({'holds' if holds else 'VIOLATED'})")
    b = binomial_tree(S, K, r, sigma, T, 500, "call")
    print(f"  500-step binomial call = {b:.4f}")


if __name__ == "__main__":
    if "--live" in sys.argv:
        run_interactive()
    else:
        demo()
