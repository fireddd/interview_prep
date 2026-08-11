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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
