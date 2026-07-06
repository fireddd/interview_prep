# Interview Questions — phase13_stat_arb_time_series

_Firm-attributed stat-arb and data-round questions. OU estimation, cointegration and pairs trading are Day 24; AR/MA identification, stationarity and GARCH are Day 25; least squares, conditioning and PCA are Day 26. This is the DE Shaw / Two Sigma / pod-shop screen — expect "how would you check that?" after every claim._

- "Here's a spread. How do you decide if it mean-reverts, and how fast?" — DE Shaw (Day 24, AR(1) fit, half-life)
- "Estimate kappa, mu, sigma of an OU process from daily data." — Cubist (Day 24)
- "What's the difference between correlation and cointegration?" — Two Sigma / DE Shaw / Millennium (Day 24 — THE classic)
- "Two stocks are 95% return-correlated. Would you pairs-trade them? What would you check first?" — WorldQuant (Day 24)
- "Walk me through Engle-Granger. Why can't you use +-1.96 on the step-2 t-stat?" — Citadel (Day 24, DF critical values)
- "Your pairs backtest is profitable. List three ways it could still be garbage." — Jump Trading (Day 24, in/out-of-sample, unit-root power, costs)
- "ACF decays geometrically, PACF cuts off at lag 1 — what's the process?" — Two Sigma (Day 25)
- "What breaks if you fit AR(1) to a random walk?" — DE Shaw (Day 25, stationarity)
- "Returns are serially uncorrelated. Are they independent? What evidence decides it?" — Citadel (Day 25, squared-return ACF)
- "Write down GARCH(1,1). What do alpha and beta each capture, and what must alpha+beta satisfy?" — Cubist (Day 25)
- "How would you fit GARCH with no libraries?" — HRT (Day 25, filter + Gaussian loglik + optimizer)
- "Why partial pivoting in Gaussian elimination?" — Jane Street (Day 26)
- "Derive the OLS normal equations. What's the geometric picture?" — Two Sigma (Day 26, projection)
- "Two of your factors are 99% collinear. What happens to the betas, and what do you do about it?" — DE Shaw (Day 26, conditioning, ridge)
- "What is the first principal component of a portfolio of equities? The second?" — Citadel (Day 26, market/sector factors)
- "PCA vs regression — when do you use which?" — Two Sigma (Day 26, unsupervised variance vs supervised prediction)
- "Compute the eigenvalues and eigenvectors of [[2,1],[1,2]] in your head." — Optiver (Day 26)

**Habit to build:** every statistical claim in this phase has a verification attached (simulate it, hold out data, check against a hand-computable case). In the interview, volunteer the check before being asked — "and I'd validate that by ..." is what separates QR-pass from QR-fail.
