"""Extension 3 (Staff) — The opt-out that arrives while the notification is asleep.

**The tension.** The client contract makes two promises that cannot both be true as written:

* `notify` — *"Guarantees an opt-out is absolute."* Opt-outs are the one requirement here with
  legal weight; "stop texting me" is not a preference.
* `run_due` — *"Sharp edge: a resumed delivery re-reads the user's preferences for the address, but
  does not re-run the suppression pipeline. A notification deferred at 23:00 will send at 07:00
  even if the user opted out at midnight."*

So the documented behaviour of the scheduler contradicts the documented guarantee of the API, and
the window is not small: a quiet-hours deferral can hold a delivery for nine hours. The demo below
runs the unmodified service and shows it emailing a user who opted out seven hours earlier.

**Why the obvious fix is wrong.** "Re-run the suppression pipeline at drain" breaks two things.
Re-running the *rate limiter* charges a second token for a delivery that was already admitted, so a
message that failed once can be silently killed by a budget it already paid — and worse, a busy
user's retries start losing to their own new notifications. Re-running *quiet hours* is a
starvation bug wearing a correctness costume: a user who widens their quiet window to 24 hours has
every deferred notification re-deferred forever, and nothing ever tells anyone.

**The resolution.** Split the pipeline by what kind of thing each stage is:

* **Consent stages** (preferences) express a legal state of the world. They are re-evaluated
  immediately before *every* transport attempt, because the answer can change and the old answer is
  not merely stale, it is wrong.
* **Flow-control stages** (rate limit, quiet-hours deferral) express pacing for *this* delivery.
  They are evaluated once, at admission, and never again — re-charging them double-bills and can
  starve.

Flow control still needs a bound, since it is no longer re-checked: a delivery gets a **staleness
horizon**. Held longer than `max_defer` and it is failed as stale rather than sent, because "your
order shipped" is not worth sending three days late and an unbounded deferral is the starvation
this design just refused to accept from the other direction.

**Client contract delta.**
* `notify`'s "an opt-out is absolute" is now true for scheduled deliveries too, and `run_due`'s
  sharp edge is deleted. The new statement, precisely: **no transport call begins after the opt-out
  is visible in the preference store.** Not "no send completes" — the preference read and the
  provider call are not one transaction, so a delivery already inside `_transport` still finishes.
  The window shrinks from up to nine hours to the width of one function call, and saying it is zero
  would be a lie.
* **New terminal transitions.** A `DEFERRED` or `RETRYING` receipt may now become `SUPPRESSED` (the
  user opted out) or `FAILED` (stale) without a transport ever being contacted. Callers that read
  `DEFERRED` as "will definitely send" must stop; the base contract already says receipts are live
  objects, and this widens what they can live into.
* **New required parameter** `max_defer`. There is no safe default: a shipping update tolerates
  hours, a one-time password tolerates none.
* **Cost:** one preference-store read per attempt, on the drain path only.
* **Explicitly not fixed:** the quiet-hours release is unmetered — a deferral skips the rate
  limiter at admission (the pipeline checks quiet hours first), so 07:00 releases the whole night's
  backlog at once. That is a pacing problem for the scheduler (jittered wake times), not a consent
  problem, and conflating the two is how the double-billing bug gets reintroduced.

    python3 problems/notification-system/extension_3_consent_recheck.py
"""
from __future__ import annotations

import threading

from solution import (
    SECONDS_PER_HOUR,
    ChannelType,
    DeliveryReceipt,
    DeliveryStatus,
    EmailChannel,
    FixedDelayRetry,
    FlakySmsChannel,
    NotificationRequest,
    NotificationService,
    PreferenceStore,
    Priority,
    PushChannel,
    QuietHours,
    Template,
    TemplateRegistry,
    UserPreferences,
    UserRateLimiter,
    FakeClock,
)


class ConsentCheckedService(NotificationService):
    """Re-reads consent immediately before every transport attempt; never re-runs flow control.

    Subclassing rather than wrapping, and that is forced rather than chosen: the resumed-delivery
    path is `run_due -> _attempt`, entirely inside the service, so there is no seam a decorator
    could sit on. That absence is the finding — a system whose only correctness-critical hook is a
    private method has an extension point missing, and in a codebase I owned I would promote
    `_attempt` to a small `DeliveryAttempt` collaborator so consent could be composed in.
    """

    def __init__(self, *args: object, max_defer: float, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.max_defer = max_defer
        self.suppressed_after_scheduling = 0
        self.expired_while_deferred = 0
        self._admitted: dict[tuple[str, object], float] = {}
        self._admit_lock = threading.Lock()

    def _dispatch(self, request: NotificationRequest, receipt: DeliveryReceipt,
                  prefs: UserPreferences) -> None:
        # Admission time, recorded once. Everything after this is "how long has this been held".
        with self._admit_lock:
            self._admitted[(receipt.notification_id, receipt.channel)] = self._clock()
        super()._dispatch(request, receipt, prefs)

    def _attempt(self, request: NotificationRequest, receipt: DeliveryReceipt,
                 prefs: UserPreferences) -> None:
        now = self._clock()
        with self._admit_lock:
            admitted = self._admitted.get((receipt.notification_id, receipt.channel), now)
        age = now - admitted

        if age > self.max_defer:
            self.expired_while_deferred += 1
            receipt.status = DeliveryStatus.FAILED
            receipt.detail = (
                f"stale: held {age / SECONDS_PER_HOUR:.1f}h, over the "
                f"{self.max_defer / SECONDS_PER_HOUR:.1f}h horizon"
            )
            receipt.next_attempt_at = None
            return

        # The authoritative consent read. The one in `notify` is a cheap filter that decides which
        # receipts exist; this one decides whether a provider is contacted.
        fresh = self._preferences.get(request.user_id)
        if receipt.channel not in fresh.channels_for(request.category):
            self.suppressed_after_scheduling += 1
            receipt.status = DeliveryStatus.SUPPRESSED
            receipt.detail = (
                f"consent for {request.category} on {receipt.channel.value} was withdrawn after "
                f"scheduling; no transport was contacted"
            )
            receipt.next_attempt_at = None
            return

        super()._attempt(request, receipt, fresh)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _wire(clock: FakeClock, *, checked: bool, max_defer: float = 12 * SECONDS_PER_HOUR,
          sms_failures: int = 0, capacity: int = 50):
    templates = TemplateRegistry()
    templates.register(Template("order_shipped", ChannelType.EMAIL, "Order {order_id} shipped",
                                "Hi {name}, order {order_id} arrives {eta}."))
    templates.register(Template("security_alert", ChannelType.SMS, "",
                                "New sign-in from {city}.", 60))

    prefs = PreferenceStore()
    prefs.save(UserPreferences(
        user_id="u1",
        addresses={ChannelType.EMAIL: "ada@example.com", ChannelType.SMS: "+15551234567"},
        enabled={"transactional": {ChannelType.EMAIL}, "security": {ChannelType.SMS}},
        quiet_hours=QuietHours(start_hour=22, end_hour=7),
    ))

    channels = {ChannelType.EMAIL: EmailChannel(), ChannelType.SMS: FlakySmsChannel(sms_failures),
                ChannelType.PUSH: PushChannel()}
    kwargs = dict(retry_policy=FixedDelayRetry(delay=30.0, max_attempts=4),
                  rate_limiter=UserRateLimiter(capacity, 1.0 / 3600.0, clock), clock=clock)
    if checked:
        service = ConsentCheckedService(templates, prefs, channels, max_defer=max_defer, **kwargs)
    else:
        service = NotificationService(templates, prefs, channels, **kwargs)
    return service, prefs, channels


def _ship(order: str = "A-1") -> NotificationRequest:
    return NotificationRequest("u1", "transactional", "order_shipped",
                               {"name": "Ada", "order_id": order, "eta": "Thursday"})


def main() -> None:
    # --- 1. the bug, reproduced on the unmodified service ------------------
    clock = FakeClock(start=23 * SECONDS_PER_HOUR)
    base, prefs, channels = _wire(clock, checked=False)
    receipt = next(r for r in base.notify(_ship()) if r.channel is ChannelType.EMAIL)
    assert receipt.status is DeliveryStatus.DEFERRED

    clock.advance(SECONDS_PER_HOUR)  # midnight
    prefs.opt_out("u1", "transactional", ChannelType.EMAIL)
    clock.advance(7 * SECONDS_PER_HOUR)  # 07:00, the window closes
    assert base.run_due() == 1
    assert receipt.status is DeliveryStatus.SENT, receipt.status
    assert len(channels[ChannelType.EMAIL].outbox) == 1
    print(f"unmodified service: opted out at 00:00, emailed anyway at 07:00 "
          f"({receipt.status.value}) — the contract says opt-outs are absolute")

    # --- 2. the same sequence, consent re-checked -------------------------
    clock = FakeClock(start=23 * SECONDS_PER_HOUR)
    fixed, prefs, channels = _wire(clock, checked=True)
    receipt = next(r for r in fixed.notify(_ship()) if r.channel is ChannelType.EMAIL)
    assert receipt.status is DeliveryStatus.DEFERRED

    clock.advance(SECONDS_PER_HOUR)
    prefs.opt_out("u1", "transactional", ChannelType.EMAIL)
    clock.advance(7 * SECONDS_PER_HOUR)
    assert fixed.run_due() == 1
    assert receipt.status is DeliveryStatus.SUPPRESSED, receipt.status
    assert len(channels[ChannelType.EMAIL].outbox) == 0, "no transport may be contacted"
    assert fixed.suppressed_after_scheduling == 1
    print(f"consent-checked service: {receipt.status.value} — {receipt.detail}")

    # --- 3. retries obey consent too, and CRITICAL does not buy an exemption
    clock = FakeClock(start=12 * SECONDS_PER_HOUR)  # midday, quiet hours irrelevant
    fixed, prefs, channels = _wire(clock, checked=True, sms_failures=3)
    alert = next(r for r in fixed.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Lagos"}, Priority.CRITICAL))
        if r.channel is ChannelType.SMS)
    assert alert.status is DeliveryStatus.RETRYING and alert.attempts == 1
    sent_before = len(channels[ChannelType.SMS].outbox)

    prefs.opt_out("u1", "security", ChannelType.SMS)
    clock.advance(30.0)
    assert fixed.run_due() == 1
    assert alert.status is DeliveryStatus.SUPPRESSED, alert.status
    assert alert.attempts == 1, "a suppressed attempt is not an attempt"
    assert len(channels[ChannelType.SMS].outbox) == sent_before
    assert fixed.pending == 0
    print(f"a CRITICAL retry after opt-out: {alert.status.value} — CRITICAL overrides quiet hours "
          f"and the rate limit, never consent")

    # --- 4. flow control is charged once, at admission --------------------
    clock = FakeClock(start=12 * SECONDS_PER_HOUR)
    fixed, prefs, channels = _wire(clock, checked=True, sms_failures=1, capacity=1)
    retrying = next(r for r in fixed.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Oslo"})) if r.channel is ChannelType.SMS)
    assert retrying.status is DeliveryStatus.RETRYING, retrying.status  # token already spent

    clock.advance(30.0)
    fixed.run_due()
    assert retrying.status is DeliveryStatus.SENT, retrying.detail
    print(f"retry after an exhausted budget still went out ({retrying.status.value}): a delivery "
          f"pays its rate-limit token once, at admission")

    fresh = next(r for r in fixed.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Kyiv"})) if r.channel is ChannelType.SMS)
    assert fresh.status is DeliveryStatus.RATE_LIMITED, fresh.status
    print(f"a genuinely new notification still pays: {fresh.status.value} — {fresh.detail}")

    # --- 5. the staleness horizon bounds what flow control no longer bounds
    clock = FakeClock(start=23 * SECONDS_PER_HOUR)
    fixed, prefs, channels = _wire(clock, checked=True, max_defer=6 * SECONDS_PER_HOUR)
    stale = next(r for r in fixed.notify(_ship("A-9")) if r.channel is ChannelType.EMAIL)
    assert stale.status is DeliveryStatus.DEFERRED
    clock.advance(8 * SECONDS_PER_HOUR)  # 07:00 — an 8h hold against a 6h horizon
    fixed.run_due()
    assert stale.status is DeliveryStatus.FAILED, stale.status
    assert len(channels[ChannelType.EMAIL].outbox) == 0
    assert fixed.expired_while_deferred == 1
    print(f"held past the horizon: {stale.status.value} — {stale.detail}")

    # And the same notification under a horizon that fits still sends: the rule is a bound on
    # staleness, not a second opinion about quiet hours.
    clock = FakeClock(start=23 * SECONDS_PER_HOUR)
    fixed, prefs, channels = _wire(clock, checked=True, max_defer=12 * SECONDS_PER_HOUR)
    ok = next(r for r in fixed.notify(_ship("A-10")) if r.channel is ChannelType.EMAIL)
    clock.advance(8 * SECONDS_PER_HOUR)
    fixed.run_due()
    assert ok.status is DeliveryStatus.SENT, ok.detail
    assert fixed.expired_while_deferred == 0 and len(channels[ChannelType.EMAIL].outbox) == 1
    print(f"same 8h hold under a 12h horizon: {ok.status.value}, provider id {ok.provider_id}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
