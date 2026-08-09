# Payment System

> Design the service that takes an order total, moves it through authorisation and capture at one
> of several payment providers, and survives duplicate requests, flaky networks and refunds.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/payment-system)

## Problem

You are building the payment orchestrator that sits between a merchant's checkout and a set of
payment service providers. Checkout calls you with an amount, a tokenised instrument and an order
reference; you decide which provider to use, authorise the money, capture it when the goods ship,
and refund some or all of it when the customer changes their mind. The merchant's finance team
reconciles against you, not against the providers, so your record of what happened is the record.

What makes it non-trivial is that almost nothing here is a pure function. The network between you
and the provider drops responses, so the same charge can arrive twice and you must not bill the
customer twice. Providers disagree about vocabulary: one returns `{"status": "declined"}`, another
returns ISO code `51`, and only some failures are worth retrying — retrying a decline is at best
noise and at worst a fraud signal. Money moves in stages rather than atomically: an authorisation
is a promise, a capture is the actual movement, and a refund is a third transfer that can only be
as large as what you captured. And downstream systems learn about all of this through webhooks,
which means you own delivery semantics for consumers you do not control.

The interviewer is mostly probing three things: whether you model the payment lifecycle as an
explicit state machine rather than a pile of booleans, whether you make replays safe with
idempotency keys instead of hoping, and whether you keep provider quirks behind an adapter so that
adding a fourth PSP is a new file rather than a new `if` in your core.

## Requirements

### Functional

1. Authorise a payment for a given amount, currency and instrument token, returning a payment
   whose status is `authorised` or `failed`.
2. Capture an authorised payment, in full or for less than the authorised amount.
3. Refund a captured payment, partially or fully, never exceeding the captured total.
4. Enforce a payment state machine: only legal transitions are permitted, and terminal states
   (`refunded`, `failed`, `voided`) accept no further transitions.
5. Accept an idempotency key per authorisation. Replaying the key with the same body returns the
   original payment without touching the provider; replaying with a different body is an error.
6. Route a payment to a provider based on the instrument, with a default, and normalise every
   provider's response into a single result type.
7. Retry provider calls that fail with a retryable code, with exponential backoff and a cap; never
   retry a decline.
8. Publish lifecycle events (`payment.authorised`, `payment.captured`, `payment.refunded`,
   `payment.failed`) to subscribers, retry failed deliveries, and dead-letter what still fails.

### Non-functional

All money is exact: integer minor units, no floating point anywhere in the value chain. State
mutation is thread safe under concurrent requests for the same payment. Provider I/O happens
outside the service lock, so one slow PSP cannot stall refunds for unrelated payments. Webhook
delivery is isolated: a subscriber that raises must not fail the payment or block other
subscribers. Everything is deterministic under test — the clock and the sleep function are
injected.

### Out of scope

Persistence and crash recovery (the store is an in-memory dict), PCI scope and card data handling
(instruments arrive already tokenised), fraud scoring, currency conversion and multi-currency
settlement, three-domain-secure and other issuer challenge flows, payouts to merchants,
chargeback and dispute lifecycle, and the HTTP layer itself.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount as integer minor units plus a currency; refuses cross-currency arithmetic. |
| `PaymentStatus` | The closed set of lifecycle states. |
| `Payment` | The unit of work: totals, provider reference, history, and its own legal transitions. |
| `GatewayResult` | Provider-neutral outcome: ok, reference, code, whether it is worth retrying. |
| `PaymentGateway` | Abstract provider port with `authorise`, `capture`, `refund`. |
| `AcmeGateway` | Adapter over a dict-and-string-status vendor SDK. |
| `LegacyBankGateway` | Adapter over a numeric-ISO-code vendor SDK. |
| `GatewayRouter` | Chooses a gateway from the instrument token prefix, with a default. |
| `RetryPolicy` | Backoff strategy for retryable gateway results; injectable sleep. |
| `PaymentEvent` | Immutable lifecycle event carried to subscribers. |
| `WebhookSubscriber` | Abstract delivery target. |
| `RecordingSubscriber` | In-process subscriber used for projections and tests. |
| `FlakyMerchantEndpoint` | Subscriber that fails its first N deliveries, to exercise retry. |
| `WebhookDispatcher` | Fan-out with per-subscriber isolation, retry and a dead-letter queue. |
| `IdempotencyStore` | Atomic first-writer-wins claim of an idempotency key plus body fingerprint. |
| `PaymentService` | Orchestrator: claims the key, routes, retries, transitions, emits events. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Money crosses this boundary as `Money(minor: int, currency: str)` and nothing else. The
constructor **rejects `float`** with a `TypeError` rather than rounding it, and refuses arithmetic
between currencies. Every amount you pass in and every total you read back is an exact whole
number of minor units; there is no rounding step anywhere in authorise, capture or refund, so
`captured` and `refunded` are sums of the amounts you supplied, not approximations of them.

### `authorise(amount: Money, token: str, idempotency_key: str) -> Payment`
- **Caller must** supply a key that is stable across its own retries, and resend the *same*
  `(minor, currency, token)` triple under that key. The fingerprint is those three fields only.
- **Guarantees** the gateway is asked to authorise **at most once per key**. A replay with a
  matching fingerprint returns the original payment and performs no provider I/O and no state
  change.
- **Snapshot vs live, and the sharp edge:** the returned `Payment` is the live object, not a copy,
  and a replay that arrives while the first call is still inside the gateway returns it in
  `INITIATED`. A returned payment is therefore **not** proof of authorisation — read `status`. Do
  not check-then-act on `status` either; capture the result of `capture` instead.
- **Raises** `IdempotencyConflictError` when the key is reused with a different body: the second
  request is rejected outright, nothing is written for it, and the first payment is untouched.
  `GatewayDeclinedError` for a terminal decline and `GatewayUnavailableError` when the retry
  budget is exhausted on a retryable code. Both leave the payment in `FAILED` with
  `failure_reason` set and both emit `payment.failed`. They are deliberately distinct: a decline
  must never be retried by the caller, an unavailability may be — with a **new** key, since the
  old one is now bound to a failed payment.

### `capture(payment_id: str, amount: Money | None = None) -> Payment`
- **Caller must** hold an `AUTHORISED` payment. Omitting `amount` captures the full authorised
  total.
- **Guarantees** the running captured total never exceeds the authorised amount, and the check is
  integer comparison — repeated partial captures sum to exactly the authorised figure with no
  residue.
- **Atomicity:** an over-capture is refused *before* any provider call, so a rejected capture
  costs nothing and moves no money.
- **Raises** `InvalidTransitionError` if the payment is not capturable, `PaymentError` on
  over-capture, `GatewayDeclinedError` if the provider refuses.

### `refund(payment_id: str, amount: Money) -> Payment`
- **Guarantees** the sum of refunds never exceeds the sum of captures, in exact minor units. A
  full refund of N partial captures returns exactly what was taken — there is no residual cent
  either way.
- **Atomicity:** `RefundExceedsCaptureError` is raised locally, before the gateway is contacted;
  the payment's status and totals are unchanged.
- **Raises** `RefundExceedsCaptureError`, `GatewayDeclinedError`.

### Read-only views

`get(payment_id) -> Payment` raises `UnknownPaymentError`. It returns the **live** payment, whose
`history` is append-only: entries are added, never rewritten, so a caller holding one from an
earlier call will see later transitions appear in it. Treat the object as a subscription to the
payment, not as a snapshot; if you need a stable view, copy the fields you care about.

Lifecycle events (`payment.authorised`, `payment.captured`, `payment.refunded`,
`payment.failed`) are delivered **at-least-once and in-process only**. A subscriber that raises is
retried and then dead-lettered; it can neither fail the payment nor block another subscriber. The
event is emitted *after* the status change, so a crash in between loses it — subscribers must
tolerate a missing event, not treat the stream as complete.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a float amount and a direct SDK call

`charge(49.99, "tok_visa_4242")` calls the vendor and keeps `amount`, `captured` and `refunded` as
floats.

**What breaks.** A $49.99 capture refunded as 19.99 + 20.00 + 10.00 leaves `3.55e-15` outstanding,
so `refundable` stays positive and the payment never reaches `REFUNDED`. Split it 16.66 + 16.66 +
16.67 and the residue is *negative* — you refunded more than you captured and the guard let it
through. Money becomes an integer count of minor units, `Money(4999)`, and the constructor rejects
a float.

### V2 — integer minor units, status as a field

`Money` holds `minor` plus a currency and refuses to mix them; `Payment` carries a `status` checked
with an `if` at each call site.

**What breaks.** The checks are scattered, so every new path must remember all of them. A declined
payment sits at `FAILED` and nothing stops `capture` moving it to `CAPTURED`; a retried webhook
captures twice. Nothing states which moves exist.

### V3 — one transition table, totals that only accumulate

`_LEGAL_TRANSITIONS` is the whole legality rule, and `transition_to` appends to `history` rather
than overwriting it. `apply_refund` adds to `refunded` and derives `refundable = captured -
refunded`, so a correction is a new refund and never an edit of the capture — which is why
`PARTIALLY_REFUNDED` versus `REFUNDED` falls out of the arithmetic.

**What breaks.** The vendors. Acme answers `{"status": "try_again"}`, the bank answers `(91,
handle)`, and a client whose HTTP layer retries a POST charges the card twice.

### V4 — vendors behind an adapter, replays behind a key

`PaymentGateway` normalises every vendor to `GatewayResult`; `GatewayRouter` picks by token prefix;
`RetryPolicy` backs off only on `retryable`; `IdempotencyStore.claim` lets the first writer for a
key win, so a replayed authorise returns the same `Payment` after one gateway call.

**What it costs.** The caller must invent the key and the store keeps it forever, and the same key
with a different amount is a conflict rather than a quiet replay. Gateway I/O runs outside the lock
so a slow PSP cannot stall unrelated refunds — which means a capture that succeeds at the vendor
and crashes before `apply_capture` leaves the two ledgers disagreeing. Reconciliation is named
here, not built.

## Design patterns

**Adapter** is the load-bearing one. `AcmeGateway` and `LegacyBankGateway` wrap two fake vendor
SDKs with deliberately incompatible shapes — one hands back a dict with a status string, the other
a `(code, handle)` tuple — and both produce `GatewayResult`. `PaymentService` therefore contains
zero vendor vocabulary, and "we are adding Adyen next quarter" is one new class.

**State machine** lives in `_LEGAL_TRANSITIONS`, a table from status to the frozenset of statuses
reachable from it, consulted by `Payment.transition_to`. Keeping legality in data rather than in
scattered `if` statements means adding a `disputed` state is a table edit, and it makes the illegal
transition test a one-liner.

**Strategy** appears twice. `RetryPolicy` encapsulates how many attempts and how long to wait, with
`sleep` injected so the demo never actually sleeps; a different policy (jittered, circuit-broken)
is a drop-in. `GatewayRouter` is the routing strategy, currently prefix matching, and could become
least-cost or health-aware routing without any caller changing.

**Observer** is `WebhookDispatcher` plus `WebhookSubscriber`. The payment flow calls `_emit` and
does not know or care who is listening, which is exactly what you want when the listener list is
merchant-configured. The dispatcher owns the delivery semantics — retry, then dead-letter — so no
subscriber can take the payment down with it.

**Value object** is `Money`: frozen, slotted, arithmetic-closed, and hostile to floats. Making the
constructor reject non-`int` turns a whole class of rounding bugs into a `TypeError` at the point
of entry.

## Key decisions and trade-offs

I chose integer minor units over `Decimal` because every amount in this system is a whole number
of cents that arrives from and returns to a provider API in cents, so the storage type and the
wire type match exactly and no quantisation policy is needed. I would flip to `Decimal` the moment
the domain grows sub-cent quantities — per-unit pricing, FX rates, interest accrual — where I need
a defined rounding mode rather than integer truncation. What I would not do under any circumstance
is use `float`: `0.1 + 0.2 != 0.3` is not a rounding inconvenience, it is a reconciliation ticket.

I chose a claim-then-call idempotency design over a check-then-call one because the check-then-call
version has a race the size of a network round trip. `IdempotencyStore.claim` atomically inserts
under a lock and returns `(payment_id, created)`; only the winner talks to the provider. The cost
is that a crash between claim and provider response leaves a payment stuck in `initiated`, which I
would resolve with a reconciliation sweep that queries the provider by idempotency key. I would
flip to a database unique constraint on the key column the moment this runs on more than one node,
because an in-process lock protects exactly one process.

I chose to hold the service lock only around state mutation and to make the provider call outside
it. Holding a lock across a five-second gateway timeout would serialise every unrelated payment in
the process, which is the classic way a payment service falls over under load. The trade-off is a
window where a payment exists in `initiated` while its gateway call is in flight, so concurrent
operations on that same payment must tolerate seeing it. If I needed strict per-payment
serialisation I would add a striped lock keyed by payment id rather than widen the global one.

I chose to distinguish retryable from terminal failures at the adapter boundary rather than in the
orchestrator. Only the adapter knows that Acme's `try_again` and the bank's `91` mean the same
thing; `RetryPolicy` just reads a boolean. This keeps the retry logic vendor-agnostic and testable.
The risk is an adapter mislabelling a decline as retryable and hammering an issuer, which is why in
production I would put a circuit breaker per gateway in front of `RetryPolicy`.

I chose an in-process dispatcher with a dead-letter list over a real queue because the interview
question is about semantics, not infrastructure. The semantics I am defending are at-least-once
delivery with subscriber isolation. In production this becomes an outbox table written in the same
transaction as the status change, drained by a separate worker — which is the only way to avoid the
window where the payment is captured but the event was lost.

## Concurrency and failure modes

The real race is two concurrent authorisations with the same idempotency key, which is precisely
what happens when a mobile client retries on a flaky connection. `IdempotencyStore.claim` resolves
it: the insert is under a lock, exactly one caller sees `created=True`, and the loser gets the
winner's payment id back. A second race is concurrent capture and refund of the same payment;
`Payment.transition_to` is called under the service `RLock`, so one of them observes the other's
status and fails the legality check rather than double-spending.

What still breaks. A crash between claiming the key and receiving the provider response leaves an
orphan in `initiated` with money possibly authorised at the provider — only an out-of-band
reconciliation against the provider's own idempotency lookup fixes that, and the code here does not
do it. A provider that returns a retryable error *after* successfully authorising causes a
duplicate authorisation on retry, which is why the idempotency key must also be passed to the
gateway in production, not just held locally. Webhook delivery is best-effort in-process, so a
crash after `transition_to` but before `publish` silently loses the event. And the dead-letter
queue is an unbounded in-memory list: a permanently broken subscriber grows it without limit, which
in production wants a cap plus alerting.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A mobile client on a bad connection fires the same authorisation twice; the
> second request lands while the first is still blocked inside the gateway call. Exactly one card
> charge may happen, both callers must end up pointed at the same payment, and the replay that
> arrives mid-flight must not be handed a payment it will mistake for authorised.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Authorise, capture and refund work end to end and money is integer minor units — a `float`
  amount anywhere in the value chain is an automatic fail, not a rounding nit.
- Status is a `PaymentStatus` enum with a transition table, not `is_captured` / `is_refunded`
  booleans that can both be true.

### Senior — expected

- The idempotency key is claimed atomically *before* the provider call, so the effect is
  deduplicated rather than the response body being cached after the fact.
- The provider round trip happens **outside** the service lock, and the candidate can say why:
  holding a lock across a five-second PSP timeout serialises every unrelated payment.
- Retryable and terminal failures are separated at the adapter, so a decline is never retried and
  the orchestrator carries no vendor vocabulary.
- Refunds are validated against the captured total, not the authorised total, and the check runs
  before the gateway call so a rejected refund writes nothing.

### Staff — differentiators

- Names the window the design does *not* close: a crash between claiming the key and receiving the
  provider response leaves a payment in `INITIATED` with money possibly authorised upstream, and
  says out loud that only reconciliation against the provider's own key lookup fixes it.
- Observes that holding the key locally is insufficient — the key must be forwarded to the PSP, or
  a retry after a post-authorisation timeout double-charges.
- States that in-process webhook emission after the status change is a lost-event window, and
  reaches for an outbox written in the same transaction rather than claiming exactly-once.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling status as a set of booleans (`is_captured`, `is_refunded`) instead of an enum plus a
transition table. It looks harmless until you have a payment that is somehow both refunded and
failed and nobody can say which write happened last.

Collapsing authorise and capture into one `charge` operation. Real commerce needs the gap — you
authorise at checkout and capture at shipment, and the two amounts differ for partial shipments.
Candidates who collapse them cannot answer the partial-capture follow-up at all.

Treating idempotency as deduplication of the response rather than of the *effect*. Caching the
response body without preventing the second provider call is not idempotency, it just hides the
duplicate charge from the caller.

Retrying every failure. A decline is deterministic; retrying it burns issuer goodwill and, on some
networks, trips velocity-based fraud rules. The retryable/terminal distinction has to be explicit.

Doing money arithmetic in floats, or worse, in floats-that-get-rounded-at-the-end. Refund
`0.1 + 0.2` three times against a `0.3` capture and watch the residual appear.

Letting a webhook subscriber's exception escape into the payment flow. The payment succeeded; a
merchant's broken endpoint must not turn that into a 500 to checkout.

## Follow-up questions

1. **How do you handle a provider that times out after actually authorising?** Pass the idempotency
   key through to the provider so the retry is deduplicated on their side too, and add a
   reconciliation job that queries the provider by key for any payment stuck in `initiated`.
2. **How would you add partial captures against a single authorisation?** `Payment.apply_capture`
   already accumulates into `captured` and validates against `amount`; the change is allowing
   `CAPTURED -> CAPTURED` in the transition table and tracking capture records individually so each
   has its own provider reference for refunding.
3. **What if two PSPs are healthy and one is cheaper?** `GatewayRouter.route` becomes a cost or
   health-based strategy over registered gateways. Nothing else moves — that is the point of having
   routing be a separate object rather than an `if` inside `authorise`.
4. **How do you stop a failing gateway from consuming your whole thread pool?** Wrap each gateway
   in a circuit breaker that opens after N consecutive retryable failures and fails fast while
   open, with a half-open probe. It composes with `RetryPolicy` rather than replacing it.
5. **How do you guarantee the webhook fires exactly once per state change?** You cannot get exactly
   once, so aim for at-least-once plus a consumer-side dedupe key. Write the event to an outbox row
   in the same transaction as the status change and let a separate worker drain it.
6. **How would you support multi-currency?** `Money` already carries a currency and refuses
   cross-currency arithmetic, which is most of the battle. You then need a settlement currency per
   merchant, an FX rate captured at authorisation time and stored on the payment, and a decision
   about who absorbs rate movement between authorisation and capture.
7. **How does the finance team reconcile?** The `history` list on `Payment` is an append-only audit
   of every transition with a note; extend it to carry the provider reference and a timestamp per
   entry and it becomes the reconciliation feed against the provider's settlement file.
8. **What changes when this runs on twenty nodes?** The idempotency lock becomes a unique index or
   a distributed lock, the payment registry becomes a database with row-level locking or optimistic
   versioning on status, and the dispatcher becomes an outbox plus queue.

## Complexity

`authorise`, `capture` and `refund` are all O(1) in local work — a dict lookup, a frozenset
membership test for transition legality, and constant-size money arithmetic — plus the provider
round trip, which dominates wall-clock time and is bounded by `RetryPolicy.max_attempts`.
`GatewayRouter.route` is O(P) in registered prefixes, with P in the single digits; a dict keyed on
an extracted instrument scheme would make it O(1) if that ever mattered. `WebhookDispatcher.publish`
is O(S) in subscribers, each with up to `attempts` deliveries. Space is O(N) payments plus O(K)
idempotency keys plus O(H) transition history entries per payment, all of which want a retention
policy in production; nothing here is unbounded by design except the dead-letter list.

## Run it

```bash
python3 problems/payment-system/solution.py
```

The demo authorises and captures a card payment through the Acme adapter, replays the same
idempotency key to prove the gateway is hit exactly once, rejects the key when the amount changes,
walks a partial then full refund and blocks an over-refund before it reaches the provider, shows a
decline landing in `failed` and the state machine refusing to capture it, retries an ACH
authorisation through two issuer outages with recorded backoff delays, and confirms every webhook
was delivered with nothing dead-lettered.
