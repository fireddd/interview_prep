# Authentication & Authorization — Study Schedule

**Target loops**: senior SWE system-design & security rounds (Uber, DE Shaw,
Amazon, Google, Stripe, Okta/Auth0-style, and any backend loop).

**Format**: 17 content days across 5 phases. Most run **real crypto** on the
Python stdlib; cross-machine flows (OAuth, mTLS, SSO) are labeled simulations of
the protocol steps.

**Language**: Python 3 standard library only — `hashlib`, `hmac`, `secrets`,
`base64`, `time`. No external crypto libraries.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read content/day_NN_*.py, RUN it, watch the real hash/sign/verify.
  Session 2 → do the exercise; implement the secure version, then break the
              insecure one to see the attack.
  Phase end → answer interview_questions.md from cold memory.
```

Each content file teaches the **secure default** and names the **attack it
prevents**, then ends with KEY TAKEAWAYS.

---

## Fast-Track Order (highest interview-yield first)

1. **Day 6 JWT** and **Day 4 cookies/sessions** — the session-vs-token decision
   is the most common auth question.
2. **Days 8–10 OAuth 2.0 / OIDC** — "log in with Google", delegation, PKCE.
3. **Day 2 password hashing** — the classic "how do you store passwords" round.
4. **Days 12–13 service/machine auth** — service-to-service, the microservice ask.
5. **Day 15 authorization models** — RBAC vs ABAC vs ReBAC.

---

## Phase 1 — Foundations & Passwords (Days 1–3)

| Day | Topic | What it covers |
|----|-------|----------------|
| 1 | AuthN vs AuthZ & the threat model | Identity, credentials, authentication vs authorization, the actors & attacks; where auth lives in a request |
| 2 | Password storage ⭐ | Hashing vs encryption, **salt & pepper**, PBKDF2/bcrypt/scrypt/**Argon2**, work factors, `hmac.compare_digest` & timing attacks — real |
| 3 | Password reset & credential attacks | Reset tokens (single-use, expiring), credential stuffing, rate limiting/lockout, breach checks (k-anonymity), enumeration |

## Phase 2 — Sessions, Cookies & JWT (Days 4–7)

| Day | Topic | What it covers |
|----|-------|----------------|
| 4 | Cookies & sessions | Server-side sessions, session IDs, cookie attributes (**HttpOnly/Secure/SameSite**), session fixation & rotation |
| 5 | Signed cookies & CSRF | HMAC-signed/stateless cookies, **CSRF** and the synchronizer-token & double-submit defenses, SameSite's role |
| 6 | JWT ⭐ | `header.payload.signature`, **HS256 (real)** vs RS256, claims/exp, validation pitfalls (**`alg=none`, key confusion**, missing exp) |
| 6b | Asymmetric JWT: RS256 & JWKS ⭐ | **Textbook RSA (real)** — RSASSA-PKCS1-v1_5/SHA-256, **JWKS** + `kid` rotation, public-key verify (no shared secret), the **RS256→HS256 key-confusion forgery** demonstrated & fixed |
| 7 | Token lifecycle | **Access vs refresh** tokens, rotation, revocation/denylist, where to store tokens on the client, stateless vs stateful tradeoff |

## Phase 3 — OAuth 2.0 & OIDC (Days 8–11)

| Day | Topic | What it covers |
|----|-------|----------------|
| 8 | OAuth 2.0 fundamentals | The four roles, why delegation (don't share passwords), scopes, tokens vs the redirect |
| 9 | Grant types & PKCE ⭐ | **Authorization Code + PKCE**, client credentials, device code; why implicit & password grants are deprecated — simulated flow |
| 10 | OpenID Connect (OIDC) | **AuthN on top of OAuth**, `id_token` vs `access_token`, userinfo, discovery/JWKS; "log in with Google" |
| 11 | SSO & SAML | Enterprise SSO, SAML assertions vs OIDC, the IdP session, SP-initiated vs IdP-initiated |

## Phase 4 — Service & Machine Auth + MFA (Days 12–14)

| Day | Topic | What it covers |
|----|-------|----------------|
| 12 | API keys & request signing | API keys, **HMAC request signing (AWS SigV4-style)** with a canonical request + timestamp to stop replay — real |
| 13 | Service accounts, mTLS & workload identity | **Service accounts**, mutual TLS, SPIFFE/SVID, cloud workload identity (no long-lived secrets) |
| 14 | MFA & TOTP | Factors, **TOTP (RFC 6238, real)**, WebAuthn/passkeys, push, recovery codes, MFA fatigue |

## Phase 5 — Authorization & Security (Days 15–17)

| Day | Topic | What it covers |
|----|-------|----------------|
| 15 | Authorization models ⭐ | **RBAC vs ABAC vs ReBAC** (Google Zanzibar), ACLs, scopes vs permissions — real policy evaluators |
| 16 | Microservice authz & zero-trust | Gateway auth, token introspection vs local JWT validation, propagating identity, service mesh & mTLS, zero-trust |
| 17 | Auth vulnerabilities & monitoring | OWASP auth failures, **IDOR/BOLA**, JWT & session attacks, and what to log/alert on (failed logins, token anomalies) |

---

## What this track leaves external

- **A specific IdP's console** (Okta/Auth0/Cognito/Keycloak config) — the
  protocols transfer; learn the vendor your firm uses.
- **Cryptographic primitive implementation** — we use stdlib PBKDF2/HMAC; never
  roll your own crypto in production.
