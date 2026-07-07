# Interview Questions — phase9_options_derivatives

_Firm-attributed options & derivatives questions. Payoffs and put-call parity are pure no-arbitrage (Day 16); the Greeks, binomial pricing, and Black-Scholes intuition are Day 17; the calculator is the capstone._

- "A stock is at S=K and r=0. What's the call worth? What about a straddle?" — Optiver (Day 16)
- "State put-call parity and prove it from replication." — Jane Street (Day 16)
- "Put-call parity is violated in the market — walk me through the arbitrage." — SIG (Day 16)
- "You're long a straddle. What's your view, and what kills you?" — IMC (Day 16)
- "What are the no-arbitrage bounds on a European call and put?" — Five Rings (Day 16)
- "Draw the payoff of a bull call spread. Why would you trade it over a plain call?" — Akuna (Day 16)
- "Split an option's price into intrinsic and time value. When is time value largest?" — Wolverine (Day 16)
- "How does put-call parity change when the stock pays a known dividend before expiry?" — Optiver (Day 16)
- "What's the no-arbitrage forward price of a stock given interest rates and dividends, and how do you replicate it?" — DE Shaw (Day 16)
- "Draw a long butterfly's payoff. What view on volatility does it express, and why is it always non-negative?" — IMC (Day 16)
- "What's a box spread, and why should it be worth a fixed discounted amount regardless of where the stock lands?" — Two Sigma (Day 16)
- "Define delta, gamma, vega, and theta. Which sign is each for a long option?" — Citadel Securities (Day 17)
- "Vol goes up. What happens to a call? To a put? Why?" — DRW (Day 17)
- "Roughly, what is a call's delta telling you probabilistically?" — Jane Street (Day 17)
- "Price a one-period binomial: S=100, u=1.2, d=0.8, r=0, K=100. Show the risk-neutral probability." — CTC (Day 17)
- "What is implied volatility, and why is the inversion unique?" — Jump (Day 17)
- "You're long gamma and paying theta — what does that mean day to day?" — Five Rings (Day 17)
- "Why is an American call on a non-dividend-paying stock never exercised early?" — SIG (Day 17)
- "In Black-Scholes, what are d1 and d2, and what does N(d2) represent?" — Optiver (Day 17)
- "You delta-hedge a long call and the stock barely moves all day. Explain your P&L in terms of gamma and theta." — Akuna (Day 17)
- "Where is gamma largest across strike and time to expiry, and why is being short a near-expiry ATM option so dangerous?" — SIG (Day 17)
- "A one-period binomial gives one price. How does the tree converge to Black-Scholes as you add steps?" — HRT (Day 17)
- "Why is an American put on a non-dividend-paying stock sometimes exercised early, when the call never is?" — DRW (Day 17)
- "Build me a fair-value calculator: how would you get the normal CDF without SciPy, and how do you know your binomial tree is right?" — Jane Street (capstone)

**Habit to build:** before pricing anything, ask "what's the no-arbitrage relation here?" (parity, bounds, replication) — a huge fraction of options questions are answered with no model at all, just the absence of free money.
