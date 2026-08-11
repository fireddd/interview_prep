"""Extension 1 (SDE-1) — A WhatsApp channel.

`Channel` is the declared seam for "add a transport", and this is the exercise it exists for:
subclass it, implement `_transport`, register per-channel templates, add one entry to the service's
channel map. `NotificationService`, `TemplateRegistry`, `PreferenceStore`, the retry policy and the
rate limiter are all untouched — the opt-out path, the 429 backoff and the quiet-hours deferral all
work on the new channel without a line of new code, which is the whole return on the abstraction.

WhatsApp is worth picking over "another SMTP" because it has a rule the other three do not: outside
a 24-hour window from the user's last inbound message, a business may only send a **pre-approved
template**, and a free-form body is rejected. That is a *permanent* failure, not a transient one —
retrying it four times gets four rejections and a reputation hit — so it lands on exactly the
transient/permanent split the base class already asks every channel to make. The approved-template
name travels in `RenderedMessage.subject`, a field SMS and push ignore; giving it meaning here costs
nothing and keeps the rule inside the channel, where it belongs.

One honest limitation, and it is the interesting part of this tier. `Channel` is open (an ABC) but
`ChannelType` is a **closed enum**, and a closed enum is the one thing you cannot extend from
outside — `Enum` subclasses with members are final. In a real codebase you would add one member to
`ChannelType`, which is a closed set that is *supposed* to be edited when a transport is added. To
keep `solution.py` byte-identical, this file declares the member in a stand-in enum instead and
relies on the fact that nothing in the service inspects the type beyond hashing it and reading
`.value`. That the rest of the system does not care is itself the proof the seam is real.

Client contract delta: none. `notify` still returns one receipt per channel considered, opt-outs
are still absolute, `FAILED` is still never retried. There is simply one more value that
`receipt.channel` can take.

    python3 problems/notification-system/extension_1_whatsapp_channel.py
"""
from __future__ import annotations

import random
from enum import Enum
from typing import Callable

from solution import (
    SECONDS_PER_HOUR,
    Channel,
    ChannelType,
    DeliveryStatus,
    EmailChannel,
    ExponentialBackoffRetry,
    FakeClock,
    NotificationRequest,
    NotificationService,
    PermanentChannelError,
    PreferenceStore,
    Priority,
    PushChannel,
    RenderedMessage,
    SmsChannel,
    Template,
    TemplateRegistry,
    TransientChannelError,
    UserPreferences,
    UserRateLimiter,
)


class ExtraChannelType(Enum):
    """What would be one new member of `ChannelType` if editing the core were on the table.

    Everything downstream keys on the object and reads `.value`, so a separate enum is
    behaviourally identical here — and demonstrates that no existing class inspects the type.
    """

    WHATSAPP = "whatsapp"


class WhatsAppChannel(Channel):
    """Business-messaging transport with a 24-hour session window.

    Inside the window (the user messaged us recently) anything may be sent. Outside it, only a
    pre-approved template — signalled by a `approved:<name>` subject — is legal, and anything else
    is a permanent rejection. Encoding that here rather than in the service is the point: the
    service must never learn that one of its transports has a consent clock.
    """

    SESSION_WINDOW = 24 * SECONDS_PER_HOUR
    APPROVED_PREFIX = "approved:"

    def __init__(self, clock: Callable[[], float], *, throttle_failures: int = 0) -> None:
        super().__init__(ExtraChannelType.WHATSAPP)
        self._clock = clock
        self._last_inbound: dict[str, float] = {}
        self._remaining_throttles = throttle_failures

    def record_inbound(self, address: str) -> None:
        """The user replied. Opens (or reopens) their 24-hour session window."""
        self._last_inbound[address] = self._clock()

    def _transport(self, address: str, message: RenderedMessage) -> str:
        if not address.startswith("+"):
            raise PermanentChannelError(f"{address!r} is not an E.164 number")

        if not message.subject.startswith(self.APPROVED_PREFIX):
            last = self._last_inbound.get(address)
            if last is None or self._clock() - last > self.SESSION_WINDOW:
                raise PermanentChannelError(
                    f"{address!r} is outside the 24h session window; free-form bodies are refused "
                    f"and an approved template is required"
                )

        if self._remaining_throttles > 0:
            self._remaining_throttles -= 1
            raise TransientChannelError("whatsapp 429: too many messages to this number")
        return f"wa-{len(self.outbox) + 1}"


def _wire(clock: FakeClock, whatsapp: WhatsAppChannel) -> tuple[NotificationService, PreferenceStore, dict]:
    templates = TemplateRegistry()
    templates.register(Template("order_shipped", ChannelType.EMAIL, "Order {order_id} shipped",
                                "Hi {name}, order {order_id} arrives {eta}."))
    templates.register(Template("order_shipped", ChannelType.SMS, "",
                                "{name}: order {order_id} arrives {eta}.", 40))
    templates.register(Template("order_shipped", ChannelType.PUSH, "Order shipped",
                                "{order_id} arrives {eta}"))
    # Subject carries the approved-template name; WhatsApp is the only channel that reads it.
    templates.register(Template("order_shipped", ExtraChannelType.WHATSAPP, "approved:order_update",
                                "Order {order_id} is on its way, {name}. Arrives {eta}.", 1024))
    # A free-form reply: no approved subject, so it is legal only inside the session window.
    templates.register(Template("support_reply", ExtraChannelType.WHATSAPP, "",
                                "{agent} here — {body}", 1024))

    prefs = PreferenceStore()
    prefs.save(UserPreferences(
        user_id="u1",
        addresses={ChannelType.EMAIL: "ada@example.com", ChannelType.SMS: "+15551234567",
                   ChannelType.PUSH: "device-ada", ExtraChannelType.WHATSAPP: "+15551234567"},
        enabled={"transactional": {ChannelType.EMAIL, ChannelType.SMS, ChannelType.PUSH,
                                   ExtraChannelType.WHATSAPP},
                 "support": {ExtraChannelType.WHATSAPP}},
    ))

    channels = {
        ChannelType.EMAIL: EmailChannel(),
        ChannelType.SMS: SmsChannel(),
        ChannelType.PUSH: PushChannel(),
        ExtraChannelType.WHATSAPP: whatsapp,
    }
    service = NotificationService(
        templates, prefs, channels,
        retry_policy=ExponentialBackoffRetry(base=2.0, max_attempts=4, rng=random.Random(7)),
        rate_limiter=UserRateLimiter(20, 1.0, clock),
        clock=clock,
    )
    return service, prefs, channels


def main() -> None:
    clock = FakeClock(start=12 * SECONDS_PER_HOUR)
    whatsapp = WhatsAppChannel(clock)
    service, prefs, channels = _wire(clock, whatsapp)

    # --- 1. the new channel joins the fan-out with no service change ---------
    receipts = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1009", "eta": "Thursday"}))
    by_channel = {r.channel: r for r in receipts}
    assert len(receipts) == 4, [r.channel.value for r in receipts]
    wa = by_channel[ExtraChannelType.WHATSAPP]
    assert wa.status is DeliveryStatus.SENT, wa.detail
    assert wa.provider_id == "wa-1", wa.provider_id
    assert whatsapp.outbox[-1][1].body == "Order A-1009 is on its way, Ada. Arrives Thursday."
    print(f"one notify -> {len(receipts)} channels including the new one: "
          f"{[r.channel.value for r in receipts]}")
    print(f"  whatsapp: {whatsapp.outbox[-1][1].body!r} via {wa.provider_id}")

    # --- 2. the session-window rule is permanent, so nothing retries ---------
    cold = service.notify(NotificationRequest(
        "u1", "support", "support_reply", {"agent": "Sam", "body": "your refund is approved"}))
    cold_wa = next(r for r in cold if r.channel is ExtraChannelType.WHATSAPP)
    assert cold_wa.status is DeliveryStatus.FAILED, cold_wa.status
    assert cold_wa.attempts == 1 and service.pending == 0, "a policy rejection must not be retried"
    assert "session window" in cold_wa.detail
    print(f"free-form outside the window: {cold_wa.detail}")

    whatsapp.record_inbound("+15551234567")
    warm = service.notify(NotificationRequest(
        "u1", "support", "support_reply", {"agent": "Sam", "body": "your refund is approved"}))
    warm_wa = next(r for r in warm if r.channel is ExtraChannelType.WHATSAPP)
    assert warm_wa.status is DeliveryStatus.SENT and warm_wa.provider_id == "wa-2"
    print(f"user replied, window open: free-form delivered as {warm_wa.provider_id}")

    clock.advance(25 * SECONDS_PER_HOUR)  # the window lapses again
    stale = service.notify(NotificationRequest(
        "u1", "support", "support_reply", {"agent": "Sam", "body": "anything else?"}))
    assert next(r for r in stale if r.channel is ExtraChannelType.WHATSAPP).status is DeliveryStatus.FAILED
    # ...but the approved template still gets through, because that is what approval buys.
    approved = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1010", "eta": "Friday"}))
    assert next(r for r in approved if r.channel is ExtraChannelType.WHATSAPP).status is DeliveryStatus.SENT
    print("25h later: free-form refused again, approved template still delivered")

    # --- 3. a 429 is transient and the existing backoff handles it ----------
    clock2 = FakeClock(start=12 * SECONDS_PER_HOUR)
    throttled = WhatsAppChannel(clock2, throttle_failures=1)
    service2, prefs2, _ = _wire(clock2, throttled)
    hit = service2.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-2000", "eta": "Monday"}))
    wa2 = next(r for r in hit if r.channel is ExtraChannelType.WHATSAPP)
    assert wa2.status is DeliveryStatus.RETRYING and wa2.attempts == 1
    delay = wa2.next_attempt_at - clock2()
    assert delay > 0.0
    clock2.advance(delay)
    assert service2.run_due() == 1
    assert wa2.status is DeliveryStatus.SENT and wa2.attempts == 2, wa2.detail
    print(f"whatsapp 429 retried after {delay:.2f}s of existing backoff and succeeded on attempt "
          f"{wa2.attempts} — no new retry code")

    # --- 4. opt-out works on the new channel for free ----------------------
    prefs.opt_out("u1", "transactional", ExtraChannelType.WHATSAPP)
    after = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1011", "eta": "Saturday"}))
    opted = next(r for r in after if r.channel is ExtraChannelType.WHATSAPP)
    assert opted.status is DeliveryStatus.SUPPRESSED
    assert "opted out" in opted.detail
    sent_count = len(whatsapp.outbox)
    service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1012", "eta": "Sunday"}, Priority.CRITICAL))
    assert len(whatsapp.outbox) == sent_count, "CRITICAL overrides quiet hours, never preferences"
    print(f"opt-out honoured on the new channel with zero new code: {opted.detail}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
