"""
Exercise -- Phase 13: Stat-Arb & Time Series (Day 25)
=====================================================

Study content/day_25_time_series_garch.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_25.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual.

QUIZ (5 MCQs)
--------------
Q1: A series shows ACF decaying geometrically and PACF cutting off after
    lag 1. The model is:
    a) MA(1)   b) AR(1)   c) white noise   d) random walk

Q2: An MA(1) with theta=0.6 has ACF at lag 1 equal to:
    a) 0.6   b) 0.36   c) theta/(1+theta^2) ~ 0.441   d) 0

Q3: An AR(1) is covariance-stationary iff:
    a) phi > 0   b) |phi| < 1   c) phi = 1   d) sigma < 1

Q4: In GARCH(1,1), sigma_t^2 = omega + alpha eps_{t-1}^2 + beta sigma_{t-1}^2,
    the unconditional variance is:
    a) omega                    b) omega/(1 - alpha - beta)
    c) omega/(alpha + beta)     d) alpha + beta

Q5: GARCH returns are:
    a) independent                     b) autocorrelated
    c) uncorrelated but NOT independent (squares correlate)
    d) Gaussian unconditionally

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=c


EXERCISES
---------
1. exercise_acf(xs, max_lag): sample autocorrelations [rho_1..rho_max_lag]
   using the biased estimator (divide every lag's covariance by n and c0).

2. exercise_fit_ar1(xs): OLS of x_t on x_{t-1}; return (c, phi, sigma2).

3. exercise_ar1_forecast(x_t, c, phi): one-step conditional mean c + phi x_t.

4. exercise_garch_variance_path(eps, omega, alpha, beta): filter sigma_t^2
   forward, seeded at the unconditional variance omega/(1-alpha-beta);
   sigma_t^2 = omega + alpha eps_{t-1}^2 + beta sigma_{t-1}^2 for t >= 1.

5. exercise_garch_uncond_var(omega, alpha, beta): omega/(1-alpha-beta).
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 40 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_acf(xs, max_lag):
    """TODO: c_k = (1/n) sum (x_t - m)(x_{t-k} - m); return [c_k/c_0]."""
    pass


def exercise_fit_ar1(xs):
    """TODO: OLS x_t on x_{t-1}; residual variance with n-2 dof."""
    pass


def exercise_ar1_forecast(x_t, c, phi):
    """TODO: c + phi * x_t."""
    pass


def exercise_garch_variance_path(eps, omega, alpha, beta):
    """TODO: forward filter; path[0] = omega/(1-alpha-beta)."""
    pass


def exercise_garch_uncond_var(omega, alpha, beta):
    """TODO: omega / (1 - alpha - beta)."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_25.py (python3 that file runs its tests).")
