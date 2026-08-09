"""Notification System — one Channel interface, per-user preferences, and a retry queue.

Central abstraction: `NotificationService.notify(...)` turns a (user, category, template) request
into zero or more channel deliveries, each of which must survive a preference check, a quiet-hours
check, a per-user rate limit, template rendering and finally a transport that may fail.

Patterns: Strategy (Channel, RetryPolicy), Template Method (Channel.deliver wraps _transport),
Registry (templates, preferences, buckets), Chain-of-responsibility-style suppression pipeline,
injected clock plus a monotonic scheduler heap so backoff is asserted, never slept through.
"""

from __future__ import annotations

import heapq
import itertools
import random
import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Mapping, Sequence

SECONDS_PER_DAY = 86_400.0
SECONDS_PER_HOUR = 3_600.0

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class NotificationError(Exception):
    """Base class for every failure this module raises."""


class UnknownTemplateError(NotificationError):
    """Raised when a request names a template that was never registered."""


class MissingTemplateVariableError(NotificationError):
    """Raised when the context does not supply every placeholder the template declares."""

    def __init__(self, template_id: str, missing: Sequence[str]) -> None:
        super().__init__(f"template {template_id!r} is missing {sorted(missing)}")
        self.template_id = template_id
        self.missing = tuple(missing)


class UnknownUserError(NotificationError):
    """Raised when notifying a user with no registered preferences."""


class ChannelError(NotificationError):
    """Base class for transport failures."""


class TransientChannelError(ChannelError):
    """A failure worth retrying: gateway timeout, 503, connection reset."""


class PermanentChannelError(ChannelError):
    """A failure retrying cannot fix: invalid address, unsubscribed, hard bounce."""


# ---------------------------------------------------------------------------
# Closed sets
# ---------------------------------------------------------------------------


class ChannelType(Enum):
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class Priority(Enum):
    """CRITICAL is the escape hatch: a security alert ignores quiet hours and rate limits."""

    LOW = 10
    NORMAL = 20
    HIGH = 30
    CRITICAL = 40


class DeliveryStatus(Enum):
    SENT = "sent"
    RETRYING = "retrying"
    DEFERRED = "deferred"  # held until quiet hours end
    SUPPRESSED = "suppressed"  # preference said no
    RATE_LIMITED = "rate_limited"
    FAILED = "failed"  # permanent, or attempts exhausted


# ---------------------------------------------------------------------------
# Templating
# ---------------------------------------------------------------------------


_PLACEHOLDER = re.compile(r"\{(\w+)\}")


@dataclass(frozen=True, slots=True)
class RenderedMessage:
    """What a channel actually transmits. `subject` is ignored by SMS and push."""

    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class Template:
    """A per-channel rendering of one logical notification.

    The same event needs three different bodies: an email can be long, an SMS has 160 characters,
    a push notification is a title and forty characters of subtitle. Keying templates by
    (template_id, channel) is what stops that difference from becoming an if-chain in the sender.
    """

    template_id: str
    channel: ChannelType
    subject: str
    body: str
    max_length: int | None = None

    def variables(self) -> set[str]:
        return set(_PLACEHOLDER.findall(self.subject)) | set(_PLACEHOLDER.findall(self.body))

    def render(self, context: Mapping[str, object]) -> RenderedMessage:
        missing = self.variables() - set(context)
        if missing:
            raise MissingTemplateVariableError(self.template_id, sorted(missing))
        substitute = lambda text: _PLACEHOLDER.sub(lambda m: str(context[m.group(1)]), text)
        body = substitute(self.body)
        if self.max_length is not None and len(body) > self.max_length:
            body = body[: self.max_length - 1] + "…"  # truncate rather than let the gateway do it
        return RenderedMessage(substitute(self.subject), body)


class TemplateRegistry:
    """Lookup by (template_id, channel), with an explicit failure when a channel has no variant.

    Immutable after start-up in practice, so it is deliberately not locked; registration happens
    during wiring, before any sender thread exists.
    """

    def __init__(self) -> None:
        self._templates: dict[tuple[str, ChannelType], Template] = {}

    def register(self, template: Template) -> None:
        self._templates[(template.template_id, template.channel)] = template

    def get(self, template_id: str, channel: ChannelType) -> Template:
        try:
            return self._templates[(template_id, channel)]
        except KeyError:
            raise UnknownTemplateError(f"no {channel.value} template for {template_id!r}") from None

    def channels_for(self, template_id: str) -> set[ChannelType]:
        return {channel for tid, channel in self._templates if tid == template_id}


# ---------------------------------------------------------------------------
# Preferences and quiet hours
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class QuietHours:
    """A local-time window during which non-critical notifications are held, not dropped.

    Stored as hours plus a UTC offset rather than a datetime, because the only question ever
    asked is "is this instant inside the window" and the only hard part is that the window wraps
    midnight for essentially every real user.
    """

    start_hour: int
    end_hour: int
    utc_offset_hours: float = 0.0

    def __post_init__(self) -> None:
        if not (0 <= self.start_hour < 24 and 0 <= self.end_hour < 24):
            raise NotificationError("quiet hours must be hours of the day")

    def local_hour(self, now: float) -> float:
        return ((now / SECONDS_PER_HOUR) + self.utc_offset_hours) % 24.0

    def contains(self, now: float) -> bool:
        hour = self.local_hour(now)
        if self.start_hour == self.end_hour:
            return False
        if self.start_hour < self.end_hour:
            return self.start_hour <= hour < self.end_hour
        return hour >= self.start_hour or hour < self.end_hour  # wraps midnight

    def ends_at(self, now: float) -> float:
        """The next instant the window closes, as an absolute time on the same clock."""
        hour = self.local_hour(now)
        delta = (self.end_hour - hour) % 24.0
        return now + delta * SECONDS_PER_HOUR


@dataclass(slots=True)
class UserPreferences:
    """Which categories reach which channels, plus the user's quiet window and contact points.

    Opt-out is per (category, channel) because that is the granularity users actually want:
    "marketing by email is fine, marketing by SMS is not."
    """

    user_id: str
    addresses: dict[ChannelType, str]
    enabled: dict[str, set[ChannelType]] = field(default_factory=dict)
    quiet_hours: QuietHours | None = None
    default_channels: set[ChannelType] = field(default_factory=set)

    def channels_for(self, category: str) -> set[ChannelType]:
        allowed = self.enabled.get(category, self.default_channels)
        return {c for c in allowed if c in self.addresses}

    def address(self, channel: ChannelType) -> str:
        return self.addresses[channel]


class PreferenceStore:
    """Registry of user preferences behind a lock, because a user can edit while a send is in
    flight and a torn read would send to a channel the user just disabled."""

    def __init__(self) -> None:
        self._prefs: dict[str, UserPreferences] = {}
        self._lock = threading.RLock()

    def save(self, prefs: UserPreferences) -> None:
        with self._lock:
            self._prefs[prefs.user_id] = prefs

    def get(self, user_id: str) -> UserPreferences:
        with self._lock:
            try:
                return self._prefs[user_id]
            except KeyError:
                raise UnknownUserError(f"no preferences for {user_id!r}") from None

    def opt_out(self, user_id: str, category: str, channel: ChannelType) -> None:
        with self._lock:
            prefs = self.get(user_id)
            current = set(prefs.channels_for(category))
            current.discard(channel)
            prefs.enabled[category] = current


# ---------------------------------------------------------------------------
# Channels — the extensibility seam
# ---------------------------------------------------------------------------


class Channel(ABC):
    """One transport. `deliver` is a template method: the base class owns the bookkeeping and
    subclasses implement `_transport`, which either returns a provider id or raises.

    Adding WhatsApp or Slack is a new subclass and a registration call — no change anywhere else,
    which is exactly what the "how would you add a channel" follow-up is asking for.
    """

    def __init__(self, channel_type: ChannelType) -> None:
        self.channel_type = channel_type
        self.outbox: list[tuple[str, RenderedMessage]] = []
        self.attempts = 0

    def deliver(self, address: str, message: RenderedMessage) -> str:
        self.attempts += 1
        provider_id = self._transport(address, message)
        self.outbox.append((address, message))
        return provider_id

    @abstractmethod
    def _transport(self, address: str, message: RenderedMessage) -> str:
        """Hand the message to the provider. Raise Transient/PermanentChannelError on failure."""

    @property
    def name(self) -> str:
        return type(self).__name__


class EmailChannel(Channel):
    """SMTP-ish. Validates the address shape locally so a hard bounce is caught before the hop."""

    def __init__(self) -> None:
        super().__init__(ChannelType.EMAIL)

    def _transport(self, address: str, message: RenderedMessage) -> str:
        if "@" not in address:
            raise PermanentChannelError(f"{address!r} is not an email address")
        return f"smtp-{len(self.outbox) + 1}"


class SmsChannel(Channel):
    """Carrier gateway. Bodies are already truncated by the template's max_length."""

    def __init__(self) -> None:
        super().__init__(ChannelType.SMS)

    def _transport(self, address: str, message: RenderedMessage) -> str:
        if not address.startswith("+"):
            raise PermanentChannelError(f"{address!r} is not an E.164 number")
        return f"sms-{len(self.outbox) + 1}"


class PushChannel(Channel):
    """APNs/FCM. A device token that the provider has retired is a permanent failure, and the
    right handling is to delete the token rather than retry it forever."""

    def __init__(self, retired_tokens: Iterable[str] = ()) -> None:
        super().__init__(ChannelType.PUSH)
        self._retired = set(retired_tokens)

    def _transport(self, address: str, message: RenderedMessage) -> str:
        if address in self._retired:
            raise PermanentChannelError(f"device token {address!r} was retired by the provider")
        return f"push-{len(self.outbox) + 1}"


# ---------------------------------------------------------------------------
# Retry policy — the second strategy seam
# ---------------------------------------------------------------------------


class RetryPolicy(ABC):
    """Returns the delay before attempt N+1, or None to stop retrying."""

    @abstractmethod
    def next_delay(self, attempt: int) -> float | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NoRetry(RetryPolicy):
    """For anything whose value expires faster than the retry would land — an OTP, a live score."""

    def next_delay(self, attempt: int) -> float | None:
        return None


class FixedDelayRetry(RetryPolicy):
    """Constant spacing. Simple, and the reason thundering herds exist."""

    def __init__(self, delay: float, max_attempts: int = 3) -> None:
        self._delay = delay
        self._max_attempts = max_attempts

    def next_delay(self, attempt: int) -> float | None:
        return None if attempt >= self._max_attempts else self._delay


class ExponentialBackoffRetry(RetryPolicy):
    """base * 2^(attempt-1), capped, with full jitter from a seeded RNG.

    Jitter is not a nicety. Without it, ten thousand notifications that failed against the same
    downed gateway all retry at the same instant and knock it over again the moment it recovers.
    """

    def __init__(
        self,
        base: float = 1.0,
        factor: float = 2.0,
        cap: float = 60.0,
        max_attempts: int = 4,
        jitter: float = 0.25,
        rng: random.Random | None = None,
    ) -> None:
        self._base = base
        self._factor = factor
        self._cap = cap
        self._max_attempts = max_attempts
        self._jitter = jitter
        self._rng = rng or random.Random(42)

    def next_delay(self, attempt: int) -> float | None:
        if attempt >= self._max_attempts:
            return None
        raw = min(self._cap, self._base * (self._factor ** (attempt - 1)))
        return raw * (1.0 + self._rng.uniform(-self._jitter, self._jitter))


# ---------------------------------------------------------------------------
# Per-user rate limiting
# ---------------------------------------------------------------------------


class TokenBucket:
    """Lazy-refill bucket. Not internally locked; the limiter owns the lock."""

    __slots__ = ("capacity", "rate", "_tokens", "_updated_at")

    def __init__(self, capacity: int, refill_per_second: float, start: float) -> None:
        self.capacity = capacity
        self.rate = refill_per_second
        self._tokens = float(capacity)
        self._updated_at = start

    def try_take(self, now: float, amount: float = 1.0) -> bool:
        elapsed = max(0.0, now - self._updated_at)
        self._tokens = min(float(self.capacity), self._tokens + elapsed * self.rate)
        self._updated_at = max(self._updated_at, now)
        if self._tokens >= amount:
            self._tokens -= amount
            return True
        return False

    def retry_after(self, now: float, amount: float = 1.0) -> float:
        return max(0.0, (amount - self._tokens) / self.rate)


class UserRateLimiter:
    """A bucket per (user, channel), because "stop emailing me" and "stop texting me" are
    different complaints and a shared budget lets a chatty channel starve an important one."""

    def __init__(self, capacity: int, per_second: float, clock: Callable[[], float]) -> None:
        self._capacity = capacity
        self._per_second = per_second
        self._clock = clock
        self._buckets: dict[tuple[str, ChannelType], TokenBucket] = {}
        self._lock = threading.Lock()

    def allow(self, user_id: str, channel: ChannelType) -> tuple[bool, float]:
        now = self._clock()
        key = (user_id, channel)
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = self._buckets[key] = TokenBucket(self._capacity, self._per_second, now)
            if bucket.try_take(now):
                return True, 0.0
            return False, bucket.retry_after(now)


# ---------------------------------------------------------------------------
# Requests, receipts and the scheduler
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NotificationRequest:
    user_id: str
    category: str
    template_id: str
    context: Mapping[str, object]
    priority: Priority = Priority.NORMAL


@dataclass(slots=True)
class DeliveryReceipt:
    """One row per (notification, channel). The audit trail the support team reads."""

    notification_id: str
    user_id: str
    channel: ChannelType
    status: DeliveryStatus
    attempts: int = 0
    detail: str = ""
    provider_id: str | None = None
    next_attempt_at: float | None = None


@dataclass(order=True, slots=True)
class _ScheduledDelivery:
    """Heap entry. `sequence` breaks ties so two deliveries due at the same instant never
    compare their payloads, which are not orderable."""

    due_at: float
    sequence: int
    receipt: DeliveryReceipt = field(compare=False)
    request: NotificationRequest = field(compare=False)


# ---------------------------------------------------------------------------
# The service
# ---------------------------------------------------------------------------


class NotificationService:
    """Orchestrates the suppression pipeline, rendering, transport and retry scheduling.

    The pipeline per channel is deliberately ordered cheapest-check-first: preferences, then quiet
    hours, then rate limit, then render, then transport. Rendering before checking preferences
    would burn CPU on messages nobody will receive, and a rate-limit token spent on a suppressed
    notification is a token stolen from one the user wants.
    """

    def __init__(
        self,
        templates: TemplateRegistry,
        preferences: PreferenceStore,
        channels: Mapping[ChannelType, Channel],
        *,
        retry_policy: RetryPolicy | None = None,
        rate_limiter: UserRateLimiter | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._templates = templates
        self._preferences = preferences
        self._channels = dict(channels)
        self._retry = retry_policy or ExponentialBackoffRetry()
        self._clock = clock
        self._limiter = rate_limiter or UserRateLimiter(5, 1.0 / 60.0, clock)
        self._queue: list[_ScheduledDelivery] = []
        self._receipts: dict[str, list[DeliveryReceipt]] = {}
        self._ids = itertools.count(1)
        self._sequence = itertools.count(1)
        self._lock = threading.Lock()

    # -- public API ---------------------------------------------------------

    def notify(self, request: NotificationRequest) -> list[DeliveryReceipt]:
        """Fan one logical notification out to every channel the user allows for its category."""
        prefs = self._preferences.get(request.user_id)
        with self._lock:
            notification_id = f"ntf-{next(self._ids)}"
        wanted = prefs.channels_for(request.category)
        available = self._templates.channels_for(request.template_id)
        receipts: list[DeliveryReceipt] = []

        for channel_type in sorted(wanted | (available - wanted), key=lambda c: c.value):
            receipt = DeliveryReceipt(notification_id, request.user_id, channel_type,
                                      DeliveryStatus.SUPPRESSED)
            if channel_type not in wanted:
                receipt.detail = f"user opted out of {request.category} on {channel_type.value}"
            elif channel_type not in available:
                receipt.detail = f"no {channel_type.value} template for {request.template_id}"
            elif channel_type not in self._channels:
                receipt.detail = f"{channel_type.value} transport not configured"
            else:
                self._dispatch(request, receipt, prefs)
            receipts.append(receipt)

        with self._lock:
            self._receipts[notification_id] = receipts
        return receipts

    def run_due(self, limit: int = 100) -> int:
        """Drain everything whose scheduled time has arrived. Called by a worker loop in
        production; called explicitly in the demo so backoff is observed rather than slept."""
        now = self._clock()
        processed = 0
        while processed < limit:
            with self._lock:
                if not self._queue or self._queue[0].due_at > now:
                    break
                entry = heapq.heappop(self._queue)
            prefs = self._preferences.get(entry.request.user_id)
            self._attempt(entry.request, entry.receipt, prefs)
            processed += 1
        return processed

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._queue)

    def next_due_at(self) -> float | None:
        with self._lock:
            return self._queue[0].due_at if self._queue else None

    def receipts(self, notification_id: str) -> list[DeliveryReceipt]:
        with self._lock:
            return list(self._receipts.get(notification_id, ()))

    # -- pipeline -----------------------------------------------------------

    def _dispatch(self, request: NotificationRequest, receipt: DeliveryReceipt,
                  prefs: UserPreferences) -> None:
        now = self._clock()
        critical = request.priority is Priority.CRITICAL

        if not critical and prefs.quiet_hours is not None and prefs.quiet_hours.contains(now):
            # Deferred, not dropped: the user still wants this, just not at 03:00.
            receipt.status = DeliveryStatus.DEFERRED
            receipt.detail = "held for quiet hours"
            self._schedule(request, receipt, prefs.quiet_hours.ends_at(now))
            return

        if not critical:
            allowed, retry_after = self._limiter.allow(request.user_id, receipt.channel)
            if not allowed:
                receipt.status = DeliveryStatus.RATE_LIMITED
                receipt.detail = f"per-user budget exhausted, retry in {retry_after:.0f}s"
                receipt.next_attempt_at = now + retry_after
                return

        self._attempt(request, receipt, prefs)

    def _attempt(self, request: NotificationRequest, receipt: DeliveryReceipt,
                 prefs: UserPreferences) -> None:
        channel = self._channels[receipt.channel]
        template = self._templates.get(request.template_id, receipt.channel)
        receipt.attempts += 1
        try:
            message = template.render(request.context)
            receipt.provider_id = channel.deliver(prefs.address(receipt.channel), message)
        except PermanentChannelError as exc:
            receipt.status = DeliveryStatus.FAILED
            receipt.detail = f"permanent: {exc}"
        except MissingTemplateVariableError as exc:
            # A template bug is permanent by definition; retrying renders the same hole.
            receipt.status = DeliveryStatus.FAILED
            receipt.detail = f"render failed: {exc}"
        except TransientChannelError as exc:
            delay = self._retry.next_delay(receipt.attempts)
            if delay is None:
                receipt.status = DeliveryStatus.FAILED
                receipt.detail = f"gave up after {receipt.attempts} attempts: {exc}"
            else:
                receipt.status = DeliveryStatus.RETRYING
                receipt.detail = f"transient: {exc}"
                self._schedule(request, receipt, self._clock() + delay)
        else:
            receipt.status = DeliveryStatus.SENT
            receipt.detail = "delivered"
            receipt.next_attempt_at = None

    def _schedule(self, request: NotificationRequest, receipt: DeliveryReceipt, due_at: float) -> None:
        receipt.next_attempt_at = due_at
        with self._lock:
            heapq.heappush(
                self._queue, _ScheduledDelivery(due_at, next(self._sequence), receipt, request)
            )


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Quiet hours and exponential backoff are both time; injecting it makes both assertable."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def set_hour(self, hour: float) -> None:
        """Jump to the next occurrence of this UTC hour-of-day, forwards only."""
        target = hour * SECONDS_PER_HOUR
        day = (self.now // SECONDS_PER_DAY) * SECONDS_PER_DAY
        self.now = day + target if day + target > self.now else day + SECONDS_PER_DAY + target


class FlakySmsChannel(SmsChannel):
    """Fails the first `failures` attempts, then succeeds — a gateway that was briefly down.

    Subclassing rather than injecting a mock is the point: this is how a real new channel is
    added, and it proves the seam is the class rather than a flag inside the sender.
    """

    def __init__(self, failures: int) -> None:
        super().__init__()
        self._remaining = failures

    def _transport(self, address: str, message: RenderedMessage) -> str:
        if self._remaining > 0:
            self._remaining -= 1
            raise TransientChannelError(f"carrier gateway 503 (will fail {self._remaining} more)")
        return super()._transport(address, message)


def demo() -> None:
    clock = FakeClock(start=12 * SECONDS_PER_HOUR)  # midday, outside anyone's quiet hours

    templates = TemplateRegistry()
    for channel, subject, body, cap in (
        (ChannelType.EMAIL, "Your order {order_id} shipped",
         "Hi {name}, order {order_id} is on its way and arrives {eta}.", None),
        (ChannelType.SMS, "", "{name}: order {order_id} shipped, arriving {eta}.", 40),
        (ChannelType.PUSH, "Order shipped", "{order_id} arrives {eta}", None),
    ):
        templates.register(Template("order_shipped", channel, subject, body, cap))
    templates.register(Template("security_alert", ChannelType.SMS, "",
                                "New sign-in from {city}. Not you? Reply STOP.", 60))
    templates.register(Template("marketing", ChannelType.EMAIL, "{percent}% off this week",
                                "Hi {name}, enjoy {percent}% off everything."))

    prefs = PreferenceStore()
    prefs.save(UserPreferences(
        user_id="u1",
        addresses={ChannelType.EMAIL: "ada@example.com", ChannelType.SMS: "+15551234567",
                   ChannelType.PUSH: "device-ada"},
        enabled={"transactional": {ChannelType.EMAIL, ChannelType.SMS, ChannelType.PUSH},
                 "marketing": {ChannelType.EMAIL},
                 "security": {ChannelType.SMS}},
        quiet_hours=QuietHours(start_hour=22, end_hour=7),
    ))

    sms = FlakySmsChannel(failures=2)
    channels: dict[ChannelType, Channel] = {
        ChannelType.EMAIL: EmailChannel(),
        ChannelType.SMS: sms,
        ChannelType.PUSH: PushChannel(retired_tokens={"device-stale"}),
    }
    retry = ExponentialBackoffRetry(base=2.0, factor=2.0, cap=30.0, max_attempts=4,
                                    rng=random.Random(42))
    limiter = UserRateLimiter(capacity=3, per_second=1.0 / 30.0, clock=clock)
    service = NotificationService(templates, prefs, channels, retry_policy=retry,
                                 rate_limiter=limiter, clock=clock)

    # --- 1. one request, three channels, three renderings -----------------
    receipts = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1009", "eta": "Thursday"},
    ))
    by_channel = {r.channel: r for r in receipts}
    assert by_channel[ChannelType.EMAIL].status is DeliveryStatus.SENT
    assert by_channel[ChannelType.PUSH].status is DeliveryStatus.SENT
    email_body = channels[ChannelType.EMAIL].outbox[-1][1].body
    sms_template = templates.get("order_shipped", ChannelType.SMS).render(
        {"name": "Ada", "order_id": "A-1009", "eta": "Thursday"})
    assert len(sms_template.body) <= 40 and sms_template.body.endswith("…")
    print(f"one notify -> {len(receipts)} channel deliveries from one template id")
    print(f"  email body: {email_body}")
    print(f"  sms body (capped at 40): {sms_template.body!r}")

    # --- 2. transient failure retried with exponential backoff ------------
    sms_receipt = by_channel[ChannelType.SMS]
    assert sms_receipt.status is DeliveryStatus.RETRYING and sms_receipt.attempts == 1
    first_delay = sms_receipt.next_attempt_at - clock()
    print(f"sms gateway 503: attempt 1 failed, retry scheduled in {first_delay:.2f}s")

    assert service.run_due() == 0, "nothing is due yet — the backoff has not elapsed"
    clock.advance(first_delay)
    assert service.run_due() == 1
    assert sms_receipt.status is DeliveryStatus.RETRYING and sms_receipt.attempts == 2
    second_delay = sms_receipt.next_attempt_at - clock()
    assert second_delay > first_delay, (first_delay, second_delay)
    print(f"attempt 2 failed too; next delay {second_delay:.2f}s is longer (exponential + jitter)")

    clock.advance(second_delay)
    service.run_due()
    assert sms_receipt.status is DeliveryStatus.SENT and sms_receipt.attempts == 3
    print(f"attempt 3 succeeded: provider id {sms_receipt.provider_id}, "
          f"{sms_receipt.attempts} attempts total")

    # --- 3. preferences suppress a channel without touching the sender ----
    marketing = service.notify(NotificationRequest(
        "u1", "marketing", "marketing", {"name": "Ada", "percent": 20}, Priority.LOW))
    statuses = {r.channel: r.status for r in marketing}
    assert statuses[ChannelType.EMAIL] is DeliveryStatus.SENT
    assert all(s is DeliveryStatus.SUPPRESSED for c, s in statuses.items() if c is not ChannelType.EMAIL)
    prefs.opt_out("u1", "marketing", ChannelType.EMAIL)
    after = service.notify(NotificationRequest(
        "u1", "marketing", "marketing", {"name": "Ada", "percent": 30}, Priority.LOW))
    assert all(r.status is DeliveryStatus.SUPPRESSED for r in after)
    print(f"opt-out honoured: marketing email suppressed — {after[0].detail}")

    # --- 4. quiet hours defer, they do not drop ---------------------------
    clock.set_hour(23)  # 23:00, inside the 22:00-07:00 window
    night = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped",
        {"name": "Ada", "order_id": "A-1010", "eta": "Friday"}))
    deferred = [r for r in night if r.status is DeliveryStatus.DEFERRED]
    assert len(deferred) == 3, [r.status for r in night]
    wake = deferred[0].next_attempt_at - clock()
    assert abs(wake - 8 * SECONDS_PER_HOUR) < 1e-6, wake
    print(f"23:00 is inside quiet hours: {len(deferred)} deliveries deferred {wake / 3600:.0f}h "
          f"to the 07:00 boundary")

    # --- 5. CRITICAL priority pierces quiet hours -------------------------
    alert = service.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Lagos"}, Priority.CRITICAL))
    sent = [r for r in alert if r.status is DeliveryStatus.SENT]
    assert len(sent) == 1 and sent[0].channel is ChannelType.SMS
    print(f"CRITICAL security alert bypassed quiet hours and the rate limit: "
          f"{channels[ChannelType.SMS].outbox[-1][1].body}")

    clock.advance(8 * SECONDS_PER_HOUR)  # morning arrives
    woken = service.run_due()
    assert woken == 3 and all(r.status is DeliveryStatus.SENT for r in night)
    print(f"07:00: {woken} deferred deliveries drained and sent, none lost")

    # --- 6. per-user rate limiting ----------------------------------------
    prefs.save(UserPreferences(
        user_id="u2",
        addresses={ChannelType.EMAIL: "bob@example.com"},
        enabled={"transactional": {ChannelType.EMAIL}},
    ))
    outcomes = []
    for n in range(5):
        r = service.notify(NotificationRequest(
            "u2", "transactional", "order_shipped",
            {"name": "Bob", "order_id": f"B-{n}", "eta": "soon"}))
        outcomes.append(r[0].status)
    assert outcomes.count(DeliveryStatus.SENT) == 3, outcomes
    assert outcomes.count(DeliveryStatus.RATE_LIMITED) == 2, outcomes
    print(f"per-user budget of 3: {outcomes.count(DeliveryStatus.SENT)} sent, "
          f"{outcomes.count(DeliveryStatus.RATE_LIMITED)} rate limited")
    clock.advance(60.0)  # two tokens refill at one per 30s
    replay = service.notify(NotificationRequest(
        "u2", "transactional", "order_shipped", {"name": "Bob", "order_id": "B-9", "eta": "soon"}))
    assert replay[0].status is DeliveryStatus.SENT
    print("after 60s the bucket refilled and the next notification went through")

    # --- 7. permanent failure is not retried ------------------------------
    prefs.save(UserPreferences(
        user_id="u3",
        addresses={ChannelType.PUSH: "device-stale"},
        enabled={"transactional": {ChannelType.PUSH}},
    ))
    dead = service.notify(NotificationRequest(
        "u3", "transactional", "order_shipped", {"name": "Cy", "order_id": "C-1", "eta": "today"}))
    push_receipt = next(r for r in dead if r.channel is ChannelType.PUSH)
    assert push_receipt.status is DeliveryStatus.FAILED and push_receipt.attempts == 1
    assert service.pending == 0, "a retired device token must not be retried"
    print(f"permanent failure not retried: {push_receipt.detail}")

    # --- 8. a template hole is a bug, caught before the gateway sees it ---
    broken = service.notify(NotificationRequest(
        "u1", "transactional", "order_shipped", {"name": "Ada", "order_id": "A-1011"}))
    assert all(r.status is DeliveryStatus.FAILED for r in broken)
    assert "eta" in broken[0].detail
    print(f"missing template variable caught at render time: {broken[0].detail}")

    # --- 9. no retry policy: fire once, never again -----------------------
    otp_service = NotificationService(templates, prefs, {ChannelType.SMS: FlakySmsChannel(5)},
                                      retry_policy=NoRetry(), clock=clock,
                                      rate_limiter=UserRateLimiter(10, 1.0, clock))
    otp = otp_service.notify(NotificationRequest(
        "u1", "security", "security_alert", {"city": "Oslo"}, Priority.CRITICAL))
    otp_sms = [r for r in otp if r.channel is ChannelType.SMS][0]
    assert otp_sms.status is DeliveryStatus.FAILED and otp_service.pending == 0
    print(f"NoRetry policy on a time-sensitive message: {otp_sms.detail}")

    print("all notification invariants hold")


if __name__ == "__main__":
    demo()
