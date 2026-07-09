# Pop Quiz — Authentication & Identity, Phase 1: Foundations & Passwords

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech password_storage_hashing`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## AuthN vs AuthZ & Threat Model — `day_01_authn_vs_authz_and_threat_model.py`
1. Define authentication and authorization, and state the ordering rule between them.
2. What is a "factor," what are the three categories, and why aren't a password plus a security question two factors?
3. Where do authN and authZ sit in the request pipeline, and what does each produce?
4. What is the difference between 401 and 403, and what is the classic gotcha?
5. What is the "deny by default" secure default, and which attack does it prevent?
6. Name the actors in the threat model and three threats this track defends against.
7. A system gets authN perfect but ships no authZ — what OWASP category is that, and why is it wide open?

## Password Storage & Hashing — `day_02_password_storage_hashing.py`
1. What is the difference between hashing and encryption, and why is encryption wrong for passwords?
2. Why is a fast hash (md5/sha256-plain) the wrong tool for passwords, and what two attacks does that speed enable?
3. What is a salt, what two things does it defeat, and does it need to be secret?
4. What is a pepper and how does it differ from a salt?
5. What is a "work factor," how do you tune it, and why must you raise it over the years?
6. Name the password KDFs taught here and which one this file uses (and why).
7. What is a timing attack on hash comparison, and what is the defense?
8. What does the self-describing stored format encode, and why does that matter for the future?

## Password Reset & Credential Attacks — `day_03_password_reset_and_credential_attacks.py`
1. What four properties must a password-reset token have, and why store a HASH of the token?
2. What is the difference between credential stuffing and password spraying, and why does per-account lockout barely help one of them?
3. How does exponential-backoff lockout slow attackers, and why prefer a temporary timed lock over a permanent one?
4. Explain the k-anonymity breach check — what does the client send, what does the service return, and what does the service never learn?
5. What is user enumeration, and what are the two defenses (message and timing)?
6. Why do you verify against a DUMMY hash when the user doesn't exist?
7. What is a reset flow effectively, and why must it be as hard to abuse as the password itself?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## AuthN vs AuthZ & Threat Model
1. Authentication (authN) proves IDENTITY — "who are you?" — by presenting
   credentials; its output is an authenticated principal. Authorization (authZ)
   checks PERMISSIONS — "what may you do?" — of an already-identified principal
   against an action on a resource; its output is allow/deny. Ordering: authN
   FIRST and once (you can't check permissions of an unknown user); authZ SECOND,
   on EVERY request for EVERY resource.
2. A factor is a category of evidence. The three: SOMETHING YOU KNOW (password,
   PIN), SOMETHING YOU HAVE (phone/TOTP, hardware key, client cert), SOMETHING
   YOU ARE (fingerprint, face). MFA requires >= 2 DIFFERENT categories. A password
   plus a security question are BOTH "something you know" — one factor, not two.
3. In the pipeline: terminate TLS, then AUTHENTICATE (validate the token/cred ->
   principal {user_id, roles}), then AUTHORIZE (may this principal do action on
   resource?), then business logic, then audit-log the decision. authN produces
   an identity; authZ produces an allow/deny.
4. 401 Unauthorized actually means UNAUTHENTICATED ("re-present valid
   credentials"); 403 Forbidden means authenticated but NOT permitted. The gotcha:
   401 literally reads "Unauthorized" but is about authN, not authZ — and
   returning 401/403 can leak that a resource exists, so 404 is sometimes used to
   hide it.
5. DENY BY DEFAULT: authorize() returns False unless an explicit grant matches, so
   any new action/resource FAILS CLOSED (no permission => no access) rather than
   falling through to "allow." It prevents PRIVILEGE ESCALATION via a forgotten
   check.
6. Actors: the USER, the SERVER, and the ATTACKER (on the network, at the client,
   or holding a stolen credential). Threats include PHISHING (defense: MFA,
   FIDO2/WebAuthn), CREDENTIAL THEFT / DB BREACH (defense: slow salted hashing),
   REPLAY (nonces, short-lived/single-use tokens, TLS), PRIVILEGE ESCALATION
   (authZ on every request, deny by default), and USER ENUMERATION (uniform
   responses and timing).
7. It's "Broken Access Control" — OWASP #1. authZ runs on every request against
   every resource; if it's missing, an authenticated user can reach or act on
   anything, so perfect identity proof alone leaves the system wide open.

## Password Storage & Hashing
1. HASHING is ONE-WAY: given h = H(pw) you cannot recover pw — you store the hash
   and re-hash the login attempt to compare. ENCRYPTION is REVERSIBLE: with the
   key you get the plaintext back, so whoever steals the key gets every password.
   The goal on breach is that a stolen table still can't be used to log in or
   recover plaintexts, which only one-way hashing gives you.
2. md5/sha1/sha256 are built to be FAST — billions of guesses/sec on a GPU — and
   that speed is the ATTACKER's weapon. It enables OFFLINE BRUTE FORCE / DICTIONARY
   attacks (try every likely password at GPU speed) and RAINBOW TABLES
   (precomputed hash->password lookups that crack unsalted hashes instantly). You
   want a DELIBERATELY SLOW, per-user-unique hash instead.
3. A salt is a random, per-password value stored ALONGSIDE the hash. It makes two
   users with the same password get DIFFERENT hashes, so rainbow tables are
   useless (they'd need one table per salt) and each hash must be cracked
   INDIVIDUALLY. It is NOT secret — it only needs to be unique and random (from
   `secrets`).
4. A pepper is a SECRET value added to EVERY hash but kept OUTSIDE the database (in
   an HSM / app config / env). If only the DB leaks, the pepper is still missing,
   so the hashes can't be attacked. It's defense-in-depth, NOT a replacement for
   the per-password salt.
5. The work factor is the KDF's tunable cost (PBKDF2 iterations, bcrypt rounds,
   scrypt/Argon2 memory-time). Tune it so a legitimate login costs ~50-250ms on
   your hardware — negligible for one user but multiplying the attacker's
   per-guess cost by the same factor. RAISE it over the years because hardware
   keeps getting faster.
6. PBKDF2 (HMAC repeated N iterations, CPU-hard, FIPS-approved, stdlib-native),
   bcrypt (Blowfish-based, tune cost), scrypt (MEMORY-hard, in stdlib), and Argon2
   (modern PHC winner, memory- AND time-hard, preferred today but NOT in the
   stdlib). This file uses PBKDF2 (`hashlib.pbkdf2_hmac`) because it's stdlib-only.
7. Comparing hashes with `==` short-circuits on the first differing byte, so the
   time taken LEAKS how many leading bytes matched, letting an attacker recover a
   secret byte-by-byte. Defense: `hmac.compare_digest`, which compares in CONSTANT
   TIME. Rule: never use `==` on secrets/MACs/hashes.
8. It encodes `pbkdf2_sha256$<iters>$<b64 salt>$<b64 derived-key>` — the algorithm,
   iteration count, salt, and hash output (but NEVER the password). Encoding the
   algo and cost means you can bump the work factor or swap algorithms later and
   still verify old hashes, transparently re-hashing on the next login.

## Password Reset & Credential Attacks
1. HIGH ENTROPY (`secrets.token_urlsafe(32)` = 256 bits, never `random` or a
   sequential id), SHORT EXPIRY (15-60 min), SINGLE USE (consumed so a leaked link
   can't be replayed), and CONSTANT-TIME lookup/compare. Store a HASH of the token,
   not the token itself, so a DB leak doesn't hand the attacker working reset
   links — the same logic as password hashing.
2. CREDENTIAL STUFFING replays username+password pairs LEAKED from other breaches
   (many accounts, one guess each, real combos) — per-account lockout barely helps
   because it's one try per account; you need breach checks + MFA + anomaly
   detection. PASSWORD SPRAYING tries a FEW common passwords across MANY accounts,
   staying under per-account limits — you need per-IP / global throttling too.
3. Count consecutive failures per account (and per IP for spraying); after a
   threshold, lock for base * 2^(failures - threshold), capped at a max, and reset
   the counter on a correct login — raising brute-force/stuffing/spraying cost to
   impractical. Prefer a temporary TIMED lock (self-heals) over a permanent one,
   because a permanent lock is a DENIAL-OF-SERVICE lever: an attacker can lock out
   a victim on purpose.
4. The client computes SHA1(password), takes the first 5 hex chars as a PREFIX, and
   sends ONLY that prefix. The service returns ALL hash suffixes it has under that
   prefix (hundreds), and the client checks LOCALLY whether its suffix is in the
   list. The service never learns the full hash or the password — it's hidden in a
   crowd of 'k' candidates sharing the prefix. Use it at registration and password
   change.
5. User enumeration is learning which accounts EXIST because "wrong password" and
   "no such user" differ in message, status, or RESPONSE TIME — then targeting real
   accounts with stuffing/spraying/phishing. Defenses: UNIFORM MESSAGE (login
   always "invalid email or password"; reset always "if that account exists, we
   sent a link") and UNIFORM TIMING (do the same work either way).
6. So the unknown-user path takes the SAME time as a real user: without it, "user
   not found" short-circuits fast and the timing difference leaks which accounts
   exist. Verifying against a DUMMY hash keeps both paths constant-time.
7. A password reset is effectively a SECOND authentication channel (usually email).
   Whoever completes it takes over the account, so it must be as hard to abuse as
   the password itself — high-entropy single-use expiring hashed tokens, uniform
   responses, and throttling.
