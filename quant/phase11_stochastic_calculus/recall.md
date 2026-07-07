# Recall — Phase 11: Stochastic Calculus

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase11_stochastic_calculus`.

## Day 19 — From Random Walk to Brownian Motion
- Q: State the four defining properties of Brownian motion, and the scaling limit it comes from.
  A: W_0 = 0; independent increments; Gaussian increments W_t − W_s ~
     N(0, t − s); continuous paths. It's the n→∞ limit of a symmetric random
     walk with steps ±√(T/n) (step variance T/n keeps Var(W_T) = T for all n)
     — Donsker/CLT.

- Q: What are Var(W_t) and Cov(W_s, W_t), and how do you derive the covariance?
  A: Var(W_t) = t; Cov(W_s, W_t) = min(s, t). For s < t, split W_t = W_s +
     (independent increment), so Cov(W_s, W_t) = E[W_s·W_t] = Var(W_s) = s =
     min(s, t).

- Q: What is the quadratic variation of BM over [0, t], and why is it deterministic?
  A: Sum of squared increments → t (written <W>_t = t, or "dW² = dt"). Each
     squared increment has mean dt and variance 2dt², so over n = t/dt terms
     the mean sums to t while the variance sums to 2t²/n → 0. The randomness
     averages out to a constant.

- Q: Why is a Brownian path continuous everywhere but differentiable nowhere?
  A: An increment over dt has size ~√dt, so the difference quotient
     |dW/dt| ~ √dt/dt = 1/√dt → ∞. Instantaneous velocity doesn't exist, but
     instantaneous variance (QV per unit time) does. Contrast: a smooth f has
     |df| ~ dt so its QV → 0.

- Q: State the reflection principle for the running max and sketch why it holds.
  A: For a > 0, P(M_t ≥ a) = 2·P(W_t ≥ a) = 2(1 − Φ(a/√t)). Reflect each
     path about level a after it first touches a: by increment symmetry this
     bijects {touch, end below a} with {end above a}, so P(touch, end below)
     = P(end above) and P(M_t ≥ a) = 2P(W_t > a).

## Day 20 — Ito Calculus: dW² = dt, Ito's Lemma, SDEs
- Q: State the three multiplication rules of Ito calculus and why dW² = dt (not dt²).
  A: dW² = dt, dW·dt = 0, dt² = 0. Over dt, dW ~ N(0, dt) has E[dW²] = dt
     and Var(dW²) = 2dt²; summing n = t/dt terms, means add to t while
     variances vanish (2t·dt → 0). So squared noise behaves like time; the
     other cross-terms die faster than dt.

- Q: Derive Ito's lemma for f(t, X) with dX = a dt + b dW.
  A: Taylor to 2nd order: df = f_t dt + f_x dX + ½ f_xx (dX)². With
     (dX)² = b² dW² = b² dt, this gives df = (f_t + a f_x + ½ b² f_xx) dt +
     b f_x dW. The ½ f_xx b² dt is the Ito correction — it survives because
     dW² is order dt, whereas in ordinary calculus the 2nd-order term dies.

- Q: Show d(W²) and use it to prove W_t² − t is a martingale.
  A: f = W²: d(W²) = 2W dW + ½·2·dW² = 2W dW + dt. Integrate:
     W_t² − t = 2∫W dW, and the Ito integral has mean zero, so E[W_t² − t] =
     0 for all t and W_t² − t is a martingale.

- Q: Why is the drift of d(ln S) equal to μ − σ²/2 for GBM, and what is it called?
  A: dS = μS dt + σS dW; f = ln S has f_x = 1/S, f_xx = −1/S². Ito gives
     d(ln S) = (μ − σ²/2) dt + σ dW. The −σ²/2 is the Ito correction =
     volatility drag: average log return < average return. GBM solves to
     S_t = S_0·exp((μ − σ²/2)t + σW_t), with E[S_t] = S_0·e^(μt).

- Q: What is the OU process, its stationary distribution, and its half-life?
  A: dX = κ(μ − X) dt + σ dW (pull toward μ at speed κ). Stationary
     distribution N(μ, σ²/(2κ)); half-life of a deviation = ln(2)/κ;
     autocorrelation decays like e^(−κ·lag). It's THE mean-reversion SDE.

- Q: What is the strong error order of Euler-Maruyama for GBM, and when should you avoid it?
  A: Strong (pathwise) error is order ½: halving dt shrinks error by ~√2.
     When an exact transition exists (GBM, OU) prefer it — zero
     discretization error. Know which error you're carrying.

## Day 21 — Black-Scholes Properly: Replication, the PDE, Risk-Neutral Pricing
- Q: Derive the Black-Scholes PDE from a self-financing hedged portfolio.
  A: Π = V − Δ·S, self-financing so dΠ = dV − Δ dS. Ito on V:
     dV = (V_t + μS V_S + ½σ²S² V_SS) dt + σS V_S dW. Choose Δ = V_S: the dW
     term (and μ with it) vanishes → riskless, so dΠ = rΠ dt. Equate:
     V_t + ½σ²S²V_SS + rSV_S − rV = 0, with V(T,S) = payoff.

- Q: Why does the drift μ not appear in the option price?
  A: Choosing Δ = V_S kills the dW term, and μ multiplies (V_S − Δ) so it
     dies with it — the hedge removes directional exposure. Two people who
     disagree wildly on μ must still agree on the price: replication makes the
     price a hedging cost, not a forecast.

- Q: What precisely is the risk-neutral measure Q, and what changes vs the real measure P?
  A: Q reweights paths (Girsanov: W^Q_t = W_t + ((μ−r)/σ)t) so the stock
     drifts at r instead of μ — ONLY the drift changes; σ and which paths are
     possible are unchanged. Under Q, discounted traded assets are
     martingales and V = e^(−rT)·E_Q[payoff]. Q is bookkeeping, not a belief.

- Q: A discrete delta hedger's per-step PnL — write it, and give the theta/gamma identity at r=0.
  A: dΠ_hedged ≈ Θ dt + ½ Γ (dS)² (dW is hedged). E[(dS)²] = σ²S² dt, and at
     r=0 the PDE gives Θ = −½ σ²S² Γ: expected gamma gains exactly pay the
     theta bill. You pay theta, receive gamma — a fair trade iff realized vol
     = implied vol.

- Q: How does a delta hedger's residual PnL behave as you rebalance more often?
  A: Mean PnL ≈ 0 regardless of μ (the hedge neutralizes drift). The residual
     comes from realized (dS)² fluctuating around its mean; its std ~
     1/√(N_rebalance) — hedge twice as often, variance halves. Continuous
     limit = exact replication, which is why the PDE argument works.
