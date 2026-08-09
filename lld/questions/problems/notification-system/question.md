# Notification System

> Email, SMS and push behind one interface, with the user's preferences, their sleep schedule and
> a retry queue standing between the event and the send.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/notification-system)

## Problem


Something happened in your product — an order shipped, a payment failed, someone signed in from a
new city — and a user has to hear about it. That sentence hides most of the design. Which channel:
email, SMS, push, all three? Rendered how, given that the email can be a paragraph and the SMS has
to fit in 160 characters? Is this user awake? Have you already sent them four notifications this
hour? And when the SMS gateway returns a 503, what exactly happens next?

The interviewer is looking for a pipeline where each of those questions is a separate,
independently testable stage, and for the transport to be a plug rather than a branch. The naive
version is a `send_notification` function with an `if channel == "email"` chain, a `time.sleep`
retry loop, and preferences checked wherever someone remembered. The version worth writing has one
`Channel` abstract base class whose subclasses know nothing about preferences, one `RetryPolicy`
that owns all backoff arithmetic and never sleeps, and a suppression pipeline ordered so the
cheapest check runs first.

The subtle parts are the ones about *not* sending. A user who opted out of marketing SMS must
never receive one, and that is a hard requirement with legal weight, not a preference. A user
inside quiet hours should have the notification *deferred to morning* rather than dropped, because
they still want to know their order shipped. A user being spammed by a runaway loop needs a
per-user, per-channel budget. And a critical security alert has to pierce all of it, because
"don't wake me" was never meant to cover "someone is in your account."

## Requirements


### Functional

1. Deliver one logical notification over any subset of email, SMS and push, choosing channels from
   the user's per-category preferences.
2. Render per-channel bodies from a template id and a context map, failing loudly when a
   placeholder has no value and truncating where the channel has a length cap.
3. Honour opt-outs at (category, channel) granularity, recording a receipt that says *why* a
   channel was suppressed.
4. Defer non-critical notifications that land inside a user's quiet hours to the moment the window
   closes, rather than dropping them.
5. Rate limit per user and per channel with a token bucket, reporting a retry-after.
6. Retry transient transport failures with exponential backoff and jitter, up to a bounded number
   of attempts; never retry permanent failures or template bugs.
7. Let `Priority.CRITICAL` bypass quiet hours and rate limiting.
8. Produce a `DeliveryReceipt` per (notification, channel) carrying status, attempt count, provider
   id and a human-readable reason.

### Non-functional

No sleeping anywhere in the library: every delay is a scheduled time on an injected clock, and a
worker loop drains what is due. Preference reads must be consistent — a user who opts out while a
fan-out is in flight must not receive on that channel. The per-user rate limit state must be
bounded and lazily created. Adding a fourth channel must not modify any existing class. Every
decision the pipeline makes must be visible after the fact in a receipt, because "why did I get
this" and "why did I not get this" are the two most common support tickets a notification system
generates.

### Out of scope

The actual SMTP, APNs and carrier integrations — `_transport` is a stub that returns a provider id
or raises. Digest and batching ("summarise everything from the last hour into one email"), which
is a real feature and a different data structure. Delivery-status webhooks from providers, which
turn `SENT` into a lifecycle rather than a terminal state. Localisation and per-locale templates.
Deduplication of identical notifications, and the storage layer.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The organising promise is that **every decision is recoverable from a receipt**. "Why did I get
this" and "why did I not get this" are the two support tickets this system generates, so a channel
that was considered and not sent still produces a row saying which stage stopped it.

### `notify(request) -> list[DeliveryReceipt]`
Fan one logical notification out across channels. Returns **one receipt per channel considered**,
which is the union of what the user's preferences allow and what the template supports — not one
per send. A three-receipt return with one `SENT` is normal. **Index the result by
`receipt.channel`, never by position.**
- **Caller must** have registered the user; **raises** `UnknownUserError` otherwise. An unknown
  template is *not* an error at this level — it surfaces as a `SUPPRESSED` receipt naming the
  missing channel variant, because a template gap should not fail the whole fan-out.
- **Guarantees** the suppression order: preferences, then quiet hours, then rate limit, then
  render, then transport. Each earlier stage is cheaper than the next, and a rate-limit token is
  never spent on a notification the preferences already refused.
- **Guarantees** an opt-out is absolute. `Priority.CRITICAL` bypasses quiet hours and the rate
  limiter; it does **not** bypass preferences. "Someone is in your account" overrides "don't wake
  me", never "don't text me".
- **Guarantees** quiet hours **defer**, they do not drop: the receipt reads `DEFERRED` with
  `next_attempt_at` set to the moment the window closes, and the delivery is queued.
- **`RATE_LIMITED` is terminal.** Unlike `DEFERRED` and `RETRYING`, nothing is queued — the
  `next_attempt_at` on that receipt is advice for the caller, not a promise the system will act on.
  Do not confuse the three; only two of them will ever progress on their own.
- **`FAILED` is never retried.** A permanent transport failure (malformed address, retired device
  token) and a template with a missing placeholder both land here, deliberately: rendering the same
  hole four more times is not a retry strategy.
- **Live objects.** The returned receipts are **mutated in place** as retries proceed — a receipt
  read as `RETRYING` today may read `SENT` after the next drain. Never snapshot a status and act on
  it as final; check for a terminal status, or re-read.

### `run_due(limit=100) -> int`
Drains everything whose scheduled time has arrived — both quiet-hours deferrals and backoff
retries, which share one queue because they are the same shape. Returns how many were processed.
- **Nothing in the service schedules this.** Deferred and retrying deliveries make no progress at
  all until a caller drives it. That is deliberate — it is why backoff can be asserted rather than
  slept through — and it is a real operational obligation.
- **Guarantees** the transport happens **outside** the service lock, so a hung gateway on one
  delivery does not block `notify` on another thread.
- **Sharp edge:** a resumed delivery re-reads the user's preferences for the address, but does
  **not** re-run the suppression pipeline. A notification deferred at 23:00 will send at 07:00 even
  if the user opted out at midnight. If that matters for your category, re-check at the top of the
  drain.

### `opt_out(user_id, category, channel) -> None`
- **Guarantees** the change is visible to every fan-out that starts after it returns.
- **Does not** stop a fan-out already in flight. Preferences are snapshotted once per `notify`, so
  a user who opts out mid-call still receives that one message. Closing the window entirely would
  mean a preference read inside every transport call.

### Read-only views

`receipts(notification_id)` returns a fresh list containing the **same live receipt objects** —
copying the list does not freeze the statuses. `pending` and `next_due_at` describe the scheduler
queue at this instant and are for a worker loop's sleep calculation, not for check-then-act;
another thread may drain between your read and your call. `DeliveryStatus.SENT` means **the
provider accepted the message**, not that a human saw it — there is no delivery confirmation in
this contract, and treating `SENT` as "read" is a category error.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
