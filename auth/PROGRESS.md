# Progress Tracker — Authentication & Authorization

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase (or week for weekly-structured tracks), Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.
>
> **Drill decks:** every phase now ships `pop_quiz.md` (open questions, answers under `# ANSWERS`) and `recall.md` (spaced-repetition cards). Drive them with `cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --track auth/phase1_foundations_passwords` and `recall_runner.py --track auth/phase1_foundations_passwords`.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Not started |
| 🟡 | In progress |
| ✅ | Completed |
| 🔁 | Needs review |

---

## Phase 1: Foundations & Passwords

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 1 | AuthN vs AuthZ & threat model | ⬜ | ⬜ | |
| 2 | Password storage ⭐ | ⬜ | ⬜ | |
| 3 | Password reset & credential attacks | ⬜ | ⬜ | |
| — | **Capstone: secure login service** | ⬜ | — | |

## Phase 2: Sessions, Cookies & JWT

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 4 | Cookies & sessions | ⬜ | ⬜ | |
| 5 | Signed cookies & CSRF | ⬜ | ⬜ | |
| 6 | JWT ⭐ | ⬜ | ⬜ | |
| 6b | Asymmetric JWT: RS256 & JWKS ⭐ | ⬜ | ⬜ | |
| 7 | Token lifecycle | ⬜ | ⬜ | |
| — | **Capstone: session & token service** | ⬜ | — | |

## Phase 3: OAuth 2.0 & OIDC

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 8 | OAuth 2.0 fundamentals | ⬜ | ⬜ | |
| 9 | Grant types & PKCE ⭐ | ⬜ | ⬜ | |
| 10 | OpenID Connect (OIDC) | ⬜ | ⬜ | |
| 11 | SSO & SAML | ⬜ | ⬜ | |
| — | **Capstone: OAuth/OIDC login flow** | ⬜ | — | |

## Phase 4: Service & Machine Auth + MFA

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 12 | API keys & request signing | ⬜ | ⬜ | |
| 13 | Service accounts, mTLS & workload identity | ⬜ | ⬜ | |
| 14 | MFA & TOTP | ⬜ | ⬜ | |
| — | **Capstone: service-to-service auth** | ⬜ | — | |

## Phase 5: Authorization & Security

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 15 | Authorization models ⭐ | ⬜ | ⬜ | |
| 16 | Microservice authz & zero-trust | ⬜ | ⬜ | |
| 17 | Auth vulnerabilities & monitoring | ⬜ | ⬜ | |
| — | **Capstone: authorization gateway** | ⬜ | — | |
