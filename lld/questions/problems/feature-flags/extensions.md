# Extensions — Feature Flags

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Semantic-version and scheduled targeting *(SDE-1)*

**Ask.** A mobile client reports `app_version` as a string, and the obvious rule —
`AttributeCondition("app_version", Operator.GREATER_THAN, ("2.9.0",))` — excludes exactly the
cohort it was written for, because string ordering puts `"2.10.0"` below `"2.9.0"`. Add real
semantic-version comparison. While you are in there, add the other rule every launch needs: a flag
armed ahead of time that turns itself on inside a wall-clock window, so nobody has to be awake for
the announcement.

**Requirements.**
1. Full semver ordering: `1.2` means `1.2.0`, build metadata is ignored, a prerelease sorts below
   its release, and numeric prerelease identifiers compare numerically (`alpha.10 > alpha.2`).
2. Unparseable data on either side is a quiet no-match. `"nightly"`, `None`, `210` and a missing
   attribute must never raise — `Condition.matches` promises that and evaluation is on the request
   path.
3. Six comparison operators, and a `describe()` that renders into the existing audit detail string.
4. The schedule rule takes its clock as a constructor argument; no `time.time()` inside evaluation.
5. Both rules compose with existing conditions inside one `TargetingRule` conjunction, with no
   change to `Evaluator`, `Flag`, `FlagStore` or `FeatureFlagClient`.

**Contract delta.** None. `Condition` is already the documented targeting seam and already
specifies both of its obligations — never raise on user data, and render yourself for the audit
trail. One honest limit is asserted rather than hidden: `FeatureFlagClient` invalidates its memo on
*flag updates*, not on the passage of time, so a memoised evaluation of a scheduled rule can outlive
its window. The rule is correct; the cache is time-blind. That fix belongs in the cache, not here.

**Why this tier.** The seam exists, is documented, and takes the new rules without argument. The
work is getting semver ordering actually right — prereleases and numeric identifiers are where
these implementations usually break — and resisting the urge to add an `Operator.SEMVER_GT` to the
core enum, which would drag `AttributeCondition._compare` into version parsing for every flag.

Solution: [`extension_1_semver_targeting.py`](extension_1_semver_targeting.py)

## Extension 2 — The sticky assignment ledger *(Senior)*

**Ask.** `bucket_of` makes a rollout sticky for a *fixed configuration*, and that is not the same
thing as sticky. Reorder the weights of a three-way split, or shrink a losing arm, and users who
were already in an arm are dragged into another one — after their exposure was logged, sometimes
mid-checkout. Make a subject's first assignment durable for the life of the experiment, independent
of later weight edits, without breaking anything that outranks a rollout.

**Requirements.**
1. First contact must agree exactly with the plain hash: the ledger records the split, it does not
   invent a different one.
2. A recorded subject keeps its arm across arbitrary weight edits — including an arm reweighted to
   zero. New subjects follow the new weights.
3. Rotating the flag's salt starts a new generation and re-randomises everyone; generations are
   independent.
4. Everything ahead of the rollout in the evaluation order still wins and must not write to the
   ledger: a disabled flag never reaches it, a failed prerequisite never reaches it, and an
   individual target bypasses it — so removing the target later drops that user into a genuinely
   fresh assignment rather than one the bypass accidentally recorded.
5. Bounded and LRU, with eviction counted. A subject with no bucketing attribute occupies no slot.
6. A recorded index that no longer exists (the flag lost variations) is repaired, not raised —
   `Flag.value_of` would reject it.
7. Concurrent first contact assigns exactly once; evaluation runs outside the client's lock.
8. Works for a rule's rollout as well as the fallthrough, with no branch anywhere.

**Contract delta.** `Rollout.variation_for` stops being a pure function of
`(flag_key, salt, subject, weights)` and becomes a pure function of `(flag_key, salt, subject)`
*plus recorded history*. Three consequences, each stated rather than discovered. **Evaluation now
writes** — idempotently, under the ledger's own lock, because the client evaluates outside its own.
**Weights become a recruiting policy, not a membership policy** — an operator reading `20/30/50` off
the config is reading the intake rate, not the current audience. **Rotating the salt is the reset
button**, and the only supported way to undo stickiness.

**Why this tier.** It introduces durable state that sits *underneath* an existing evaluation order
and must not disturb it. The interesting work is not the ledger; it is enumerating what outranks it
and proving each one still does — the kill switch, the prerequisite, the individual target — plus
the two failure modes that only appear once state is durable: a stored index outliving the variation
it points at, and an LRU eviction quietly costing stickiness. It also stays a zero-core-change
extension by subclassing `Rollout`, which is what `Flag`'s validation and `Evaluator`'s call site
both already accept.

Solution: [`extension_2_sticky_assignments.py`](extension_2_sticky_assignments.py)

## Extension 3 — Request-scoped evaluation *(Staff)*

**Ask.** One page render evaluates `new-checkout` in the header, the cart, the price formatter and
the payment button. A write between the second and third call gives the user half a feature: a
compact header above a legacy cart, a price computed by the new engine and charged by the old one.
Pin the flags for the life of a request so a flag evaluated during that request stays constant.
Then decide what happens when the kill switch is thrown while the request is still in flight.

**Requirements.**
1. Within a scope, repeated evaluations of the same flag return the same value, guaranteed across
   writes — not best-effort like the memo cache, which an update silently invalidates mid-request.
2. An ordinary reconfiguration — new rules, a ramped rollout, a flipped fallthrough — does not
   pierce the pin. Staleness lasts exactly one request; a scope opened afterwards sees the new world.
3. A kill lands inside the request. So does a newly failing prerequisite and a deleted flag.
4. The exception is one-way and monotone: a flag transitions at most once per request, always toward
   its safe value. Re-enabling mid-request does not transition it back, and enabling alone never
   pierces a pin.
5. `hard_pin` refuses even the safe transition for flags where a split answer is worse than a bad
   one, and every deferral is recorded — once per flag, however many components read it.
6. `report()` returns the request's exposures, its overrides and its deferrals for the request log.

**Contract delta.** `RequestScope` mirrors `FeatureFlagClient`'s read API with a promise that is
strictly stronger in one direction and strictly weaker in the other. **Stronger:** constancy is
guaranteed across writes, not merely likely. **Weaker:** a scope's answers may be older than the
client's, since everything but a safety transition reads the snapshot taken when the scope opened.
**The named exception:** disabled, deleted or newly prerequisite-blocked flags transition once,
unless hard-pinned. Scopes are per request and not thread-shared; the client stays fully concurrent.
The extension needs exactly one core change, and says so: a four-line `snapshot_for_scope()`
accessor on the client, which hands out the immutable mapping the client already holds and already
swaps wholesale. It is attached from the extension file rather than edited into `solution.py`.

**The tension.** Both requirements are in the contract and they contradict each other.

*Consistency within a request* is why the memo cache exists at all — an accidental, best-effort
version of this guarantee. Half a feature is worse than either variant of it.

*Immediacy of the kill switch* is why the README calls the off switch the only thing an on-call
engineer should have to reach for, and why the whole delivery story prefers streaming to polling:
polling's staleness window is the flaw. A pinned snapshot reintroduces precisely that window at the
worst possible moment, because the requests in flight during an incident are the requests the kill
was meant to stop. For a websocket session or a batch job, "until the current request ends" is
minutes.

A pin that never breaks means a killed flag keeps serving. A pin that always breaks is not a pin.

**The resolution.** Consistency is the default; the kill switch is the exception; the exception is
one-way. What makes this decidable is the *direction* of the two changes, not their urgency.

A kill can only move a request toward `off_variation`, which is by construction the value the system
ran with before the flag existed — the already-shipped path. A failing prerequisite is the same move
for the same reason, and a deleted flag collapses to the caller's own default. So piercing the pin
for a kill can only downgrade a request from new code to old code, a transition the codebase is
already required to survive because it is what every unflagged request does. The resulting
inconsistency is real but bounded: it is exactly the shape a deploy or a process restart produces.

Turning a flag *on* mid-request has no such property. It moves a request onto a path that assumes
setup the earlier calls never performed, and it buys nothing — nobody pages at 2 a.m. to make a
feature start sooner. So enabling never pierces. Because the override is one-way it is also
monotone: a request observes at most one transition per flag, always toward safety, which bounds the
damage to a single well-understood shape instead of leaving the request open to flapping.

`hard_pin` covers the residual case: an experiment whose exposure already went to the analytics
pipeline, or a payment that must capture on the engine it authorised on. Those flags never move, and
the deferred kill is surfaced in the report — because the failure mode of an escape hatch is that
nobody finds out it was used. A hard pin protects in-flight requests only; it cannot keep a killed
flag alive past their end.

Solution: [`extension_3_request_scope.py`](extension_3_request_scope.py)
