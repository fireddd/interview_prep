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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Message` | Immutable published record: id, topic, payload, publish time, attempt number. |
| `DeadLetter` | A message the broker gave up on, with the subscription, reason and time. |
| `DeliveryMode` | Closed set of semantics: at-most-once or at-least-once. |
| `TopicFilter` | A compiled subscription pattern plus the linear reference matcher. |
| `SubscriptionIndex` | Routing trie over topic segments; add, remove with pruning, and match. |
| `_TrieNode` | One segment of the topic tree, with wildcards as ordinary keyed children. |
| `OverflowPolicy` | Interface for what a full mailbox does with an arriving message. |
| `DropOldest` | Ring-buffer semantics: evict the head, keep the freshest window. |
| `DropNewest` | Keep the backlog intact, shed the arrival. |
| `RejectPublish` | Raise `QueueOverflowError` so backpressure reaches the publisher. |
| `DeliveryStrategy` | Interface for what happens the instant a message leaves the queue. |
| `AtMostOnceDelivery` | Forget the message on dequeue; no ack table, no redelivery. |
| `AtLeastOnceDelivery` | Record the message in flight with an ack deadline. |
| `Subscription` | One subscriber's bounded FIFO, in-flight table, retry logic and lock. |
| `SubscriptionStats` | Per-subscription counters. |
| `Broker` | Registry, router, sweeper and the single owner of the dead-letter queue. |
| `BrokerStats` | Broker-wide counters. |
| `FakeClock` | Test clock; the reason ack deadlines can be asserted exactly. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — dict of topic to callbacks, called inline

`subscribers: dict[str, list[Callable]]`. `publish` looks the topic up and invokes each handler in
turn. Observer, textbook, twelve lines.

**What breaks.** One subscriber writes to a webhook that takes two seconds, so every publisher
blocks for two seconds — and if that handler raises, fan-out stops mid-list and the three
subscribers behind it never see the message at all. Literal keys also can't express `orders.*`:
publishing `orders.eu.created` matches nobody who subscribed to `orders`.

### V2 — routing trie and a queue per subscriber

`SubscriptionIndex` walks topic segments with `*` and `#` as ordinary keyed children, so matching
costs O(segments) rather than O(subscriptions). `publish` holds the broker lock only long enough
to resolve ids, then `offer`s into each `Subscription`'s own `deque` under its own lock. A slow
consumer now falls behind on its own queue.

**What breaks.** That queue is unbounded. An audit consumer offline for twenty minutes at 5k
msg/s is six million `Message` objects, and the slow subscriber takes the broker's memory with it.

### V3 — bounded mailbox with an overflow policy

`max_queue` is required and must be positive — an unbounded queue is not a queue. `OverflowPolicy`
decides what a full mailbox does: `DropOldest` keeps the freshest window, `DropNewest` protects
the backlog, `RejectPublish` raises so backpressure reaches the publisher.

**What breaks.** A consumer polls a message and crashes before processing it. `poll` already
removed it from the deque, so it is gone. Fine for a metrics feed, wrong for a billing event.

### V4 — in-flight table, lazy sweeper, dead letters

`AtLeastOnceDelivery.on_dequeue` records `(message, now + ack_timeout)` in `_in_flight` instead of
forgetting it. `Broker.sweep` requeues anything past deadline at the *head* of the deque with
`attempt` bumped; past `max_attempts` it becomes a `DeadLetter`, which only the broker writes. All
timing comes from an injected clock, so `FakeClock.advance` replaces a sleep.

**What it costs.** At-most-once quietly became at-least-once: an ack that races the sweeper
redelivers a message the consumer already handled, so consumers must be idempotent. One sweeper
instead of a timer per message means redelivery is late by up to one sweep interval — and nothing
schedules `sweep`, so at-least-once is only as correct as the caller's cadence.

## Design patterns

**Observer** is the shape of the whole system, with one deliberate change from the textbook
version: subscribers do not hold a callback the broker invokes. They hold a queue the broker
appends to. A synchronous callback means a slow or throwing subscriber stalls or breaks the
publisher, and the entire point of pub/sub is that it does not. `Subscription.offer` is the
notification, and `poll` is the consumer's own thread pulling at its own pace.

**Strategy** appears twice, at the two places the problem genuinely varies. `DeliveryStrategy`
has `AtMostOnceDelivery` and `AtLeastOnceDelivery`, so the semantics of a subscription are one
constructor argument, and `Subscription.poll` contains no branch on mode at all. `OverflowPolicy`
has three implementations because "the consumer is behind" has three defensible answers and the
right one depends on the payload — telemetry wants `DropOldest`, an audit stream wants
`DropNewest`, a command queue wants `RejectPublish` to make the producer feel it.

**Composite / trie routing.** `SubscriptionIndex` is a tree of `_TrieNode`, one level per topic
segment, with `*` and `#` stored as ordinary children under reserved keys. Matching is a recursive
descent that branches into at most three children per level (literal, `*`, `#`), so the cost is a
function of the topic's depth rather than the number of subscribers. The demo cross-checks it
against `TopicFilter.matches`, the obvious linear implementation, on every pattern/topic pair —
because a routing table that is subtly wrong loses messages silently.

**Dependency injection of the clock.** Ack deadlines, redelivery and dead-lettering are all time
driven. Passing `clock` into the broker rather than calling `time.monotonic()` inline lets the
demo advance six seconds three times and assert the exact attempt number and the exact moment the
dead letter appears, in microseconds and without a single flaky sleep.

## Key decisions and trade-offs

I chose queues over callbacks for delivery. A callback-based observer is fewer moving parts and it
is what most candidates write, but it couples publisher latency to consumer speed and it turns a
consumer exception into a publisher exception. Queues give each subscriber its own bounded buffer
and its own failure domain, which is what makes the overflow policy and the ack table possible at
all. The cost is that consumers need a thread or a poll loop, and the broker cannot tell you a
message was *processed* — only that it was handed over. I would flip to callbacks only for an
in-process event bus where every handler is trusted and trivially fast.

I chose a lazy sweeper over one timer per in-flight message. `Broker.sweep()` walks the in-flight
tables and redelivers everything past its deadline; the work is proportional to what is actually
in flight, and the cadence is the operator's choice. A timer per message is precise and does not
scale — thousands of scheduled callbacks whose only job is usually to be cancelled. The trade is
that redelivery is late by up to one sweep interval, which for an ack timeout measured in seconds
is irrelevant.

I chose to make the retry go to the *head* of the queue rather than the tail. A redelivered
message is older than everything behind it, and pushing it to the back means a busy subscription
can starve a retry indefinitely. The cost is that a genuinely poison message blocks the front of
the queue for its whole attempt budget, which is exactly why the attempt budget is small and the
dead-letter queue exists. If head-of-line blocking mattered more than ordering, I would put
retries on a delay queue keyed by next-attempt time.

I chose a bounded queue with a mandatory policy over an unbounded one. An unbounded queue does not
remove the failure, it just relocates it to the allocator and converts a lost message into a dead
process. Making `max_queue` a required, validated constructor parameter forces the person creating
the subscription to answer the question. The cost is that every subscription owner must have an
opinion, which is the point.

I chose to have the broker own the dead-letter queue while subscriptions merely *return* dead
letters from `nack` and `sweep_expired`. Subscriptions run under their own locks; if they also
wrote to a shared DLQ they would need the broker lock while holding their own, and that is a lock
ordering waiting to become a deadlock. Returning values up to the broker keeps the lock hierarchy
strictly one-directional.

## Concurrency and failure modes

The shared mutable state is the id-to-subscription map and the routing trie (guarded by the broker
lock) and, inside each subscription, the queue and in-flight table (guarded by that subscription's
own lock). `publish` takes the broker lock to resolve matching subscriptions and to allocate a
message id, releases it, and then calls `offer` on each target under that target's own lock. A
publisher therefore never waits on a consumer's critical section, and two publishers only contend
for the duration of a trie walk. The demo runs six threads publishing two hundred messages each and
asserts that exactly twelve hundred distinct ids arrive.

The lock hierarchy is strictly broker-then-subscription and never the reverse. That is why
`_retry_or_dead_letter` returns dead letters instead of appending them: it runs under the
subscription lock, and taking the broker lock there would invert the order against `publish`.

What still breaks. A subscription unsubscribed mid-publish can still receive one message — the
target list is snapshotted under the broker lock, and `offer` runs after it is released. `offer`
checks `closed` under the subscription lock so the message is dropped rather than queued into a
dead object, but the fan-out count already counted it. A consumer that crashes after processing
and before acking causes a duplicate on redelivery, which is inherent to at-least-once and is why
the consumer must be idempotent. A consumer that polls and never acks holds messages in flight
until the deadline, so an ack timeout far longer than real processing time silently caps
throughput. And `sweep` must actually be called: nothing in the broker schedules it, which is a
deliberate choice that makes the module testable and a real operational obligation.

## Expectations by level

Target level for this problem: **Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** One slow subscriber. It must not stall delivery to everyone else, and its backlog must not grow without bound.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Topics, subscribers and messages are modelled; publish fans out to current subscribers.
- Subscribe and unsubscribe work while the system is idle.

### Senior — expected
- Unsubscribing during an in-flight fan-out does not corrupt iteration or lose a message for other subscribers.
- Per-subscriber queues, so one slow consumer cannot block the publisher.
- Delivery semantics stated explicitly: at-least-once, with what that implies for the consumer.
- Retry with backoff, and a dead-letter path for a message that cannot be delivered.

### Staff — differentiators
- Bounds subscriber backlog and states the policy when it is hit — block, drop oldest, or disconnect — rather than growing forever.
- Distinguishes fan-out broadcast from consumer-group semantics and knows they are different problems.
- Discusses ordering guarantees: what is ordered, per what key, and what is not.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Iterating every subscription on every publish and calling `filter.matches(topic)`. It is correct
and it is O(subscribers) per message, which is the one cost that must not scale with the number
of listeners.

Invoking subscriber callbacks synchronously inside `publish`. The first slow handler becomes the
publisher's latency and the first throwing handler becomes the publisher's exception — and worse,
the subscribers after it in the list never get the message.

Leaving the per-subscriber queue unbounded. It looks like it works right up until one consumer
stalls, and then the failure is an OOM in the publisher rather than a dropped message in the
consumer.

Treating at-least-once as if it were exactly-once. If you redeliver on timeout you *will* deliver
duplicates, and the design is only complete when you have said where idempotency lives — a
dedupe table keyed by message id on the consumer side, usually.

Redelivering forever. Without an attempt budget and a dead-letter queue, one message the consumer
can never process becomes an infinite loop that looks like healthy throughput on a dashboard.

Letting `#` appear anywhere but the last segment. `orders.#.created` reads like it should work,
has no sensible matching semantics, and if you do not reject it at parse time you will implement
some accidental behaviour and then have to keep it.

Forgetting to prune the trie on unsubscribe. Nodes accumulate for every pattern ever registered,
which in a system with per-request ephemeral subscriptions is a slow leak that no queue cap covers.

## Follow-up questions

1. **How do you add consumer groups, where N workers share one subscription's stream?** Put a
   single queue behind a group id and let each member poll from it, so a message goes to exactly
   one member. The in-flight table has to become per-member so one worker's crash only redelivers
   its own leases, and ordering guarantees weaken to per-key rather than global.
2. **How would you preserve ordering per key?** Hash the key to one of N ordered lanes inside the
   subscription and only allow one in-flight message per lane. Throughput then drops to the slowest
   lane, which is the honest trade — global ordering and parallel consumption are incompatible.
3. **What changes when this becomes a network broker?** The queue stays, but delivery becomes a
   push over a connection with flow control, acks become round trips with their own timeouts, and
   the ack table has to survive a reconnect — which means keying leases by consumer session rather
   than by subscription object.
4. **How do you make it durable?** Append every message to a log before fanning out, and make the
   per-subscriber queue a cursor into that log rather than a copy of the payloads. Redelivery
   becomes rewinding the cursor, and the dead-letter queue becomes another topic in the same log.
5. **How would you support retained or last-value messages so a new subscriber gets current
   state?** Keep the most recent message per topic in a map, and on subscribe replay any retained
   messages whose topic matches the new filter. The subtlety is that `#` subscriptions can then
   receive a large burst at subscribe time, which the queue cap must survive.
6. **How do you implement exponential backoff on retry?** Store a `not_before` timestamp with the
   retry instead of pushing it straight onto the queue head, and have `poll` skip messages whose
   time has not come. That turns the queue into a small priority queue keyed by availability time.
7. **How do you detect a subscriber that is permanently stuck?** Track the age of the oldest
   in-flight message and the queue's high-water mark per subscription; a mailbox that is at cap
   with an in-flight message older than several deadlines is a consumer to be cut off rather than
   fed. The counters in `SubscriptionStats` are there for exactly this.
8. **Why not just use a callback with a thread pool per subscriber?** That is a legitimate design
   and it is the same system with the queue hidden inside the executor. The reason to make the
   queue explicit is that its bound and its overflow policy are the decisions that matter, and an
   executor's work queue hides both.

## Complexity

Publish is O(S + M) where S is the number of topic segments — the trie walk branches into at most
three children per level — and M is the number of matched subscribers, each of which costs an O(1)
enqueue. Subscribe and unsubscribe are O(S) in the pattern length, plus O(S) for pruning. Poll is
O(k) for a batch of k. Ack and nack are O(1) hash operations. Sweep is O(total in-flight messages)
and is the reason the ack timeout and sweep cadence are configurable. Space is O(total pattern
segments) for the trie plus O(max_queue) per subscription plus O(in-flight) per at-least-once
subscription — every term bounded and known, which was the goal.

## Run it

```bash
python3 problems/pub-sub-system/solution.py
```

The demo routes a publish through literal, single-segment and tail wildcard filters and
cross-checks the trie against a linear matcher; contrasts an at-most-once subscription that
forgets a message instantly with an at-least-once worker whose unacked job is redelivered, retried
and finally dead-lettered; shows the three overflow policies producing three different survivors
from the same six messages; and finishes with six concurrent publishers proving no message is lost
or duplicated.
