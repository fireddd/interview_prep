"""
Exercise — Day 04: Cloud queues (Kinesis / SQS / SNS)

Probed at: Amazon, Stripe, DoorDash, Netflix, Coinbase.

(a) A 5-question quiz including a "when would you NOT use X / what would you
monitor" question, then (b) extend the SQS model: implement visibility-timeout
visibility logic and the SNS filter-policy match.

In-process MODEL only — no real AWS. Deterministic (injected clock), stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. One line each: Kinesis vs SQS vs SNS.
Q2. Walk through SQS's visibility timeout. What delivery guarantee does it give,
    and how should you size the timeout?
Q3. Standard vs FIFO SQS — the tradeoff.
Q4. How do you durably fan one event out to three services on AWS?
Q5. (WHEN-NOT / MONITOR) When would you NOT use SQS (name the alternative), and
    what's the key CloudWatch health metric for SQS and for Kinesis?

--- ANSWERS ---
A1. Kinesis = managed sharded LOG (ordered per shard, replayable within
    retention). SQS = managed QUEUE (pull, delete-on-ack, no replay). SNS =
    pub/sub fan-out topic (push to many subscribers, no storage/replay).
A2. ReceiveMessage makes a message INVISIBLE for `visibility_timeout` seconds
    instead of deleting it; the consumer must DeleteMessage after processing. If
    it crashes / doesn't delete before the timeout, the message becomes visible
    and is redelivered => AT-LEAST-ONCE (duplicates possible). Size the timeout
    ABOVE your p99 processing time (or extend it) to avoid spurious redelivery.
A3. Standard = near-unlimited throughput, best-effort ordering, at-least-once
    (duplicates). FIFO = strict ordering + exactly-once WITHIN a message group +
    a dedup window, but throughput-capped (~300 msg/s, 3000 with batching).
A4. SNS -> SQS: publish once to an SNS topic; subscribe one SQS queue per
    service, so each gets its own durable, independently-drained copy (with its
    own DLQ). SNS alone is push-and-forget.
A5. NOT SQS when you need REPLAY (use Kinesis/Kafka), content-based ROUTING or
    priorities (use RabbitMQ), or strict high-throughput ordering (FIFO caps
    it). Key metrics: SQS = ApproximateAgeOfOldestMessage (backlog/stuck signal);
    Kinesis = GetRecords.IteratorAgeMilliseconds (consumer lag analogue).

=============================================================================
HANDS-ON TASK
=============================================================================
Implement two pieces of the cloud-queue model:

  1. is_visible(msg_invisible_until, msg_deleted, now) -> bool
        An SQS message is receivable iff it is not deleted AND now is at/after
        its invisible_until timestamp.

  2. sns_filter_matches(filter_policy, attributes) -> bool
        SNS filter policy: every attribute named in the policy must be present in
        the message and have a value in the policy's allowed-list. An EMPTY
        policy matches everything.

Fill in the stubs; tests() must pass and the file must exit 0.
"""

from __future__ import annotations

from typing import Any


# =============================================================================
# YOUR IMPLEMENTATION (fill in the stubs)
# =============================================================================

def is_visible(msg_invisible_until: float, msg_deleted: bool, now: float) -> bool:
    """True if the message can be received now (not deleted, timeout elapsed)."""
    # TODO(you)
    raise NotImplementedError


def sns_filter_matches(filter_policy: dict[str, list[Any]],
                       attributes: dict[str, Any]) -> bool:
    """True if the message attributes satisfy the SNS filter policy."""
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek)
# =============================================================================

def _ref_is_visible(msg_invisible_until: float, msg_deleted: bool,
                    now: float) -> bool:
    return (not msg_deleted) and now >= msg_invisible_until


def _ref_sns_filter_matches(filter_policy: dict[str, list[Any]],
                            attributes: dict[str, Any]) -> bool:
    for attr, allowed in filter_policy.items():
        if attributes.get(attr) not in allowed:
            return False
    return True


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    try:
        _iv = is_visible
        _fm = sns_filter_matches
        _iv(0.0, False, 0.0)
        _fm({}, {})
    except NotImplementedError:
        _iv = _ref_is_visible
        _fm = _ref_sns_filter_matches

    # Visibility: a fresh message (invisible_until in the future) is hidden.
    now = 1000.0
    assert _iv(1030.0, False, now) is False, "in-flight message hidden"
    # After the timeout elapses it becomes visible again (redelivery).
    assert _iv(1030.0, False, 1031.0) is True, "timeout elapsed -> visible"
    # A deleted (acked) message is never visible.
    assert _iv(0.0, True, now) is False, "deleted message never visible"
    # Exactly at the boundary it is visible.
    assert _iv(1000.0, False, 1000.0) is True

    # SNS filter policy.
    assert _fm({}, {"type": "x"}) is True                 # empty policy = all
    assert _fm({"type": ["order.created"]}, {"type": "order.created"}) is True
    assert _fm({"type": ["order.created", "order.cancelled"]},
               {"type": "order.cancelled"}) is True
    assert _fm({"type": ["order.created"]}, {"type": "order.updated"}) is False
    assert _fm({"type": ["order.created"]}, {}) is False  # missing attr -> no
    # Multi-attribute policy: ALL named attrs must match.
    assert _fm({"type": ["a"], "region": ["eu"]},
               {"type": "a", "region": "eu"}) is True
    assert _fm({"type": ["a"], "region": ["eu"]},
               {"type": "a", "region": "us"}) is False

    # Reference sanity.
    assert _ref_is_visible(5.0, False, 10.0) is True
    assert _ref_sns_filter_matches({"k": ["v"]}, {"k": "v"}) is True

    print("All tests passed.")


if __name__ == "__main__":
    tests()
