# Interview Questions — phase5_distributions

_Firm-attributed distribution questions. Name the distribution, recite its mean/variance, and the answer usually falls out in one line. Days 8-9 prepare these._

- "You roll a fair die until you see a 6. What's the expected number of rolls?" — Optiver (Day 8)
- "What's the distribution of the number of heads in 10 fair coin flips, and its mean and variance?" — Jane Street (Day 8)
- "Trades arrive at 3 per minute on average. What's the probability of exactly 5 in a given minute, and what distribution is that?" — IMC (Day 8)
- "When is the Poisson a good approximation to the Binomial, and why?" — SIG (Day 8)
- "What's the variance of a Bernoulli(p), and for which p is it largest?" — Akuna (Day 8)
- "I flip a coin until the first tails. What's the expected number of flips, and what's the chance it takes more than 3?" — Five Rings (Day 8)
- "You have 20 resting orders, each filled independently with probability 0.1. Expected number of fills? Variance?" — DRW (Day 8)
- "Explain the memorylessness of the exponential distribution. Prove P(X>s+t | X>s) = P(X>t)." — Jane Street (Day 9)
- "A bus comes on average every 10 minutes (exponential). You've waited 5 minutes already. What's your expected additional wait?" — Citadel Securities (Day 9)
- "State the Central Limit Theorem precisely. What are the assumptions?" — Two Sigma (Day 9)
- "If I average 100 iid draws with variance σ², what's the standard deviation of the average? How much data to halve it?" — Jump (Day 9)
- "What's the 68-95-99.7 rule? A move is 2σ out — roughly how surprising is that?" — Optiver (Day 9)
- "A stock's daily return is N(0, σ²). How do you standardize a return, and what does a z-score of 3 mean?" — Citadel Securities (Day 9)
- "You draw from a Uniform(0,1). What's its mean and variance, and how would you use it to simulate other distributions?" — Akuna (Day 9)
- "Sum of many independent small random shocks — why does the total look normal?" — Two Sigma / DRW (Day 9)
- "Probability of at least one arrival in a minute if arrivals are Poisson with rate λ=2?" — Jump (Day 8)
- "Orders from venue A arrive Poisson(2/min), from venue B Poisson(3/min), independent. What's the distribution of the total per minute?" — HRT (Day 8) (superposition: Poisson(5))
- "Expected number of fair-coin flips to get your 3rd head?" — SIG (Day 8) (negative binomial: r/p = 3/0.5 = 6)
- "You've already waited through 4 tails for a first head. Expected number of additional flips?" — Akuna (Day 8) (geometric is memoryless: still 1/p = 2)
- "If arrivals are Poisson with rate λ, what's the distribution of the time between consecutive arrivals, and why?" — Citadel Securities (Day 8) (Exponential(λ) — from P(no arrival in t) = e^(−λt))
- "Two components have independent exponential lifetimes with rates λ₁ and λ₂. What's the distribution of the time until the first one fails?" — DE Shaw (Day 9) (min of exponentials is Exponential(λ₁+λ₂))
- "You only have a Uniform(0,1) generator. How do you sample an Exponential(λ)?" — Jane Street (Day 9) (inverse-CDF: X = −ln(U)/λ)
- "Draw n iid Uniform(0,1). Expected value of the maximum? Of the minimum?" — Optiver (Day 9) (order statistics: n/(n+1) and 1/(n+1))
- "X ~ N(1, 4) and Y ~ N(2, 9) are independent. Distribution of X + Y? Of X − Y?" — QRT (Day 9) (N(3, 13) and N(−1, 13) — means add/subtract, variances always add)

**Habit to build:** first ask "discrete or continuous, and which of the four shapes is this?" — then the mean/variance and the answer are a formula away. Say the distribution's name out loud before computing.
