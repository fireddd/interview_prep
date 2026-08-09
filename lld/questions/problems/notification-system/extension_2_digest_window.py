"""Extension 2 (Senior) — Digest windows: "one email an hour, not forty".

A busy repository, a chatty support queue or a shared document generate dozens of notifications per
hour, and the user's actual request is not "send fewer" — it is "send them together". So each
(user, category) gets a **tumbling window**: the first notification opens it, later ones join it,
and when it closes the whole batch ships as one notification rendered from a *different* template.

This is where a digest stops being a loop and starts being a design problem, and each of these is
asserted below:

* **A digest spends one rate-limit token per channel, not N.** That is the feature. It also means
  the per-user budget stops bounding "notifications" and starts bounding "digests", which is a real
  weakening and has to be said out loud rather than discovered in production.
* **The window is tumbling, not sliding.** A window that extended on every arrival would let a
  chatty category starve forever — an hourly digest that never closes because something happens
  every four minutes. The close time is fixed by the *first* fragment.
* **Flush must snapshot-and-clear atomically.** A fragment arriving mid-flush has to land in the
  next window; losing it or emitting it twice are both easy and both invisible. Proven under 8
  threads below.
* **Preferences are re-read at flush, not at admission.** A user who opts out during the window is
  not in the digest, because the flush goes through `service.notify` like any other send.
* **Quiet hours still win.** A window that closes at 23:30 produces a digest the service defers to
  07:00 — batching does not get to skip the pipeline it feeds.
* **`CRITICAL` is never batched.** "Someone is in your account, and four other things happened" is
  not a security alert.
* **A window holding one item is not a digest of one.** It ships with its original template, which
  is the case that exposes how different the digest template is from its constituents.

Client contract delta:
* Callers must drive `DigestingNotifier.run_due()` instead of `NotificationService.run_due()`. The
  service's heap knows nothing about windows; calling it directly drains retries and never closes a
  window.
* `notify` on a digested category returns `DEFERRED` receipts whose `next_attempt_at` is the window
  close. They are **mirrors** of the eventual digest's receipts and are updated in place as it
  progresses — which is not a new rule, it is the base contract's "receipts are live objects"
  applied one level up. Read `detail` to find which digest carried your notification.
* Per-channel rate-limit budgets now meter digests, not notifications.
* The digest template must exist for the same channels as its constituents, or those channels are
  suppressed with a reason.

    python3 problems/notification-system/extension_2_digest_window.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Mapping

from solution import (
    SECONDS_PER_HOUR,
    ChannelType,
    DeliveryReceipt,
    DeliveryStatus,
    EmailChannel,
    NoRetry,
    NotificationRequest,
    NotificationService,
    PreferenceStore,
    Priority,
    PushChannel,
    QuietHours,
    SmsChannel,
    Template,
    TemplateRegistry,
    UserPreferences,
    UserRateLimiter,
    FakeClock,
)

_TERMINAL = {
    DeliveryStatus.SENT,
    DeliveryStatus.FAILED,
    DeliveryStatus.SUPPRESSED,
    DeliveryStatus.RATE_LIMITED,
}


@dataclass(frozen=True, slots=True)
class DigestPolicy:
    """How one category batches. `window` is measured from the first fragment, never extended."""

    window: float
    digest_template_id: str
    min_items: int = 2


@dataclass(slots=True)
class _Window:
    closes_at: float
    requests: list[NotificationRequest] = field(default_factory=list)
    receipts: list[DeliveryReceipt] = field(default_factory=list)


class DigestingNotifier:
    """Batches notifications per (user, category) in front of an untouched `NotificationService`.

    Composition, not a subclass: the service's pipeline is exactly what a digest wants to run
    *once* instead of N times, so the wrapper's whole job is deciding what a single send contains.
    """

    def __init__(
        self,
        service: NotificationService,
        templates: TemplateRegistry,
        preferences: PreferenceStore,
        policies: Mapping[str, DigestPolicy],
        summarise: Callable[[NotificationRequest], str],
        clock: Callable[[], float],
    ) -> None:
        self._service = service
        self._templates = templates
        self._preferences = preferences
        self._policies = dict(policies)
        self._summarise = summarise
        self._clock = clock
        self._windows: dict[tuple[str, str], _Window] = {}
        self._mirrors: list[tuple[DeliveryReceipt, DeliveryReceipt]] = []
        self._lock = threading.Lock()
        self.emitted: list[tuple[str, str, list[str]]] = []

    # -- public API ---------------------------------------------------------

    def notify(self, request: NotificationRequest) -> list[DeliveryReceipt]:
        policy = self._policies.get(request.category)
        if policy is None or request.priority is Priority.CRITICAL:
            return self._service.notify(request)

        prefs = self._preferences.get(request.user_id)
        now = self._clock()
        considered = sorted(
            prefs.channels_for(request.category)
            | self._templates.channels_for(policy.digest_template_id),
            key=lambda c: c.value,
        )
        key = (request.user_id, request.category)
        with self._lock:
            window = self._windows.get(key)
            if window is None:
                # Tumbling: the close time is set by the first fragment and never moves.
                window = self._windows[key] = _Window(closes_at=now + policy.window)
            receipts = [
                DeliveryReceipt(
                    notification_id=f"digest-pending:{key[0]}:{key[1]}",
                    user_id=request.user_id,
                    channel=channel,
                    status=DeliveryStatus.DEFERRED,
                    detail=f"batched into the {request.category} digest closing at "
                           f"{window.closes_at:.0f}",
                    next_attempt_at=window.closes_at,
                )
                for channel in considered
            ]
            window.requests.append(request)
            window.receipts.extend(receipts)
        return receipts

    def run_due(self, limit: int = 100) -> int:
        """Close every ripe window, then drain the service's heap. One call for the worker loop."""
        flushed = self.flush_ripe()
        drained = self._service.run_due(limit)
        self._sync()
        return flushed + drained

    def flush_ripe(self, *, force: bool = False) -> int:
        now = self._clock()
        with self._lock:
            ripe = [k for k, w in self._windows.items() if force or w.closes_at <= now]
            # Snapshot and clear together: a fragment arriving between these two lines would
            # otherwise be emitted twice or lost, depending on which side of the pop it landed.
            batches = [(k, self._windows.pop(k)) for k in ripe]
        for key, window in batches:
            self._emit(key, window)
        self._sync()
        return len(batches)

    @property
    def open_windows(self) -> int:
        with self._lock:
            return len(self._windows)

    def next_close_at(self) -> float | None:
        with self._lock:
            return min((w.closes_at for w in self._windows.values()), default=None)

    # -- internals ----------------------------------------------------------

    def _emit(self, key: tuple[str, str], window: _Window) -> None:
        user_id, category = key
        policy = self._policies[category]
        items = window.requests
        if not items:
            return

        if len(items) < policy.min_items:
            # Not a digest. One notification with its own template — which is why the digest
            # template is a separate registration rather than a variant of the constituent one.
            source = self._service.notify(items[0])
            summaries = [self._summarise(items[0])]
        else:
            summaries = [self._summarise(r) for r in items]
            priority = max((r.priority for r in items), key=lambda p: p.value)
            source = self._service.notify(NotificationRequest(
                user_id=user_id,
                category=category,
                template_id=policy.digest_template_id,
                context={"count": len(items), "items": "; ".join(summaries)},
                priority=priority,
            ))
        self.emitted.append((user_id, category, summaries))

        by_channel = {r.channel: r for r in source}
        with self._lock:
            for mirror in window.receipts:
                origin = by_channel.get(mirror.channel)
                if origin is None:
                    mirror.status = DeliveryStatus.SUPPRESSED
                    mirror.detail = (
                        f"no {mirror.channel.value} variant of the digest template "
                        f"{policy.digest_template_id!r}"
                    )
                    mirror.next_attempt_at = None
                    continue
                self._mirrors.append((origin, mirror))
        self._sync()

    def _sync(self) -> None:
        """Mirror each digest receipt onto the placeholders handed to the original callers."""
        with self._lock:
            remaining: list[tuple[DeliveryReceipt, DeliveryReceipt]] = []
            for origin, mirror in self._mirrors:
                mirror.notification_id = origin.notification_id
                mirror.status = origin.status
                mirror.attempts = origin.attempts
                mirror.provider_id = origin.provider_id
                mirror.next_attempt_at = origin.next_attempt_at
                mirror.detail = f"{origin.detail} (in digest {origin.notification_id})"
                if origin.status not in _TERMINAL:
                    remaining.append((origin, mirror))
            self._mirrors = remaining


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _build(clock: FakeClock, *, capacity: int = 20, quiet: QuietHours | None = None):
    templates = TemplateRegistry()
    templates.register(Template("comment", ChannelType.EMAIL, "New comment on {doc}",
                                "{author} commented on {doc}."))
    templates.register(Template("comment", ChannelType.PUSH, "New comment", "{author} on {doc}"))
    templates.register(Template("comment_digest", ChannelType.EMAIL, "{count} new comments",
                                "While you were away: {items}."))
    templates.register(Template("comment_digest", ChannelType.PUSH, "{count} new comments",
                                "{items}", 60))
    templates.register(Template("security_alert", ChannelType.SMS, "",
                                "New sign-in from {city}.", 60))

    prefs = PreferenceStore()
    prefs.save(UserPreferences(
        user_id="u1",
        addresses={ChannelType.EMAIL: "ada@example.com", ChannelType.PUSH: "device-ada",
                   ChannelType.SMS: "+15551234567"},
        enabled={"social": {ChannelType.EMAIL, ChannelType.PUSH},
                 "security": {ChannelType.SMS}},
        quiet_hours=quiet,
    ))

    channels = {ChannelType.EMAIL: EmailChannel(), ChannelType.PUSH: PushChannel(),
                ChannelType.SMS: SmsChannel()}
    service = NotificationService(
        templates, prefs, channels, retry_policy=NoRetry(),
        rate_limiter=UserRateLimiter(capacity, 1.0 / 3600.0, clock), clock=clock)
    notifier = DigestingNotifier(
        service, templates, prefs,
        policies={"social": DigestPolicy(window=SECONDS_PER_HOUR, digest_template_id="comment_digest")},
        summarise=lambda r: f"{r.context['author']} on {r.context['doc']}",
        clock=clock,
    )
    return notifier, service, prefs, channels


def _comment(author: str, doc: str) -> NotificationRequest:
    return NotificationRequest("u1", "social", "comment", {"author": author, "doc": doc})


def main() -> None:
    # --- 1. four notifications, one email --------------------------------
    clock = FakeClock(start=12 * SECONDS_PER_HOUR)
    notifier, service, prefs, channels = _build(clock, capacity=2)
    email = channels[ChannelType.EMAIL]

    held = [notifier.notify(_comment(a, "design-doc")) for a in ("Ada", "Bo", "Cy", "Di")]
    assert all(r.status is DeliveryStatus.DEFERRED for batch in held for r in batch)
    assert notifier.open_windows == 1 and len(email.outbox) == 0
    assert notifier.next_close_at() == 12 * SECONDS_PER_HOUR + SECONDS_PER_HOUR
    print(f"4 comments batched into 1 open window closing in "
          f"{(notifier.next_close_at() - clock()) / 60:.0f} min; 0 emails so far")

    clock.advance(SECONDS_PER_HOUR)
    assert notifier.run_due() == 1
    assert len(email.outbox) == 1, len(email.outbox)
    body = email.outbox[0][1].body
    assert body == "While you were away: Ada on design-doc; Bo on design-doc; " \
                   "Cy on design-doc; Di on design-doc.", body
    print(f"window closed -> 1 email: {body!r}")

    # The rate-limit budget is 2 per hour. Unbatched, comments 3 and 4 would have been
    # RATE_LIMITED; batched, the whole window costs one token per channel.
    first = held[0][0]
    assert first.status is DeliveryStatus.SENT, first.detail
    assert all(r.status is DeliveryStatus.SENT for batch in held for r in batch)
    assert "in digest" in first.detail
    print(f"mirrored receipt for comment 1 now reads {first.status.value}: {first.detail}")

    unbatched = [service.notify(_comment(a, "other-doc")) for a in ("Ed", "Fi", "Gil")]
    statuses = [next(r for r in b if r.channel is ChannelType.EMAIL).status for b in unbatched]
    assert statuses == [DeliveryStatus.SENT, DeliveryStatus.RATE_LIMITED,
                        DeliveryStatus.RATE_LIMITED], statuses
    print(f"same budget without batching: {[s.value for s in statuses]} — the digest is what "
          f"bought those sends")

    # --- 2. tumbling, not sliding ----------------------------------------
    clock2 = FakeClock(start=12 * SECONDS_PER_HOUR)
    notifier2, _, _, channels2 = _build(clock2)
    notifier2.notify(_comment("Ada", "spec"))
    close = notifier2.next_close_at()
    for _ in range(5):
        clock2.advance(10 * 60.0)  # a fragment every ten minutes, forever
        notifier2.notify(_comment("Bo", "spec"))
        assert notifier2.next_close_at() == close, "a sliding window would starve this user"
        notifier2.run_due()
    clock2.advance(10 * 60.0)
    assert notifier2.run_due() == 1
    assert len(channels2[ChannelType.EMAIL].outbox) == 1
    assert notifier2.emitted[-1][2].count("Bo on spec") == 5
    print(f"steady 10-min arrivals for an hour still shipped exactly once, with "
          f"{len(notifier2.emitted[-1][2])} items — tumbling, not sliding")

    # --- 3. opt-out mid-window, and quiet hours over the close ------------
    clock3 = FakeClock(start=22 * SECONDS_PER_HOUR + 45 * 60.0)  # 22:45, quiet 22:00-07:00
    notifier3, service3, prefs3, channels3 = _build(clock3, quiet=QuietHours(22, 7))
    pending = [notifier3.notify(_comment(a, "roadmap")) for a in ("Ada", "Bo")]
    prefs3.opt_out("u1", "social", ChannelType.PUSH)

    clock3.advance(SECONDS_PER_HOUR)  # 23:45 — the window closes inside quiet hours
    assert notifier3.run_due() == 1
    push_receipt = next(r for r in pending[0] if r.channel is ChannelType.PUSH)
    email_receipt = next(r for r in pending[0] if r.channel is ChannelType.EMAIL)
    assert push_receipt.status is DeliveryStatus.SUPPRESSED, push_receipt.status
    assert email_receipt.status is DeliveryStatus.DEFERRED, email_receipt.status
    wake = email_receipt.next_attempt_at - clock3()
    assert abs(wake - (7 * SECONDS_PER_HOUR + 15 * 60.0)) < 1e-6, wake
    assert len(channels3[ChannelType.EMAIL].outbox) == 0
    print(f"opted out of push mid-window -> suppressed; email digest deferred "
          f"{wake / 3600:.2f}h to the 07:00 boundary")

    clock3.advance(wake)
    notifier3.run_due()
    assert email_receipt.status is DeliveryStatus.SENT, email_receipt.detail
    assert len(channels3[ChannelType.EMAIL].outbox) == 1
    print(f"07:00: digest drained and sent — {channels3[ChannelType.EMAIL].outbox[0][1].body!r}")

    # --- 4. CRITICAL is never batched, and a window of one is not a digest -
    clock4 = FakeClock(start=12 * SECONDS_PER_HOUR)
    notifier4, _, _, channels4 = _build(clock4)
    alert = notifier4.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Lagos"}, Priority.CRITICAL))
    assert next(r for r in alert if r.channel is ChannelType.SMS).status is DeliveryStatus.SENT
    assert notifier4.open_windows == 0
    print("CRITICAL security alert went straight out; no window was opened")

    lone = notifier4.notify(_comment("Ada", "one-off"))
    clock4.advance(SECONDS_PER_HOUR)
    notifier4.run_due()
    assert next(r for r in lone if r.channel is ChannelType.EMAIL).status is DeliveryStatus.SENT
    body = channels4[ChannelType.EMAIL].outbox[-1][1].body
    assert body == "Ada commented on one-off.", body
    print(f"a window of one shipped with its own template, not a digest of 1: {body!r}")

    # --- 5. fragments arriving mid-flush are neither lost nor doubled -----
    clock5 = FakeClock(start=12 * SECONDS_PER_HOUR)
    notifier5, _, _, _ = _build(clock5, capacity=10_000)
    stop = threading.Event()

    def producer(worker: int) -> None:
        for n in range(25):
            notifier5.notify(_comment(f"w{worker}", f"d{n}"))

    def flusher() -> None:
        while not stop.is_set():
            notifier5.flush_ripe(force=True)

    threads = [threading.Thread(target=producer, args=(i,)) for i in range(8)]
    pump = threading.Thread(target=flusher)
    pump.start()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    stop.set()
    pump.join()
    notifier5.flush_ripe(force=True)

    delivered = [item for _, _, items in notifier5.emitted for item in items]
    expected = [f"w{i} on d{n}" for i in range(8) for n in range(25)]
    assert len(delivered) == 200, len(delivered)
    assert sorted(delivered) == sorted(expected), "every fragment exactly once"
    assert notifier5.open_windows == 0
    print(f"8 producers x 25 comments against a concurrent flusher: {len(delivered)} items across "
          f"{len(notifier5.emitted)} digests, none lost, none duplicated")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
