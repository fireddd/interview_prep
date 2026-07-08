"""
=============================================================================
Day 23 — Design a Notification System (push / email / SMS)
=============================================================================

Probed at: Amazon, Uber, Stripe, Airbnb, and most infra/platform loops.

A deceptively deep platform question. Sending one email is trivial; the design
is about the CONTROL PLANE around delivery at scale: multi-channel dispatch,
DEDUP (never send the same notification twice), RETRIES with exponential backoff
on transient provider failures, per-user PREFERENCES / opt-outs, and RATE LIMITS
so you don't spam a user or blow a provider quota.

We walk the 7-step frame, then build a runnable DISPATCHER that models dedup,
per-channel retry with backoff, preference filtering, and rate limiting.
Deterministic — providers are stubs, time is injected.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - notify(user, type, payload) -> deliver via the user's chosen CHANNELS
     (push / email / SMS / in-app).
   - Respect per-user PREFERENCES and opt-outs per (channel, notification type).
   - IDEMPOTENT: a duplicate request (same idempotency key) sends once.
   - Retry transient provider failures with backoff; give up after N tries.
   - Rate-limit per user (don't spam) and per provider (respect quotas).

2) NON-FUNCTIONAL REQUIREMENTS
   - Reliable AT-LEAST-ONCE delivery + dedup to make it EFFECTIVELY-once.
   - High throughput, async: the caller enqueues and returns; workers deliver.
   - Isolation: a slow/broken channel (SMS provider down) must not block others.
   - Auditable: every attempt logged (compliance, debugging, "did they get it?").

3) CAPACITY ESTIMATION
   - 100M users, ~10 notifications/user/day => 1B/day => ~11.5k/sec avg, 5x peak.
   - Fan-out to up to 3 channels => up to ~35k provider calls/sec.
   - Provider calls are slow + failure-prone => a QUEUE + worker pool per channel
     absorbs bursts and isolates failures. Dedup store: keyed by idempotency key,
     ~1B keys/day with a TTL.

4) API
   - POST /notifications {user_id, type, payload, idempotency_key}
   - Preferences: GET/PUT /users/{id}/preferences  (channel x type opt-in map)

5) DATA MODEL
   - preferences: user_id -> {(type, channel): enabled}
   - dedup: idempotency_key -> sent_at (TTL'd) — the "have we sent this?" set
   - outbox/attempts: notification_id | channel | attempt | status | next_retry
   - rate limit: per-user + per-provider counters (see Day 19 limiter)

6) HIGH-LEVEL DESIGN
   caller ─▶ [API] ─▶ dedup check ─▶ [Queue] ─▶ per-channel WORKERS
                          │                          │  push worker ─▶ APNs/FCM
                    (idempotency key)                │  email worker ─▶ SES
                                                     │  sms worker  ─▶ Twilio
              preferences filter + rate limit ───────┘   each retries w/ backoff
                                                          on transient failure

7) DEEP DIVE & BOTTLENECKS — the HARD PART: dedup + retries/backoff + prefs/limits
   - DEDUP: callers pass an idempotency key (e.g. "order_shipped:{order_id}").
     Before sending, atomically check-and-set the key; if present, skip. This
     makes retried/duplicate requests EFFECTIVELY-once despite at-least-once
     queues. (Same idea as a payment idempotency key.)
   - RETRY + BACKOFF: provider calls fail transiently (429, 5xx, timeout). Retry
     with EXPONENTIAL backoff + jitter, capped attempts, then dead-letter. Do NOT
     retry permanent failures (invalid address) — classify the error first.
   - PREFERENCES: filter channels by the user's opt-in map BEFORE dispatch; a
     disabled channel is silently dropped (and audited).
   - RATE LIMITS: cap per-user sends (anti-spam) and per-provider throughput
     (quota) — reuse the Day 19 limiter.
   - ISOLATION: one queue/worker pool PER channel so a down SMS provider doesn't
     stall push/email.

Below: a runnable dispatcher proving dedup, backoff schedule, preference
filtering, and rate limiting — with a flaky provider stub and injected clock.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Set, Tuple


class Channel(Enum):
    PUSH = "push"
    EMAIL = "email"
    SMS = "sms"


class DeliveryResult(Enum):
    SENT = "sent"
    TRANSIENT_FAILURE = "transient"   # retryable (429/5xx/timeout)
    PERMANENT_FAILURE = "permanent"   # do NOT retry (bad address)


# --- Backoff schedule (pure, testable) ---------------------------------------

def backoff_delays(base: float, attempts: int, factor: float = 2.0,
                   cap: float = 60.0) -> List[float]:
    """Exponential backoff schedule: base * factor**i, capped. Pure function.

    Real systems add JITTER (randomized within the delay) to avoid thundering-
    herd retries; we keep it deterministic here and note jitter in takeaways.
    """
    delays = []
    for i in range(attempts):
        delays.append(min(cap, base * (factor ** i)))
    return delays


# --- Injectable clock --------------------------------------------------------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


# --- Per-user preferences ----------------------------------------------------

class Preferences:
    """(notification_type, channel) -> enabled. Default: enabled unless opted out."""

    def __init__(self) -> None:
        self._opted_out: Set[Tuple[str, Channel]] = set()

    def opt_out(self, ntype: str, channel: Channel) -> None:
        self._opted_out.add((ntype, channel))

    def is_enabled(self, ntype: str, channel: Channel) -> bool:
        return (ntype, channel) not in self._opted_out


# --- Rate limiter (per key; reuses the token-bucket idea from Day 19) ---------

class RateLimiter:
    def __init__(self, limit: int, window: float, clock: FakeClock):
        self._limit = limit
        self._window = window
        self._clock = clock
        self._hits: Dict[str, List[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock.now()
        hits = [t for t in self._hits.get(key, []) if t > now - self._window]
        if len(hits) >= self._limit:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True


# --- Notification + dispatcher -----------------------------------------------

@dataclass
class Notification:
    user_id: str
    ntype: str
    channels: List[Channel]
    payload: str
    idempotency_key: str


@dataclass
class AttemptLog:
    channel: Channel
    attempts: int
    final: DeliveryResult


# A provider is a stub: (channel, user, payload, attempt) -> DeliveryResult.
Provider = Callable[[Channel, str, str, int], DeliveryResult]


class NotificationDispatcher:
    """Control plane over delivery: dedup, preference filter, rate limit, and
    per-channel retry with backoff. Providers are injected stubs so the demo is
    deterministic and network-free."""

    def __init__(self, provider: Provider, clock: FakeClock,
                 max_attempts: int = 4, base_backoff: float = 1.0,
                 user_limiter: Optional[RateLimiter] = None):
        self._provider = provider
        self._clock = clock
        self._max_attempts = max_attempts
        self._backoff = backoff_delays(base_backoff, max_attempts)
        self._dedup: Dict[str, float] = {}                 # idempotency_key->ts
        self._prefs: Dict[str, Preferences] = {}
        self._user_limiter = user_limiter
        self.audit: List[Tuple[str, Channel, str]] = []    # (idem_key, ch, event)

    def set_preferences(self, user_id: str, prefs: Preferences) -> None:
        self._prefs[user_id] = prefs

    def _enabled_channels(self, n: Notification) -> List[Channel]:
        prefs = self._prefs.get(n.user_id)
        if prefs is None:
            return list(n.channels)
        return [c for c in n.channels if prefs.is_enabled(n.ntype, c)]

    def dispatch(self, n: Notification) -> Dict[Channel, AttemptLog]:
        """Deliver a notification. Returns per-channel attempt logs.

        DEDUP first (idempotency key): a repeat request is a no-op. Then filter
        by preferences and per-user rate limit, then deliver each channel with
        retry+backoff."""
        # 1) DEDUP — effectively-once despite at-least-once callers.
        if n.idempotency_key in self._dedup:
            self.audit.append((n.idempotency_key, Channel.PUSH, "deduped"))
            return {}
        self._dedup[n.idempotency_key] = self._clock.now()

        # 2) per-user RATE LIMIT (anti-spam).
        if self._user_limiter is not None and not self._user_limiter.allow(n.user_id):
            self.audit.append((n.idempotency_key, Channel.PUSH, "rate_limited"))
            return {}

        # 3) PREFERENCE filter.
        channels = self._enabled_channels(n)

        # 4) deliver each enabled channel with retry+backoff (isolated).
        results: Dict[Channel, AttemptLog] = {}
        for channel in channels:
            results[channel] = self._deliver_with_retry(n, channel)
        return results

    def _deliver_with_retry(self, n: Notification, channel: Channel) -> AttemptLog:
        for attempt in range(1, self._max_attempts + 1):
            result = self._provider(channel, n.user_id, n.payload, attempt)
            if result == DeliveryResult.SENT:
                self.audit.append((n.idempotency_key, channel, f"sent@{attempt}"))
                return AttemptLog(channel, attempt, DeliveryResult.SENT)
            if result == DeliveryResult.PERMANENT_FAILURE:
                self.audit.append((n.idempotency_key, channel, "permanent_fail"))
                return AttemptLog(channel, attempt, DeliveryResult.PERMANENT_FAILURE)
            # transient: back off (advance injected clock) and retry
            if attempt < self._max_attempts:
                self._clock.advance(self._backoff[attempt - 1])
        self.audit.append((n.idempotency_key, channel, "dead_letter"))
        return AttemptLog(channel, self._max_attempts, DeliveryResult.TRANSIENT_FAILURE)


# --- Demos -------------------------------------------------------------------

def _always_sends(_ch, _u, _p, _attempt) -> DeliveryResult:
    return DeliveryResult.SENT


def demo_dedup_effectively_once() -> None:
    clock = FakeClock()
    d = NotificationDispatcher(_always_sends, clock)
    n = Notification("u1", "order_shipped", [Channel.EMAIL], "shipped!",
                     idempotency_key="order_shipped:42")
    r1 = d.dispatch(n)
    r2 = d.dispatch(n)                            # duplicate request
    assert r1 and r1[Channel.EMAIL].final == DeliveryResult.SENT
    assert r2 == {}                              # deduped: no second send
    assert ("order_shipped:42", Channel.PUSH, "deduped") in d.audit
    print("[ok] dedup: duplicate idempotency key sends exactly once")


def demo_retry_with_backoff() -> None:
    # Provider fails transiently twice, then succeeds on the 3rd attempt.
    calls = {"n": 0}

    def flaky(_ch, _u, _p, attempt) -> DeliveryResult:
        calls["n"] += 1
        return DeliveryResult.SENT if attempt >= 3 else DeliveryResult.TRANSIENT_FAILURE

    clock = FakeClock()
    d = NotificationDispatcher(flaky, clock, max_attempts=5, base_backoff=1.0)
    n = Notification("u1", "promo", [Channel.PUSH], "hi", "promo:1")
    log = d.dispatch(n)[Channel.PUSH]
    assert log.final == DeliveryResult.SENT
    assert log.attempts == 3
    # Backoff advanced the clock by 1 + 2 = 3s across the two failed attempts.
    assert clock.now() == 3.0
    print(f"[ok] retry+backoff: succeeded on attempt {log.attempts}, "
          f"waited {clock.now()}s total")


def demo_permanent_failure_no_retry() -> None:
    # A permanent failure (bad address) must NOT be retried.
    calls = {"n": 0}

    def permanent(_ch, _u, _p, _attempt) -> DeliveryResult:
        calls["n"] += 1
        return DeliveryResult.PERMANENT_FAILURE

    clock = FakeClock()
    d = NotificationDispatcher(permanent, clock, max_attempts=5)
    n = Notification("u1", "verify", [Channel.EMAIL], "code", "verify:1")
    log = d.dispatch(n)[Channel.EMAIL]
    assert log.final == DeliveryResult.PERMANENT_FAILURE
    assert calls["n"] == 1                        # tried exactly once, no retry
    print("[ok] permanent failure classified: 1 attempt, no wasteful retries")


def demo_dead_letter_after_max() -> None:
    clock = FakeClock()
    d = NotificationDispatcher(lambda *_: DeliveryResult.TRANSIENT_FAILURE,
                               clock, max_attempts=4, base_backoff=1.0)
    n = Notification("u1", "alert", [Channel.SMS], "!", "alert:1")
    log = d.dispatch(n)[Channel.SMS]
    assert log.final == DeliveryResult.TRANSIENT_FAILURE
    assert log.attempts == 4                      # exhausted, dead-lettered
    assert ("alert:1", Channel.SMS, "dead_letter") in d.audit
    print("[ok] dead-letter after max attempts (no infinite retry)")


def demo_preferences_filter() -> None:
    clock = FakeClock()
    d = NotificationDispatcher(_always_sends, clock)
    prefs = Preferences()
    prefs.opt_out("promo", Channel.SMS)           # user hates promo texts
    d.set_preferences("u1", prefs)
    n = Notification("u1", "promo", [Channel.EMAIL, Channel.SMS], "sale", "promo:9")
    results = d.dispatch(n)
    assert Channel.EMAIL in results               # allowed
    assert Channel.SMS not in results             # opted out => dropped
    print("[ok] preference filter: opted-out channel dropped, others sent")


def demo_rate_limit_antispam() -> None:
    clock = FakeClock()
    limiter = RateLimiter(limit=2, window=60.0, clock=clock)
    d = NotificationDispatcher(_always_sends, clock, user_limiter=limiter)
    sent = 0
    for i in range(5):
        r = d.dispatch(Notification("u1", "ping", [Channel.PUSH], "p", f"ping:{i}"))
        if r:
            sent += 1
    # Only 2 within the window; the rest are rate-limited (anti-spam).
    assert sent == 2
    print(f"[ok] per-user rate limit: {sent}/5 sent, rest throttled")


def demo_backoff_schedule_helper() -> None:
    assert backoff_delays(1.0, 4) == [1.0, 2.0, 4.0, 8.0]
    assert backoff_delays(1.0, 8, cap=10.0) == [1, 2, 4, 8, 10, 10, 10, 10]
    print("[ok] backoff_delays: exponential, capped")


def main() -> None:
    demo_dedup_effectively_once()
    demo_retry_with_backoff()
    demo_permanent_failure_no_retry()
    demo_dead_letter_after_max()
    demo_preferences_filter()
    demo_rate_limit_antispam()
    demo_backoff_schedule_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The value is the CONTROL PLANE, not the send. Multi-channel dispatch with
#   per-channel queues/workers ISOLATES failures (a down SMS provider must not
#   stall push/email).
# - DEDUP via an idempotency key makes at-least-once queues EFFECTIVELY-once:
#   check-and-set the key before sending; a repeat request is a no-op (demo).
# - RETRY only TRANSIENT failures (429/5xx/timeout) with EXPONENTIAL backoff +
#   JITTER, capped attempts, then DEAD-LETTER. Never retry permanent failures
#   (bad address) — classify the error first (demo: 1 attempt, no retry).
# - Respect per-user PREFERENCES/opt-outs BEFORE dispatch, and RATE-LIMIT per
#   user (anti-spam) and per provider (quota) — reuse the Day 19 limiter.
# - Everything is AUDITED (sent/deduped/rate_limited/dead_letter) for debugging
#   and compliance ("did the user get it, and why not?").
# - Add jitter to backoff in production to avoid synchronized retry storms; the
#   demo omits it only to stay deterministic.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Uber Engineering — "Uber's Real-Time Push Platform": server-initiated
#   delivery to millions of devices (the RAMEN fan-out pipeline) —
#   https://www.uber.com/blog/real-time-push-platform/
# - Uber Engineering — "Uber's Next-Gen Push Platform on gRPC": the move to
#   gRPC bidirectional streaming for reliable push at scale —
#   https://www.uber.com/blog/ubers-next-gen-push-platform-on-grpc/
# - Stripe — "Designing robust and predictable APIs with idempotency":
#   idempotency keys, the mechanism behind notification DEDUP and safe retries —
#   https://stripe.com/blog/idempotency
# =============================================================================
