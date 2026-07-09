# Authentication & Authorization

A hands-on tour of how **auth actually works** — the material that shows up in
system-design rounds ("design login / SSO for this"), security rounds ("what's
wrong with this JWT usage"), and day-to-day senior engineering. It covers the
full landscape the question "how does auth work?" really spans: passwords &
hashing, cookies & sessions, **JWT**, **OAuth 2.0 / OIDC**, SSO/SAML, API keys &
request signing, **service accounts / mTLS / workload identity**, MFA/TOTP, and
the authorization models (RBAC/ABAC/ReBAC) on top.

## Mostly real, not simulated

Unlike the systems tracks where Python only models the mechanism, **most of auth
runs for real on the stdlib**: PBKDF2 password hashing (`hashlib.pbkdf2_hmac`),
constant-time comparison (`hmac.compare_digest`), CSPRNG tokens (`secrets`),
HMAC-signed cookies, **real HS256 JWTs** (`hmac` + `base64url`), **textbook RSA
for RS256/JWKS** (RSASSA-PKCS1-v1_5 over SHA-256, from scratch), and **TOTP** per
RFC 6238. Where a flow inherently spans machines (the OAuth redirect dance,
mTLS handshakes, an IdP), it's a clearly-labeled in-process simulation of the
protocol steps.

Every file teaches the **secure default** and names the specific attack it
defends against (timing attacks, session fixation, CSRF, `alg=none`, key
confusion, IDOR). This is defensive material: how to do auth correctly and what
breaks when you don't.

## Layout

Each phase folder has `content/`, `exercises/`, `capstone/`,
`interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
auth/
  phase1_foundations_passwords/   # Days 1-3   — authn vs authz & threat model, password hashing, reset & attacks
  phase2_sessions_cookies_jwt/    # Days 4-7   — cookies & sessions, signed cookies & CSRF, JWT (HS256), asymmetric JWT (RS256/JWKS), token lifecycle
  phase3_oauth_oidc/              # Days 8-11  — OAuth 2.0 fundamentals, grant types & PKCE, OIDC, SSO/SAML
  phase4_service_machine_auth/    # Days 12-14 — API keys & request signing, service accounts/mTLS/workload identity, MFA/TOTP
  phase5_authorization_security/  # Days 15-17 — RBAC/ABAC/ReBAC, microservice authz & zero-trust, vulns & monitoring
  tests/                          # pytest harness (real-crypto unit tests + "every file runs" smoke test)
  SCHEDULE.md  PROGRESS.md
```

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py, then RUN it and watch the real crypto / flow.
  2. Do exercises/exercise_day_NN.py — implement the verify/sign/validate step
     before revealing the reference; break the insecure version, then fix it.
  3. At the end of a phase, answer interview_questions.md from cold memory.
  4. Run capstone/capstone_*.py — the phase's ideas working together, end to end.
  5. Drill pop_quiz.md and recall.md out loud (see cross_curriculum/verbal_rehearsal/).
```

## Why auth for the loop

"Design authentication for this system" is a top-5 system-design prompt, and the
follow-ups are exactly the distinctions here: **session vs JWT** (and where you
store each), **OAuth vs OIDC** (authorization vs authentication), **access vs
refresh tokens**, **how service-to-service auth works** (mTLS, service accounts,
signed requests), and **RBAC vs ABAC vs ReBAC**. Being able to say "here's the
flow, here's the secure default, here's the attack it prevents, here's what I'd
monitor" is a strong senior signal.

See [`SCHEDULE.md`](SCHEDULE.md) and [`PROGRESS.md`](PROGRESS.md).
