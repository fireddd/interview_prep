# Pop Quiz — Auth, Phase 4: Service & Machine Auth

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech api keys & request signing`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## API Keys & Request Signing — `day_12_api_keys_and_request_signing.py`
1. An API key does TWO jobs at once — name them, and which half of the key does each.
2. How should an API key be stored server-side, and what is the exact lesson it borrows from password storage?
3. What does a human see in the dashboard instead of the full key, and when is the full secret ever shown?
4. Why prefix keys with `sk_live_` / `sk_test_`, and is the prefix secret?
5. In HMAC request signing, what actually travels on the wire instead of the secret, and what is the signature bound to?
6. Walk the canonical request: what goes into the string that gets signed, and why include `sha256(body)`?
7. A timestamp window and a nonce cache both fight replay — what does each one actually stop, and why do you need both?
8. Why does signing beat a bare bearer API key — name the two things it fixes that a bearer key cannot?
9. Why HMAC-SHA256 rather than `sha256(secret || message)`, and why `compare_digest` on verify?

## Service Accounts, mTLS & Workload Identity — `day_13_service_accounts_mtls_workload_identity.py`
1. What is a service account, and how does it differ from a human account?
2. State the three-step progression from static secret to "store nothing," and the secret problem each step fixes.
3. What is the specific danger of a downloaded service-account JSON key file?
4. In mTLS, what is different from normal TLS, and where does the caller's identity come from?
5. What attack does mTLS prevent that a stolen bearer token does not, and why is "mutual" the point?
6. What does SPIFFE give a workload, and what is an SVID?
7. In cloud workload identity, what does the platform do, and why is a leaked token nearly worthless?
8. Interview closer: "How do two microservices authenticate to each other?" — what's the answer, and what do you avoid?

## MFA, TOTP & WebAuthn — `day_14_mfa_totp_webauthn.py`
1. Name the three factor categories, and give the rule for what counts as real MFA.
2. What does MFA actually stop, and what does it NOT stop?
3. How is a TOTP code produced — the RFC 6238 relationship to HOTP and the counter?
4. Why is there a time-step WINDOW, and what is the security cost of widening it?
5. Two TOTP secure defaults beyond `compare_digest` — what are they, and which attack does each stop?
6. Why is TOTP phishable but WebAuthn is not — name the two mechanisms that make passkeys phishing-resistant.
7. How should backup / recovery codes be handled, and why?
8. What is MFA fatigue (push bombing), and one defense?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## API Keys & Request Signing
1. IDENTIFY — which customer/app is this? (the key's PREFIX / id half) — and
   AUTHENTICATE — prove they own it (the SECRET half). A key both names the
   caller and is the proof, which is exactly why it's a bearer secret: whoever
   holds it is treated as that caller.
2. Store ONLY the HASH of the secret (sha256), never plaintext — the same lesson
   as password storage applied to a machine credential. A leaked HASH table
   can't be replayed as keys; a leaked PLAINTEXT key table is instant compromise
   of every customer.
3. The dashboard shows a masked form — PREFIX + LAST4 ("sk_live_ab12…WXYZ") — so
   a human can recognize which key without the server ever holding the plaintext.
   The full secret is displayed EXACTLY ONCE, at creation; after that, only the
   masked form.
4. The prefix makes keys self-describing and scannable: `sk_live_` / `sk_test_`
   lets secret-scanners (GitHub, Stripe) detect a leaked key by its SHAPE and
   auto-revoke it, and tells live from test at a glance. The prefix is NOT the
   secret — only the random tail is.
5. Only a SIGNATURE derived from the secret travels — the secret itself never
   goes on the wire. The signature is HMAC-SHA256 over a CANONICAL request
   (method, path, sorted query, sorted signed headers, `sha256(body)`) plus a
   TIMESTAMP, so it's bound to THIS exact request at THIS time.
6. The canonical string is method \n path \n sorted-query \n sorted-signed-headers
   \n `sha256(body)`. Both sides must serialize it IDENTICALLY. Including
   `sha256(body)` binds the payload: flip one byte and the hash changes, so the
   signature no longer matches — this defeats request TAMPERING / a MITM body
   swap. (A canonicalization mismatch is the classic SigV4 "signature does not
   match" bug.)
7. The TIMESTAMP + small window makes an old captured request EXPIRE — it narrows
   the replay window to a few minutes, but WITHIN that window the same signed
   request can still be replayed verbatim. The NONCE cache remembers request ids
   already seen and rejects duplicates, killing replay inside the window. You
   need both: the window bounds how long you must remember nonces; the nonce
   cache stops replay the window still allows.
8. A bearer API key can be replayed by anyone who sees it (proxy logs, a mirrored
   TLS session, a shoulder-surfed curl). Signing fixes two things a bearer key
   cannot: (1) the secret NEVER travels on the wire (only a derived signature),
   and (2) the request is bound to method/path/headers/body and a timestamp, so
   it can't be TAMPERED with or REPLAYED.
9. HMAC is a KEYED hash immune to length-extension attacks that `sha256(secret ||
   msg)` is vulnerable to. On verify, use `hmac.compare_digest` (constant time)
   so comparing the signature doesn't leak, byte-by-byte via timing, how many
   bytes matched — no TIMING oracle. Never `==` on a MAC.

## Service Accounts, mTLS & Workload Identity
1. A service account is an identity for CODE, not a person. It has no password,
   no MFA, no interactive login — it authenticates with a key or cert. It's
   SCOPED to least privilege (this job may read bucket X, nothing else) and
   OWNED/auditable, so every action is attributable to the account.
2. STATIC SECRET / API key (you store a secret — it can leak and is long-lived) →
   mTLS CLIENT CERT (you hold a signed cert + private key; identity is proven
   cryptographically, no shared secret on the wire, but you still hold a key to
   rotate) → WORKLOAD IDENTITY (the platform mints a SHORT-LIVED token on demand
   and you store NOTHING). Each step shrinks what can leak: from a durable secret,
   to a rotatable cert, to nothing at rest.
3. It's a long-lived BEARER secret (a private key in a JSON file) that often NEVER
   EXPIRES and gets copied into env vars, CI, laptops, and — infamously —
   committed to git. One leak = durable, silent access. The fix is workload
   identity (no stored key); if you must use a key, scope it, rotate it, and
   never let it be long-lived.
4. Normal TLS: only the SERVER proves who it is (its cert). mTLS: the CLIENT ALSO
   presents a cert, so BOTH sides authenticate. Identity comes FROM THE CERT — the
   SUBJECT (e.g. CN "svc://payments") that only the trusted CA could have signed.
   No password or token is transmitted.
5. mTLS prevents impersonation and unauthenticated clients: you cannot even talk
   to the service without a cert the CA signed, so a stolen BEARER token alone is
   useless. "Mutual" matters because the client verifies the server too, which
   also blocks a ROGUE SERVER — both ends are authenticated.
6. SPIFFE gives every workload a URI identity like
   `spiffe://trust-domain/ns/payments`. An SVID is the short-lived credential
   (cert or JWT) that CARRIES that ID, auto-rotated by the platform (SPIRE / a
   service mesh), so the workload never handles a long-lived key.
7. The platform ATTESTS the workload (it knows this pod runs as service account S,
   or this EC2 has role R) and hands it a SHORT-LIVED token on demand. There is no
   secret at rest, and the token lives for minutes — a leaked token expires almost
   immediately and can't be exfiltrated to a laptop for later use, so the blast
   radius of any leak is bounded to the token's TTL.
8. Use mTLS — each side presents a cert, so identity comes from the client cert,
   usually issued and rotated by a service mesh — or short-lived signed tokens.
   AVOID shared static secrets between services: they're long-lived, they leak,
   and a leak compromises both ends durably.

## MFA, TOTP & WebAuthn
1. KNOW (password, PIN), HAVE (phone/TOTP app, a WebAuthn security key), ARE
   (fingerprint, face). Real MFA requires >= 2 of these THREE DIFFERENT
   categories — two things in the same category (password + security question,
   both "know") is still one factor, not MFA.
2. MFA stops a leaked or guessed PASSWORD alone from granting access — it blunts
   credential stuffing and password-phishing, because the attacker also needs the
   second factor. It does NOT stop real-time phishing proxies (which relay a TOTP
   code), MFA fatigue, or SIM-swap/theft of the second factor itself — the
   FACTOR's phishing-resistance still matters.
3. TOTP = HOTP (RFC 4226, counter-based) where the counter is
   floor(unix_time / 30). Dynamic truncation (RFC 4226 §5.3): mac =
   HMAC-SHA1(secret, counter_as_8_bytes); offset = mac[19] & 0x0F; take 31 bits
   starting at mac[offset] (mask the sign bit); code = bin % 10^digits. Both app
   and server derive the SAME 6 digits from (secret, time) with no network hop.
4. The phone clock and server clock DRIFT, so the server accepts the previous and
   next 30s steps (t-1, t, t+1), tolerating ~30s skew. The cost: a WIDER window
   means MORE codes are valid at once, which weakens security — it's a real
   tradeoff, not a free knob.
5. SINGLE-USE per step (cache used codes) stops the same code being REPLAYED
   within its 30s window; RATE-LIMIT attempts, because a 6-digit code is only a
   ~1e6 space and without a limit it's BRUTE-FORCEABLE. (`compare_digest` on top
   removes the timing oracle.)
6. TOTP is a shared CODE the user reads and types, so a real-time phishing proxy
   can simply RELAY it. WebAuthn is phishing-resistant because (1) ORIGIN
   BINDING: the authenticator signs over the real origin (rpId), so a signature
   made for evil.com won't verify at the bank; and (2) CHALLENGE-RESPONSE with a
   fresh random challenge and a PRIVATE KEY that never leaves the device — nothing
   reusable is ever sent to relay, which also defeats replay.
7. Treat them like passwords: HIGH-ENTROPY (from `secrets`), STORED HASHED, and
   SINGLE-USE (consumed on use). Hashing means a DB leak of recovery codes can't
   be replayed; single-use means a used code can't be reused.
8. MFA fatigue / push bombing: the attacker, already holding the password, spams
   "Approve this login?" prompts until a tired user taps Approve. Defense: NUMBER
   MATCHING (the user must type a number shown on the login screen), plus rate-
   limiting prompts and showing context (location/app) on the prompt.
