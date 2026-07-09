# Recall — Phase 4: Service & Machine Auth

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track auth/phase4_service_machine_auth`.

## Day 12 — API Keys & Request Signing
- Q: What two jobs does an API key do, and why is it a bearer secret?
  A: IDENTIFY (which caller — the prefix/id half) and AUTHENTICATE (proof of
     ownership — the secret half). Because the key both names the caller and IS
     the proof, whoever holds it is treated as that caller — a bearer secret.
- Q: How do you store an API key, and what's the display rule?
  A: Store ONLY the sha256 HASH, never plaintext (the password-storage lesson for
     machine creds) — a leaked hash table can't be replayed. Show the full secret
     EXACTLY ONCE at creation; after that only prefix + last4 ("sk_live_ab12…WXYZ").
- Q: In HMAC request signing, what's on the wire, and what is signed?
  A: Only a SIGNATURE, never the secret. Sign a CANONICAL request (method, path,
     sorted query, sorted signed headers, sha256(body)) + a timestamp with
     HMAC-SHA256. Binds the signature to THIS exact request at THIS time.
- Q: Timestamp window vs nonce cache — what does each stop?
  A: The timestamp window makes an old request EXPIRE — it narrows replay to a few
     minutes but doesn't stop replay WITHIN the window. The nonce cache rejects
     already-seen request ids, killing replay inside the window. You need both.
- Q: Why signing beats a bare bearer key, and why HMAC not sha256(secret||msg)?
  A: A bearer key is replayable by anyone who sees it; signing keeps the secret
     off the wire AND binds method/path/body/timestamp (no tamper, no replay).
     HMAC is a keyed hash immune to length-extension; verify with compare_digest.

## Day 13 — Service Accounts, mTLS & Workload Identity
- Q: What is a service account and how does it differ from a human one?
  A: An identity for CODE, not a person: no password, no MFA, no interactive
     login — it authenticates with a key or cert. Scoped to least privilege and
     owned/auditable so every action is attributable.
- Q: The progression from static secret to "store nothing"?
  A: Static secret / API key (you store a leakable, long-lived secret) → mTLS
     client cert (hold a signed cert + private key; identity proven crypto, no
     secret on the wire) → workload identity (platform mints short-lived tokens,
     you store NOTHING). Each step shrinks what can leak.
- Q: What's dangerous about a downloaded service-account JSON key?
  A: It's a long-lived bearer private key that often never expires and leaks into
     env vars, CI, laptops, and git — one leak = durable silent access. Prefer
     workload identity; if unavoidable, scope, rotate, keep it short-lived.
- Q: mTLS vs normal TLS — and what attack does it stop?
  A: Normal TLS: only the server proves itself. mTLS: the CLIENT presents a cert
     too, so both authenticate; identity = the cert SUBJECT the CA signed. Stops
     impersonation/unauthenticated clients (a stolen bearer token is useless) and
     rogue servers (client verifies too).
- Q: Cloud workload identity — what does the platform do and why is a leak cheap?
  A: The platform ATTESTS the workload (this pod = SA S, this EC2 = role R) and
     mints a SHORT-LIVED token on demand. No secret at rest; the token lives
     minutes, so a leaked token expires almost immediately — blast radius bounded
     to its TTL.

## Day 14 — MFA, TOTP & WebAuthn
- Q: The three factors and the rule for real MFA?
  A: KNOW (password/PIN), HAVE (phone/TOTP, security key), ARE (fingerprint/face).
     MFA needs >= 2 DIFFERENT categories. Password + security question are both
     "know" — one factor, not MFA. MFA stops a leaked password ALONE; not real-time
     phishing or fatigue.
- Q: How is a TOTP code produced?
  A: TOTP = HOTP (RFC 4226) with counter = floor(unix_time/30). Dynamic
     truncation: HMAC-SHA1(secret, counter) → offset = mac[19] & 0x0F → 31 bits at
     mac[offset] → % 10^6. App and server derive the same 6 digits with no network
     hop.
- Q: Why a time-step window, and its cost?
  A: Clocks drift, so accept t-1, t, t+1 (~30s skew). Cost: a wider window means
     MORE valid codes at once — weaker security. A real tradeoff.
- Q: Why is TOTP phishable but WebAuthn is not?
  A: TOTP is a shared code the user types, so a real-time proxy can relay it.
     WebAuthn signs over the real ORIGIN (rpId) with a private key that never
     leaves the device, via fresh-challenge challenge-response — a signature for
     evil.com won't verify at the bank, and nothing reusable is sent.
- Q: How do you handle backup codes, and what is MFA fatigue?
  A: Backup codes = treat like passwords: high-entropy, stored HASHED, single-use.
     MFA fatigue / push bombing: attacker with the password spams "Approve?"
     prompts until a tired user taps yes. Defense: number matching + rate-limit +
     context on the prompt.
