# Interview Questions — phase5_authorization_security

_Authentication & Authorization curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that covers each._

## Authorization models (Day 15)

- "Design our permission system. Walk me through RBAC vs ABAC vs ReBAC and when you'd pick each." — Google (Day 15)
- "Why did Google build Zanzibar instead of using role-based access control? What can a relationship graph express that roles can't?" — Google (Day 15)
- "Model Google-Docs-style sharing: owners, editors, viewers, and 'anyone in this group is an editor.' How do the relation tuples and computed relations work?" — Google (Day 15)
- "What is 'role explosion' and how do ABAC or ReBAC avoid it?" — Okta (Day 15)
- "Design an ABAC policy where access depends on the user's department, the time of day, and the resource's classification. How does the evaluator decide?" — Amazon (Day 15)
- "Explain IAM-style policy evaluation: how do you combine allow and deny across roles and resources? What wins?" — Amazon (Day 15)
- "What's the difference between an OAuth scope and a permission? If a token's scope is broader than the user's own permissions, what access does the app actually get?" — Auth0 (Day 15)
- "When would you use an ACL over RBAC, and why do ACLs stop scaling?" — Airbnb (Day 15)
- "Implement a `check(subject, relation, object)` over relationship tuples with group membership expansion. How do you keep it from looping on cyclic groups?" — Stripe (Day 15)
- "How would you answer 'what can this user access?' under RBAC vs ABAC vs ReBAC — and why is it harder in one of them?" — Databricks (Day 15)
- "Design tenant-isolated RBAC for a multi-tenant SaaS: roles scoped per organization, with no path to cross-tenant privilege escalation." — Rippling (Day 15)
- "How do you enforce data residency and per-tenant encryption for a payroll/HR SaaS under GDPR/SOC2/HIPAA?" — Rippling (Day 15)
- "Design permission-aware search: a user must never retrieve a document they can't access. Pre-filter vs post-filter — which and why?" — Glean (Day 15)
- "How do you isolate tenants in a shared vector store — a per-tenant index vs a shared index with metadata filtering? Cost vs isolation." — Glean (Day 15)

## Microservice authorization & zero-trust (Day 16)

- "Where does authorization happen in a microservice architecture — at the gateway, in each service, or both? Justify it." — Amazon (Day 16)
- "Local JWT validation vs token introspection: give me the trade-off. How would you support instant logout/revocation without a network hop on every request?" — Stripe (Day 16)
- "How do you propagate the end-user's identity from service A to service B five hops deep? What's wrong with an `X-User-Id` header?" — Uber (Day 16)
- "Explain zero-trust / BeyondCorp. Why does 'inside the network' grant nothing, and what do you verify at each hop?" — Google (Day 16)
- "What does mTLS give you that a user identity token doesn't, and where does a service mesh fit?" — Cloudflare (Day 16)
- "An attacker compromises one internal host. In a zero-trust mesh, why can't they call the payments service as an arbitrary user?" — Netflix (Day 16)
- "Design service-to-service auth for a system where a trade-execution service calls a risk service on behalf of a user. Who authenticates whom?" — DE Shaw (Day 16)
- "Your JWTs have a 15-minute TTL and you can't revoke them. A token is stolen — what actually limits the damage, and what would you add?" — Okta (Day 16)

## Auth vulnerabilities & monitoring (Day 17)

- "Here's `GET /accounts/{id}` that returns the account after checking the user is logged in. What's the vulnerability and how do you fix it?" — Stripe (Day 17)
- "What is IDOR / BOLA and why is it the #1 API security risk? How do you prevent it?" — Uber (Day 17)
- "Authentication passes but the endpoint is still insecure. Give an example and explain the missing control." — Amazon (Day 17)
- "Why isn't switching object ids to unguessable UUIDs a real fix for IDOR?" — Cloudflare (Day 17)
- "What would you monitor and alert on to detect an account takeover in progress? Which signal specifically catches an IDOR probe?" — DE Shaw (Day 17)
- "Walk me through session fixation and hijacking. What single change most reduces fixation risk?" — Auth0 (Day 17)
- "A profile-update endpoint binds the whole request body to the user row, including a `role` field. What attack is this and how do you stop it?" — Okta (Day 17)
- "Recap the JWT pitfalls: alg=none, missing exp, and key confusion. How does each get exploited and how do you close it?" — Cloudflare (Day 17)
- "Design the detection rule for 'impossible travel.' What inputs do you need and what's the false-positive risk?" — Amazon (Day 17)
