# Pop Quiz — Auth, Phase 2: Sessions, Cookies & JWT

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech jwt`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Cookies & Server-Side Sessions — `day_04_cookies_and_sessions.py`
1. In a server-side session scheme, where does the user's identity actually live, what does the cookie carry, and why does that make sessions trivially revocable?
2. Explain the steal-id vs steal-store asymmetry: what can an attacker do with a stolen session-store row versus a stolen session id?
3. Name the session-cookie attributes and the specific attack each one stops.
4. What is the secure-default `Set-Cookie` line for a session cookie, and what does the `__Host-` prefix buy you?
5. What is session fixation, and what is the fix?
6. Why must the session id be an opaque random value (`secrets.token_urlsafe`) rather than an incrementing integer or a hash of the username?
7. Idle timeout vs absolute timeout — what does each one cap, and why run both?
8. What does it mean that a session id is a "bearer token," and what security posture does that force?

## Signed Cookies & CSRF — `day_05_signed_cookies_and_csrf.py`
1. What does an HMAC-signed cookie give you, and what does it explicitly NOT give you?
2. Walk through signing and verifying `value|hmac(value)`. Why `hmac.compare_digest` and not `==`?
3. If a signed cookie's payload is readable by the client, when is it wrong to put something in one?
4. Why is cookie-based authentication uniquely vulnerable to CSRF? Name the root cause.
5. Explain a CSRF attack against bank.com in one breath — and note what the attacker did and did NOT do.
6. Synchronizer token vs double-submit cookie — how does each stop CSRF, and what single asymmetry do both exploit?
7. `SameSite=Lax/Strict` — what does it do, and why treat it as defense-in-depth rather than the whole answer?

## JWT — `day_06_jwt.py`
1. What are the three parts of a JWT, what exactly is signed, and is a JWT encrypted?
2. What is the whole appeal of a JWT, and what is the flip side of that same property?
3. HS256 vs RS256 — the key model of each, and when do you insist on RS256?
4. What is the `alg=none` attack, and what is the fix?
5. What is the RS256/HS256 key-confusion attack, and what is the one-line fix?
6. What goes wrong with no `exp` check, and separately with no `aud` check — and how do you fix each?
7. Name the standard RFC 7519 claims and say what `jti` is for.

## Asymmetric JWT (RS256 & JWKS) — `day_06b_asymmetric_jwt_rs256_jwks.py`
1. Why doesn't HS256's shared secret scale across a trust boundary, and how does RS256 fix it?
2. State precisely what RS256 signing and verification each do, and which key each uses.
3. What is JWKS, and how does a verifier use the token's `kid` to get the right key?
4. How do you rotate signing keys with zero downtime?
5. Explain the RS256→HS256 key-confusion forgery end to end, and give the one-line fix.
6. Why is the RSA public key being public NOT a problem for verification, yet the very thing that enables the key-confusion attack?
7. What is the general principle behind both `alg=none` and key confusion — who must decide the algorithm?

## Token Lifecycle — `day_07_token_lifecycle.py`
1. Why issue two tokens (access + refresh) instead of one, and what does the split buy you?
2. Contrast access and refresh tokens on TTL, where they travel, and stateful vs stateless.
3. What is refresh-token rotation, and why is each refresh token single-use?
4. What does presenting an already-rotated refresh token signal, and what do you do about it — and why the whole family?
5. Can you revoke a JWT? Describe the denylist-by-`jti` approach and the tradeoff it makes.
6. Where should you store tokens on the client — HttpOnly cookie vs localStorage — and what's the rule of thumb?
7. How does "short access TTL + revocable refresh" give you near-instant logout without a store lookup on every API call?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Cookies & Server-Side Sessions
1. The identity lives SERVER-SIDE in the session store, keyed by an opaque
   random session id. The cookie carries ONLY that id — no identity of its own.
   Because the mapping id→user is server-held, the server can delete the row to
   invalidate a session instantly, which is what makes server-side sessions
   trivially REVOCABLE (unlike a self-contained token).
2. Asymmetry: steal the STORE row and you have `{user: alice}` but no id, so you
   can't present anything the server will accept — useless without the id. Steal
   the ID and you ARE that user until it expires or is revoked, because the id is
   a bearer token the server trusts on sight. The entire security model is: don't
   leak the id, and limit the blast radius if it leaks.
3. `HttpOnly` — JS can't read `document.cookie`, so an XSS payload can't
   exfiltrate the id (stops XSS token theft). `Secure` — sent only over HTTPS
   (stops network sniffing). `SameSite=Lax/Strict` — not sent on cross-site POSTs
   / any cross-site request (stops CSRF). `Domain`/`Path` — scope to exactly the
   host+path that needs it (limits blast radius). `Max-Age`/`Expires` — bound the
   lifetime so a stolen id dies (limits token life). `__Host-` prefix — browser
   enforces Secure + Path=/ + no Domain, so a subdomain can't overwrite it (stops
   cookie fixation/subdomain injection).
4. `Set-Cookie: __Host-sid=<opaque>; Secure; HttpOnly; SameSite=Lax; Path=/`.
   The `__Host-` prefix makes the browser REFUSE the cookie unless it's Secure,
   Path=/, and has no Domain attribute — which means a sibling subdomain can't
   set or overwrite it, closing the fixation/injection door.
5. Session fixation: the attacker obtains a valid PRE-login session id (the app
   hands anonymous visitors one, or the attacker plants one via a crafted link),
   then tricks the victim into logging in while carrying that id. If the server
   keeps the same id after auth, the attacker — who already knows it — is now
   logged in as the victim. Fix: on EVERY privilege change (login, step-up, role
   change) throw away the pre-auth id and issue a brand-new random one, so the
   planted id points at nothing.
6. Because a session id is a bearer credential: it must be UNGUESSABLE. An
   incrementing integer lets an attacker enumerate other users' sessions; a hash
   of the username is deterministic and forgeable. `secrets.token_urlsafe` gives
   a high-entropy, unpredictable value from a CSPRNG — the only safe source.
7. Idle (sliding) timeout expires N minutes after the LAST request — it kills
   abandoned sessions on shared machines. Absolute timeout expires M hours after
   LOGIN regardless of activity — it caps how long a stolen-but-active id stays
   useful. Use both: the session dies at `min(last_seen + idle, created +
   absolute)`.
8. A bearer token means "whoever holds it is trusted" — there's no separate proof
   the presenter is the rightful owner, like cash. Consequence: everything is
   about not leaking it (HttpOnly, Secure, TLS) and limiting the damage if it
   leaks (short lifetimes, scoping, and server-side revocability).

## Signed Cookies & CSRF
1. It gives you INTEGRITY / tamper-evidence: `value|HMAC(secret, value)` lets the
   server trust a client-held value without a store lookup, because the client
   can't forge a valid MAC without the secret. It does NOT give CONFIDENTIALITY —
   the payload is plain base64url and fully readable. Sign for integrity, never
   for secrecy; never put secrets in a signed-but-unencrypted cookie.
2. Sign: `payload`, `mac = HMAC-SHA256(secret, payload)`, cookie =
   `base64url(payload).mac`. Verify: split, recompute `expected = HMAC-SHA256(
   secret, payload)`, and reject unless `hmac.compare_digest(mac, expected)`.
   Use `compare_digest` because `==` short-circuits on the first differing byte,
   leaking via timing how many bytes matched and letting an attacker recover the
   MAC byte-by-byte; `compare_digest` is CONSTANT-TIME.
3. Whenever the value must stay SECRET from the user holding it. Signing proves it
   wasn't tampered with, but the user can still read every byte. Anything
   sensitive (another user's data, internal flags you don't want revealed) must be
   encrypted or kept server-side, not merely signed.
4. Because browsers AUTO-SEND a site's cookies on EVERY request to that site,
   including requests forged by another site. The root cause is AMBIENT
   AUTHORITY: cookies authenticate the BROWSER, not the PAGE that made the
   request — so a cross-site request rides the victim's session without the
   attacker ever reading the cookie.
5. The victim is logged into bank.com. They visit evil.com, which auto-submits a
   hidden `<form action="https://bank.com/transfer" method="POST">`. The browser
   attaches bank.com's session cookie to that cross-site POST, bank.com sees a
   valid session and executes the transfer. The attacker made the browser SEND the
   cookie but never READ it — the browser sent it for them.
6. Synchronizer token (stateful): the server stores a random CSRF token in the
   session and embeds it in the page; a genuine POST echoes it back and the server
   compares. Double-submit cookie (stateless): the server sets a random token as a
   (non-HttpOnly) cookie AND the page copies it into a header; on POST the server
   checks header == cookie. Both exploit the same asymmetry — an attacker's page
   can make your browser SEND cookies but CANNOT READ your page or cookie (same-
   origin policy) to echo the secret back.
7. `SameSite` tells the browser not to send the cookie on cross-site POSTs (Lax)
   or any cross-site request (Strict) — the cheap first line of defense; ship it.
   But treat it as defense-in-depth because older clients may ignore it, GET-based
   state changes and same-site subdomain attacks can slip past it, so you still
   pair it with a CSRF token.

## JWT
1. `base64url(header).base64url(payload).base64url(signature)`. The signature is
   computed over the SIGNING INPUT `header_b64.payload_b64`. It is SIGNED, not
   encrypted — header and payload are base64url JSON, readable by anyone, so never
   put secrets in the payload.
2. The appeal: a JWT is SELF-CONTAINED, so any server can verify it with just the
   signing key and NO database lookup — stateless verification. The flip side:
   that same statelessness means there's no server-side record to delete, so a
   JWT is hard to REVOKE before it expires, and every classic JWT bug flows from
   trusting a token you can't easily take back.
3. HS256: one shared SECRET both signs and verifies — fine when the same party
   does both, but every verifier that can check a token can also MINT one. RS256:
   PRIVATE key signs, PUBLIC key verifies — verifiers can check but never forge.
   Insist on RS256 when verifiers must NOT be able to mint: many services, or
   crossing a trust boundary.
4. The spec allows an "unsecured" JWT with `alg:"none"` and an empty signature. A
   naive verifier that trusts the header's `alg` will accept a FORGED, unsigned
   token. Fix: pin the expected algorithm and reject `none` outright.
5. The server expects RS256 and verifies with the RSA PUBLIC key. The attacker
   crafts an HS256 token and uses the public key's bytes as the HMAC secret; a
   verifier that picks the algorithm from the TOKEN header HMACs with the public
   key and accepts the forgery. Fix: the VERIFIER, not the token, decides the
   algorithm — pin/allowlist RS256 and never let `header.alg` choose the
   verification path.
6. No `exp` (or a verifier that never checks it): the token is valid forever, so a
   leaked token never dies — fix by requiring `exp` and rejecting expired tokens.
   No `aud` check: a token minted for service A is replayed against service B —
   fix by having each service check `aud` is itself, stopping cross-service replay.
7. `iss` (issuer — who minted it), `sub` (subject — the principal/user), `aud`
   (audience — who it's for), `exp` (expiry — reject after), `iat` (issued-at),
   `nbf` (not-before — valid from), `jti` (JWT id). `jti` is a unique per-token id
   that lets you denylist ONE specific token for revocation (Day 7).

## Asymmetric JWT (RS256 & JWKS)
1. With HS256 the single secret both signs AND verifies, so if ten resource
   servers must verify a token, all ten hold the secret — and any one of them can
   then MINT tokens. That doesn't scale across a trust boundary. RS256 splits the
   keys: the IdP holds the PRIVATE key and signs; every verifier holds only the
   PUBLIC key and can verify but never forge. That's why real OIDC/OAuth issuers
   sign with RS256 and publish a JWKS.
2. Sign: `sig = RSA-sign(PRIVATE key, SHA256(signing_input))`. Verify:
   `RSA-verify(PUBLIC key, sig, SHA256(signing_input))`. Private signs, public
   verifies — so possession of the verification key never lets you mint.
3. JWKS (JSON Web Key Set) is the JSON document the IdP publishes at
   `/.well-known/jwks.json`, listing its public keys, each tagged with a `kid`
   (plus `kty`, `use`, `alg`, and the RSA `n`/`e`). A token's header carries its
   `kid`; the verifier looks up the matching key in the JWKS and verifies the RSA
   signature — no shared secret ever changes hands.
4. Publish the NEW public key in the JWKS alongside the old one and start signing
   new tokens with the new `kid`. Tokens signed by the previous key still verify
   against the old key during the overlap; once those have expired you retire the
   old key. Multiple keys coexisting in the JWKS is what makes rotation
   downtime-free.
5. The verifier expects RS256 and has the RSA public key on file (it's in the
   JWKS). The attacker takes that PUBLIC key's bytes and uses them as an HMAC
   SECRET to mint an HS256 token. A naive verifier reads `alg=HS256` from the
   header and HMAC-verifies with the "RSA public key" it holds — the signature
   matches → forgery. Fix: PIN/allowlist the expected algorithm per key (RS256
   only); reject an `alg` mismatch before any signature math runs.
6. Verification only needs the public key, and RSA is built so that holding the
   public key lets you VERIFY but never SIGN — so publishing it is safe by design.
   The attack isn't that the key is public; it's that a naive verifier lets the
   token's `alg` header reinterpret that public key as an HMAC secret. The key
   being public just means the attacker already has the "secret" HS256 would use.
7. The VERIFIER — not the token — must decide the algorithm. Both `alg=none` and
   key confusion are the same root bug: trusting an attacker-controlled `header.
   alg` to pick the verification path. Pin/allowlist the expected algorithm and
   the token no longer gets a vote.

## Token Lifecycle
1. To separate two goals that pull opposite ways. The access token is short-lived
   (5–15 min), sent on EVERY API call, and stateless — so verification is cheap
   (no DB hit) and a stolen one dies fast. The refresh token is long-lived, sent
   ONLY to `/refresh`, and stored server-side — so you get long sessions plus
   revocability. The split gives you cheap stateless verification on the hot path
   and revocable long sessions on the cold path.
2. Access: short TTL (5–15 min), sent on every API call, STATELESS (a JWT,
   verified with no DB hit), dies fast if stolen. Refresh: long TTL (days/weeks),
   sent ONLY to the auth server's `/refresh` endpoint, STORED SERVER-SIDE so it
   can be revoked, and rarely transmitted so its exposure is small.
3. On each `/refresh`, the server retires the presented refresh token and issues a
   new one (R1→R2→…). Each refresh token is SINGLE-USE so that reusing an
   already-rotated token is a detectable signal — it's the mechanism that turns
   silent theft into something the server can catch.
4. Presenting an already-rotated (used) refresh token means either a benign race
   or a THEFT — an attacker replayed a token you also still hold — and you can't
   tell which, so you assume the worst. You REVOKE THE ENTIRE TOKEN FAMILY (every
   descendant), logging out both the user and the thief; only the legitimate user
   can re-authenticate. Revoking the whole family is what makes the thief's stolen
   descendant token worthless too.
5. Not a pure stateless JWT — it stays valid until `exp`. To revoke a specific
   still-valid token you store its `jti` in a DENYLIST the verifier checks, which
   reintroduces a lookup — you trade pure statelessness for revocability. Keep the
   denylist small by only listing tokens revoked BEFORE their natural `exp`;
   entries expire when the token would have.
6. Prefer an HttpOnly Secure cookie: JS can't read it so XSS can't exfiltrate it —
   but the browser auto-sends it, so it's CSRF-exposed and you add SameSite + a
   CSRF token. localStorage is readable by JS so ANY XSS steals the token (though
   it's not auto-sent, so not CSRF-exposed). Rule of thumb: prefer HttpOnly
   cookies and fight CSRF separately, because XSS is the deadlier, more common bug
   — "cookie ⇒ fight CSRF; localStorage ⇒ fight XSS."
7. The short access TTL means a revoked or logged-out user's access token expires
   within minutes on its own — no per-request store lookup needed on the hot path.
   You revoke the server-side refresh token so no NEW access tokens can be minted,
   and the current one dies at its short `exp`. That combination gives
   "instant-ish" logout while keeping API verification stateless.
