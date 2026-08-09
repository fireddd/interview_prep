# Extensions — Pub/Sub System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Coalescing mailbox *(SDE-1)*

**Ask.** A dashboard subscribes to `sensors.#` to show the current reading of every device in the
fleet. Its mailbox is small and the fleet is chatty, so today it shows the last 32 *readings* —
which in practice means thirty updates from the one noisy sensor and nothing at all from the
others. It should show the newest reading from each of the last 32 *devices* instead.

**Requirements.**
1. When a subscriber's mailbox is full and the arriving message is for a topic already queued,
   replace that topic's stale entry instead of evicting an unrelated subscriber's message.
2. When the arriving message is for a topic that is not queued, there is nothing to coalesce —
   delegate to another policy, so `DropOldest`, `DropNewest` and `RejectPublish` can all sit
   underneath it.
3. Delivery order of the surviving messages must stay publish order.
4. Zero changes to `Broker`, `Subscription` or the routing trie.

**Contract delta.** None. `publish` still returns the number of queues that accepted, `poll` still
returns in publish order, the mailbox is still bounded. Only *which* messages survive an overflow
changes — and deciding that is the sole job of an `OverflowPolicy`.

**Why this tier.** `OverflowPolicy` is already the declared seam for "the consumer is behind", and
this is a fourth answer to that question that composes with the existing three.

Solution: [`extension_1_coalescing_mailbox.py`](extension_1_coalescing_mailbox.py)

## Extension 2 — Consumer groups *(Senior)*

**Ask.** Rendering jobs are published to `jobs.#` and today every worker that subscribes gets every
job, so three workers render each frame three times. We want a pool: N workers share one stream,
each job goes to exactly one of them, and when a worker dies its unfinished jobs go to somebody
else instead of waiting out an ack deadline.

**Requirements.**
1. A group owns one subscription. Because there is one queue, a message can only be popped once,
   so "exactly one member" falls out of the structure rather than out of a check.
2. Track leases per member: which member currently holds which in-flight message.
3. `leave(member)` returns that member's leases to the queue immediately and disturbs no other
   member's work.
4. A member may not ack a message it does not hold.
5. `Broker.sweep()` knows nothing about groups. When it requeues a stalled member's message and
   another member takes it, ownership must move, and the original holder's late ack must be
   rejected rather than cancelling the new holder's redelivery.
6. Reject `AT_MOST_ONCE` at construction.
7. Prove under threads that N members racing on one stream see every item exactly once.

**Contract delta.** Real, and worth stating out loud. Callers must stop using `Broker.poll/ack/nack`
on a grouped subscription — the group takes it over, and mixing the two corrupts the lease map.
`AT_MOST_ONCE` is no longer a legal mode: in a group a dropped message is unperformed work, not a
missed sample. And ordering weakens from per-subscription FIFO to *no* order guarantee across
members; parallel consumption and global order are incompatible.

**Why this tier.** It adds a lifecycle and a second ownership table on top of the existing
in-flight table, and it only works if the poll and the lease record are one atomic step under a
lock ordering that never inverts against `publish`.

Solution: [`extension_2_consumer_groups.py`](extension_2_consumer_groups.py)

## Extension 3 — "We need exactly-once for payments" *(Staff)*

**Ask.** Payments are published to `payments.#` and the team has asked for exactly-once delivery,
because charging a customer twice is not a duplicate, it is an incident. The broker's documented
contract says exactly-once is not on offer. Decide what you will actually promise, build it, and
state precisely where the promise stops.

**Requirements.**
1. Do not change `Broker`'s contract, and do not add an `EXACTLY_ONCE` `DeliveryMode`.
2. Build the guarantee where the side effect lives: a consumer whose effect and processed-message-id
   commit together, so a crash cannot leave one written and the other not.
3. Bound the dedupe memory, and derive the window from the broker's own redelivery behaviour rather
   than picking a number.
4. Reject a configuration whose window is narrower than the redelivery window the broker can
   produce.
5. Assert the failure boundary, not just the success: show a duplicate escaping an undersized
   window, and show two separate stores double-applying after a crash between the writes.

**Contract delta.** The broker's contract is unchanged, deliberately. The new promise belongs to
the consumer: *a message whose redeliveries all fall within `horizon` has its effect applied
exactly once.* Exclusions are part of the promise — a message replayed from the dead-letter queue
is outside every horizon and is at-least-once; effects written anywhere but the shared commit are
at-least-once; and the ack is sent after the commit, so a lost ack costs a redelivery rather than a
lost payment.

**The tension.** "Duplicates are guaranteed to be possible" and "never charge twice" are both
requirements and cannot both be met by the broker, because the broker sees acks and not effects,
and the duplicate lives in the gap between them. Adding an `EXACTLY_ONCE` mode would encode a lie
in the type system; switching to `AT_MOST_ONCE` trades double-charging for never-charging. The
resolution moves the guarantee to the consumer and renames it honestly — *effectively-once
processing* — which is achievable but only within a stated window, because unbounded dedupe memory
is a leak. So the promise carries its bound with it: exactly once within
`ack_timeout * max_attempts`, and at-least-once outside it.

Solution: [`extension_3_effectively_once.py`](extension_3_effectively_once.py)
