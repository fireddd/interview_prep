"""Extension 3 (Staff) — "We need exactly-once for payments."

**The tension.** The README promises two modes and says neither is exactly-once: `AT_LEAST_ONCE`
guarantees duplicates are *possible*, because a consumer can process a message and die before the
ack reaches the broker. Payments cannot double-charge. Those two statements are both true, and the
naive resolutions are both wrong:

* Adding an `EXACTLY_ONCE` `DeliveryStrategy` would be a lie in the type system. The broker cannot
  see whether the consumer's side effect happened; it only sees whether an ack arrived, and the
  gap between those two is where the duplicate lives. No amount of broker code closes it.
* Switching payments to `AT_MOST_ONCE` trades double-charging for silently-never-charging, which
  is worse and is not what was asked.

**The resolution.** Keep the broker's contract exactly as written — at-least-once, duplicates
possible — and move the guarantee to the consumer, where the side effect actually lives. What can
honestly be promised is *effectively-once processing*: the message may be delivered many times, but
its effect appears in the consumer's store once. That requires two things, and the whole extension
exists to make them concrete and to prove what happens when either is missing.

1. **The effect and the processed-id must commit together.** `Ledger` holds both, and
   `commit(message_id, entry)` writes both or neither. The `SplitLedger` below writes them to two
   stores and is demonstrably wrong: a crash between them double-applies on redelivery. This is
   the whole reason "just keep a set of seen ids" is not an answer — a set in a second store just
   moves the window, it does not close it.
2. **The dedupe memory must be bounded, so the guarantee is bounded too.** An unbounded seen-set is
   a leak with extra steps. A time-windowed one means a duplicate arriving after the window *will*
   be reprocessed. So the honest promise is not "exactly once" but **"exactly once within
   `horizon`"**, and the horizon has to be derived, not guessed: the broker will keep redelivering
   a message for at most `ack_timeout * max_attempts` before it dead-letters, so
   `horizon >= ack_timeout * max_attempts` makes every redelivery the broker can produce fall
   inside the window. `strict=True` enforces that at construction; the demo builds an undersized
   one on purpose to show what the check is guarding.

**Client contract delta.**
* `Broker`'s contract is unchanged — deliberately. Nothing here weakens or extends it.
* New promise, owned by `EffectivelyOnceConsumer`: *for a message whose redeliveries all occur
  within `horizon`, `effect` is applied exactly once.* Named exclusions, because a guarantee
  without stated exclusions is marketing: (a) a message replayed from the dead-letter queue is
  outside every horizon by construction — DLQ replay is at-least-once and the operator owns it;
  (b) the promise binds only effects written through `Ledger.commit`, so a consumer that also
  writes to an external system in `effect` is back to at-least-once for that system;
  (c) the ack is deliberately sent *after* the commit and outside it — a lost ack costs a
  redelivery, which the ledger then suppresses, whereas acking first would lose the message.

    python3 problems/pub-sub-system/extension_3_effectively_once.py
"""
from __future__ import annotations

import threading
from typing import Callable

from solution import (
    Broker,
    BrokerError,
    DeliveryMode,
    FakeClock,
    Message,
    Subscription,
)


class ExactlyOnceImpossible(BrokerError):
    """Raised when a configuration would claim a guarantee this design cannot honour."""


class Ledger:
    """The consumer's store. Applied effects and processed ids live here **together**.

    That co-location is the entire mechanism. Two stores can disagree after a crash; one store
    with one commit cannot. In a real service this is one row insert plus one unique index, or one
    transaction touching two tables in the same database — never a cache next to a database.
    """

    def __init__(self, clock: Callable[[], float], horizon: float) -> None:
        self._clock = clock
        self._horizon = horizon
        self._lock = threading.Lock()
        self._applied: list[object] = []
        self._seen: dict[str, float] = {}

    def commit(self, message_id: str, entry: object) -> bool:
        """Apply `entry` and record `message_id`, atomically. False means it was already applied."""
        now = self._clock()
        with self._lock:
            self._evict(now)
            if message_id in self._seen:
                return False
            self._applied.append(entry)
            self._seen[message_id] = now
            return True

    def _evict(self, now: float) -> None:
        """Bounded memory is why the guarantee is bounded. Caller holds the lock."""
        cutoff = now - self._horizon
        for message_id in [k for k, at in self._seen.items() if at <= cutoff]:
            del self._seen[message_id]

    @property
    def applied(self) -> list[object]:
        with self._lock:
            return list(self._applied)

    @property
    def remembered(self) -> int:
        with self._lock:
            return len(self._seen)


class SplitLedger(Ledger):
    """The wrong shape, kept runnable so the failure can be asserted rather than asserted about.

    Effects go to one store and ids to another, with `crash_between` standing in for the process
    dying, the second write timing out, or the two stores simply not sharing a transaction.
    """

    crash_between = False

    def commit(self, message_id: str, entry: object) -> bool:
        now = self._clock()
        with self._lock:
            self._evict(now)
            if message_id in self._seen:
                return False
            self._applied.append(entry)  # store A
        if self.crash_between:
            raise RuntimeError("crashed after applying the effect, before recording the id")
        with self._lock:
            self._seen[message_id] = now  # store B
        return True


class EffectivelyOnceConsumer:
    """At-least-once delivery plus an idempotent, windowed consumer = effectively-once processing.

    Wraps a subscription; the broker is untouched and unaware. This is the only place in the
    system that may use the phrase "once", and it may only use it with the horizon attached.
    """

    def __init__(
        self,
        broker: Broker,
        subscription: Subscription,
        effect: Callable[[Message], object],
        ledger: Ledger,
        *,
        horizon: float,
        strict: bool = True,
    ) -> None:
        if subscription.strategy.mode is not DeliveryMode.AT_LEAST_ONCE:
            raise ExactlyOnceImpossible(
                "effectively-once is built on at-least-once; at-most-once has nothing to dedupe"
            )
        required = subscription.ack_timeout * subscription.max_attempts
        if strict and horizon < required:
            raise ExactlyOnceImpossible(
                f"horizon {horizon}s is shorter than the broker's own redelivery window "
                f"({subscription.ack_timeout} x {subscription.max_attempts} = {required}s); "
                f"a duplicate the broker can still produce would be reprocessed"
            )
        self.horizon = horizon
        self.required_horizon = required
        self._broker = broker
        self._sub = subscription
        self._effect = effect
        self._ledger = ledger

    def process(self, *, max_messages: int = 1, lose_ack: bool = False) -> tuple[int, int]:
        """Returns (applied, suppressed). `lose_ack` injects the failure the whole design is about.

        Order matters and is not negotiable: commit, then ack. Ack-then-commit would turn a crash
        into a lost payment, which is the one outcome worse than a duplicate.
        """
        applied = suppressed = 0
        for message in self._broker.poll(self._sub, max_messages):
            if self._ledger.commit(message.id, self._effect(message)):
                applied += 1
            else:
                suppressed += 1
            if not lose_ack:
                self._broker.ack(self._sub, message.id)
        return applied, suppressed


def _payments_broker(clock: FakeClock) -> tuple[Broker, Subscription]:
    broker = Broker(clock)
    sub = broker.subscribe(
        "payments.#", mode=DeliveryMode.AT_LEAST_ONCE, ack_timeout=5.0, max_attempts=3
    )
    return broker, sub


def main() -> None:
    # --- 1. a real duplicate, suppressed --------------------------------------
    clock = FakeClock()
    broker, sub = _payments_broker(clock)
    ledger = Ledger(clock, horizon=30.0)
    consumer = EffectivelyOnceConsumer(
        broker, sub, lambda m: m.payload["amount"], ledger, horizon=30.0
    )
    assert consumer.required_horizon == 15.0

    broker.publish("payments.captured", {"amount": 500})
    assert consumer.process(lose_ack=True) == (1, 0)
    assert ledger.applied == [500]

    clock.advance(6.0)
    assert broker.sweep() == 0, "the deadline lapsed, so a redelivery is due"
    applied, suppressed = consumer.process()
    assert (applied, suppressed) == (0, 1), (applied, suppressed)
    assert sub.stats.delivered == 2, "the broker really did deliver it twice"
    assert ledger.applied == [500], ledger.applied
    print(f"broker delivered the payment {sub.stats.delivered}x; ledger charged it "
          f"{len(ledger.applied)}x for {ledger.applied[0]}")

    # --- 2. two stores lose the race -----------------------------------------
    clock = FakeClock()
    broker, sub = _payments_broker(clock)
    split = SplitLedger(clock, horizon=30.0)
    split_consumer = EffectivelyOnceConsumer(
        broker, sub, lambda m: m.payload["amount"], split, horizon=30.0
    )
    broker.publish("payments.captured", {"amount": 700})
    split.crash_between = True
    try:
        split_consumer.process(lose_ack=True)
        raise AssertionError("the injected crash should have propagated")
    except RuntimeError:
        pass
    split.crash_between = False
    assert split.applied == [700] and split.remembered == 0

    clock.advance(6.0)
    broker.sweep()
    assert split_consumer.process() == (1, 0), "the id was never recorded, so it looks new"
    assert split.applied == [700, 700], split.applied
    print(f"split stores, crash between the two writes: charged twice {split.applied} — this is "
          f"why the effect and the processed-id share one commit")

    # --- 3. the guarantee is bounded, and the bound is the horizon -----------
    clock = FakeClock()
    broker, sub = _payments_broker(clock)
    narrow = Ledger(clock, horizon=2.0)
    try:
        EffectivelyOnceConsumer(broker, sub, lambda m: m.payload, narrow, horizon=2.0)
        raise AssertionError("an undersized horizon must be refused in strict mode")
    except ExactlyOnceImpossible as exc:
        print(f"strict mode refused the undersized horizon: {exc}")

    lax = EffectivelyOnceConsumer(
        broker, sub, lambda m: m.payload["amount"], narrow, horizon=2.0, strict=False
    )
    broker.publish("payments.captured", {"amount": 900})
    assert lax.process(lose_ack=True) == (1, 0)
    clock.advance(6.0)  # past the 5s ack deadline, and well past the 2s dedupe horizon
    broker.sweep()
    assert narrow.remembered == 1, "eviction is lazy; it happens on the next commit"
    applied, suppressed = lax.process()
    assert (applied, suppressed) == (1, 0), (applied, suppressed)
    assert narrow.applied == [900, 900], narrow.applied
    print(f"horizon 2s < redelivery window {lax.required_horizon}s: the duplicate escaped and "
          f"charged twice {narrow.applied} — the approximation's exact failure boundary")

    # --- 4. the bound holds for the worst case the broker can produce --------
    clock = FakeClock()
    broker, sub = _payments_broker(clock)
    ledger = Ledger(clock, horizon=15.0)
    consumer = EffectivelyOnceConsumer(
        broker, sub, lambda m: m.payload["amount"], ledger, horizon=15.0
    )
    broker.publish("payments.captured", {"amount": 1200})
    assert consumer.process(lose_ack=True) == (1, 0)
    for _ in range(2):  # every redelivery the broker will ever make for this message
        clock.advance(5.0)
        broker.sweep()
        assert consumer.process(lose_ack=True) == (0, 1)
    clock.advance(5.0)
    assert broker.sweep() == 1, "attempt budget exhausted -> dead letter"
    assert ledger.applied == [1200], ledger.applied
    assert sub.stats.delivered == 3
    dead = broker.dead_letters
    assert len(dead) == 1 and dead[0].message.attempt == 3
    print(f"horizon == ack_timeout x max_attempts: {sub.stats.delivered} deliveries, "
          f"{len(ledger.applied)} charge, then dead-lettered — DLQ replay is outside the promise")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
