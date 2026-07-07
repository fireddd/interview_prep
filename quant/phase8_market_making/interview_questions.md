# Interview Questions — phase8_market_making

_Firm-attributed market-making questions. This is the core interview for options-MM firms: they will literally play the market-making game with you at the table. Days 14–15 and the capstone prepare these._

## The market-making game (they make you quote, then trade against you)

- "Make me a market on the sum of two dice." — Optiver (Day 14)
- "Make me a market on the number of countries in Africa." — IMC (Day 14)
- "Make me a market on my age." — SIG (Day 14)
- "Make me a market on the number of gas stations in the US." — Jane Street (Day 14)
- "You quoted 6/8 on the dice sum. I'll trade against your market — now what?" — Optiver (Day 14)
- "How do you find fair value when you have no information?" (anchor on EV / a reasonable prior, then quote a width proportional to your uncertainty) — Akuna (Day 14)
- "You quoted a market and I lifted your offer immediately. What does that tell you, and what do you do next?" (you were likely picked off; re-mark fair value up and re-quote) — Five Rings (Day 14)
- "You quoted 6/8 on the dice sum — what actually determines that 2-point width?" (the value is nearly known, so competition and tick size set the width, not adverse selection) — IMC (Day 14)
- "I just sold you 100 lots at your bid of 6. Before you re-quote, where's your fair value now?" (below 6 — the fill itself is information; mark down and skew the next quote) — Optiver (Day 14)

## Spread, adverse selection, inventory

- "What is adverse selection and how do you protect against it?" (informed flow only trades when your quote is wrong; widen, and update fair value on fills) — Jane Street (Day 14)
- "Tight vs wide market — what's the tradeoff?" (volume & competitiveness vs edge per fill & protection from being picked off) — Citadel Securities (Day 14)
- "You're long 500 lots. How do you adjust your quotes?" (skew both bid and ask DOWN to sell more / buy less and revert to flat) — DRW (Day 14)
- "Why do you quote two-sided instead of just the side you like?" (you don't know the counterparty's direction; two-sided captures the spread either way and is the obligation of a market maker) — Flow Traders (Day 14)
- "Your quote keeps getting hit on only one side. What's happening and what do you do?" (one-sided flow = information or inventory pressure; re-center fair value and skew) — Wolverine (Day 14)
- "How does the width of your market relate to your uncertainty about fair value?" (wider when less sure; the spread prices your adverse-selection risk) — Jump (Day 14)
- "Two competitors are quoting tighter than you. How do you win flow without getting picked off?" (don't cross into toxic width; only tighten when your fair value genuinely supports it, else accept a smaller fill share) — Jump Trading (Day 14)
- "You're long 500 lots at your position limit and I hit your bid again. What now?" (pull or widen the bid, aggressively improve the offer; inventory risk now dominates the spread you'd earn) — DRW (Day 14)
- "How would you decide, from your fills alone, whether the flow you're getting is toxic?" (measure post-fill markouts — if price systematically moves against you seconds after a fill, the flow is informed; widen or step back) — Citadel Securities (Day 14)

## Edge, variance, sizing (Day 15)

- "You have a one-cent edge per lot. Is that a good business? What do you need for it to be?" (yes, with enough volume and independence — LLN turns pennies into real PnL) — Optiver (Day 15)
- "You had a positive edge and still lost money today. What happened?" (variance; one day / few trades is noise; edge dominates only as N grows) — IMC (Day 15)
- "Would you rather make one \$1M bet at 55%, or ten thousand \$100 bets at 55%?" (the many-small-bets book: signal ~ N, noise ~ √N, far lower risk of ruin) — SIG (Day 15)
- "Why do market makers want many small edges across many names rather than one big position?" (diversification across independent markets: same expected profit, much lower book volatility; ties to Kelly sizing) — Akuna (Day 15)
- "How does your Sharpe scale as you go from one trade to N independent trades of the same edge?" (mean grows like N, standard deviation like √N, so Sharpe grows like √N — the whole case for high-volume MM) — Two Sigma (Day 15)
- "What's the difference between your quoted spread and your realized spread, and which one is your real edge?" (realized < quoted because adverse selection eats part of it; realized spread net of markouts is the true edge) — Optiver (Day 15)
- "Your many small edges aren't truly independent — they load on a common factor. How does that change your risk?" (diversification benefit shrinks, effective N falls, book vol scales up with the correlation, so you must size down) — QRT (Day 15)

## Capstone / put-it-together

- "Let's play: I'll draw a hidden number, you quote me a two-sided market each round, and I'll trade to pick you off when you're wrong. Maximize your PnL over 10 rounds." — Jane Street / Optiver (capstone)

**Habit to build:** center on fair value (EV), quote a width sized to your uncertainty and to how toxic the flow is, skew to manage inventory, and remember that the business is a small repeated edge — never one hero trade.
