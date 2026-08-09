# Extensions — RBAC Permission System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **A grant is a statement, not a
capability** — `(effect, permission, scope, condition)` says what *would* be true if the request
matched, and nothing is decided until a `PrecedencePolicy` sees the whole matched set. And **the
request carries the world** — `AccessRequest` stamps `at`, `resource` and `scope` up front, so no
predicate ever reads a clock or a database of its own, which is what makes any of this testable.

## Extension 1 — Conditions the core forgot *(SDE-1)*

**Ask.** Express three rules the shipped predicates cannot: "this grant only fires inside the EU
subtree", "manager *or* named delegate", and "never while suspended". Add them without touching a
line of `solution.py`.

**Requirements.**
1. `AnyOf` and `Not`, so an existing predicate can be reused rather than mirrored — the core ships
   `AllOf` and stops, which forces a second grant for every disjunction, and a second grant is a
   second thing to revoke.
2. `ScopeUnder`, which reads `AccessRequest.scope` — a field none of the shipped conditions look
   at. Every core predicate asks about the user or the object; none asks *where the question was
   asked*.
3. `DelegatedBy`, reading a `delegated_to` list off the resource, tolerating both a bare string and
   a sequence.
4. An `all_of()` helper that flattens nested conjunctions and drops `ALWAYS`, so an audit line
   reads as one clause rather than a tree.

**Contract delta.** None. Every class implements the existing `Condition` ABC (`holds` +
`describe`), so it is legal in the `condition=` slot of any `Grant`, and `AccessControlService`,
`PrecedencePolicy` and `Decision` are all untouched.

**Why this tier.** This is the ABAC seam working exactly as the docstring claims — "the condition
slot is where ABAC enters an RBAC model" — and the value is in what falls out for free. A grant
whose condition fails is not silently dropped: it lands in `Decision.skipped` with a reason, so
"why can't I approve this" is answerable from the decision object with no extra plumbing. And
`permissions_of` refuses to advertise any grant whose condition is not `Always`, which means all
four new predicates are automatically excluded from the list a UI greys buttons out with. Neither
behaviour is arranged by the extension; both are asserted by it.

The thing worth noticing on the way: `ScopeUnder(eu)` and `Grant(scope=eu)` look interchangeable
and are not. The grant's scope is intersected with the *assignment* scope by `_narrow` and decides
whether the grant reaches the request at all; the predicate runs afterwards and can therefore be
composed — "in the EU subtree AND cleared AND not suspended" is one grant, not a scope trick plus
two others.

Solution: [`extension_1_scoped_predicate.py`](extension_1_scoped_predicate.py)

## Extension 2 — Time-bounded elevation and break-glass *(Senior)*

**Ask.** An on-call engineer at 03:00 needs to restart production and has no path to it. Give them
one that expires on its own: `break_glass(user, permission, scope, ttl, justification)` grants
immediately with no approver, `elevate(...)` requires one, both stop working when the clock passes
the deadline, and every grant, use, expiry and revocation lands in an audit trail.

**Requirements.**
1. **Nothing calls a revoker at the deadline.** The clock passing `expires_at` is the entire
   mechanism. An elevation that has expired must be invisible to `check`, absent from `active()`,
   and still present in `audit()`.
2. Scope and subject still bind: an elevation on `acme/prod` does not reach `acme/staging`, and
   rhea's elevation is not sam's.
3. `elevate` with no approver is refused; `break_glass` is the only unapproved path and is tagged
   as such forever. `ttl <= 0` is refused. `unreviewed_break_glass()` is what the security team
   reads on Monday.
4. Early `revoke()` must work through the same mechanism as expiry, not a different one.
5. A live elevation must not appear in `permissions_of`.

**Contract delta.** Additive and composed, never inherited. `AccessControlService` is unmodified;
`ElevationService` wraps it and reaches the core through the two seams it already has — an
elevation *is* a direct grant whose condition is `WithinWindow(start, end)`, so the core's scope
narrowing, precedence and skipped-trail apply to it unchanged. `check`/`enforce`/`permissions_of`
keep their signatures and return the core `Decision`, so an `ElevationService` is a drop-in. What
is new: `ElevationError` on an unapproved `elevate`, a non-positive ttl, or an empty justification;
and `audit()`, which is the only place the distinction between *expired* and *revoked* survives.

**Why this tier.** The state is small — a dict of elevations — and the difficulty is entirely in
making it interact correctly with invariants that already exist.

Two decisions carry it. The first is that **the grant is never removed**. It goes in via
`grant_directly` and stays in the user's `direct_grants` forever; its condition simply stops
holding. Deleting it would delete the evidence it was ever used, and `User` is frozen anyway. The
second falls out of the first: **revocation cannot withdraw the grant, so it shadows it** with a
deny over the remaining window. That makes early revocation and natural expiry the same
phenomenon — "the window no longer contains the request instant" — and it means revocation depends
on the ambient precedence policy being deny-overrides. That dependency is exactly the thread
extension 3 pulls on.

The invariant most people miss is the last one. A live elevation is conditional by construction,
so `permissions_of` never lists it. That is not an oversight to work around — a permission that
evaporates in four minutes is not a capability a UI should render as durable, and the core already
took that position for ownership conditions.

Solution: [`extension_2_break_glass.py`](extension_2_break_glass.py)

## Extension 3 — Denies that cannot be shadowed *(Staff)*

**Ask.** An operator writes `Grant.deny("invoice:approve", finance)`. Six months later someone adds
a narrow allow on one ledger inside finance. Under `MostSpecificWins` the deny is now decorative
and nobody was told. Make an explicit deny mean something — and find the ones already shadowed.

**Requirements.**
1. `mandatory_deny(...)`: a deny no allow may outrank, under *any* policy, at any scope depth,
   whenever it was written.
2. It must work over `DenyOverrides`, `AllowOverrides` and `MostSpecificWins` without editing any
   of them, and over policies that do not exist yet.
3. `ShadowAudit.scan(user)` reports every *advisory* deny some allow can beat, statically — before
   a request, not by observing an unexpected ALLOW in production.
4. `GuardedAccessService.grant_directly` refuses an allow that a mandatory deny would swallow.
5. The audit must reuse the core's own `_applicable` flattening. An audit that reimplements scope
   narrowing audits a different system.

**The tension.** The core's `check()` is a **set** computation: collect every applicable grant, hand
the unordered set to a policy, get a verdict. That is not an accident — it is why the role closure
can be memoised, why `with_policy` can share registries across two services, and why the
concurrency demo can rewrite the role graph under six live readers without producing a torn answer.
Order is not part of the model because order is not part of the *meaning*.

An explicit deny breaks that. A deny is not a preference with a weight; it is a claim that this must
not happen, and such a claim is only meaningful relative to everything that could contradict it.
Under `DenyOverrides` the set model survives. Under `AllowOverrides` the deny is decorative and at
least obviously so. Under `MostSpecificWins` — the policy operators actually want, because "I
granted access on this one folder" has to mean something — a deny at org level loses to any allow
one level deeper, including one added months later by someone who has never heard of the deny. The
set has no order, so nothing in the model can express "this deny came first and therefore wins".
`extension_3` demonstrates it directly: one grant set, three policies, three different answers to
one security question.

**How it resolves.** *Not* by ordering the set. Ordering is the tempting fix and it is wrong: grant
order in `_applicable` is an artefact of assignment history, memo eviction and DAG traversal order,
none of which any human authored. Making security depend on it would make the answer depend on when
the cache was last cleared.

Instead the **deny carries its own strength**. A mandatory deny is not a louder voter — it is a veto
applied *after* the policy has spoken, via a `Mandatory(inner)` policy decorator. Strength rides on
the `condition` slot (`MandatoryMarker`, which delegates to whatever it wraps, so a mandatory deny
can still be conditional), because `Grant` is frozen and slotted and gains no field here. Applying
the veto after rather than folding it into precedence is the load-bearing choice: folded in, it
becomes one more rule every future policy author must remember; applied after, it holds for every
policy that exists and every policy written later.

The cost is real and is stated rather than hidden: **a mandatory deny is unappealable**. No scope is
narrow enough, and no elevation or break-glass from extension 2 reaches past it. That is what makes
it usable for the two things it exists for — legal holds and terminated accounts — and it is also
why the write-time refusal matters. An operator adding a narrow allow deserves `ShadowedDenyError`
in the pull request, not the discovery at 3am that their grant silently did nothing.
`ShadowAudit` covers the other half: advisory denies that already exist and cannot be retrofitted
into mandatory ones, so that the same failure is at least *visible*.

**Contract delta.** Three real changes, all opt-in at construction.

1. `Grant.deny(...)` is no longer the strongest thing in the system. Code reasoning "deny-overrides
   means denies always win" is still correct; code reasoning "most-specific-wins means a narrow
   allow always wins" is now wrong for mandatory denies, by design.
2. `Decision.reason` gains a new shape, `"vetoed by mandatory <grant>"`, and `Decision.policy`
   becomes `"Mandatory(<inner>)"`. Callers that string-match on reasons must be updated; callers
   that read `.allowed` are unaffected.
3. `grant_directly` can now raise. The core never rejected a grant on semantic grounds — this is a
   new write-time failure mode, chosen deliberately over a silent read-time one.

`AccessControlService` itself is still unmodified.

Solution: [`extension_3_deny_shadowing.py`](extension_3_deny_shadowing.py)

---

Run them:

```
cd questions
python3 problems/rbac-permissions/extension_1_scoped_predicate.py
python3 problems/rbac-permissions/extension_2_break_glass.py
python3 problems/rbac-permissions/extension_3_deny_shadowing.py
```
