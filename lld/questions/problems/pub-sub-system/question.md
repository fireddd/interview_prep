# Pub/Sub System

> A topic tree with wildcards, one bounded mailbox per subscriber, and the ack that decides
> whether a lost message is your problem or theirs.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/pub-sub-system)

## Problem


You are building the in-process message broker that sits between producers who do not know who
is listening and consumers who do not know who is talking. A producer calls `publish("orders.us.created", payload)`.
Somewhere else, three components have registered interest — one in that exact topic, one in
`orders.*.created` across all regions, one in `orders.#` because it writes an audit log. All three
should get the message, and the producer should never learn their names.

Two things make this non-trivial, and they are the two things an interviewer will push on. The
first is routing: matching a topic against every registered filter linearly is fine for ten
subscribers and quadratic misery for ten thousand, so the filters want to be compiled once and
organised into a tree that the topic walks down. The second, and more important, is what happens
when a subscriber is slower than the publisher. That is not an edge case — it is the steady state
of every real system — and the design has to have an explicit, configurable answer rather than an
unbounded list that grows until the process dies.

Underneath the routing sits the delivery-semantics question. At-most-once means you hand the
message over and forget it; if the consumer dies mid-processing, the message is gone, and for a
CPU-utilisation sample that is entirely correct. At-least-once means you hold the message in an
in-flight table with an ack deadline, redeliver when the deadline lapses, and eventually give up
and park it in a dead-letter queue. That buys durability and costs duplicates, which the consumer
must absorb by being idempotent. Exactly-once, as always, is a thing you talk about rather than
build.

## Requirements


### Functional

1. Subscribe with a filter that supports literal topics, a single-segment wildcard (`*`) and a
   multi-segment tail wildcard (`#`), rejecting malformed patterns at subscribe time.
2. Publish to a topic and fan out to every matching subscriber without the publisher knowing them.
3. Give each subscription its own bounded queue with a configurable policy for what happens when
   it is full.
4. Support at-most-once and at-least-once delivery, chosen per subscription.
5. For at-least-once, hold delivered messages in flight until acked, redeliver on ack-deadline
   expiry or explicit nack, and bump an attempt counter.
6. Dead-letter a message once it exhausts its attempt budget, retaining who failed it and why.
7. Unsubscribe cleanly: remove the route, prune the trie branch, and reject later polls.
8. Report per-subscription and broker-wide counters (enqueued, delivered, acked, dropped,
   dead-lettered) for observability.

### Non-functional

Publish is the hot path and must not serialise on consumers: matching is O(topic segments), and
the broker lock is held only for the trie walk, never for the per-subscriber enqueue. Memory per
subscription is bounded and known — that is the entire point of the queue cap. Every ack deadline
and redelivery is driven by an injected clock, so the behaviour is deterministic and testable with
no sleeping. Concurrent publishers must not lose messages or reuse message ids.

### Out of scope

Durability across a restart — everything here is in memory, and persistence would put a write-ahead
log in front of the queues. Network transport, serialisation and framing. Ordered delivery across
partitions and consumer groups with rebalancing, which is the Kafka-shaped problem rather than the
broker-shaped one. Exactly-once semantics. Authorisation of who may publish or subscribe to what.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Three promises frame everything below, and each is a promise about what the broker will *not* do.

**Delivery.** Two modes, chosen per subscription, and neither is exactly-once. `AT_MOST_ONCE`
forgets a message the instant `poll` hands it over: a consumer that dies mid-processing loses it,
and no ack is expected. `AT_LEAST_ONCE` holds it in an in-flight table with a deadline and
redelivers until acked or until the attempt budget runs out. **Duplicates are guaranteed to be
possible** on that mode — a consumer that processes and then dies before acking will see the
message again. Consumers must be idempotent; the broker cannot make them so, and does not claim to.

**Ordering.** Per subscription, messages are FIFO in publish order — with one deliberate exception:
a **redelivery goes to the head of the queue**, ahead of fresher messages already waiting. A retry
is older than everything behind it, and sending it to the tail lets a busy subscription starve it
forever. The cost is that a poison message blocks the front of that queue for its whole attempt
budget. There is **no ordering guarantee across subscriptions**, and none across topics.

**Backpressure.** Every queue is bounded and `max_queue` is a required, validated parameter — an
unbounded queue does not remove the failure, it relocates it to the allocator. What happens when
one is full is the subscriber's declared policy, not the broker's guess.

### `subscribe(pattern, *, mode, max_queue, overflow, ack_timeout, max_attempts) -> Subscription`
- **Caller must** supply a well-formed pattern. `*` matches exactly one segment; `#` matches one or
  more trailing segments and is legal **only as the final segment**. Both are validated here, at
  subscribe time, so a typo is a startup failure rather than silently-zero traffic later.
- **Caller must** pick an overflow policy deliberately: `DropOldest` keeps the freshest window
  (telemetry), `DropNewest` keeps the backlog intact (audit), `RejectPublish` pushes the failure
  back to the publisher (commands). There is no safe default for all three.
- **Raises** `InvalidTopicError` for a malformed pattern, `BrokerError` for a non-positive
  `max_queue`.

### `publish(topic, payload) -> int`
- **Caller must** publish to a **literal** topic. A wildcard in a published topic raises
  `InvalidTopicError` rather than fanning out to everything.
- **Guarantees** every subscription whose filter matches is offered the message, and the publisher
  never learns who they are. Matching cost is a function of the topic's segment count, not the
  number of subscribers.
- **Guarantees** the publisher does not wait on any consumer's critical section: routing happens
  under the broker's lock, the per-subscriber enqueue happens outside it.
- **Returns how many queues accepted it** — not how many consumers will process it, and not how
  many matched. A shed message counts as matched and not accepted.
- **Not atomic across subscribers.** With `RejectPublish`, a full queue raises `QueueOverflowError`
  **out of the middle of the fan-out**: subscribers visited before it already have the message,
  those after it never will, and the accepted count is lost with the exception. Treat a
  `QueueOverflowError` as "partially delivered", never as "not delivered".
- Message ids are unique across concurrent publishers.

### `poll(subscription, max_messages=1) -> list[Message]`
- **Guarantees** it never blocks and never waits: it returns what is queued right now, up to the
  batch size, possibly empty.
- **Guarantees** on `AT_LEAST_ONCE` that every returned message is now in flight with a deadline of
  `ack_timeout` from this moment. Failing to ack within it means redelivery with a bumped
  `attempt`, not silent loss.
- **Raises** `UnknownSubscriptionError` once the subscription is closed.

### `ack(subscription, message_id) -> None` / `nack(subscription, message_id) -> None`
- `ack` on an `AT_MOST_ONCE` subscription is a deliberate **no-op**, so a generic consumer loop can
  ack unconditionally without knowing its own mode.
- **Raises** `UnackedMessageError` on `AT_LEAST_ONCE` when the id is not in flight. That covers
  three distinct client situations that deliberately share one error: acking twice, acking a
  message that was never delivered, and acking one whose deadline already lapsed and which has
  been requeued. If you are seeing it, your `ack_timeout` is shorter than your processing time.
- `nack` requeues immediately rather than waiting out the deadline, and may retire the message to
  the dead-letter queue if this was its last attempt.

### `sweep() -> int`
Redelivers everything past its ack deadline and dead-letters what has exhausted `max_attempts`.
Returns the number of dead letters produced.
- **Nothing schedules this.** Unlike a lazy cleanup, at-least-once **correctness depends on it
  being called**: a message whose consumer died stays in flight forever until a sweep runs. That is
  a deliberate trade — it makes the broker testable on an injected clock — and it is a real
  operational obligation on the caller.

### `unsubscribe(subscription) -> None`
- **Guarantees** the route is removed and the trie branch pruned, so a churn of short-lived
  subscribers does not leak nodes.
- **Guarantees** no further message is queued: the subscription's backlog and in-flight table are
  cleared and later `poll` raises.
- **Sharp edge:** a publish already past the routing step still offers to it. The offer is refused,
  so nothing is queued into a dead object, but the broker's shed counter moves.
- **Raises** `UnknownSubscriptionError` on a second unsubscribe.

### Read-only views

`dead_letters` returns a **copy** of the DLQ — each entry carries the message, which subscription
failed it, why, and when. It is unbounded by design; a permanently broken consumer grows it
without limit, so a production build caps it. `matching(topic)` answers "who would receive this"
without publishing, which is the routing table's own test hook. `backlog`, `in_flight` and the
counters on `stats` are point-in-time samples of a moving system — never check a backlog and then
decide whether to publish, because the answer is stale before you act on it.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
