# Recall — Phase 13: Stat Arb & Time Series

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase13_stat_arb_time_series`.

## Day 24 — Mean Reversion & Pairs: OU Estimation, Cointegration, Stat-Arb
- Q: How do you estimate an OU process's half-life from a discrete series?
  A: The exact OU transition is an AR(1): X_{t+1} = a + b·X_t + eps with
     b = e^(−κ·dt), a = μ(1−b). OLS-regress X_{t+1} on X_t, then invert:
     κ = −ln(b)/dt, μ = a/(1−b), σ = sd(eps)·√(2κ/(1−b²)). Half-life =
     ln(2)/κ — the number desks quote; it sets your holding period.

- Q: Contrast correlation and cointegration precisely.
  A: Correlation = RETURNS moving together today (short-horizon). Cointegration
     = LEVELS chained forever: two I(1) series A, B are cointegrated if some
     A − h·B is stationary (I(0)). Two series can be highly return-correlated
     yet not cointegrated (their spread is itself a random walk that drifts
     off). Only cointegration makes the SPREAD mean-revert.

- Q: Walk through the Engle-Granger two-step test.
  A: Step 1: OLS B_t = c + h·A_t → hedge ratio h and residual spread z_t.
     Step 2: unit-root (ADF-style) test on z_t: regress dz_t = α + ρ·z_{t−1}
     + err and take the t-stat of ρ. Reject "no cointegration" if the t-stat
     is below the tabulated critical value.

- Q: Why can't you compare the Engle-Granger t-stat to ±1.96, and what value do you use?
  A: Under the unit-root null the statistic is NOT Student-t — it follows the
     Dickey-Fuller distribution. Use tabulated critical values: ~−3.34 at 5%
     for Engle-Granger with an ESTIMATED hedge ratio (more negative than the
     plain ADF −2.86, because step-1 OLS makes residuals look as stationary
     as possible). Caveats: no lags here (DF not ADF); small samples lose power.

- Q: Describe the pairs-trading z-score rule and why expectancy needs cointegration.
  A: In-sample: estimate hedge h and spread mean/sd. Out-of-sample trade
     z = (spread − mean)/sd: enter short-spread at z > 2, long-spread at
     z < −2, exit at |z| < 0.5. Positive expectancy on truly cointegrated
     pairs; ~zero and wildly dispersed on merely-correlated pairs. Same code,
     same thresholds — cointegration is the edge; the z-score just harvests it.

## Day 25 — Time Series: AR/MA, ACF/PACF, Stationarity, GARCH(1,1)
- Q: State the AR(1) and MA(1) models and their ACF/PACF signatures.
  A: AR(1): x_t = c + φx_{t−1} + eps — ACF decays geometrically (φ^k), PACF
     CUTS OFF after lag 1. MA(1): x_t = μ + eps_t + θeps_{t−1} — ACF cuts off
     after lag 1 (ρ₁ = θ/(1+θ²), ρ_{k>1}=0), PACF decays. The duality
     (which one cuts, which decays) identifies the model.

- Q: When is AR(1) stationary, and what breaks at φ = 1?
  A: Stationary iff |φ| < 1: mean c/(1−φ), variance σ²/(1−φ²) exist, shocks
     decay like φ^k. At φ = 1 (unit root / random walk) variance grows
     linearly in t — the level has no stationary distribution, so you
     DIFFERENCE before modeling. (This is Day 24's unit-root test, from the
     other side.)

- Q: Fitting AR(1) and forecasting one step — where is the predictability?
  A: Fit = OLS of x_t on x_{t−1}. One-step forecast E[x_{t+1}|x_t] = c + φx_t
     with irreducible MSE σ², versus the unconditional forecaster's MSE
     σ²/(1−φ²). The gap IS the alpha; predictability R² = φ².

- Q: "Returns are uncorrelated — are they independent?" Answer with the GARCH stylized facts.
  A: No. Returns have ~zero autocorrelation but SQUARED returns are strongly
     autocorrelated — volatility clusters ("large moves follow large moves,
     of either sign"). The sign is unpredictable; the SIZE is not.
     Uncorrelated ≠ independent — that asymmetry is what a vol desk trades.

- Q: Write GARCH(1,1), the meaning of alpha and beta, and the stationarity/uncond-variance conditions.
  A: eps_t = σ_t·z_t, σ_t² = ω + α·eps_{t−1}² + β·σ_{t−1}². α = reaction to
     yesterday's shock; β = persistence of variance. Stationary iff α+β < 1;
     unconditional variance = ω/(1−α−β). eps is white noise yet eps² is
     autocorrelated.

- Q: How do you fit GARCH(1,1) by MLE with no library?
  A: Filter σ_t² forward from the unconditional variance; conditional on
     σ_t², eps_t ~ N(0, σ_t²), so log L = Σ −½(ln(2πσ_t²) + eps_t²/σ_t²).
     Minimize the negative log-likelihood with a numerical optimizer
     (Nelder-Mead simplex). Persistence α+β pins down fastest; ω and the
     α/β split need more data.

## Day 26 — Linear Algebra for Quant: Least Squares, Conditioning, PCA
- Q: Why is partial pivoting in Gaussian elimination not optional?
  A: Forward-eliminate to upper-triangular, back-substitute (O(n³/3)). A
     small pivot amplifies rounding error catastrophically — dividing by a
     tiny number blows float error into a garbage answer. Swapping up the
     largest |pivot| from the rows below costs nothing and fixes it.

- Q: Derive the OLS normal equations and state their geometric meaning.
  A: min ||y − Xb||² has gradient −2X'(y − Xb) = 0 => (X'X)b = X'y.
     Geometrically the residual is orthogonal to every column of X: OLS is
     the orthogonal projection of y onto span(X); the normal equations are
     that geometry as algebra.

- Q: Why are the normal equations ill-conditioned, and what happens to collinear betas?
  A: Condition number bounds error amplification (rel. output error ≤
     κ·rel. input error); forming X'X SQUARES it: κ(X'X) = κ(X)². Two nearly
     collinear factors make κ astronomical — tiny data noise swings the
     coefficients wildly in OPPOSITE directions. Only their SUM is
     identified. Cures: drop/combine factors, orthogonalize (QR), or ridge
     (add λI to lift λ_min).

- Q: How does power iteration + deflation compute PCA?
  A: Covariance C is symmetric PSD. Repeatedly applying C to any vector
     rotates it toward the top eigenvector (each application scales component
     i by λ_i, so the biggest λ wins); normalize each step, Rayleigh quotient
     v'Cv gives λ. DEFLATE: C ← C − λvv' removes that component; iterate for
     the next eigenpair.

- Q: What does PCA mean on a desk — eigenvector, eigenvalue, first component?
  A: Eigenvector = a PORTFOLIO (weights); eigenvalue = that portfolio's
     variance; λ_i/Σλ = variance explained. First component of an equity book
     = "the market" (all weights same sign, similar size); of rates =
     "level", second = "slope".

- Q: "PCA vs regression?" — give the distinction.
  A: Regression is SUPERVISED: needs a labeled y, finds the combination of X
     that predicts it, minimizes residual in y (vertical distances). PCA is
     UNSUPERVISED: no y, finds directions of maximal VARIANCE in X itself,
     treats all coordinates alike (perpendicular distances, like total least
     squares).
