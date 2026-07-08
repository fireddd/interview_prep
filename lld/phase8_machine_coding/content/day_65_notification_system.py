"""
=============================================================================
Day 65 — Multi-Channel Notification System (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Swiggy, PhonePe, Meesho, Zomato.

A 90-minute machine-coding round. Build a notification service that fans a
message out to a user across multiple channels, respecting per-user
preferences and a do-not-disturb window, rendering from templates, retrying on
transient channel failures, and logging every delivery attempt.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Users receive notifications over Email, SMS, and Push. Each channel has the
same interface but a different transport. Users opt in/out per channel and set
a do-not-disturb (DND) window. Messages are rendered from a named template plus
params. If a channel send fails transiently, retry up to a cap. Every attempt's
outcome is observable (logged). Channels are created via a factory so adding a
new one is a one-line registration.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Channels (Email / SMS / Push): each a Strategy/adapter implementing a shared
   send(recipient, message) interface, created via a Factory.
2. Per-user Preferences: opt-in/opt-out per channel + a DND window [start,end)
   in hours. During DND, suppress delivery on that user's channels.
3. Templating: render(template_name, params) -> final message string.
4. Retry: on a channel failure, retry up to max_attempts. Failures are injected
   deterministically (a scripted transport) — no real network, no sleep.
5. Observer: every attempt (SUCCESS / RETRY / FAILED / SUPPRESSED / OPTED_OUT)
   is pushed to registered observers (e.g. an in-memory audit log).
6. Factory: channel creation is centralized and registration-based.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only. Deterministic and unattended: inject
failures and the clock; no input(), no real network, no wall-clock sleep.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS
-----------------------------------------------------------------------------
- If a user is opted out of a channel, is that a failure or a silent skip?
  (Silent skip, but recorded as OPTED_OUT so it's auditable.)
- Does DND drop the message or queue it? (For this round: suppress/drop, record
  SUPPRESSED. Queue-until-after is an extension.)
- Do retries count the first try? (max_attempts is the TOTAL number of tries.)
- Is the DND window allowed to wrap past midnight (22:00–06:00)? (Yes, handle
  the wrap case.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Real transports, delivery receipts, provider SDKs.
- Rate limiting, batching, priority queues, scheduling/queue-until-after-DND.
- Persistence, idempotency keys, exactly-once semantics.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add a WhatsApp channel." Enabled by Factory + Strategy: implement one
  Channel subclass and register it. Core dispatcher unchanged.
- (Others:) per-channel retry caps; a metrics observer; template inheritance.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Channel, Factory, TemplateEngine, Preferences,
  RetryPolicy, Dispatcher, Observer each own one concern.
- Extensibility & OCP: new channel = one subclass + one registration.
- Correctness & edge cases: opt-out skip, DND (incl. midnight wrap), retry
  then success, retry exhausted, unknown template/channel.
- Cleanliness: no dead code; main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Clock / FakeClock            — injectable time (for DND checks).
  Channel (Strategy/adapter)   — EmailChannel, SMSChannel, PushChannel.
  ChannelFactory               — registry: name -> channel constructor.
  TemplateEngine               — named templates -> rendered strings.
  UserPreferences              — per-channel opt-in + DND window.
  RetryPolicy                  — attempt cap.
  DeliveryObserver (Observer)  — AuditLog collects attempt records.
  NotificationService (Facade) — orchestrates the whole flow.

Patterns & why:
  Strategy/Adapter — each channel wraps a different transport behind one send().
  Factory          — decouple channel creation from the dispatcher (OCP).
  Observer         — delivery status streamed to any number of listeners.
  Dependency Injection — clock + scripted transports make tests deterministic.
  Facade           — NotificationService is the single public entry point.

TIME BUDGET (90 min):
  10 read/clarify + design
  20 Channel interface + 3 channels + Factory
  15 TemplateEngine + UserPreferences + DND (with wrap)
  25 Dispatcher + RetryPolicy + Observer wiring
  20 main() demo + asserts + WhatsApp live extension
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional


# --- Clock (injectable) -----------------------------------------------------

class Clock(ABC):
    @abstractmethod
    def hour(self) -> int:
        """Current hour of day, 0..23. Only used for DND windows."""


class FakeClock(Clock):
    def __init__(self, hour: int = 12):
        self._hour = hour

    def hour(self) -> int:
        return self._hour

    def set_hour(self, hour: int) -> None:
        self._hour = hour


# --- Transport failure injection (deterministic, no network) ----------------

class ChannelError(Exception):
    """Raised by a transport to simulate a transient send failure."""


class Transport:
    """A scripted, in-memory transport. `script` is a list of booleans:
    True => this attempt succeeds, False => raise ChannelError. Deterministic;
    no real I/O, no sleep. If the script runs out, subsequent sends succeed."""

    def __init__(self, script: Optional[list[bool]] = None):
        self._script = list(script or [])
        self._i = 0
        self.sent: list[str] = []  # payloads that actually went out

    def send(self, payload: str) -> None:
        ok = self._script[self._i] if self._i < len(self._script) else True
        self._i += 1
        if not ok:
            raise ChannelError("transient failure")
        self.sent.append(payload)


# --- Channels (Strategy / Adapter) ------------------------------------------

class Channel(ABC):
    name: str = "base"

    def __init__(self, transport: Optional[Transport] = None):
        self.transport = transport or Transport()

    @abstractmethod
    def format(self, recipient: str, message: str) -> str:
        """Adapt the generic message to this channel's wire shape."""

    def send(self, recipient: str, message: str) -> None:
        self.transport.send(self.format(recipient, message))


class EmailChannel(Channel):
    name = "email"

    def format(self, recipient: str, message: str) -> str:
        return f"EMAIL to <{recipient}>: {message}"


class SMSChannel(Channel):
    name = "sms"

    def format(self, recipient: str, message: str) -> str:
        return f"SMS to +{recipient}: {message}"


class PushChannel(Channel):
    name = "push"

    def format(self, recipient: str, message: str) -> str:
        return f"PUSH[{recipient}]: {message}"


# --- Factory ----------------------------------------------------------------

class ChannelFactory:
    """Registry-based factory. Register a name -> constructor once; create by
    name. Adding a channel is a single register() call (OCP)."""

    def __init__(self):
        self._registry: dict[str, Callable[[Optional[Transport]], Channel]] = {}

    def register(self, name: str, ctor: Callable[[Optional[Transport]], Channel]) -> None:
        self._registry[name] = ctor

    def create(self, name: str, transport: Optional[Transport] = None) -> Channel:
        if name not in self._registry:
            raise ValueError(f"unknown channel: {name}")
        return self._registry[name](transport)

    @classmethod
    def default(cls) -> "ChannelFactory":
        f = cls()
        f.register("email", EmailChannel)
        f.register("sms", SMSChannel)
        f.register("push", PushChannel)
        return f


# --- Template engine --------------------------------------------------------

class TemplateEngine:
    def __init__(self):
        self._templates: dict[str, str] = {}

    def register(self, name: str, template: str) -> None:
        self._templates[name] = template

    def render(self, name: str, params: dict) -> str:
        if name not in self._templates:
            raise ValueError(f"unknown template: {name}")
        try:
            return self._templates[name].format(**params)
        except KeyError as exc:
            raise ValueError(f"missing template param: {exc}") from exc


# --- User preferences (opt-in per channel + DND window) ---------------------

@dataclass
class UserPreferences:
    user_id: str
    recipient: str
    enabled_channels: set[str] = field(default_factory=set)
    dnd_start: Optional[int] = None  # inclusive hour
    dnd_end: Optional[int] = None    # exclusive hour

    def is_opted_in(self, channel: str) -> bool:
        return channel in self.enabled_channels

    def in_dnd(self, hour: int) -> bool:
        if self.dnd_start is None or self.dnd_end is None:
            return False
        if self.dnd_start <= self.dnd_end:
            return self.dnd_start <= hour < self.dnd_end
        # wrap past midnight, e.g. 22 -> 6
        return hour >= self.dnd_start or hour < self.dnd_end


# --- Retry policy -----------------------------------------------------------

@dataclass
class RetryPolicy:
    max_attempts: int = 3  # total tries, including the first


# --- Observer ---------------------------------------------------------------

class DeliveryStatus(Enum):
    SUCCESS = auto()
    RETRY = auto()
    FAILED = auto()
    SUPPRESSED = auto()   # DND
    OPTED_OUT = auto()


@dataclass
class AttemptRecord:
    user_id: str
    channel: str
    status: DeliveryStatus
    attempt: int
    detail: str = ""


class DeliveryObserver(ABC):
    @abstractmethod
    def on_attempt(self, record: AttemptRecord) -> None: ...


class AuditLog(DeliveryObserver):
    def __init__(self):
        self.records: list[AttemptRecord] = []

    def on_attempt(self, record: AttemptRecord) -> None:
        self.records.append(record)

    def statuses(self, channel: Optional[str] = None) -> list[DeliveryStatus]:
        return [r.status for r in self.records
                if channel is None or r.channel == channel]


# --- Notification service (Facade / dispatcher) -----------------------------

class NotificationService:
    def __init__(self, factory: ChannelFactory, templates: TemplateEngine,
                 retry: Optional[RetryPolicy] = None,
                 clock: Optional[Clock] = None):
        self._factory = factory
        self._templates = templates
        self._retry = retry or RetryPolicy()
        self._clock = clock or FakeClock()
        self._channels: dict[str, Channel] = {}
        self._observers: list[DeliveryObserver] = []

    # channel instances are created via factory and cached so tests can
    # pre-wire scripted transports
    def configure_channel(self, name: str, transport: Optional[Transport] = None) -> Channel:
        channel = self._factory.create(name, transport)
        self._channels[name] = channel
        return channel

    def add_observer(self, observer: DeliveryObserver) -> None:
        self._observers.append(observer)

    def _emit(self, record: AttemptRecord) -> None:
        for obs in self._observers:
            obs.on_attempt(record)

    def notify(self, prefs: UserPreferences, channel_name: str,
               template_name: str, params: dict) -> bool:
        # opt-out gate
        if not prefs.is_opted_in(channel_name):
            self._emit(AttemptRecord(prefs.user_id, channel_name,
                                     DeliveryStatus.OPTED_OUT, 0, "not opted in"))
            return False

        # DND gate
        if prefs.in_dnd(self._clock.hour()):
            self._emit(AttemptRecord(prefs.user_id, channel_name,
                                     DeliveryStatus.SUPPRESSED, 0, "in DND window"))
            return False

        channel = self._channels.get(channel_name) or self.configure_channel(channel_name)
        message = self._templates.render(template_name, params)

        # retry loop with a hard cap
        for attempt in range(1, self._retry.max_attempts + 1):
            try:
                channel.send(prefs.recipient, message)
                self._emit(AttemptRecord(prefs.user_id, channel_name,
                                         DeliveryStatus.SUCCESS, attempt))
                return True
            except ChannelError as exc:
                last = attempt == self._retry.max_attempts
                status = DeliveryStatus.FAILED if last else DeliveryStatus.RETRY
                self._emit(AttemptRecord(prefs.user_id, channel_name, status,
                                         attempt, str(exc)))
        return False


# --- Live extension: WhatsApp channel (no core change) ----------------------

class WhatsAppChannel(Channel):
    name = "whatsapp"

    def format(self, recipient: str, message: str) -> str:
        return f"WA[{recipient}] {message}"


# --- Demo -------------------------------------------------------------------

def main() -> None:
    factory = ChannelFactory.default()

    templates = TemplateEngine()
    templates.register("order_shipped",
                       "Hi {name}, your order {order_id} has shipped!")
    templates.register("otp", "Your OTP is {code}. Valid for 5 minutes.")

    clock = FakeClock(hour=14)  # afternoon, outside any DND

    # ---- Happy path: opted-in Email, first-try success ------------------
    audit = AuditLog()
    svc = NotificationService(factory, templates,
                              RetryPolicy(max_attempts=3), clock)
    svc.add_observer(audit)

    email_tp = Transport()  # empty script => always succeeds
    svc.configure_channel("email", email_tp)

    alice = UserPreferences("u1", "alice@example.com",
                            enabled_channels={"email", "sms"})
    ok = svc.notify(alice, "email", "order_shipped",
                    {"name": "Alice", "order_id": "ORD-42"})
    assert ok is True
    assert audit.statuses("email") == [DeliveryStatus.SUCCESS]
    assert email_tp.sent == ["EMAIL to <alice@example.com>: "
                             "Hi Alice, your order ORD-42 has shipped!"]
    print("[ok] happy-path email send")

    # ---- Opt-out is a recorded skip, not a failure ----------------------
    ok = svc.notify(alice, "push", "otp", {"code": "9999"})  # alice not opted into push
    assert ok is False
    assert audit.statuses("push") == [DeliveryStatus.OPTED_OUT]
    print("[ok] opt-out skip")

    # ---- Retry then success (deterministic injected failures) -----------
    audit2 = AuditLog()
    svc2 = NotificationService(factory, templates,
                               RetryPolicy(max_attempts=3), clock)
    svc2.add_observer(audit2)
    # fail, fail, succeed
    sms_tp = Transport(script=[False, False, True])
    svc2.configure_channel("sms", sms_tp)
    bob = UserPreferences("u2", "919812345678", enabled_channels={"sms"})
    ok = svc2.notify(bob, "sms", "otp", {"code": "1234"})
    assert ok is True
    assert audit2.statuses("sms") == [DeliveryStatus.RETRY,
                                      DeliveryStatus.RETRY,
                                      DeliveryStatus.SUCCESS]
    assert len(sms_tp.sent) == 1  # only the successful attempt went out
    print("[ok] retry-then-success")

    # ---- Retry exhausted -> FAILED --------------------------------------
    audit3 = AuditLog()
    svc3 = NotificationService(factory, templates,
                               RetryPolicy(max_attempts=2), clock)
    svc3.add_observer(audit3)
    dead_tp = Transport(script=[False, False])  # both tries fail
    svc3.configure_channel("sms", dead_tp)
    ok = svc3.notify(bob, "sms", "otp", {"code": "0000"})
    assert ok is False
    assert audit3.statuses("sms") == [DeliveryStatus.RETRY, DeliveryStatus.FAILED]
    print("[ok] retry exhausted -> failed")

    # ---- DND suppression, including midnight wrap -----------------------
    night = FakeClock(hour=23)
    audit4 = AuditLog()
    svc4 = NotificationService(factory, templates, RetryPolicy(), night)
    svc4.add_observer(audit4)
    svc4.configure_channel("sms", Transport())
    # DND 22:00 -> 06:00 wraps midnight
    carol = UserPreferences("u3", "919800000000", enabled_channels={"sms"},
                            dnd_start=22, dnd_end=6)
    assert carol.in_dnd(23) is True and carol.in_dnd(5) is True
    assert carol.in_dnd(12) is False
    ok = svc4.notify(carol, "sms", "otp", {"code": "5555"})
    assert ok is False
    assert audit4.statuses("sms") == [DeliveryStatus.SUPPRESSED]
    print("[ok] DND suppression (midnight wrap)")

    # ---- Unknown template / unknown channel are surfaced ----------------
    try:
        svc.notify(alice, "email", "no_such_template", {})
        assert False, "expected unknown template error"
    except ValueError:
        pass
    try:
        factory.create("carrier_pigeon")
        assert False, "expected unknown channel error"
    except ValueError:
        pass
    print("[ok] unknown template/channel errors")

    # ---- LIVE EXTENSION: WhatsApp channel, zero core change -------------
    factory.register("whatsapp", WhatsAppChannel)
    audit5 = AuditLog()
    svc5 = NotificationService(factory, templates, RetryPolicy(), clock)
    svc5.add_observer(audit5)
    wa_tp = Transport()
    svc5.configure_channel("whatsapp", wa_tp)
    dave = UserPreferences("u4", "919777777777", enabled_channels={"whatsapp"})
    ok = svc5.notify(dave, "whatsapp", "order_shipped",
                     {"name": "Dave", "order_id": "ORD-99"})
    assert ok is True
    assert audit5.statuses("whatsapp") == [DeliveryStatus.SUCCESS]
    assert wa_tp.sent == ["WA[919777777777] Hi Dave, your order ORD-99 has shipped!"]
    print("[ok] WhatsApp live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Every channel hides its transport behind one send()/format() interface
#   (Strategy + Adapter). The dispatcher never special-cases a channel, so it
#   stays closed for modification.
# - A registry-based Factory makes "add WhatsApp" a subclass + one register()
#   call — the live extension touches zero existing dispatcher code (OCP).
# - Failures are INJECTED via a scripted Transport and time via a FakeClock:
#   tests for retry, DND, and success are fully deterministic, instant, and do
#   no real I/O or sleeping.
# - Observer decouples "what happened" from "who cares": the AuditLog is one
#   listener; a metrics sink or alerting hook could be added without touching
#   the send path.
# - Preferences gate before transport: opt-out => OPTED_OUT (auditable skip),
#   DND => SUPPRESSED, and DND handles the midnight-wrap window correctly.
# - RetryPolicy caps total attempts; only a successful attempt actually emits a
#   payload, and the terminal failure is recorded as FAILED (vs interim RETRY).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: Observer pattern — fanning one event out to many
#   subscribers — the system's spine —
#   https://refactoring.guru/design-patterns/observer
# - Refactoring.Guru: Strategy pattern — one send() interface with per-
#   channel (email/SMS/push) strategies —
#   https://refactoring.guru/design-patterns/strategy
# =============================================================================
