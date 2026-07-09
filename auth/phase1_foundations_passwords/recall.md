# Recall — Phase 1: Foundations & Passwords

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track auth/phase1_foundations_passwords`.

## Day 01 — Authentication vs Authorization & the Threat Model
- Q: authN vs authZ — define each and the ordering rule.
  A: authN proves IDENTITY ("who are you?") from credentials -> an authenticated
     principal. authZ checks PERMISSIONS ("what may you do?") of that principal
     against an action+resource -> allow/deny. authN first and once; authZ on
     EVERY request for EVERY resource.
- Q: What is a factor, and is password + security question MFA?
  A: A factor is a category of evidence: know / have / are. MFA needs >= 2
     DIFFERENT categories. Password + security question are both "something you
     know" — one factor, not MFA. Password + TOTP is MFA.
- Q: 401 vs 403 — what does each really mean?
  A: 401 = UNAUTHENTICATED (present valid credentials), despite reading
     "Unauthorized"; 403 = authenticated but NOT permitted. Sometimes 404 hides a
     resource's existence from an unauthorized caller.
- Q: What is "deny by default" and what does it prevent?
  A: authorize() returns False unless an explicit grant matches, so new
     actions/resources FAIL CLOSED. It prevents PRIVILEGE ESCALATION through a
     forgotten check — the single design choice that closes that hole.
- Q: Name three threats in the model and one defense each.
  A: Phishing -> MFA / FIDO2. DB breach / credential theft -> slow salted hashing.
     Replay -> nonces + short-lived/single-use tokens + TLS. (Also privilege
     escalation -> authZ every request; user enumeration -> uniform responses.)

## Day 02 — Password Storage & Hashing
- Q: Hashing vs encryption — why is encryption wrong for passwords?
  A: Hashing is ONE-WAY (store h = H(pw), re-hash to verify); encryption is
     REVERSIBLE, so whoever steals the key recovers every password. On breach you
     want a store that still can't be used to log in — only hashing gives that.
- Q: Why is sha256-plain the wrong hash for passwords, and what fixes it?
  A: It's built to be FAST — billions of GPU guesses/sec — enabling offline brute
     force and rainbow tables. Use a deliberately SLOW, tunable password KDF
     (PBKDF2/bcrypt/scrypt/Argon2) with a per-password random SALT.
- Q: Salt vs pepper — what is each, and is either secret?
  A: Salt: random per-password value stored WITH the hash; makes equal passwords
     hash differently, kills rainbow tables, forces per-hash cracking. NOT secret.
     Pepper: a secret added to every hash, kept OUTSIDE the DB — defense-in-depth,
     not a salt replacement.
- Q: What is the work factor and why raise it over time?
  A: The KDF's tunable cost (PBKDF2 iterations, etc.). Set so a login costs
     ~50-250ms — trivial for one user, multiplying the attacker's per-guess cost.
     Raise it as hardware speeds up so cracking stays expensive.
- Q: Why hmac.compare_digest instead of == when verifying a hash?
  A: == short-circuits on the first differing byte, leaking via timing how many
     bytes matched (a timing attack recovering a secret byte-by-byte).
     compare_digest is constant-time. Never use == on secrets/MACs/hashes.

## Day 03 — Password Reset & Credential Attacks
- Q: What four properties must a reset token have, and why store its hash?
  A: High-entropy (secrets.token_urlsafe(32)), short expiry (15-60 min),
     single-use, constant-time compared. Store the HASH, not the token, so a DB
     leak doesn't yield working reset links — same logic as password hashing.
- Q: Credential stuffing vs password spraying?
  A: Stuffing replays leaked user+password PAIRS (many accounts, one try each) —
     per-account lockout barely helps; need breach checks + MFA. Spraying tries a
     FEW common passwords across MANY accounts under the lockout — need per-IP /
     global throttling.
- Q: How does exponential-backoff lockout work, and why timed not permanent?
  A: Count consecutive failures; after a threshold lock for base*2^(extra),
     capped, reset on success. Prefer a temporary timed lock: a permanent lock is
     a DoS lever letting an attacker lock a victim out on purpose.
- Q: Explain the k-anonymity breach check.
  A: Client sends only the first 5 hex chars of SHA1(password); the service
     returns all suffixes under that prefix; the client checks its suffix LOCALLY.
     The service never sees the full hash or password — hidden among 'k'
     candidates.
- Q: How do you prevent user enumeration on login and reset?
  A: Uniform MESSAGE ("invalid email or password"; "if that account exists, we
     sent a link") and uniform TIMING — verify unknown users against a DUMMY hash
     so both paths cost the same and don't leak which accounts exist.
