"""
Exercise -- Phase 13: Stat-Arb & Time Series (Day 24)
=====================================================

Study content/day_24_mean_reversion_pairs.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_24.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual.

QUIZ (5 MCQs)
--------------
Q1: A discrete OU series follows X_{t+1} = a + b X_t + eps with b = 0.9 and
    dt = 1. Its mean-reversion speed kappa is:
    a) 0.9   b) 0.1   c) -ln(0.9) ~ 0.105   d) ln(0.9)

Q2: The half-life of an OU deviation is:
    a) 1/kappa   b) ln(2)/kappa   c) kappa/2   d) 2/kappa

Q3: Two random walks whose INCREMENTS are 95% correlated:
    a) must be cointegrated            b) have a stationary difference
    c) can drift arbitrarily far apart d) cannot be traded at all
    (correlation constrains steps, not levels.)

Q4: The Engle-Granger step-2 test statistic is compared against:
    a) +-1.96 (normal)              b) Student-t critical values
    c) Dickey-Fuller critical values (more negative, ~-3.34 at 5%)
    d) chi-squared values
    (and it's stricter because step 1 estimated the hedge ratio.)

Q5: A pairs trade on a merely-correlated (non-cointegrated) pair has:
    a) positive expectancy from the correlation
    b) ~zero expectancy — the spread has no anchor to revert to
    c) guaranteed losses
    d) lower variance than a cointegrated pair

ANSWERS: Q1=c, Q2=b, Q3=c, Q4=c, Q5=b


EXERCISES
---------
1. exercise_estimate_ou(path, dt): regress X_{t+1} on X_t (OLS with
   intercept); return (kappa, mu, sigma) via kappa=-ln(b)/dt, mu=a/(1-b),
   sigma^2 = Var(resid) * 2 kappa / (1 - b^2).

2. exercise_half_life(kappa): ln(2)/kappa.

3. exercise_hedge_ratio(path_a, path_b): OLS slope of B on A (step 1 of
   Engle-Granger). Return just the slope.

4. exercise_adf_tstat(series): regress dz_t on z_{t-1} (with intercept);
   return the t-statistic of the z_{t-1} coefficient.

5. exercise_zscore(x, mean, sd): (x - mean) / sd.
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 40 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_estimate_ou(path, dt):
    """TODO: OLS X_{t+1} on X_t, then invert the AR(1)<->OU map."""
    pass


def exercise_half_life(kappa):
    """TODO: math.log(2)/kappa."""
    pass


def exercise_hedge_ratio(path_a, path_b):
    """TODO: OLS slope of path_b on path_a."""
    pass


def exercise_adf_tstat(series):
    """TODO: t-stat of rho in dz = alpha + rho*z_{t-1} + err."""
    pass


def exercise_zscore(x, mean, sd):
    """TODO: (x - mean) / sd."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_24.py (python3 that file runs its tests).")
