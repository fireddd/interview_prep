# RBAC Permission System

> Roles that inherit, permissions scoped to instances, deny beating allow, and one condition slot
> where ABAC gets in.

**Archetype:** Rule / Pricing Engine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/rbac-permissions)

## Problem

You are building the authorisation layer for a multi-tenant product. Every request that reaches
the API asks the same question — may this user perform this action on this object — and the answer
has to be fast, consistent across services, and explainable, because the second question anyone
asks is "why can't I delete this?"

Role-based access control is the standard answer and it is nearly right. Users hold roles, roles
hold permissions, and permissions are resource-action pairs. What makes it a design problem is
everything that has to be true at once. Roles inherit, because nobody wants to re-list the twelve
viewer permissions on the editor role, and the inheritance graph is a DAG rather than a tree once
someone needs both `support` and `reporting`. Roles are held somewhere rather than everywhere:
"editor" is meaningless as a global statement, and instance scoping is the difference between a
model that works for one customer and one that works for a thousand projects. There are
exceptions, so there has to be an explicit deny, and the moment allow and deny can both match you
have to pick a precedence rule and defend it.

And then there are the rules RBAC genuinely cannot express. "Users may delete their own documents"
is not a role — it is a predicate over the object being accessed. "Payroll may be read during
business hours by the HR department" mixes a role, a user attribute and the clock. The temptation
is to throw out RBAC for full ABAC, and the cost is that nobody can any longer answer "what can
this user do" without enumerating every object in the system. The design in this file keeps the
role model — enumerable, auditable, cacheable — and adds a condition slot on each grant, which is
the narrowest seam through which attributes can enter.

## Requirements

### Functional

1. Answer `check(user, permission, scope, resource)` with a decision plus the grant that decided
   it and the grants that were considered and skipped.
2. Model permissions as resource-action pairs with wildcards on either axis, so `*:*` is an
   administrator and `document:*` is a document administrator.
3. Support roles that inherit from multiple parent roles, with cycles rejected at write time.
4. Assign a role at a scope, so a user is an editor on one project and nothing on another, and
   apply grants down the resource hierarchy but never up it.
5. Support explicit deny grants and direct per-user grants for the exceptions the role model
   cannot absorb.
6. Make the allow/deny precedence rule pluggable, with deny-overrides the default.
7. Allow attribute conditions on a grant — ownership, user attributes, time of day — evaluated
   against the request.
8. Enumerate a user's effective unconditional permissions at a scope, for greying out UI.
9. Provide an enforcing entry point that raises, so callers can let a denial propagate.

### Non-functional

A check runs on every request, so it must be pure in-memory computation over data already loaded:
no I/O, and the role closure memoised rather than recomputed. Default deny is the posture —
absence of a grant is a denial, never an allow. Every decision must be explainable after the fact,
which means the matched and skipped grants are part of the return value rather than a debug log.
Administration is concurrent with checking: an admin editing a role must not be able to make a
check observe a half-updated inheritance closure. Writes are rare and reads are constant, which is
what justifies memoising aggressively and invalidating bluntly.

### Out of scope

Authentication — this system starts once you know who the user is. Token issuance, sessions and
API key management. Persistence and the admin UI. Delegation and approval workflows ("grant me
this for four hours"), which need a durable expiring grant store. Row-level filtering of list
endpoints, which is a query-rewriting problem rather than a yes/no decision, and which is where
this design would need the most extension. Policy distribution across services, and negative
caching of decisions.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Permission` | A resource-action pair with wildcard semantics and an `implies` test. |
| `ResourceScope` | A path in the resource hierarchy; `contains` defines downward inheritance. |
| `Effect` | Allow or deny, the closed set that makes precedence a real question. |
| `Condition` | The attribute-predicate interface; where ABAC enters an RBAC model. |
| `Always` | The trivial condition, so a plain RBAC grant needs no special case. |
| `ResourceOwner` | Ownership check against a resource attribute — the rule RBAC cannot express. |
| `AttributeEquals` | A user attribute must match: department, clearance, employment status. |
| `BusinessHours` | Time-boxed access, evaluated against the request's stamped time. |
| `AllOf` | Composite condition, so a grant can carry several attribute rules. |
| `Grant` | Effect, permission, scope and condition — one authorisation statement. |
| `Role` | A named bundle of grants plus the parent roles it inherits from. |
| `RoleAssignment` | A role held at a scope, rather than globally. |
| `User` | Subject: assignments, direct grants and attributes. |
| `AccessRequest` | The complete question, including resource attributes and the stamped time. |
| `MatchedGrant` | A grant that applied, its source, and the effective scope it applied at. |
| `Decision` | Allowed or not, the reason, the matched trail and the skipped trail. |
| `PrecedencePolicy` | How conflicting grants resolve. |
| `DenyOverrides` | Any deny wins; silence is denial. The safe default. |
| `AllowOverrides` | Any allow wins; right for collaboration tools. |
| `MostSpecificWins` | The deepest scope decides, with deny as the tie-break. |
| `AccessControlService` | Owns roles and users, memoises the role closure, answers checks. |
| `FakeClock` | Test clock, the reason time conditions are testable without waiting. |
| `AccessControlError` | Base exception; unknown role, unknown user, cycle, bad permission, denial. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The posture is **default deny**: the absence of a grant is a denial, never an allow. Nothing at
this boundary can be configured to make silence mean yes.

### `check(user_id, permission, scope=GLOBAL, resource=None) -> Decision`
The request-path question, asked on every API call.
- **Guarantees no I/O.** A check is pure computation over data already in memory.
- **Guarantees an explanation, not a boolean.** The `Decision` carries the grants that matched,
  the policy that resolved them, and — the part that matters operationally — the grants that were
  *considered and skipped*, each with a reason: scope did not cover, or condition not met. This is
  what turns "access denied" into "your editor role is scoped to project alpha and this document is
  in project beta." It is part of the return value, not a debug log, and callers may rely on it.
- **Guarantees a consistent view.** The user's grants are flattened under the lock, so a check can
  never observe half of an administrator's edit to the role graph.
- **Guarantees scope flows down and never up.** A grant at `/org/alpha` covers `/org/alpha/doc-1`;
  a grant at `/org/alpha/doc-1` does not cover `/org/alpha`. There is no configuration that
  reverses this.
- **Guarantees the precedence rule is the service's decision, not a grant's.** Under the default,
  any deny wins outright — so adding a deny can never accidentally widen access. Callers must
  understand this cuts both ways: one broad org-level deny silences every narrow allow beneath it.
- **Raises** `UnknownUserError` for a user the service has never seen, and `InvalidPermissionError`
  for an unparseable permission string. Both are programming errors on the caller's side, distinct
  from a denial, and must never be caught and turned into a denial — an unknown user is a bug, not
  an unauthorised person.
- **Conditions are evaluated against attributes the caller supplies.** The service does not
  validate them. An endpoint passing unvalidated request data as `resource` has handed the user
  control of its own ownership check. That is the caller's responsibility, and it is stated here
  because it is the most damaging way to misuse this API.

### `enforce(...) -> Decision`
Identical to `check` and **raises `AccessDeniedError` carrying the whole `Decision`** rather than
returning it. The exception is not a bare message: the explanation survives the raise, so a
handler can render it.

### `permissions_of(user_id, scope=GLOBAL) -> set[str]`
What a UI greys buttons out with.
- **Deliberately under-reports.** Only **unconditional allows** appear. A permission gated on
  ownership or a time window is omitted even though `check` may well grant it for a specific
  object. Promising a UI a permission whose condition might fail is worse than omitting it.
- **Callers must not use this to authorise anything.** It is a display aid. `check` is the only
  authority, and the two are *expected* to disagree.

### `add_role(role) -> Role` / `add_user(user) -> User`
Administration, where failing loudly is correct.
- **Raises** `RoleCycleError` naming the full inheritance path, and `UnknownRoleError` for a parent
  or assignment that does not exist — **before** anything is written. A cycle is rejected at write
  time so it fails for the person who made it, rather than on every request afterwards.

### `assign(user_id, role, scope=GLOBAL) -> User` / `grant_directly(user_id, grant) -> User`
Both return the **new** user object; users are immutable and an edit is a replacement.
- **Guarantees** the returned user is the one now registered, so a caller need not re-read.
- **Not idempotent**: assigning the same role at the same scope twice records it twice. Harmless to
  the decision, untidy in an audit.
- `grant_directly` bypasses the role model on purpose. It exists so exceptions are explicit and
  reportable rather than hidden as single-member roles named after people.
- **Raises** `UnknownRoleError` / `UnknownUserError`, leaving the registry unchanged.

### `with_policy(policy) -> AccessControlService`
A view of the **same** registries and the **same lock** under a different precedence rule — for
comparing verdicts, not for isolation.
- **Guarantees** both objects always see identical data; a copy would silently diverge.
- **Warning:** consequently, administering one administers the other. A caller holding both must
  not treat them as separate services.

### What this boundary does not promise
Revocation is not instantaneous in any deployment: decisions are deliberately **not cached here**,
but a caller that caches one has re-created the problem, and a token issued before a revoke is
honoured after it. Bounding token lifetime is the caller's job. There is also no answer to "who can
do this?" — the model is enumerable by design, but that query is not part of this API.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a set of permission strings on the user

`"document:write" in user.permissions`. Fast, obvious, and where every service lands once it
outgrows an `is_admin` boolean.

**What breaks.** Four hundred people doing the same job carry four hundred copies of the same nine
strings. Onboarding means remembering all nine; offboarding means finding them again, and one that
gets missed is invisible. An administrator has to enumerate every action that will ever exist.

### V2 — roles with inheritance and wildcards

`Permission.parse` gives `implies`, so `*:*` and `document:*` say what they mean, and `Role.parents`
lets `editor` inherit `viewer` instead of restating it. A role is now the unit administrators
actually reason about.

**What breaks.** Every role is global. Bob is an editor on project alpha — and, silently, on beta
and on everything the company creates next week. Access is not a property of a person, it is a
property of a person *at a place*.

### V3 — assignments scoped to a resource hierarchy

`RoleAssignment` carries a `ResourceScope`, `contains` defines inheritance down the tree and never
up it, and `_narrow` reconciles an assignment's scope with a grant's own.

**What breaks.** The exception. There is one document bob must not touch, and an allow-only model
cannot say so — the workarounds are stripping his editor role or inventing a single-member
`bob-cannot-write-doc-7` role. And the moment `Effect.DENY` exists, "deny wins" stops being obvious
and becomes a *choice*: right for a compliance system, wrong for a collaboration tool where the
most specific statement should decide. Ownership — "you may delete documents you wrote" — no role
can express at all.

### V4 — effects, a precedence policy, and a condition seam

Shipped. `check` collects every applicable `(grant, source, effective scope)` triple, filters on
`implies`, `contains` and `condition.holds`, and hands the survivors to `PrecedencePolicy`.
`DenyOverrides` is the default; `AllowOverrides` and `MostSpecificWins` reach opposite verdicts on
identical grants. `Condition` is where ABAC enters — `ResourceOwner`, `AttributeEquals`,
`BusinessHours`, composed with `AllOf` — and the clock is stamped on the `AccessRequest` so a
time-boxed grant is a unit test. Role cycles are refused at `add_role`, not discovered at check
time.

**What it costs.** A check is O(grants) with no short-circuit: it keeps evaluating after a deny
appears, because the policy decides, and stopping early would break `AllowOverrides` and destroy
the `skipped` trail that makes a denial explainable. A single role write calls `_closure.clear()`,
discarding every role's memo — blunt and correct without argument, the right trade when writes are
rare. And `permissions_of` omits conditional grants, because advertising a button the check would
refuse is worse than greying one out.

## Design patterns

**Strategy** appears twice, at the two axes that genuinely vary. `PrecedencePolicy.decide` takes
the matched grants and produces a verdict; swapping `DenyOverrides` for `AllowOverrides` or
`MostSpecificWins` changes the answer to the identical question, which the demo shows by running
one request through all three. `Condition.holds` is the second: it is the only place a grant can
consult data that is not in the role model, and its five implementations cover ownership, user
attributes, and time without the engine knowing about any of them.

**Composite** is doing two jobs. The role graph is a composite — a role's effective grants are its
own plus its parents', resolved recursively — and `AllOf` composes conditions the same way, so a
grant that needs both a department and a time window carries one condition object rather than a
list field the engine has to interpret.

**Memoisation with explicit invalidation** is the performance pattern. `_role_closure` computes
the transitive grant set for a role once and caches it; every write to the role graph clears the
cache under the same lock that guards the graph. That pairing — cache and invalidation in one
critical section — is the part that is easy to get wrong and the reason both live in the service
rather than on `Role`.

**Value objects and a decision trail.** `Grant`, `Permission`, `ResourceScope`, `Role`, `User` and
`Decision` are all frozen. Mutating a user means replacing it, which is why `assign` builds a new
`User` rather than appending to a list. The upside beyond thread safety is that a `Decision` can
safely hold references to the grants that produced it, which is what makes the explanation
trustworthy rather than a reconstruction.

**Dependency injection of the clock** puts `at` on the request instead of letting `BusinessHours`
read the system time. The demo flips one request between 10:00 and 03:00 UTC and shows the same
grant matching and then failing its condition, instantly and deterministically.

## Key decisions and trade-offs

I chose deny-overrides as the default and made the policy pluggable rather than hard-coding it.
Deny-overrides is the only rule that is safe to reason about under pressure: if any statement says
no, the answer is no, so adding a deny can never accidentally widen access. The cost is that a
broad deny is a blunt instrument — one org-level deny silences every narrow allow beneath it,
which is unintuitive to administrators and is exactly why `MostSpecificWins` exists as an
alternative. I would pick most-specific for a file-sharing product where users expect a per-folder
share to override an inherited restriction, and I would document loudly that specificity ties
resolve to deny.

I chose to scope role assignments rather than to bake scope into permission strings. The
alternative — `document:read:project-alpha` — collapses two dimensions into one and makes
wildcards ambiguous, hierarchical containment a string prefix hack, and the "same role, different
project" case a role explosion. Separating them means `ResourceScope.contains` is the only place
hierarchy is implemented and the same role object is reused everywhere it is held. The cost is
that a check must intersect the assignment scope with the grant scope, which is the `_narrow`
method and the one piece of the model that needs a moment's thought to read.

I chose to put conditions on grants rather than to build a general policy language. A full ABAC
engine with a rule DSL is more expressive and it destroys the property that makes RBAC operable:
you can no longer answer "what can this user do" or "who can do this" without evaluating rules
against every object. With conditions as a slot, the role model stays enumerable, the common case
stays unconditional, and `permissions_of` deliberately reports only unconditional allows — because
promising the UI a permission whose condition might fail is worse than under-reporting. I would
move to a real policy engine when the conditions start referring to more than one object at a
time, which is where this design stops scaling.

I chose to invalidate the entire closure cache on any role write, rather than invalidating the
affected subtree. Roles change a handful of times a day and are read thousands of times a second;
a full clear is one line, is obviously correct, and costs a few recomputations. Targeted
invalidation needs the reverse inheritance graph and gets subtly wrong the moment a role gains a
parent. I would only build it if the role graph were large enough that recomputing a closure were
measurable — which for a few hundred roles it is not.

I chose to return a `Decision` carrying both matched and skipped grants rather than a boolean. The
skipped list is what turns "access denied" into "your editor role is scoped to project alpha and
this document is in project beta," which is the difference between a support ticket and a
self-service answer. It costs a list allocation per check and it is the feature every operator
will thank you for.

I chose direct per-user grants as a first-class concept. They are an anti-pattern in the sense
that a well-run system minimises them, and they are inevitable, so the choice is between an
explicit, auditable field and a proliferation of single-member roles named after people. Making
them explicit means they can be reported on and expired.

## Concurrency and failure modes

The mutable state is the role registry, the user registry and the closure memo, and all three are
guarded by one `RLock`. It is reentrant because `_role_closure` recurses into itself for parent
roles while already holding the lock. A check takes the lock only to resolve the user and flatten
their applicable grants into a list of immutable triples; condition evaluation and precedence
resolution happen outside it, against frozen objects, so a long-running condition cannot block an
administrator. The race that matters is between a role write and a check: if the closure cache
were cleared outside the lock that guards the graph, a check could read a closure computed from a
graph that no longer exists, and the user would get permissions nobody granted. Clearing inside
the same critical section is what prevents it, and the demo runs six checking threads against
twenty live rewrites of the `viewer` role, asserting that every verdict corresponds to some
consistent state of the graph and that the final state grants read.

What still breaks. Nothing here is durable, so a crash loses grants; in reality this service is a
read model over a database and the interesting failure is a stale replica granting access after a
revocation. Revocation latency is the fundamental problem in every authorisation system: a token
or a cached decision issued before a revoke is honoured after it, which is why decisions are not
cached here and why real systems bound token lifetime instead. `with_policy` deliberately shares
the registries and the lock with its parent so two policies see identical data — a copy would
diverge silently, which would be worse, but it does mean a caller holding both objects can be
surprised that administering one administers the other. Conditions can read arbitrary attributes
supplied by the caller, so an endpoint that passes unvalidated request data as resource attributes
has handed the user control of its own ownership check. And `permissions_of` under-reports by
design, which is correct but will confuse anyone who expects it to mirror `check`.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A user holds `editor` at `/org/alpha`, and the `editor` role carries a grant scoped to `/org/beta`. Two scopes are in play and the answer is their intersection — empty, so no access. Implementations that honour only the assignment scope let an alpha editor edit beta; implementations that honour only the grant scope give every alpha editor beta as well. Both pass every test written with global scopes, which is every test written first.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Users hold roles, roles hold permissions, and a check returns the right answer for the simple global case.
- A permission is a resource-action pair with a wildcard rule, and effect is an enum — not a string matched by equality or substring.

### Senior — expected
- Role inheritance is a DAG resolved transitively, memoised, and the memo is cleared inside the same critical section that mutates the graph.
- A role assignment carries a scope, and a check intersects the assignment scope with the grant scope; grants flow down the resource hierarchy and never up.
- Explicit deny exists, precedence is one named pluggable rule with deny-overrides as the default, and default-deny is the posture rather than a fallthrough.
- Every decision returns the grants that matched *and* the grants that were skipped with reasons — explainability is a return value, not logging.

### Staff — differentiators
- Defends the precedence choice rather than asserting it: says that deny-overrides is the only rule safe to reason about under pressure, *and* that one broad deny silencing every narrow allow is why a file-sharing product wants most-specific instead.
- Keeps conditions as a slot on a grant rather than reaching for a general policy DSL, and can say precisely what is lost when you go full ABAC — you can no longer answer "what can this user do" without enumerating every object.
- Notices that `permissions_of` must under-report conditional grants, and that revocation latency, not the check, is the real weakness of every authorisation system.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling permissions as a flat string and matching by equality. Wildcards then become substring
matching, `document:read` accidentally matches `document:read-secret`, and hierarchy is expressed
by naming convention.

Forgetting scope entirely. The model works beautifully in the demo, and then the first customer
with two projects discovers their editor can edit everything.

Implementing role inheritance as a tree, or without cycle detection. A DAG is what people actually
need, and a cycle is a stack overflow at request time instead of an error message at write time.

Resolving conflicts by "last grant wins" or by insertion order. This is unspecifiable behaviour:
the same set of grants produces different answers depending on how they were loaded, and it cannot
be reasoned about by the person clicking the checkbox.

Defaulting to allow when nothing matched. Default deny is the single most important property of an
authorisation system and it must be the code path with the fewest branches.

Caching the final decision instead of the role closure. Decisions depend on the resource and on
conditions, so a decision cache is stale the moment ownership changes, and it is what makes
revocation slow.

Letting the role model absorb rules it cannot express — creating `document-7-deleter` roles, or a
role per customer. The give-away is roles whose names contain identifiers; the fix is scoping and
conditions.

Returning a bare boolean. Six months later there is a screen that has to explain the denial, and
the reason has to be reconstructed by re-running the check with a debugger.

Evaluating conditions before checking the permission and the scope. It is a correctness non-issue
and a performance one: conditions are the expensive part, and they should only run for grants that
have already matched on the cheap axes.

## Follow-up questions

1. **RBAC or ABAC — which is this, and when would you switch?** This is RBAC with an
   attribute-condition seam. RBAC wins on enumerability: you can answer "what can Alice do" and
   "who can approve invoices" from the model alone, which is what auditors and admin UIs need.
   ABAC wins on expressiveness for rules about the object rather than the subject. I keep roles as
   the coarse grain, express object-dependent rules as conditions, and would move to a real policy
   engine when conditions start spanning several objects or need to be authored by non-engineers.
2. **How do you answer "who can delete this document"?** Reverse the query: iterate roles whose
   closure contains a matching allow, then the users assigned those roles at a covering scope. It
   is O(roles + assignments) and it is only answerable because the role model is enumerable —
   which is the concrete argument for keeping RBAC at the core.
3. **How do you handle a permission check on a list endpoint?** You do not check a thousand
   objects one at a time; you translate the grants into a query predicate. That is a different
   problem — authorisation as filtering — and the honest answer is that scope-based grants
   translate into a `WHERE project_id IN (...)` clause while conditions generally do not.
4. **How would you add time-limited grants?** An `expires_at` on `Grant` checked in the same place
   conditions are, or a `NotAfter` condition, which needs no schema change at all. The harder half
   is expiry-driven cache invalidation, which argues for keeping the closure cache free of
   time-dependent data — as it is here, since conditions are evaluated after the closure.
5. **Two services need the same decisions. How do you distribute the policy?** Ship the policy, not
   the decisions: replicate roles and assignments to each service and evaluate locally, versioned
   so a service can report which policy version it decided under. Centralising the check adds a
   network hop to every request and a new outage mode.
6. **How do you prevent privilege escalation through role administration?** Administering roles is
   itself a permission (`role:assign`), and it must be bounded by scope and by the grants the
   administrator already holds — otherwise a project admin grants themselves `*:*`. That "may not
   grant more than you hold" rule is a check inside `assign`, and it is the thing most homegrown
   systems miss.
7. **What is the difference between a role and a group?** A group is a set of users; a role is a
   set of permissions. Conflating them is convenient until you need a group to hold two roles in
   different scopes. Here, `RoleAssignment` on a group object would be the extension, and it slots
   in by making `_applicable` walk group memberships as well.
8. **How would you audit this?** Every `Decision` already carries the matched grant and the source
   role. Log denials always and allows for sensitive permissions, with the policy name, because an
   audit that cannot say which precedence rule was in force cannot be replayed.
9. **A user has fifty roles. Is the check still fast?** Yes — the closure is memoised per role, so
   a check is a scan over the flattened grant list. The number to watch is total grants per user,
   not roles, and when that grows past a few hundred the answer is to index grants by resource
   rather than to scan.

## Complexity

Let `R` be the roles a user holds, `G` the grants in a role's closure, `D` the depth of the role
DAG, and `S` the depth of the resource scope path.

`Permission.implies` and `ResourceScope.contains` are O(1) and O(S) respectively — a tuple prefix
comparison, where S is three or four in practice. `_role_closure` is O(G·D) the first time it runs
for a role, because the deduplicating `not in` scan over a list is linear; it is O(1) on every
subsequent call until a write clears the memo. For roles with hundreds of grants the list scan
should become a set with an insertion-ordered sidecar, which is the one micro-optimisation this
file leaves on the table deliberately.

`check` is O(R·G) to flatten the user's grants plus O(matched) for the precedence policy, with one
condition evaluation per grant that survives the permission and scope filters — which is why those
filters run first. `permissions_of` is the same flatten with a set build.

Writes cost more: `add_role` is O(V + E) for the cycle walk plus an O(1) memo clear that
invalidates every cached closure, so the next few checks pay to rebuild. Since roles change orders
of magnitude less often than checks run, that is the right side of the trade.

Space is O(roles·grants) for the registry, O(users·assignments) for the users, and O(roles·G) for
the memo — all proportional to the configuration, not to the number of objects in the system,
which is the property that makes RBAC scale where per-object ACLs do not.

## Run it

```bash
python3 problems/rbac-permissions/solution.py
```

The demo builds a viewer/editor/admin hierarchy and twelve scenarios on a fake clock. It shows a
scoped viewer reading one project and being refused on another with the scope mismatch printed,
an editor inheriting read without anyone granting it, a wildcard admin reaching a resource nobody
enumerated, and an explicit deny on one document beating an inherited allow while its sibling is
unaffected. It then runs the identical grants through `AllowOverrides` to reach the opposite
verdict and through `MostSpecificWins` to let a document-level allow beat a project-level deny.
The ABAC seam follows: an ownership condition that permits deleting your own document and refuses
someone else's, and a payroll grant that requires both an HR department attribute and business
hours, which the same user fails at 03:00. Finally it raises on an enforced denial, refuses a role
cycle and unknown principals, and runs six checking threads against twenty live role rewrites.
