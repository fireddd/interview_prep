# Interview Questions — phase4_service_machine_auth

_Auth curriculum, Phase 4 (Service & Machine Auth + MFA). Firm-attributed
questions are representative of the firm's STYLE, not verbatim; day numbers point
to the prep file that gets you ready for each._

## Day 12 — API keys & HMAC request signing

- "How do you store API keys at rest, and why is that different from how you store user passwords?" — Stripe (Day 12)
- "Walk me through AWS SigV4-style request signing. What goes into the canonical request and why?" — Amazon/AWS (Day 12)
- "A raw API key is captured from a proxy log. How does HMAC request signing make that capture far less dangerous?" — Cloudflare (Day 12)
- "How does request signing stop a replayed request, and how would you get exactly-once instead of just a time window?" — Amazon/AWS (Day 12)
- "Why HMAC(secret, message) instead of sha256(secret + message)? What attack does the naive version enable?" — Okta/Auth0-style (Day 12)
- "Design API key rotation with zero downtime for thousands of customers. What does the overlap window look like?" — Stripe (Day 12)
- "Why compare signatures with a constant-time function? What leaks if you use `==`?" — DE Shaw (Day 12)
- "You issue keys shaped `sk_live_...`. What does the prefix buy you operationally and for incident response?" — Stripe (Day 12)
- "Client and server disagree on the signature ('SignatureDoesNotMatch') even though the secret is right. What's the usual cause?" — Amazon/AWS (Day 12)

## Day 13 — Service accounts, mTLS & workload identity

- "How do two microservices authenticate to each other in a zero-trust network?" — Uber (Day 13)
- "What's wrong with a downloaded, long-lived service-account JSON key, and what would you use instead?" — Google (Day 13)
- "Explain mutual TLS. Where does the server get the client's identity, and what does 'mutual' add over ordinary TLS?" — Cloudflare (Day 13)
- "What is SPIFFE/SVID and how does a service mesh give every workload an identity without static secrets?" — HashiCorp-style (Day 13)
- "Explain cloud workload identity (GCP Workload Identity / IAM roles for pods). Why are short-lived tokens safer than a stored key?" — Google (Day 13)
- "A short-lived workload token leaks to an attacker's laptop. Why is the blast radius smaller than leaking a service-account key?" — Amazon/AWS (Day 13)
- "Design service-to-service auth for a 200-service platform. mTLS everywhere, signed tokens, or both — and who issues/rotates the credentials?" — Uber (Day 13)
- "How do you scope and audit a non-human identity so a compromise is bounded?" — HashiCorp-style (Day 13)

## Day 14 — MFA, TOTP & WebAuthn

- "Explain how TOTP works. How do the phone and server agree on the same 6-digit code with no network call?" — Okta/Auth0-style (Day 14)
- "Why does a TOTP verifier accept a +/-1 step window, and what's the security cost of widening it?" — Amazon (Day 14)
- "TOTP is 'phishable' but WebAuthn is 'phishing-resistant'. Explain the difference." — Google (Day 14)
- "How would you stop brute force and replay against a 6-digit OTP?" — Stripe (Day 14)
- "Design MFA enrollment and recovery. How do you store backup codes, and what happens when a user loses their phone?" — Okta/Auth0-style (Day 14)
- "What is MFA fatigue / push bombing, and how does number matching defend against it?" — Uber (Day 14)
- "Walk through a WebAuthn/passkey login. What does the server store, and what makes it origin-bound?" — Cloudflare (Day 14)
- "You're rolling out MFA to millions of users. How do you sequence factors (SMS vs TOTP vs passkey) given phishing risk and support cost?" — Amazon (Day 14)
