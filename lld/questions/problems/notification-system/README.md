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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `ChannelType` | Closed set of transports: email, SMS, push. |
| `Priority` | Closed set; `CRITICAL` is the bypass for quiet hours and rate limits. |
| `DeliveryStatus` | Terminal and non-terminal outcomes recorded on a receipt. |
| `RenderedMessage` | Subject plus body — what a channel actually transmits. |
| `Template` | One (template id, channel) rendering, with placeholder extraction and a length cap. |
| `TemplateRegistry` | Lookup by (template id, channel); reports which channels a template supports. |
| `QuietHours` | A local-hour window that wraps midnight, with `contains` and `ends_at`. |
| `UserPreferences` | Contact addresses, per-category enabled channels, quiet window. |
| `PreferenceStore` | Locked registry of preferences with an `opt_out` mutator. |
| `Channel` | Abstract transport; `deliver` is the template method, `_transport` the hook. |
| `EmailChannel` | SMTP-shaped transport; rejects addresses without an `@` permanently. |
| `SmsChannel` | Carrier-shaped transport; requires E.164. |
| `PushChannel` | APNs/FCM-shaped transport; retired device tokens fail permanently. |
| `RetryPolicy` | Interface returning the delay before attempt N+1, or None to stop. |
| `NoRetry` | For messages that expire faster than a retry would land. |
| `FixedDelayRetry` | Constant spacing; kept because its herd behaviour is instructive. |
| `ExponentialBackoffRetry` | Capped exponential growth with seeded full jitter. |
| `TokenBucket` | Lazy-refill budget; no internal lock. |
| `UserRateLimiter` | A bucket per (user, channel) behind one lock. |
| `NotificationRequest` | The immutable ask: user, category, template, context, priority. |
| `DeliveryReceipt` | Per-channel audit row: status, attempts, provider id, next attempt. |
| `_ScheduledDelivery` | Heap entry pairing a due time with the receipt and request to retry. |
| `NotificationService` | The pipeline, the scheduler heap and the receipt store. |
| `FakeClock` | Test clock with `set_hour`, which is what makes quiet hours assertable. |
| `FlakySmsChannel` | Demo subclass failing N attempts, proving the seam is the class. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — one `send`, an `if` per transport

`send(user, template_id, context)` renders once, then: if the user has an email, call SMTP; if a
phone, call the carrier; if a token, call APNs. Straight-line and readable.

**What breaks.** SMTP times out for one user and the notification is simply gone — no record it
was attempted, so "why didn't I get my receipt" is unanswerable. Adding WhatsApp means editing
`send` and re-testing the other three, and an SMS body has to truncate where an email does not.

### V2 — `Channel` subclasses and a retry loop

Each transport is a `Channel` whose `deliver` is a template method over a `_transport` hook, and
transient failures retry three times with `time.sleep(30)` between attempts.

**What breaks.** The provider blips for ten thousand users and all ten thousand retries land in
the same second, thirty seconds later — the retry *is* the outage. Meanwhile a
`MissingTemplateVariableError` retries three times to render the same hole, and the test proving
backoff works takes ninety seconds, so nobody runs it.

### V3 — schedule on an injected clock, classify the failure

Nothing sleeps. `_schedule` pushes `(due_at, seq, receipt, request)` onto a heap and `run_due`
drains what is due. `ExponentialBackoffRetry` adds seeded full jitter, so the herd spreads.
`PermanentChannelError` and template bugs go straight to `FAILED`, never rescheduled.

**What breaks.** Correctness is fine and the user is furious: a marketing push at 03:00, two
hundred alerts in a minute from a runaway upstream. Nothing here knows what the user wants.

### V4 — preferences, quiet hours, budget, a receipt per decision

`notify` emits a `DeliveryReceipt` per channel *even when nothing is sent*, carrying the reason —
opted out, no template, transport not configured. Quiet hours **defer** rather than drop,
rescheduling at `QuietHours.ends_at`. `UserRateLimiter` holds a lazily created `TokenBucket` per
(user, channel), so muting email cannot starve SMS. `Priority.CRITICAL` bypasses both gates.

**What it costs.** Every deadline — backoff, quiet-hours release, bucket refill — is an absolute
time on one injected clock, defaulting to `time.monotonic`. `TokenBucket` clamps `elapsed` at zero
and never rewinds `_updated_at`, so a wall clock stepped backwards throttles harder rather than
minting free tokens; that clamp is the only thing standing between you and a free-token bug. And
nothing schedules `run_due`: a deferred message sits in the heap until a worker calls it.

## Design patterns

**Strategy** carries the two axes that genuinely vary. `Channel` is the transport axis: three
implementations in the file, and `NotificationService` holds them in a `Mapping[ChannelType, Channel]`
so it never names one. `RetryPolicy` is the durability axis: `NoRetry` for an OTP that is worthless
sixty seconds late, `FixedDelayRetry` for predictable spacing, `ExponentialBackoffRetry` for
everything else. Both are constructor arguments, so a service configured for transactional mail and
one configured for one-time passwords differ by two lines of wiring and share all the code.

**Template Method** is `Channel.deliver`. The base class increments the attempt counter, calls the
abstract `_transport`, and appends to the outbox only on success. A subclass writes the one method
that is genuinely different. `FlakySmsChannel` in the demo is the proof: it extends `SmsChannel`,
overrides `_transport` to fail twice and then delegate up, and no other code changes — which is the
same shape a real WhatsApp channel would take.

**Registry** appears three times, and each instance answers a "how do I add one" question without
subclassing anything. `TemplateRegistry` is keyed by (template id, channel) so per-channel copy is
data rather than code. `PreferenceStore` is the user-facing state. `UserRateLimiter` lazily creates
a bucket per (user, channel) so the memory cost is proportional to active users, not to the user
table.

**Chain of suppression.** `_dispatch` runs the checks in a fixed, deliberate order — preferences,
quiet hours, rate limit, render, transport — and each stage can terminate the delivery with a
distinct `DeliveryStatus`. It is not a formal Chain of Responsibility with linked handler objects,
and the docstring says why the order matters: rendering before checking preferences wastes CPU on
messages nobody will receive, and spending a rate-limit token on a suppressed notification steals
budget from one the user actually wants.

**Injected clock plus a scheduler heap.** Quiet hours, backoff delays and token refill are all
time, and none of them sleep. `_ScheduledDelivery` entries sit in a `heapq` keyed by due time, and
`run_due()` drains what has come due. That is what lets the demo assert that the second backoff is
strictly longer than the first, and that a notification deferred at 23:00 wakes at exactly the
07:00 boundary, eight hours later, in microseconds of real time.

## Key decisions and trade-offs

I chose to defer quiet-hours notifications onto the same scheduler heap that handles retries,
rather than dropping them or holding them in a separate table. They are the same shape — a delivery
with a time it becomes eligible — so one heap, one drain loop and one `next_attempt_at` field cover
both, and the receipt reads the same either way. The cost is that a long quiet window puts entries
on an in-memory heap for hours, which does not survive a restart; the production form is a durable
queue with a visibility timeout, and the interface here would not change.

I chose to record a receipt for every channel considered, including the ones suppressed by
preference and the ones with no template. A receipt list that only contains sends is useless for
the most common support question, which is "why did I *not* get this." The cost is more rows and a
`notify` that returns three receipts when only one send happened, which the demo has to index by
channel rather than by position — a small ergonomic tax for a large debuggability win.

I chose to classify failures at the transport boundary into transient and permanent, as two
exception types, rather than returning a status code the service interprets. The channel is the
only component that knows whether a 503 is retryable and a retired device token is not, and pushing
that knowledge up into the service means every new channel edits a mapping table somewhere else. A
render failure is treated as permanent for the same reason: retrying a template with a missing
variable produces the identical hole four more times.

I chose per-(user, channel) rate-limit buckets over one bucket per user. A shared budget lets a
chatty channel starve an important one — the third marketing push consumes the token the password
reset SMS needed. The cost is more buckets, which is why they are created lazily and are one small
object each. If I needed a global per-user cap on top, I would compose two limiters the way a
tiered rate limiter does, and check the coarse one first.

I chose to make `CRITICAL` bypass both quiet hours and rate limiting, in one branch, rather than
adding per-category override flags. Two flags is four combinations and three of them are wrong. The
risk is obvious and worth stating: `CRITICAL` becomes the priority everyone uses, so it needs to be
governed at the point where notification types are registered rather than at the call site. That is
a process control, not a code one, and saying so out loud is the senior answer.

## Concurrency and failure modes

The shared mutable state is the scheduler heap, the receipt store, the id counters and the rate
limiter's bucket map. The service lock guards the first four; the limiter has its own lock for the
last. Locks are held only for the data structure operation — critically, `run_due` pops one entry
under the lock and then performs the transport *outside* it, so a slow gateway does not block
`notify` on another thread. `PreferenceStore` uses an `RLock` because `opt_out` calls `get` while
already holding it.

The races that remain are the interesting ones. A user who opts out between `channels_for` and
`_attempt` still receives that one message, because the preference snapshot is taken at fan-out
time; closing that window fully would mean re-reading preferences inside the transport call, which
trades a rare extra send for a read on every retry. Two threads notifying the same user
concurrently can both pass the rate-limit check only if the bucket has budget for both — the
check-and-decrement is inside the limiter's lock, so the count is exact.

What still breaks. Everything is in memory: a crash loses the heap, so deferred and retrying
deliveries evaporate, and the fix is a durable queue rather than a design change. `SENT` means the
provider accepted the message, not that a human saw it — a real system reconciles that with
delivery webhooks and the status becomes a lifecycle. Clock skew matters twice over: quiet hours
depend on a UTC offset stored per user, so a user who travels gets the wrong window until they
update it, and a backwards clock step delays the heap drain. Nothing in the service schedules
`run_due`, which is deliberate for testability and a genuine operational obligation.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A shipping update and a new-device security alert both arrive at 03:00, inside
> the user's quiet window. The shipping one must be **held until 07:00 and then sent** — not
> dropped, the user still wants it — while the alert pierces quiet hours and the rate limiter and
> goes out now. Neither may touch a channel the user opted out of, because `CRITICAL` overrides
> "don't wake me" and never overrides "don't text me".
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Email, SMS and push sit behind one `Channel` abstraction rather than an `if channel == "email"`
  chain, and status is a `DeliveryStatus` enum rather than a pair of booleans.
- Per-user preferences are consulted before sending, and a suppressed send leaves some record.

### Senior — expected

- Quiet hours defer onto a schedule rather than dropping, and the deferral and the retry backoff
  share one queue because they are the same shape: a delivery with a time it becomes eligible.
- Nothing sleeps. Every delay is a due time on an injected clock, so backoff growth and the exact
  07:00 wake-up are assertions, not flaky tests.
- Transient and permanent failures are separated **at the transport**, so a 503 retries and a
  retired device token does not — and a render failure is classified permanent for the same reason.
- Rate-limit budgets are per (user, channel), not per user, so a chatty marketing channel cannot
  starve the password-reset SMS.

### Staff — differentiators

- Records a receipt for every channel *considered*, and defends the ergonomic cost — three receipts
  for one send — against the value of answering "why did I not get this".
- Names `CRITICAL` as a governance problem rather than a code one: it becomes the priority everyone
  uses, so it has to be controlled where notification types are registered.
- Says out loud that `SENT` means the provider accepted it, and that turning that into a real
  delivery lifecycle needs provider webhooks — and that an in-memory schedule loses every deferred
  notification on restart.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Branching on channel type inside the sender. It works for three channels, and then someone adds
Slack and edits eight methods. The `Channel` ABC exists so that adding a transport is a new file.

Sleeping in the retry loop. It occupies a thread per failing notification, it makes the behaviour
untestable without waiting in real time, and it turns a gateway outage into thread-pool exhaustion.
Scheduling a due time and draining a heap costs nothing while waiting.

Retrying everything. A hard bounce, an unsubscribed address and a retired device token do not get
better with four more attempts — they burn quota, they damage sender reputation, and they hide the
real fix, which is to delete the contact point.

Backoff without jitter. Ten thousand notifications that failed against the same downed gateway all
retry at the same instant and take it down again the moment it recovers. Full jitter is one line.

Treating quiet hours as a filter rather than a delay. Dropping a shipping notification because it
was generated at 02:00 is a bug the user will report as "your app never told me."

Checking preferences last, after rendering and after spending a rate-limit token. Cheap checks
first is not a micro-optimisation here: the rate limit token is a scarce resource with semantics,
and spending it on a message that was never going to be sent is a correctness bug.

Storing quiet hours as a datetime range instead of hours plus an offset. The only question ever
asked is "is now inside the window," the window wraps midnight for most users, and the wrap is
where every off-by-one lives.

Letting a template render with a missing placeholder and shipping `Hi {name}` to a customer. Strict
rendering that raises is worth the failed notification.

## Follow-up questions

1. **How do you add a WhatsApp channel?** Subclass `Channel`, implement `_transport`, register
   templates for `ChannelType.WHATSAPP`, and add it to the service's channel map. No existing class
   changes — the demo's `FlakySmsChannel` is the same exercise performed as a test double.
2. **How would you batch notifications into a daily digest?** Add a per-(user, category) digest
   window in preferences; instead of dispatching, append the rendered fragment to a pending digest
   and schedule one delivery at the window's end on the same heap. The hard part is that a digest
   needs a different template than its constituents.
3. **What happens on a process crash with fifty thousand entries on the heap?** They are lost.
   Replace the heap with a durable queue whose entries carry a visibility timeout — the scheduler
   interface (`_schedule`, `run_due`) survives, and at-least-once redelivery means the transport
   needs an idempotency key so a retry after a crash does not double-send.
4. **How do you deduplicate a notification that two services both emit?** Give the request an
   idempotency key derived from the event id, and keep a short-TTL set of keys already dispatched
   per user. The window has to exceed your retry horizon or the dedupe defeats the retry.
5. **How do you know if a notification was actually delivered?** Provider webhooks. `SENT` becomes
   `ACCEPTED`, and `DELIVERED`, `BOUNCED` and `OPENED` arrive later keyed by `provider_id` — which
   is why the receipt stores it. Bounces then feed back into preferences as automatic opt-outs.
6. **How would you support a user's preferred language?** The template key becomes (template id,
   channel, locale) with a fallback chain to a default locale. Rendering is unchanged; the
   interesting failure is a locale whose translation is missing a placeholder the default has.
7. **How do you stop a runaway loop from sending a user a thousand notifications?** The per-user
   bucket is the first defence and it is deliberately small. The second is a circuit breaker on the
   *producer*: a category emitting orders of magnitude above baseline should be halted centrally,
   because a rate limiter turns a bug into silent suppression rather than surfacing it.
8. **How do you scale the sender across machines?** The pipeline is stateless apart from the heap
   and the buckets; move both to shared storage (a queue and Redis), and shard workers by user id
   so per-user rate limiting stays local and lock-free. Ordering per user comes free from the shard.

## Complexity

`notify` is O(C) in the number of channels considered, each of which costs one preference lookup, a
quiet-hours check, an O(1) bucket operation and a render that is linear in the template length.
Scheduling and draining a retry are O(log n) on the heap. Rate limiting is O(1) amortised with
lazy refill and no timers. Space is O(users) for preferences, O(templates x channels) for the
registry, O(active users x channels) for buckets and O(pending) for the heap — the last is the only
term that grows with traffic, which is why deferrals and retries both have bounded horizons.

## Run it

```bash
python3 problems/notification-system/solution.py
```

The demo sends one order-shipped notification across three channels from one template id, watches
the SMS gateway fail twice and succeed on the third attempt with growing backoff delays, honours an
opt-out, defers three deliveries at 23:00 and drains them at 07:00, lets a `CRITICAL` security
alert pierce both quiet hours and the rate limit, exhausts a per-user budget, and refuses to retry
a retired device token or a template with a missing variable.
