# Interview Questions — phase12_microstructure_models

_Firm-attributed microstructure-model questions. Glosten-Milgrom (adverse-selection spread, Bayesian quotes) and Kyle's lambda (price impact) are Day 22; Avellaneda-Stoikov (reservation price, optimal spread, inventory skew) is Day 23; the composed market maker is the capstone. Phase 8 gave the instincts — here you must name and derive the models._

- "Why is there a bid-ask spread even with zero fees and a risk-neutral market maker?" — Citadel Securities (Day 22)
- "Derive the Glosten-Milgrom spread when the prior is 50/50." — Jane Street (Day 22, alpha*(VH-VL))
- "What happens to GM quotes as trades arrive? What is the market 'learning'?" — SIG (Day 22, Bayesian price discovery)
- "In GM the market maker earns zero. Who pays the informed trader's profit?" — Optiver (Day 22)
- "What is Kyle's lambda? What makes it go up or down?" — HRT (Day 22)
- "How would you measure adverse selection / price impact from a desk's data?" — Jump Trading (Day 22, regress price moves on signed flow)
- "Retail (noise) flow doubles overnight. What happens to impact, informed sizing, and informed profit?" — DE Shaw (Day 22, comparative statics)
- "You're long 500 lots into the close. Where do your quotes go, and by how much?" — Optiver (Day 23, reservation price)
- "Write down the Avellaneda-Stoikov reservation price and spread. What does each term price?" — IMC (Day 23)
- "Derive the optimal distance from your indifference price when fills arrive at A·e^{-k·delta}." — Citadel Securities (Day 23, FOC)
- "What does raising gamma do to your quotes and your P&L distribution?" — Five Rings (Day 23)
- "Why does the A-S spread narrow as the session ends?" — Akuna (Day 23)
- "Symmetric quoting earns more on average than inventory skewing. Why skew anyway?" — Flow Traders (Day 23, mean/variance trade)
- "Some of your flow is toxic. Compose a quoting strategy: what covers the average pickoff, what caps the variance, what caps the tail?" — Jane Street (capstone)
- "Your fair-value model is frozen and the market jumps. Walk me through exactly how you bleed, and the cheapest fix." — CTC (capstone, fill-driven updates)

**Habit to build:** when any market-making question appears, name the decomposition out loud — spread = adverse selection (GM) + inventory risk (A-S) + liquidity margin — then derive whichever term the interviewer pulls on. Naming the models is table stakes at MM firms.
