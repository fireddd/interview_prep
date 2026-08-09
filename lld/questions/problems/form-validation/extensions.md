# Extensions — Form Validation Engine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

One rule holds throughout, because it is the rule the whole design exists to protect: **no rule
anywhere produces a sentence.** Every extension adds codes and parameters, and every extension
asserts that the catalog can render them.

## Extension 1 — A password policy behind the existing seam *(SDE-1)*

**Ask.** Product wants a real password policy: mix at least three character classes, reject the
top-N leaked passwords, see through `P@ssw0rd`, and refuse a password containing the user's own
email address. Also add a `username` field with a reserved-name list. Change nothing in the core.

**Requirements.**
1. Every addition implements `Rule` or `CrossFieldRule` and is installed through the existing
   `FormValidator.field` / `.cross` builder — which *appends*, so the stock `signup_form()` is
   specialised in place with no copy of `solution.py`.
2. Leetspeak normalisation must not be baked into the blocklist rule. Write the normaliser as a
   composite — a `Rule` holding a `Rule`, in the family of `Each` and `AnyOf` — so the blocklist
   stays a set-membership test that knows nothing about `@` meaning `a`.
3. The composite must forward the inner rule's `blocking` flag. Whether a failure invalidates the
   rest of the chain is a property of the check; wrapping it does not change the check.
4. The same `NotAmong` rule serves the password blocklist and the username reserved-list, with a
   different code each time.

**Contract delta.** None structurally. Three new codes (`too_few_classes`, `banned_value`,
`reserved_name`, `resembles_field`) that a catalog must carry or the resolver degrades to rendering
the raw code. That is the standing cost of codes-plus-parameters, and the demo pays it explicitly
rather than smuggling prose into a rule.

**Why this tier.** The seam is already there and correctly shaped, so the work is recognising it
rather than building it. But the extension is not busywork: adding a cross-field rule walks
straight into the suppression heuristic, and the demo turns up an edge the README does not spell
out. `FormValidator.validate` marks a field as failed if it produced *any* violation —
**warnings included**. So a password carrying only the non-blocking `weak_password` warning
suppresses `resembles_field`: the submission is `ok`, and the user is never told their password
contains their email address. Add one digit, the warning disappears, and the real error surfaces.
The demo asserts both halves. It is arguably a bug in the core; it is not this extension's to fix,
and saying so is the SDE-1-to-Senior boundary in miniature.

Solution: [`extension_1_password_policy.py`](extension_1_password_policy.py)

## Extension 2 — "Is this username taken?" *(Senior)*

**Ask.** Add remote checks — username availability, coupon validity. The answer arrives over the
network, which means it arrives after the user has typed more.

**Requirements.**
1. `Rule` must stay synchronous and pure. The README's contract says the assembled validator
   "performs no I/O, so one instance is safe to share across every request thread with no locking.
   This is the property that makes rules synchronous-only." Do not spend it.
2. A late answer about a value the user has abandoned must never reach the screen.
3. Backtracking to a previously-checked value must not cost a second round trip.
4. `result.ok` must be false while an answer is outstanding.
5. No probe is issued for a field that already failed locally.

**Contract delta.**
- `FormValidator` keeps every guarantee. The new `ValidationSession` has none of them: mutable,
  per-user, not shareable. The split *is* the design.
- A submission is now valid / invalid / **not yet known**, and unknown is reported as an
  ERROR-severity `pending_check`.
- `settle(probe, answer)` returns whether the answer was still current.

**Why this tier.** The timeout is not the hard part; what asynchrony *creates* is. The instinct is
to invalidate in-flight requests when the value changes, which needs cancellation, request
sequence numbers, and a story for the answer that races the cancel. The extension instead keys the
verdict cache by `(field, token)` where the token is *the exact value that was asked about*. That
makes staleness a read-time question: a verdict for a token that is not the field's current token
is simply never consulted, and it is never discarded — so requirement 3 falls out for free instead
of being a second feature.

Two invariants get renegotiated rather than broken. Severity is the sharper one: `pending_check`
must be an ERROR, because as a WARNING `ok` stays true and the submit button lights up while
uniqueness is unknown — the engine's own "warnings do not block" guarantee is exactly what makes
the wrong choice dangerous. And suppression is reused deliberately: these checks report on the
very field they read, so the README's "keyed on the reported field" heuristic is *exact* here
rather than approximate, which is worth saying out loud instead of inheriting by accident.

Solution: [`extension_2_async_checks.py`](extension_2_async_checks.py)

## Extension 3 — The client and the server must agree *(Staff)*

**Ask.** The browser must reject a bad email before the user clicks submit. The server must reject
it again, because a browser is an attacker-controlled runtime. So the rules exist twice. Define
what "agree" means and make it testable.

**Requirements.**
1. The client cannot hold the server's data — the breached-password corpus, the licence table, the
   retired-plan list. The server cannot observe whether the client ran anything.
2. State the shared contract precisely enough that CI can fail on a violation of it.
3. A client that is one version behind is the normal case, not an edge case.
4. The client must be able to display a rejection reason it has never heard of.

**The tension.** `validate` guarantees "same input always produces the same violations in the same
sequence" — and that guarantee is scoped to *one* `FormValidator`. The cross-boundary version of
it, "client and server agree", is not merely unproven; it is **false by construction**, because
the server has rules the client must never have. Sharing a library does not rescue it: a Python
`FormValidator` cannot run in a browser, and even where the language matches, deployment is not
atomic — there is always a window with client N-1 talking to server N.

The resolution is to stop chasing equality and make the disagreement *typed and directional*.
The shared artefact is a declaration plus a **vocabulary**: the codes a `SHARED` spec can emit,
because codes are the only thing that actually crosses the wire. The contract is one-directional
containment over that vocabulary — every shared-vocabulary violation the server produces, the
client produces too. A stricter client is a UX bug; a laxer client is a false accept, where the
user is told they are fine and then rejected, and that is the only condition worth a CI gate.

Two declaration-time checks make it hold rather than merely stating it. A `SHARED` spec must use a
portable kind, so declaring `Satisfies(lambda …)` as shared raises at startup — the escape hatch
that keeps one-off checks out of core is precisely the thing that cannot cross the wire. And a
`SERVER_ONLY` spec must emit codes *outside* the shared vocabulary, or a divergence is
unattributable: a client that failed to run looks identical to a legitimate server-side rejection.

Together those force a release rule, which is the actual deliverable: **a shared rule may only be
loosened. A tightening ships as `SERVER_ONLY` under a new code first, and is promoted to `SHARED`
only once every client carries it.** Expand/contract, for validation. The demo shows both roads —
editing `OneOf` in place produces a false accept the conformance run catches; the disciplined
version passes with the rejection classified as server-only.

Two details are worth the read. The client renders `plan_retired` as `"plan: plan_retired"` via the
`CatalogResolver` fallback chain, and `misses` becomes the metric that says the fleet is stale —
the design had already paid for requirement 4 and nobody had noticed. And the README's sharp edge
resurfaces at the boundary: `FieldsMatch("password", "confirm")` reports on `confirm`, so a
server-only rule failing `password` leaves `must_match` intact on both sides. Swap the arguments so
it reports on `password`, and the server suppresses `must_match` while the client still emits it —
same check, same data, and a cross-boundary divergence created purely by which field the rule
nominates. Argument order in a cross-field rule is a wire-protocol decision.

**Contract delta.** `FormValidator`, `Rule` and `validate` are untouched. What is renegotiated is
the *scope* of the determinism guarantee: a `ValidationResult` is meaningful only relative to a
`(side, schema_version)` pair, the server's is authoritative, and the cross-boundary promise is
downgraded from equality of results to containment on a declared shared vocabulary — plus a
conformance corpus that proves it for a given skew pair.

Solution: [`extension_3_two_sided_contract.py`](extension_3_two_sided_contract.py)
