# Recall — Phase 5: Distributions

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase5_distributions`.

## Day 08 — Discrete Distributions: Bernoulli, Binomial, Geometric, Poisson
- Q: Bernoulli(p) — pmf, mean, variance, and where is variance largest?
  A: One trial: P(1)=p, P(0)=1−p. Mean = p, Var = p(1−p). Variance maxed at
     p=0.5 (most uncertain coin), zero at p∈{0,1}.

- Q: Binomial(n,p) — what it counts, pmf, mean, variance?
  A: Successes in n independent trials. P(X=k)=C(n,k)p^k(1−p)^(n−k).
     Mean = np, Var = np(1−p) — it's a sum of n Bernoullis so both add.

- Q: Geometric(p) — what it counts, and its mean? Key property?
  A: Trials up to and including the first success. Mean = 1/p (expected rolls
     to a 6 = 6). Memoryless — past failures don't change the remaining wait.

- Q: Poisson(λ) — what it models, pmf, mean, variance, the diagnostic?
  A: Count of rare events in a fixed window at rate λ. P(X=k)=e^(−λ)λ^k/k!.
     Mean = Var = λ (that equality is the diagnostic).

- Q: When does Poisson approximate Binomial?
  A: As n→∞, p→0 with np = λ fixed — "many trials, each tiny probability."
     Use it for arrivals/fills per unit time.

- Q: One-line mental model separating the four discrete distributions?
  A: Bernoulli = one shot; Binomial = successes in a FIXED number of shots;
     Geometric = shots until the FIRST success (mean 1/p); Poisson = count of
     rare arrivals in a FIXED window (mean = var = λ).

## Day 09 — Continuous Distributions & the Central Limit Theorem
- Q: Uniform(a,b) — density, mean, variance? Why does it matter?
  A: f(x)=1/(b−a) on [a,b]. Mean=(a+b)/2, Var=(b−a)²/12. It's the
     random.random() building block you transform into every other dist.

- Q: Exponential(λ) — mean, and state its defining memorylessness property.
  A: Waiting time for a Poisson process, mean = 1/λ, Var = 1/λ².
     Memoryless: P(X > s+t | X > s) = P(X > t). The past doesn't matter.

- Q: State the 68-95-99.7 rule and how to standardize a normal.
  A: Mass within ±1σ ≈ 68%, ±2σ ≈ 95%, ±3σ ≈ 99.7%. Standardize with
     z = (x−μ)/σ to measure "how many sigmas out" a move is.

- Q: State the Central Limit Theorem.
  A: For iid Xᵢ with mean μ, finite variance σ², the sample mean X̄ →
     Normal(μ, σ²/n) regardless of the original shape; sum has std σ√n,
     mean has std σ/√n.

- Q: What is the √n law and its practical consequence?
  A: The standard error of an estimate shrinks like σ/√n — so to HALVE the
     error you need 4× the data.

- Q: A move is 3σ out — how surprising, two-tailed?
  A: ~0.3% of the mass lies beyond ±3σ (99.7% inside), so it's rare — about a
     1-in-300 event.
