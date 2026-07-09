# Pop Quiz — Auth, Phase 5: Authorization & Security

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech authorization models`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Authorization Models — `day_15_authorization_models.py`
1. Contrast RBAC, ABAC, and ReBAC in one line each — what does each key its decision on?
2. What is an ACL, and why doesn't it scale?
3. RBAC is the 90% default — what's the indirection that makes it work, and what is its weakness?
4. When do you reach for ABAC over RBAC, and what does ABAC make HARDER?
5. What is a Zanzibar relation tuple, and read `doc:readme#editor@group:eng#member` out loud.
6. What is a userset rewrite / computed relation, and how does `check()` answer a query?
7. Scope vs permission — the common mix-up: which one is which?
8. What is the difference between a policy DECISION point and a policy ENFORCEMENT point?

## Microservice AuthZ & Zero Trust — `day_16_microservice_authz_zero_trust.py`
1. State the division of labor: who authenticates and who authorizes in a microservice mesh?
2. What does the API gateway turn the external credential into, and why?
3. Why must each downstream service re-check authZ instead of trusting "the gateway let them in"?
4. Local JWT validation vs token introspection — the core trade-off, and when to use each?
5. Two honest ways to propagate end-user identity between services — and what does token narrowing (on-behalf-of) add?
6. What is the anti-pattern for identity propagation, and why is it catastrophic?
7. What does "zero trust" mean, and what three things does every hop verify?
8. Contrast zero-trust with the old castle-and-moat model.

## Auth Vulnerabilities & Monitoring — `day_17_auth_vulnerabilities_and_monitoring.py`
1. What is IDOR / BOLA, why is it the headline API risk, and what does the insecure handler do wrong?
2. What is the one-line fix for IDOR, and why isn't an unguessable id a fix?
3. Name three more entries in the OWASP-style failure catalog and one defense each.
4. What are the two JWT pitfalls named here, and the defense?
5. Horizontal vs vertical privilege escalation — and what client-supplied fields must you never trust?
6. What do you log/alert on to catch account takeover — name four signals?
7. Which monitoring signal maps straight back to an IDOR probe in progress, and why?
8. "Authentication passes but the endpoint is still insecure — how?" — give the crisp answer.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Authorization Models
1. RBAC keys on ROLES the user holds ("editors may write posts"). ABAC keys on
   ATTRIBUTES of (subject, resource, action, environment) evaluated by a POLICY
   ("allow if user.dept == resource.dept AND business hours"). ReBAC keys on
   RELATIONSHIPS in a graph ("you may view a doc if you own it, edit it, or belong
   to a group that edits it") — Google Zanzibar.
2. An ACL is a per-object list of (subject → permissions): "this file:
   alice=rw, bob=r". It doesn't scale because it's N objects × M users of
   entries, and answering "what can alice see?" means SCANNING EVERY OBJECT —
   there's no roll-up.
3. The indirection is the ROLE: users get roles, roles carry permissions, so you
   assign a role once and change what it can do in ONE place. It scales by
   collapsing many users into a handful of roles. Weakness: ROLE EXPLOSION when
   policy needs context (region, time, ownership) — you end up minting
   editor_us_daytime_owner roles.
4. Reach for ABAC when access depends on CONTEXT an RBAC role can't capture —
   time of day, department match, resource classification, IP, risk. Often it's
   RBAC + ABAC together. ABAC makes AUDITING harder: you can't enumerate "who can
   read record 42?" without evaluating the policy against every subject, because
   the answer is COMPUTED, not stored.
5. A relation tuple is `object # relation @ subject` — the atomic fact Zanzibar
   stores. `doc:readme#editor@group:eng#member` reads: "the MEMBERS of group:eng
   are EDITORS of doc:readme" — the subject is itself a userset (a group's member
   set), which is how groups/nesting work.
6. A userset rewrite defines COMPUTED relations, e.g. "viewer = viewer + editor +
   owner" and "editor = editor + owner" — anyone who is an editor or owner is
   implicitly a viewer. `check(subject, relation, object)` WALKS the tuples,
   expanding group membership and computed relations, until it finds a path from
   the object to the subject — or exhausts the graph. Deny if no path.
7. PERMISSION = what the USER is allowed to do (decided by RBAC/ABAC/ReBAC).
   SCOPE = what the user DELEGATED to a third-party APP via OAuth — a ceiling on
   the app, not a grant to the user. An app with `photos.read` scope still only
   sees photos the USER themselves is permitted to see; scope narrows, it never
   widens.
8. The policy DECISION point (PDP) EVALUATES the policy and returns allow/deny;
   the policy ENFORCEMENT point (PEP) sits in the request path and ACTUALLY
   BLOCKS or permits the action based on that decision. Separating them lets you
   centralize policy logic (one PDP) while enforcing it at many PEPs — but the
   PEP must actually be in every path, or the decision is moot.

## Microservice AuthZ & Zero Trust
1. AUTHENTICATE ONCE at the EDGE, AUTHORIZE EVERYWHERE. The API gateway
   authenticates the caller a single time; every downstream service makes its OWN
   authorization decision for the resource IT owns. Identity is established at the
   edge; permission is checked at each service.
2. The gateway turns the external credential (an opaque session or OAuth token)
   into a short-lived, SIGNED internal identity token the mesh can verify CHEAPLY
   (a local signature check, no call back to the auth server per hop). It's the
   translation from "external, opaque" to "internal, verifiable."
3. Because "the gateway let them in" only proves AUTHENTICATION, not authorization
   for THIS action on THIS resource. A logged-in user may still not own the object
   service B is about to touch. Zero trust: each service re-checks authZ for what
   IT performs — it never infers permission from the fact the request reached it.
4. LOCAL JWT VALIDATION is stateless — verify the signature with a shared/public
   key, no network hop, microseconds, scales — BUT you can't revoke instantly (a
   stolen token is valid until it EXPIRES; mitigate with short TTLs + a deny
   list). TOKEN INTROSPECTION (RFC 7662) asks the auth server "is this still
   active?" — INSTANT revocation and central truth, but a network hop and
   dependency per request (mitigate with a short cache). Use local JWT for hot
   paths with short TTLs; introspection (or a hybrid) when instant revocation
   matters — logout, compromised token, high-value actions.
5. (1) FORWARD A SIGNED TOKEN — pass the user's signed identity token along; B
   verifies the SAME signature and sees exactly who the user is. (2) ON-BEHALF-OF
   (token exchange) — A swaps the user token for a NEW token scoped to "A acting
   for user U calling B." Token narrowing means B learns both the user AND the
   calling service, and the narrowed token CAN'T be replayed onward to service C —
   least privilege per hop.
6. The anti-pattern is A sending B a bare header like `X-User-Id: alice` with NO
   signature. It's catastrophic because ANY service (or attacker) that can reach B
   can now claim to be any user — instant impersonation. Identity in the mesh must
   be SIGNED and VERIFIED at each hop, never a trusted plaintext header.
7. "Never trust, always verify" — there is NO trusted internal network; being
   inside the perimeter grants NOTHING. Every hop verifies: the USER's identity
   (signed token, verified each hop), the SERVICE's identity (mTLS — who is
   calling), and the AUTHORIZATION for THIS action on THIS resource — all under
   least privilege.
8. Castle-and-moat authenticated once at the edge and then TRUSTED everything
   inside the perimeter — so one breached host owned the whole mesh. Zero trust
   removes the trusted interior: identity and authorization are re-verified at
   every hop, so a single compromised host can't move laterally for free.

## Auth Vulnerabilities & Monitoring
1. IDOR / BOLA = Broken Object-Level Authorization: the endpoint verifies you're
   LOGGED IN but not that you OWN the object, so `GET /accounts/42` returns
   anyone's data by just changing the id. It's OWASP API risk #1 because it's
   everywhere and trivial to exploit — the code "works" and passes login. The
   insecure handler does `authN(token)` then `return db.get(42)` with NO ownership
   check.
2. Load the object, then verify the caller OWNS (or is granted) THIS object,
   EVERY time — object-level authZ, deny by default (`if acct.owner != caller:
   403`). An unguessable id is NOT a fix: that's security by obscurity — ids leak
   in logs, referrers, and sequential guesses, and the check must exist regardless.
3. BROKEN AUTHENTICATION (weak/guessable or non-rotated sessions, no lockout) →
   strong hashing, rotate session id on login, rate-limit + lockout, MFA. SESSION
   FIXATION / HIJACK → rotate id on privilege change, HttpOnly+Secure+SameSite
   cookies, short idle timeout. PRIVILEGE ESCALATION → deny by default, never
   trust client-supplied role/owner fields.
4. `alg=none` (a token that claims no signature) and KEY CONFUSION (RS256→HS256,
   tricking the server into verifying an RSA token with the public key used as an
   HMAC secret); also missing `exp`. Defense: PIN the algorithm server-side,
   REQUIRE `exp`, and NEVER trust the token's own `alg` header to choose the key.
5. HORIZONTAL = act as ANOTHER USER at the same level (read user 42's data as user
   7 — that's IDOR). VERTICAL = gain HIGHER privilege (become admin), often via
   mass-assignment of a `role` field. Never trust client-supplied ROLE or OWNER
   fields — deny by default and assign privilege server-side.
6. FAILED-LOGIN SPIKE (many failures for one account or one IP → stuffing/brute
   force). IMPOSSIBLE TRAVEL (logins from two far-apart geos too close in time →
   stolen credential). AUTHZ-DENIAL PATTERN (one principal hitting many 403s
   across object ids → IDOR probing). TOKEN ANOMALY (a token used from a new
   IP/UA, after logout, or a spike of signature failures → theft/forgery). Also
   NEW-DEVICE / NEW-GEO → step-up MFA.
7. The AUTHZ-DENIAL PATTERN: one principal hitting many 403s across DIFFERENT
   object ids is someone walking the id space looking for an object they can
   access — exactly an IDOR probe in progress. You PREVENT IDOR with correct
   object-level authZ and DETECT the probe with this signal; both are required.
8. Missing AUTHORIZATION. authN != authZ: the request is authenticated but no one
   checked whether this principal may perform THIS action on THIS object. The
   classic case is IDOR — logged in, but not permitted for this specific object.
