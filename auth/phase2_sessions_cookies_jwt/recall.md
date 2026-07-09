# Recall — Phase 2: Sessions, Cookies & JWT

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track auth/phase2_sessions_cookies_jwt`.

## Day 04 — Cookies & Sessions
- Q: In a server-side session, where does identity live and what's in the cookie?
  A: Identity lives SERVER-SIDE in the session store, keyed by an opaque random
     id. The cookie carries only that id. Because the mapping is server-held, you
     delete the row to revoke instantly — that's why server-side sessions are
     trivially revocable.
- Q: Steal-id vs steal-store — what can an attacker do with each?
  A: Steal the store row and you get `{user: alice}` but no id — useless, nothing
     to present. Steal the ID and you ARE that user until it expires or is revoked.
     The whole model is: don't leak the id, limit blast radius if you do.
- Q: Name the session-cookie flags and the attack each stops.
  A: HttpOnly — XSS can't read it (token theft). Secure — HTTPS-only (sniffing).
     SameSite=Lax/Strict — no cross-site send (CSRF). Max-Age — bounds lifetime.
     __Host- prefix — Secure+Path=/+no Domain, so a subdomain can't overwrite it
     (fixation/injection).
- Q: What is session fixation and the fix?
  A: Attacker plants a valid PRE-login id, tricks the victim into logging in with
     it; if the server keeps the id, the attacker (who knows it) is now the victim.
     Fix: rotate — issue a brand-new random id on every privilege change (login,
     step-up), so the planted id points at nothing.
- Q: Idle vs absolute timeout — why both?
  A: Idle expires N min after the LAST request (kills abandoned sessions);
     absolute expires M hours after LOGIN regardless of activity (caps a
     stolen-but-active id). Session dies at min(last_seen+idle, created+absolute).

## Day 05 — Signed Cookies & CSRF
- Q: What does an HMAC-signed cookie protect, and what does it NOT?
  A: value|HMAC(secret,value) gives INTEGRITY/tamper-evidence without a store
     lookup — the client can't forge a valid MAC. It does NOT give
     CONFIDENTIALITY: the payload is readable base64url. Sign for integrity, never
     for secrecy; no secrets in a signed-but-unencrypted cookie.
- Q: Why hmac.compare_digest and not == when checking the MAC?
  A: == short-circuits on the first differing byte, leaking via timing how many
     bytes matched, so an attacker recovers the MAC byte-by-byte. compare_digest
     is CONSTANT-TIME. Never == on secrets/MACs/hashes.
- Q: Why is cookie auth uniquely vulnerable to CSRF?
  A: Browsers AUTO-SEND a site's cookies on every request to it, including ones
     forged by another site. Root cause is AMBIENT AUTHORITY: cookies authenticate
     the BROWSER, not the PAGE that made the request.
- Q: Synchronizer token vs double-submit — how does each stop CSRF?
  A: Synchronizer (stateful): server stores a random token in the SESSION, embeds
     it in the page, compares on POST. Double-submit (stateless): token set as a
     non-HttpOnly cookie AND copied into a header; server checks header==cookie.
     Both exploit: evil.com can SEND your cookie but can't READ your page to echo
     the secret.
- Q: Why is SameSite defense-in-depth, not the whole CSRF answer?
  A: It stops the browser sending the cookie cross-site (Lax on POSTs), a cheap
     first line — ship it. But older clients ignore it, GET-based state changes
     and same-site subdomain attacks can slip past, so pair it with a CSRF token.

## Day 06 — JWT
- Q: Three parts of a JWT, what's signed, encrypted?
  A: header.payload.signature (each base64url). Signature covers the signing input
     header_b64.payload_b64. SIGNED, not encrypted — header+payload are readable
     JSON, so never put secrets in the payload.
- Q: The appeal of a JWT and its flip side?
  A: Self-contained → any server verifies it with just the key, no DB lookup
     (stateless). Flip side: no server record to delete, so it's hard to REVOKE
     before exp — every classic JWT bug flows from that.
- Q: HS256 vs RS256 — key model and when RS256?
  A: HS256: one shared secret signs AND verifies — any verifier can also mint.
     RS256: private signs, public verifies — verifiers can't forge. Insist on
     RS256 when verifiers must not mint: many services or crossing a trust
     boundary.
- Q: alg=none and RS256/HS256 key confusion — attack and shared fix?
  A: alg=none: forged token with empty sig accepted if you trust header.alg. Key
     confusion: attacker HMACs with the RSA public key as secret; a header-trusting
     verifier accepts it. Shared fix: the VERIFIER pins the algorithm; never let
     header.alg pick the path.
- Q: Why check exp and aud?
  A: No exp → token valid forever, a leaked one never dies (require exp, reject
     expired). No aud → a token minted for service A replays against B (each
     service checks aud is itself). Also jti gives per-token revocation.

## Day 06b — Asymmetric JWT (RS256 & JWKS)
- Q: Why doesn't HS256 scale across a trust boundary?
  A: The one secret both signs and verifies, so every verifier that can check a
     token can also MINT one. Ten resource servers = ten minting-capable secrets.
     RS256 fixes it: IdP holds the private key and signs; verifiers hold only the
     public key and can verify but never forge.
- Q: What is JWKS and how is kid used?
  A: JWKS = the IdP's public keys published at /.well-known/jwks.json, each tagged
     with a kid (plus kty/use/alg/n/e). A token's header carries its kid; the
     verifier looks up the matching key and verifies the RSA signature — no shared
     secret changes hands.
- Q: How do you rotate signing keys with zero downtime?
  A: Publish the NEW public key in JWKS alongside the old, start signing new
     tokens with the new kid. Old tokens still verify against the old key during
     overlap; retire the old key once those expire. Coexisting keys = no downtime.
- Q: Explain the RS256→HS256 key-confusion forgery and the fix.
  A: Verifier expects RS256 with the RSA public key. Attacker uses that public
     key's bytes as an HMAC secret to mint an HS256 token; a naive verifier reads
     alg=HS256 and HMAC-verifies with the public key → match → forgery. Fix:
     pin/allowlist RS256 per key; reject alg mismatch before any signature math.
- Q: If the public key is public, why is that safe for verification but the attack enabler?
  A: RSA is built so the public key can VERIFY but never SIGN, so publishing it is
     safe by design. The bug is a verifier letting header.alg reinterpret that
     public key as an HMAC secret. Being public just means the attacker already
     holds the "secret" HS256 would use.

## Day 07 — Token Lifecycle
- Q: Why two tokens instead of one?
  A: They pull opposite ways. Access: short (5–15m), sent every call, stateless →
     cheap verification + small theft window. Refresh: long, sent only to
     /refresh, server-side → long sessions + revocability. Split the concerns.
- Q: What is refresh rotation and why single-use?
  A: On each /refresh the server retires the old refresh token and issues a new
     one (R1→R2→…). Single-use so that reusing an already-rotated token is a
     detectable signal — it turns silent theft into something the server can catch.
- Q: What does replay of a rotated refresh token trigger, and why the whole family?
  A: It signals a race or a THEFT and you can't tell which, so assume the worst:
     REVOKE THE ENTIRE FAMILY (every descendant), forcing re-login. That's what
     makes the thief's stolen descendant token worthless too; only the real user
     can re-auth.
- Q: Can you revoke a JWT?
  A: Not a pure stateless one — it's valid until exp. To revoke early, put its jti
     on a DENYLIST the verifier checks (reintroducing a lookup — statelessness
     traded for revocability). Keep it small: only pre-exp revocations, entries
     expire with the token.
- Q: HttpOnly cookie vs localStorage for tokens?
  A: HttpOnly cookie: JS can't read it (XSS-safe) but auto-sent (CSRF-exposed → add
     SameSite + CSRF token). localStorage: readable by JS so any XSS steals it (not
     CSRF-exposed). Prefer cookies — XSS is deadlier. "Cookie ⇒ fight CSRF;
     localStorage ⇒ fight XSS."
