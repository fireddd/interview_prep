# Recall — Phase 5: Authorization & Security

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track auth/phase5_authorization_security`.

## Day 15 — Authorization Models
- Q: RBAC vs ABAC vs ReBAC — what does each key its decision on?
  A: RBAC on ROLES the user holds. ABAC on ATTRIBUTES of (subject, resource,
     action, environment) via a policy. ReBAC on RELATIONSHIPS in a graph (Google
     Zanzibar) — "owner/editor/member" tuples. Rule of thumb: few coarse roles →
     RBAC; needs context → ABAC; social sharing/nested groups → ReBAC.
- Q: Why is RBAC the default, and what's its weakness?
  A: The ROLE indirection: assign a role once, change what it grants in one place;
     collapses many users into a few roles. Weakness: ROLE EXPLOSION when policy
     needs context (region/time/ownership) — editor_us_daytime_owner roles.
- Q: What does ABAC make harder, and why?
  A: Auditing. You can't enumerate "who can read record 42?" without evaluating
     the policy against every possible subject — the answer is COMPUTED, not
     stored. RBAC's grants are enumerable; ABAC's are derived.
- Q: What is a Zanzibar tuple, and read doc:readme#editor@group:eng#member.
  A: object#relation@subject — the atomic stored fact. It reads "the members of
     group:eng are editors of doc:readme." The subject is itself a userset (a
     group's member set), which is how groups and nesting work.
- Q: Scope vs permission — which is which?
  A: Permission = what the USER may do (RBAC/ABAC/ReBAC decide). Scope = what the
     user DELEGATED to a third-party APP via OAuth — a ceiling on the app, not a
     grant to the user. Scope narrows, never widens, the user's own permissions.

## Day 16 — Microservice AuthZ & Zero Trust
- Q: Who authenticates and who authorizes in a microservice mesh?
  A: AUTHENTICATE ONCE at the EDGE (the gateway), AUTHORIZE EVERYWHERE. The
     gateway turns the opaque external credential into a short-lived SIGNED
     internal identity token; every downstream service still makes its OWN authZ
     decision for the resource it owns.
- Q: Why re-check authZ at each service?
  A: "The gateway let them in" only proves authentication, not permission for THIS
     action on THIS resource. A logged-in user may not own the object service B
     touches. Never infer permission from the fact the request reached you.
- Q: Local JWT validation vs token introspection?
  A: Local JWT: verify signature with a key, no network hop, fast/stateless — but
     can't revoke instantly (valid till exp; use short TTL + deny list).
     Introspection (RFC 7662): ask the auth server if it's active — instant
     revocation, central truth, but a hop + dependency per request (cache it).
- Q: Two ways to propagate user identity, and what token narrowing adds?
  A: (1) Forward the signed user token; B verifies the same signature. (2)
     On-behalf-of token exchange: A swaps it for a token scoped to "A acting for U
     calling B." Narrowing means B sees user AND caller, and the token can't be
     replayed onward to service C. The anti-pattern is a bare unsigned X-User-Id
     header — any service can impersonate anyone.
- Q: What is zero trust, and what does each hop verify?
  A: "Never trust, always verify" — no trusted internal network; being inside
     grants nothing. Each hop verifies the USER (signed token), the SERVICE (mTLS),
     and AUTHORIZATION for this action/resource, under least privilege. Contrast
     castle-and-moat: trust the interior, and one breached host owns the mesh.

## Day 17 — Auth Vulnerabilities & Monitoring
- Q: What is IDOR / BOLA and how do you prevent it?
  A: Broken Object-Level Authorization: the endpoint checks you're LOGGED IN but
     not that you OWN the object, so changing the id returns someone else's data
     (OWASP API #1). Prevent by loading the object and checking ownership/grant on
     EVERY access — deny by default. Unguessable ids are NOT a fix (obscurity).
- Q: The JWT pitfalls and their defense?
  A: alg=none (no signature), key confusion (RS256→HS256 verifying with the public
     key as an HMAC secret), and missing exp. Defense: PIN the algorithm, REQUIRE
     exp, never trust the token's own alg header to pick the key.
- Q: Horizontal vs vertical privilege escalation?
  A: Horizontal = act as another user at the same level (that's IDOR). Vertical =
     gain higher privilege (become admin), often via mass-assignment of a role
     field. Never trust client-supplied role/owner fields; assign privilege
     server-side, deny by default.
- Q: Four signals to monitor for account takeover?
  A: Failed-login spike (stuffing/brute force), impossible travel (far geos too
     close in time), authz-denial pattern (one principal, many 403s across object
     ids → IDOR probe), token anomaly (new IP/UA, used after logout, signature-fail
     spike). Also new-device/new-geo → step-up MFA.
- Q: Which signal catches an IDOR probe, and why?
  A: The AUTHZ-DENIAL PATTERN: one principal hitting many 403s across DIFFERENT
     object ids is someone walking the id space for something they can access. You
     PREVENT IDOR with object-level authZ and DETECT the probe with this signal —
     both required.
