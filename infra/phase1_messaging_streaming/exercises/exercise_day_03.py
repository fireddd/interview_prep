"""
Exercise — Day 03: RabbitMQ (AMQP routing, ack/nack, dead-letter exchange)

Probed at: Stripe, DoorDash, Instacart, Reddit.

(a) A 5-question quiz including a "when would you NOT use RabbitMQ / what would
you monitor" question, then (b) extend the routing simulation: implement AMQP
TOPIC matching and a dead-letter decision.

In-process MODEL only — no real broker. Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. In AMQP, do producers publish to a queue? Walk the path a message takes.
Q2. Name the exchange types and what each routes on.
Q3. What is a dead-letter exchange (DLX), and name two events that trigger
    dead-lettering.
Q4. RabbitMQ's default delivery guarantee, and what it demands of consumers.
Q5. (WHEN-NOT / MONITOR) Give two workloads where you'd pick Kafka over
    RabbitMQ, and name the RabbitMQ signals you'd alert on (including the one
    that BLOCKS producers).

--- ANSWERS ---
A1. No — producers publish to an EXCHANGE with a routing key. The exchange
    applies its type + bindings to decide which QUEUE(s) get a copy; consumers
    then pull from queues and ack. A message may fan out to many queues or match
    none (unroutable).
A2. DIRECT (exact routing-key match), TOPIC (wildcard patterns: * = one word,
    # = zero or more words), FANOUT (broadcast to all bound queues), HEADERS
    (match on message header attributes).
A3. A DLX is an exchange a queue re-publishes messages to when they can't be
    delivered normally. Triggers: (1) consumer rejects/nacks with requeue=false
    (poison message), (2) message TTL expiry, (3) queue max-length exceeded.
A4. At-least-once: an unacked message (consumer died / channel lost) is
    redelivered, so consumers must be IDEMPOTENT.
A5. Kafka over Rabbit when you need a high-throughput REPLAYABLE stream with many
    independent consumers, deep retention/reprocessing, or event sourcing —
    Rabbit deletes on ack and degrades with very deep queues. Alert on: queue
    depth (backlog), unacked count, dead-letter-queue depth, publish-vs-ack
    rate, and the MEMORY/DISK high-watermark alarm that BLOCKS publishers.

=============================================================================
HANDS-ON TASK
=============================================================================
Implement two pieces of the routing/DLX mechanism:

  1. topic_matches(pattern, routing_key) -> bool
        AMQP topic matching over dot-separated words: '*' matches exactly one
        word, '#' matches zero or more words. e.g. "order.*.eu" matches
        "order.created.eu" but not "order.created.us"; "logs.#" matches "logs"
        and "logs.error.db".

  2. should_dead_letter(rejected_no_requeue, ttl_expired, over_max_length) -> bool
        Return True if ANY of the three dead-letter triggers fired.

Fill in the stubs; tests() must pass and the file must exit 0.
"""

from __future__ import annotations


# =============================================================================
# YOUR IMPLEMENTATION (fill in the stubs)
# =============================================================================

def topic_matches(pattern: str, routing_key: str) -> bool:
    """AMQP topic match: '*' = one word, '#' = zero+ words (dot-separated)."""
    # TODO(you): implement wildcard matching over dot-separated words.
    raise NotImplementedError


def should_dead_letter(rejected_no_requeue: bool, ttl_expired: bool,
                       over_max_length: bool) -> bool:
    """True if any dead-letter trigger fired."""
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek)
# =============================================================================

def _ref_topic_matches(pattern: str, routing_key: str) -> bool:
    p = pattern.split(".") if pattern else []
    r = routing_key.split(".") if routing_key else []
    memo: dict[tuple[int, int], bool] = {}

    def match(i: int, j: int) -> bool:
        if (i, j) in memo:
            return memo[(i, j)]
        if i == len(p):
            res = (j == len(r))
        elif p[i] == "#":
            res = match(i + 1, j) or (j < len(r) and match(i, j + 1))
        elif j < len(r) and (p[i] == "*" or p[i] == r[j]):
            res = match(i + 1, j + 1)
        else:
            res = False
        memo[(i, j)] = res
        return res

    return match(0, 0)


def _ref_should_dead_letter(rejected_no_requeue: bool, ttl_expired: bool,
                            over_max_length: bool) -> bool:
    return rejected_no_requeue or ttl_expired or over_max_length


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    try:
        _tm = topic_matches
        _dl = should_dead_letter
        _tm("a", "a")
        _dl(False, False, False)
    except NotImplementedError:
        _tm = _ref_topic_matches
        _dl = _ref_should_dead_letter

    # '*' = exactly one word.
    assert _tm("order.*.eu", "order.created.eu") is True
    assert _tm("order.*.eu", "order.created.us") is False
    assert _tm("order.*.eu", "order.created.shipped.eu") is False
    assert _tm("*.created", "order.created") is True
    assert _tm("*.created", "created") is False  # '*' needs exactly one word

    # '#' = zero or more words.
    assert _tm("logs.#", "logs") is True          # zero words
    assert _tm("logs.#", "logs.error") is True
    assert _tm("logs.#", "logs.error.db") is True
    assert _tm("#", "anything.at.all") is True
    assert _tm("order.created.#", "order.created") is True
    assert _tm("order.created.#", "order.shipped") is False

    # Exact (direct-like) still works via topic.
    assert _tm("payment.settled", "payment.settled") is True
    assert _tm("payment.settled", "payment.failed") is False

    # Dead-letter triggers: any of the three.
    assert _dl(True, False, False) is True   # poison reject
    assert _dl(False, True, False) is True   # TTL expiry
    assert _dl(False, False, True) is True   # max-length
    assert _dl(False, False, False) is False

    # Reference sanity.
    assert _ref_topic_matches("a.#.z", "a.b.c.z") is True
    assert _ref_should_dead_letter(False, True, False) is True

    print("All tests passed.")


if __name__ == "__main__":
    tests()
