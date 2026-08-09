# Extensions — Notification System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — WhatsApp channel *(SDE-1)*

**Ask.** Support wants to reach customers on WhatsApp. It is a transport like the other three, with
one rule that is not like the other three: outside a 24-hour window from the customer's last inbound
message a business may only send a **pre-approved template**, and a free-form body is rejected
outright.

**Requirements.**
1. Add the transport by subclassing `Channel` and implementing `_transport`. No existing class may
   change.
2. Classify the session-window rejection as *permanent*, so it is never retried, and a 429 as
   *transient*, so the existing backoff handles it.
3. Carry the approved-template name in `RenderedMessage.subject` — a field SMS and push ignore —
   so the rule stays inside the channel and the service never learns a transport has a consent
   clock.
4. Opt-out, quiet hours, deferral and rate limiting must all work on the new channel with no new
   code.

**Contract delta.** None. One more value that `receipt.channel` can take, and the same guarantees
on it. Note the one thing that *is* forced: `ChannelType` is a closed enum and enums with members
are final, so a real build adds one member there — the solution file uses a stand-in enum to keep
`solution.py` untouched, which incidentally proves nothing downstream inspects the type.

**Why this tier.** `Channel` is the declared seam and `FlakySmsChannel` in the demo is the same
exercise performed as a test double. This is that exercise done for real.

Solution: [`extension_1_whatsapp_channel.py`](extension_1_whatsapp_channel.py)

## Extension 2 — Digest windows *(Senior)*

**Ask.** A busy document generates forty comment notifications an hour. The user does not want
fewer — they want them together. Give each (user, category) an hourly window: the first
notification opens it, later ones join, and when it closes the batch ships as one notification
rendered from a different template.

**Requirements.**
1. Batch per (user, category) behind an untouched `NotificationService`; the digest is one call
   into the existing pipeline, not a bypass of it.
2. The window is **tumbling**, not sliding — the close time is fixed by the first fragment, or a
   chatty category starves forever.
3. Flushing must snapshot-and-clear atomically: a notification arriving mid-flush lands in the next
   window, and is neither lost nor emitted twice. Prove it under threads.
4. `CRITICAL` is never batched.
5. A window holding a single item ships with its *original* template, not a digest of one.
6. Preferences are re-read at flush time, so an opt-out during the window takes effect.
7. A window closing inside quiet hours still defers.

**Contract delta.** Real. Callers must drive `DigestingNotifier.run_due()` — the service's heap
knows nothing about windows. `notify` returns `DEFERRED` receipts that are **mirrors** of the
eventual digest's receipts, updated in place as it progresses; that is the base contract's "receipts
are live objects" rule applied one level up. And the per-channel rate-limit budget now meters
*digests*, not notifications — which is the feature, and is also a real weakening of what the budget
protects.

**Why this tier.** It adds a lifecycle with an expiry, it changes what a scarce resource (the
rate-limit token) is spent on, and it only works if the flush is atomic against concurrent arrivals.

Solution: [`extension_2_digest_window.py`](extension_2_digest_window.py)

## Extension 3 — The opt-out that arrives while the notification is asleep *(Staff)*

**Ask.** A user opts out of transactional email at midnight. A notification deferred at 23:00 for
quiet hours sends at 07:00 anyway. Legal has an opinion about this. Decide what the system will
actually promise about opt-outs, implement it, and be precise about where the promise stops.

**Requirements.**
1. Reproduce the current behaviour first, on the unmodified service, and assert it — the bug is the
   premise.
2. Do not simply "re-run the suppression pipeline at drain": show why re-charging the rate limiter
   and re-evaluating quiet hours are each their own bug.
3. Re-evaluate consent immediately before every transport attempt, on both the deferral path and
   the retry path.
4. Bound what flow control no longer bounds: a delivery held past a staleness horizon is failed as
   stale, not sent.
5. `CRITICAL` must still not buy an exemption from consent.

**Contract delta.** `notify`'s "an opt-out is absolute" becomes true for scheduled deliveries and
`run_due`'s sharp edge is deleted, replaced by an exact statement: *no transport call begins after
the opt-out is visible in the preference store*. A `DEFERRED` or `RETRYING` receipt may now become
`SUPPRESSED` or `FAILED` without a transport being contacted, so callers must stop reading
`DEFERRED` as "will definitely send". `max_defer` becomes a required parameter with no safe default.

**The tension.** The contract promises opt-outs are absolute, and the scheduler documents a path
that sends after one. Both statements are in the README and only one can survive. The obvious
resolution — re-run every check at drain — trades a consent bug for a starvation bug: re-charging
the rate limiter lets a delivery be killed by a budget it already paid, and re-evaluating quiet
hours lets a user who widens their window defer a notification forever. The resolution taken splits
the pipeline by kind: **consent** stages describe a legal state of the world and are re-read on
every attempt; **flow-control** stages describe pacing for one delivery and are charged once, at
admission, with a staleness horizon standing in for the bound they used to provide. The residual is
stated rather than hidden — the preference read and the provider call are not one transaction, so
the window shrinks from nine hours to one function call and never reaches zero.

Solution: [`extension_3_consent_recheck.py`](extension_3_consent_recheck.py)
