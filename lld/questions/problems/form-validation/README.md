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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Severity` | Enum: errors block a submission, warnings do not |
| `Violation` | Immutable failure: field, code, parameters, severity |
| `FieldContext` | What a rule sees: its name, its value, and the whole submission |
| `Rule` | Abstract single check with a `blocking` flag |
| `Required` | Blocking presence check; distinguishes absent, null and whitespace |
| `Length` | Minimum and maximum string length |
| `Matches` | Regular expression with a human label for the message |
| `InRange` | Numeric bounds, with a non-numeric violation of its own |
| `OneOf` | Membership in a fixed set |
| `Satisfies` | Arbitrary predicate with a caller-supplied code and severity |
| `AnyOf` | Composite: passes if any wrapped rule passes |
| `Each` | Composite: applies a rule to every element, reporting the failing index |
| `CrossFieldRule` | Abstract check over the whole submission |
| `FieldsMatch` | Two fields must be equal |
| `RequiredIf` | A field becomes mandatory when another holds certain values |
| `AtLeastOneOf` | At least one of a set of fields must be present |
| `FieldValidator` | The per-field chain; runs rules in order, stops on a blocking failure |
| `FormValidator` | Fluent assembly; runs all fields then all cross-field rules |
| `ValidationResult` | Immutable violation set with `ok`, `warnings`, `by_field`, `codes`, `render` |
| `MessageResolver` | Abstract violation-to-text strategy |
| `CatalogResolver` | Locale catalog with field labels, a fallback resolver and miss tracking |
| `CodeResolver` | Stable identifiers for APIs and logs |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one function, first error wins

`validate(data)` walks the fields and returns as soon as something is wrong:
`return "Email is required"`. Every signup form starts here and it is perfectly readable.

**What breaks.** The user fixes the email, resubmits, and is told the password is too short;
fixes that, resubmits, and is told it does not match the confirmation. One bad form becomes five
round trips. The signature can only carry one answer, so this is not a bug to patch.

### V2 — rules as objects, failures accumulated

A `Rule` returns a `Violation` or `None`, a `FieldValidator` runs a list of them, and
`FormValidator` collects everything. `Length(minimum=8)` is written once and reused by signup,
profile and password reset.

**What breaks.** A blank email now reports `required` *and* `malformed` — the form tells the user
their empty box is badly formatted. Meanwhile `weak_password` is advice, not a defect, and there is
nowhere to say so: everything in the list blocks submission equally.

### V3 — the chain carries policy

`Required.blocking = True` ends *that field's* chain and no other, so a blank email reports only
`required` while `plan` still runs. Every other rule treats absence as not-its-job.
`Severity.WARNING` lets `weak_password` appear on an `ok` result. Cross-field rules run last and
skip fields that already failed, so two empty passwords do not also claim they fail to match.

**What breaks.** The `Violation` still holds an English sentence. The French site, the JSON API and
the log line each want different text from the identical failure, and none of them can reword
`must be at least 8 characters (got 5)` after the fact.

### V4 — codes and parameters, rendered later

A `Violation` carries `code` plus `params` and never any prose. `CatalogResolver` renders per
locale with a fallback chain; `CodeResolver` emits `confirm.must_match[other=password]` for the
API.

**What it costs.** Two artifacts must now stay in step. A new rule needs a catalog entry in every
locale, and a gap surfaces at render time rather than at build — French silently falls back for
`not_allowed` and records the miss. A catalog template naming a parameter its code does not emit
raises `KeyError` in front of the user. That is the deliberate price of never freezing text early.

## Design patterns

**Chain of Responsibility** is `FieldValidator.validate`. The rules for a field form an ordered
chain, and the `blocking` flag on `Rule` is what decides whether a failure terminates it. This is a
deliberate variation on the textbook pattern, where the first handler that acts always stops the
chain: here most handlers act *and* pass on, because accumulation is the requirement, and only
precondition rules like `Required` stop. Naming that difference is the point - a candidate who says
"Chain of Responsibility" and then short-circuits on every failure has built a form that reports one
error per submit.

**Composite** is `AnyOf` and `Each`, which are `Rule`s holding `Rule`s. `Each(Length(minimum=2))`
validates every tag in a list with a rule that knows nothing about lists, and `AnyOf` expresses
"either a phone number or an email" without either branch knowing about the other. Because the
composites implement the same interface, they nest: `Each(AnyOf(...))` is valid and needed nowhere
in the code, which is how you know the abstraction is right.

**Strategy** is `MessageResolver`. `CatalogResolver` and `CodeResolver` consume the same
`Violation` and serve different audiences - a browser rendering French prose and a mobile client
switching on `confirm.must_match`. Locale selection is itself a strategy instance rather than a
parameter, which is why adding a language is constructing a catalog rather than editing anything.

**Builder** in a light form is `FormValidator.field` and `.cross`, which return `self` so a form is
declared as one expression. `field` uses `setdefault`, so calling it twice for the same name extends
that field's chain rather than replacing it - which is what lets a base form be extended by a
caller.

**Null Object** in effect is `_is_blank` plus the convention that every non-`Required` rule returns
`None` for a blank value. Without it, every rule needs its own presence check and optional fields
become impossible to express.

## Key decisions and trade-offs

I chose accumulate-by-default with an explicit `blocking` flag over fail-fast. Fail-fast is simpler
and produces a worse product: users abandon forms that reveal one problem at a time. The flag is the
minimum machinery that also avoids nonsense output, and it lives on the rule rather than on the
field because whether a failure invalidates later checks is a property of the check - `Required`
always blocks, `Length` never does. The alternative, letting the field declare where to stop, puts
the same knowledge in every field definition and lets them disagree.

I chose codes plus parameters over rendered messages, and I would not flip on this for any product
with more than one client. The cost is real: every code needs a catalog entry, a missing entry is a
runtime miss rather than a compile error, and message templates are stringly typed against parameter
names. The mitigations are the fallback chain - French falls back to English falls back to rendering
the code - and `CatalogResolver.misses`, which turns silent gaps into something a test or a metric
can assert on. A monolingual internal tool could reasonably hard-code strings; anything user-facing
cannot.

I chose to run cross-field rules after the per-field pass and to suppress a cross-field violation
when its target field already failed. Running them first would mean comparing values that may be
absent or malformed. Suppressing is the interesting half: without it, an empty password produces
both `required` and `must_match`, and the second is not actionable. The trade-off is that a user
fixing the first error may then see a new one they were not warned about - a second round trip in
exactly the case where the first message made the second inevitable. I think that is the right
side of the trade, and I would revisit it if a form had cross-field rules that were genuinely
independent of the fields' own validity.

I chose a `MISSING` sentinel distinct from `None` and from `""`. Three states matter and collapsing
them causes real bugs: a field absent from the payload (the client did not send it), present and
null (the user cleared it), and present and empty (the user typed spaces). A PATCH endpoint must
treat the first as "leave alone" and the second as "set to null", and a validator that cannot tell
them apart makes that impossible to express.

I chose severity on the violation over a separate warnings channel. `ok` ignores warnings and
`warnings` filters them, so the caller gets both a decision and the detail from one object. The
alternative - a second list on the result - duplicates every accessor and makes it easy to build a
result where a violation appears in neither. The cost is that `Rule` implementations must remember
to set severity, which is why `Satisfies` takes it as a constructor argument rather than defaulting
silently.

## Concurrency and failure modes

There is no shared mutable state on the validation path, which is the design's most useful
property. `FormValidator`, `FieldValidator` and every `Rule` are configured once and only read
during `validate`, so a single form object serves every request thread with no locking. `Violation`
and `ValidationResult` are frozen. The one exception is `CatalogResolver.misses`, which appends
during rendering - it is diagnostic state, and in a threaded server it should be a counter metric
rather than a list, or the resolver should be per-request.

The failure modes are mostly about message rendering, because that is the only place a string
template meets a parameter dictionary. A catalog entry referencing `{maximum}` for a code that only
supplies `{minimum}` raises `KeyError` at render time - the code is correct and the message is
broken, and it surfaces on the user's screen rather than in a test. Two defences apply: a startup
check that every catalog template's placeholders are a subset of what its code emits, and a render
that catches formatting errors and degrades to the code. This implementation does neither and it is
the first thing I would add.

Rules themselves are defended by contract rather than by mechanism: `Rule.check` must not raise,
because one bad rule would abort the whole submission and report nothing. `InRange` demonstrates
the discipline by catching the conversion failure and turning it into a `not_a_number` violation.
A production engine would additionally wrap each rule call, so a third-party rule that throws
becomes an internal-error violation on that field instead of a 500.

The remaining gap is unvalidated input: a field present in the submission with no `FieldValidator`
is silently ignored. That is right for a form and wrong for an API, where an unexpected key often
means a typo'd field name that will be silently dropped. A strict mode that reports unknown keys is
a small addition and worth naming.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The conditional and cross-field pair. `seats` is required only when `plan`
> is `team` — so a rule that sees only one field's value cannot express it, and a rule that runs
> before the per-field pass compares values that may be absent or malformed. Worse, an empty
> password happily produces both `required` and `must_match`, and the second is noise the user
> cannot act on. Deciding *when* cross-field rules run and *which* of their violations to suppress
> is the whole question, and every happy-path demo skips it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Every field is checked and all the failures come back from one call, not the first one.
- A rule is an object with a `check` method, not a branch in a `validate_signup` function, and a violation is a value object rather than a string in a list.

### Senior — expected
- Rules accumulate by default and only precondition rules terminate the chain — and the terminate/accumulate decision lives on the rule, not on the field, so two fields cannot disagree about what `Required` means.
- Cross-field rules are a separate type that sees the whole submission and nominates the field to report against, so the UI knows where to put the message.
- Violations carry a code plus parameters; no rule anywhere produces a sentence.
- Composites (`AnyOf`, `Each`) implement the rule interface, so "every tag is 2–12 characters" reuses a length rule that knows nothing about lists.

### Staff — differentiators
- Insists that absent, null and empty-string are three distinct states, and can name the endpoint that breaks when they are collapsed.
- Spots that suppression keyed on the *reported* field is a heuristic, not a dependency model, and says what it does and does not cover.
- Names the failure the design imports: a catalog template referencing a parameter its code never emits fails at render time in front of a user, and proposes the startup check that would catch it.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Returning a rendered English string from the rule. It is the single most common mistake and it is
unrecoverable without rewriting every rule, because the parameters have been baked into prose.

Fail-fast on the first violation. It passes every test and produces a form users hate.

Short-circuiting the whole form on a blocking failure rather than just that field. An empty email
should not stop the password from being checked.

Putting the "is it blank" check in every rule inconsistently, so some optional fields report
`too_short` for an empty value and others do not. One helper, applied by convention, in every rule.

Implementing cross-field rules as a special case inside a field's rule list, reaching into
`ctx.data`. It works, and the violation ends up attached to whichever field happened to host the
rule, which is rarely the field the user needs to fix.

Treating absent and empty as the same thing, then discovering that PATCH semantics are impossible.

Comparing password and confirmation before checking that either is present, so an empty form
reports a mismatch.

Building the validator per request. These objects are immutable configuration; constructing a
compiled regex per submission is pure waste.

Letting warnings block submission, or dropping them from the result entirely. Both defeat the point
of having a severity.

## Follow-up questions

1. **How would you add an async rule like "is this email already taken"?** Split the rule
   interface: synchronous rules run first and cheaply, and only if a field passes them does an
   async pass run the I/O-backed rules, concurrently across fields. Never interleave them - a
   database round trip for a malformed email is wasted.
2. **How would you validate nested objects and arrays of objects?** `Each` already handles a list
   of scalars; for objects, add a rule that holds a `FormValidator` and re-labels the child
   violations with a dotted path (`addresses[1].postcode`). The result type stays flat, which is
   what a UI wants.
3. **How would you define forms in JSON so non-engineers can edit them?** A registry mapping rule
   names to constructors, and a loader that builds `FormValidator` from a document. The rules are
   already data-shaped dataclasses, so this is a factory, not a redesign.
4. **How do you keep locale catalogs from drifting?** A test that walks every rule's possible codes
   and asserts each locale has a template whose placeholders match the parameters that code emits.
   `CatalogResolver.misses` gives the runtime half of the same check.
5. **How would you share the same rules between the browser and the server?** Serialise the form
   definition rather than the code, and implement the small rule set twice against one shared
   catalog of codes. The codes are the contract, which is another argument for not rendering in
   rules.
6. **How would you handle pluralisation - "1 character" versus "8 characters"?** The catalog entry
   becomes a set of plural forms selected by a CLDR category derived from a numeric parameter. This
   is where a real i18n library earns its place and a hand-rolled `str.format` stops being enough.
7. **What if a rule needs to know the user's country or subscription tier?** Widen `FieldContext`
   with an environment mapping distinct from the submission data, so rules can read policy without
   the caller smuggling it in as a hidden form field.
8. **How would you report violations to an API client?** `CodeResolver` is the sketch: a stable
   `field.code` identifier plus the parameters as structured data, so the client renders its own
   text. Never send the server's prose to a client that has its own locale.

## Complexity

`validate` is O(sum over fields of rules run) plus O(cross-field rules). Each rule is O(1) except
`Length` and `Matches`, which are O(value length), and `Each`, which is O(elements * inner rule).
With f fields and r rules per field the whole pass is O(f * r) checks, and the blocking flag reduces
that in the common case where a required field is empty.

Grouping by field is O(v) in the violation count, and rendering is O(v) template formats. Building a
`FormValidator` is O(total rules), paid once at startup - which matters because `Matches` compiles
its regex in `__post_init__` rather than per call.

Space is O(total rules) for the configuration, O(v) for the result, and O(codes * locales) for the
catalogs. Nothing here grows with the number of concurrent requests, which is the practical
consequence of the validators being immutable.

## Run it

```bash
python3 problems/form-validation/solution.py
```

The demo declares one signup form with seven fields, three cross-field rules and a warning-severity
password check. It validates a good submission, then a bad one that produces seven violations in a
single pass, shows a blank email reporting only `required` while other fields still run, triggers a
password mismatch and a conditionally required `seats` field, proves the mismatch rule stays silent
when the password itself is missing, shows a warning that does not block, renders the same violation
in English, French and as an API code, falls back gracefully when French is missing an entry, and
finishes by reporting the index of the bad element in a list field.
