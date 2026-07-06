"""
Exercise -- Phase 11: Stochastic Calculus (Day 20)
==================================================

Study content/day_20_ito_calculus.py first, then implement the stubs.
Reference implementations live in solutions/solution_day_20.py — the shared
test harness imports the solution_* names there, so their signatures are
contractual. Derive Q1-Q3 on paper; that's the interview skill.

QUIZ (5 MCQs)
--------------
Q1: Ito's lemma applied to f(W) = W^2 gives d(W^2) =
    a) 2W dW              b) 2W dW + dt
    c) 2W dW + dW         d) W^2 dt
    (f'' = 2, and (1/2) f'' dW^2 = dt.)

Q2: For GBM dS = mu S dt + sigma S dW, the process ln S has drift:
    a) mu   b) mu + sigma^2/2   c) mu - sigma^2/2   d) 0
    (the Ito correction from f'' = -1/S^2.)

Q3: E[S_t] for GBM with S_0=100, mu=0.1, t=1 is:
    a) 100 e^{0.1 - sigma^2/2}   b) 100 e^{0.1}
    c) 100                        d) depends on sigma
    (the lognormal mean restores the sigma^2/2.)

Q4: Euler-Maruyama's strong (pathwise) error order for GBM is:
    a) dt   b) sqrt(dt)   c) dt^2   d) exact
    (multiplicative noise: order 1/2; Milstein gets order 1.)

Q5: The OU process dX = kappa(mu - X)dt + sigma dW has stationary variance:
    a) sigma^2           b) sigma^2 / kappa
    c) sigma^2 / (2 kappa)   d) sigma^2 * kappa
    (noise in vs pull out balance.)

ANSWERS: Q1=b, Q2=c, Q3=b, Q4=b, Q5=c


EXERCISES
---------
1. exercise_ito_log_drift(mu, sigma): the drift of ln S under GBM,
   mu - sigma^2/2.

2. exercise_gbm_exact_terminal(s0, mu, sigma, t, w_t): the exact GBM
   solution S_t given the terminal Brownian value w_t.

3. exercise_euler_maruyama_gbm(s0, mu, sigma, t, n, seed): Euler-Maruyama
   terminal value with n steps, driving noise from random.Random(seed).gauss:
   S += mu*S*dt + sigma*S*sqrt(dt)*z each step.

4. exercise_ou_exact_step(x, kappa, mu, sigma, dt, z): one exact OU
   transition: mu + (x-mu)e^{-kappa dt} + sigma*sqrt((1-e^{-2 kappa dt})
   /(2 kappa)) * z.

5. exercise_ou_stationary_var(sigma, kappa): sigma^2 / (2 kappa).
"""


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium-Hard    Time limit: 30 minutes
# ─────────────────────────────────────────────────────────────────────


def exercise_ito_log_drift(mu, sigma):
    """TODO: mu - 0.5 * sigma**2."""
    pass


def exercise_gbm_exact_terminal(s0, mu, sigma, t, w_t):
    """TODO: s0 * exp((mu - sigma^2/2) t + sigma w_t)."""
    pass


def exercise_euler_maruyama_gbm(s0, mu, sigma, t, n, seed):
    """TODO: n Euler steps with dt=t/n and z=rng.gauss(0,1) per step."""
    pass


def exercise_ou_exact_step(x, kappa, mu, sigma, dt, z):
    """TODO: exact OU transition (see docstring above)."""
    pass


def exercise_ou_stationary_var(sigma, kappa):
    """TODO: sigma^2 / (2*kappa)."""
    pass


if __name__ == "__main__":
    print("Implement the exercise_* stubs, then check against")
    print("solutions/solution_day_20.py (python3 that file runs its tests).")
