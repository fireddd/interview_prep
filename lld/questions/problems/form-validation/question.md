# Form Validation Engine

> Build the engine behind a signup form: composable rules per field, a chain that knows when to
> stop, rules that span fields, every failure accumulated, and messages that can be translated.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/form-validation)

## Problem


The requirement sounds trivial until you write the second form. Validate a signup submission:
email present and well formed, password at least eight characters, confirmation matching, age at
least thirteen, plan one of a fixed set, seats required only when the plan is a team plan. Now
render it in French, return machine-readable codes to the mobile client, and let the growth team
add a rule next week without touching the engine.

Three things make it more than an if-chain. The first is accumulation: a form that reports one
error at a time forces the user through a round trip per mistake, so validation must run
everything and collect. But not blindly - if the email is empty, telling the user it is also badly
formatted is noise. So the per-field rules form a chain where most rules accumulate and a few,
the ones that establish a precondition, terminate it. Getting that distinction right is the
difference between a helpful form and an infuriating one.

The second is that messages must not be strings produced by rules. The moment `MinLength` returns
`"Password must be at least 8 characters"`, the engine has hard-coded a language, a field label
and a tone of voice. What a rule knows is a code and its parameters - `too_short`,
`minimum=8, actual=5` - and rendering happens later, against a catalog chosen by the request's
locale, or not at all if the caller is an API client that wants the code.

The third is cross-field rules. `confirm` matching `password` is not a property of either field; it
is a property of the submission. It needs its own rule type, run after the per-field pass, and it
needs a policy for what happens when the fields it compares have already failed - because
"passwords must match" on top of "password is required" is the same noise problem in a different
place.

## Requirements


### Functional

1. Rules are small, independent objects that map a field value to zero or one violation.
2. Rules compose: a field carries an ordered list, and combinators wrap rules to express "any of
   these" and "every element of this list".
3. Each field's rules run as a chain; a blocking rule that fails ends that field's chain and no
   other's.
4. Violations from every field accumulate into one result, so a submission is validated once.
5. Cross-field rules see the whole submission and report against a nominated field so the UI can
   place the message.
6. A cross-field rule stays silent when the field it would report on already failed on its own.
7. Violations carry a code and parameters, never rendered text.
8. Messages resolve through a swappable resolver: a locale catalog with fallback, or raw codes for
   machine consumers.
9. Violations have a severity, and warnings do not make a submission invalid.
10. A missing catalog entry falls back rather than raising.

### Non-functional

Validation is a pure function of the submission: no I/O, no shared state, no ordering
dependencies between fields, so the same input always produces the same violations in the same
order. Because there is no mutable state, validators are safe to build once at startup and share
across every request thread. Adding a rule must not require editing the engine, and adding a locale
must not require editing a rule.

### Out of scope

Type coercion and deserialisation - values arrive already parsed, and a validation engine that
also parses is two responsibilities. Also out: asynchronous or I/O-backed rules such as "is this
email already registered", which need a different execution model; conditional field visibility;
schema definition from JSON or decorators; pluralisation and gender agreement in messages, which
real i18n requires; and sanitisation, which is a transformation rather than a check.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `FormValidator().field(name, *rules)` / `.cross(*rules)`
Declaration, done once at startup. Both return `self`.
- **Guarantees** `field` **extends** an existing chain rather than replacing it. Calling
  `field("email", ...)` twice appends, which is what lets a shared base form be specialised by a
  caller without a copy.
- **Guarantees** the assembled validator holds no mutable state and performs no I/O, so one
  instance is safe to share across every request thread with no locking. This is the property that
  makes rules synchronous-only: an "is this email already registered" check does not fit here.

### `validate(data) -> ValidationResult`
A pure function of the submission. Never raises — a rule that cannot decide returns a violation
instead (a non-numeric age becomes `not_a_number`, not a `TypeError`).
- **Guarantees accumulation, not fail-fast.** Every field is checked; the caller gets the whole
  picture from one submission, not one error per round trip.
- **Guarantees** a blocking failure ends **that field's** chain and no other's. `Required` blocks,
  so an empty email is reported as required and not additionally as malformed.
- **Guarantees ordering is deterministic**: fields in declaration order, rules within a field in
  chain order, then cross-field rules in registration order. The same input always produces the
  same violations in the same sequence, which is what makes result assertions worth writing.
- **Guarantees** cross-field rules run **after** the whole per-field pass, so they never compare
  values that a field-level rule has already rejected as absent or malformed.
- **Guarantees** the caller may distinguish three states of a value: absent from the payload,
  present and null, present and empty. They are not collapsed — a PATCH endpoint needs "leave
  alone" and "set to null" to be different things.
- **Silently ignores** any key in `data` with no declared field. There is no unknown-key
  violation, which is right for a browser form and wrong for a strict API.

### Cross-field suppression — read this one carefully
A cross-field violation is dropped when **the field it is reported against** already failed — not
when the fields it compares failed. `FieldsMatch("password", "confirm")` reports on `confirm`, so
it is suppressed by a failure on `confirm` and *not* by a failure on `password`. The rule keeps
"passwords must match" off the screen of a user who was told the confirmation is empty; it does
not promise to suppress every downstream consequence of an upstream failure. Callers building new
cross-field rules choose the reporting field, and that choice decides the suppression behaviour.

### `ValidationResult`
Frozen, and the whole answer for one submission.
- `ok` is **false only for errors**. A submission carrying nothing but warnings is valid, and the
  warnings are still there to show.
- `by_field()` and `codes()` return fresh structures; mutating them changes nothing.
- **Violations carry a code and parameters, never rendered text.** `too_short` with
  `minimum=8, actual=5` is the payload; the sentence is somebody else's job. This is the constraint
  the whole design exists to preserve.

### `result.render(resolver) -> list[str]`
- **Guarantees** a missing catalog entry **falls back** rather than raising: locale, then fallback
  locale, then a last-resort rendering of the raw code. Misses are recorded so a test or a metric
  can catch them.
- **Raises** `KeyError` if a catalog template references a parameter its code does not emit. This
  is the one place in the API that can throw, and it throws on the user's screen rather than in a
  test — the honest statement of the trade that codes-plus-parameters buys.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
