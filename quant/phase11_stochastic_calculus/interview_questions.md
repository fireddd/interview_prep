# Interview Questions — phase11_stochastic_calculus

_Firm-attributed stochastic-calculus questions — the quant-researcher gate. Brownian motion and its quadratic variation are Day 19; Ito's lemma and SDEs (GBM, OU) are Day 20; the Black-Scholes derivation, risk-neutral pricing and delta-hedged P&L are Day 21. These are DERIVATION questions: the formula alone scores zero._

- "Define Brownian motion. Which of the four properties does a random walk already have?" — HRT (Day 19)
- "What is Cov(W_s, W_t)? Derive it." — Jane Street (Day 19)
- "What does the sum of squared Brownian increments over [0,t] converge to, and why does the randomness vanish?" — Citadel (Day 19)
- "Why is a Brownian path continuous but nowhere differentiable?" — Jump Trading (Day 19)
- "What's the probability a driftless price hits +a before time t? Prove it with reflection." — DE Shaw (Day 19)
- "Show that Brownian motion is itself a martingale, and compute E[W_t | F_s]." — Optiver (Day 19)
- "What's the distribution of the running maximum of Brownian motion over [0,t]? Derive it with the reflection principle." — Jane Street (Day 19)
- "Use self-similarity to relate W_{ct} to W_t in distribution. What scaling symmetry does that express?" — SIG (Day 19)
- "Derive Ito's lemma. Where exactly does ordinary calculus break?" — HRT (Day 20)
- "Show W_t^2 - t is a martingale." — Five Rings (Day 20)
- "dS = mu S dt + sigma S dW. What SDE does ln S follow, and why is the drift not mu?" — Citadel (Day 20)
- "Solve the GBM SDE exactly. What is E[S_t] and why does the sigma^2/2 come back?" — Cubist (Day 20)
- "You simulate an SDE with Euler-Maruyama. What error order are you carrying, and when can you avoid it entirely?" — Jump Trading (Day 20)
- "Write the mean-reverting SDE and derive its stationary variance." — DE Shaw (Day 20)
- "State and prove the Ito isometry. What does it let you compute about a stochastic integral?" — Two Sigma (Day 20)
- "Apply Ito's lemma to f(W) = W_t^3. What's the drift term, and why isn't it zero?" — IMC (Day 20)
- "For the OU process, derive its mean and autocovariance, and define its half-life from the mean-reversion speed." — QRT (Day 20)
- "Derive the Black-Scholes PDE from a hedging argument." — HRT / Citadel / Jump (Day 21)
- "Why doesn't the stock's expected return appear in the option price?" — Jane Street (Day 21)
- "What is the risk-neutral measure, precisely? What changes under Girsanov and what doesn't?" — Citadel (Day 21)
- "You price by Monte Carlo. Under which measure do you simulate, and how do you validate the result?" — Two Sigma (Day 21, MC vs closed form + parity)
- "You're short a call and delta-hedge discretely. Describe your P&L: mean, variance, and what happens as you rebalance more often." — Optiver (Day 21)
- "Explain 'theta is the rent on gamma' with the PDE." — SIG (Day 21)
- "State the Feynman-Kac theorem and connect it to pricing an option as a discounted risk-neutral expectation." — Citadel (Day 21)
- "Show that the Black-Scholes delta is N(d1), and explain why that is exactly the shares you hold to hedge." — HRT (Day 21)

**Habit to build:** every derivation here is Taylor-expand, apply dW^2 = dt, cancel what the hedge kills. Practice writing the BS derivation start-to-finish on a whiteboard in under four minutes — it is the single most-asked derivation in QR interviews.
