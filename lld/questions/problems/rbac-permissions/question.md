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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
