"""
Machine Coding Exercise — Day 65: Multi-Channel Notification System
Time limit: 90 minutes

Asked (in various forms) at: Swiggy, PhonePe, Meesho, Zomato.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a notification service that delivers a message to a user across multiple
channels (Email / SMS / Push). Respect per-user preferences (opt-in per channel
+ a do-not-disturb window), render messages from templates, retry on transient
channel failure up to a cap, and log every delivery attempt via observers.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Channels share one send(recipient, message) interface (Strategy/adapter),
   created via a Factory.
2. Per-user preferences: opt-in/out per channel + DND window [start,end) hours
   (may wrap past midnight). During DND, suppress on that channel.
3. Templating: render(template_name, params) -> string.
4. Retry up to max_attempts on failure. Inject failures deterministically —
   no real network, no sleep.
5. Observer: each attempt (SUCCESS / RETRY / FAILED / SUPPRESSED / OPTED_OUT)
   is pushed to registered observers.
6. Factory: channel creation is registration-based.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
In-memory, Python 3 stdlib only, deterministic (inject failures + clock),
no input(), no wall-clock sleep.

-----------------------------------------------------------------------------
EXTENSION (after core works)
-----------------------------------------------------------------------------
Add a WhatsApp channel WITHOUT changing the dispatcher — prove the Factory +
Strategy seam holds.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP | extensibility & OCP (new channel = subclass
+ one registration) | correctness & edge cases (opt-out, DND wrap, retry then
success, retry exhausted, unknown template) | cleanliness.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Which two patterns let you add a WhatsApp channel without editing the
    dispatcher?
Q2. Why model transport failures with a scripted/injected object instead of a
    random or network call?
Q3. A DND window is 22:00–06:00. How do you test whether hour 5 is inside it?
Q4. Should an opt-out be reported the same way as a delivery failure? Why/why
    not?
Q5. If max_attempts is 3 and the first two tries fail but the third succeeds,
    what sequence of statuses should the observer see?

--- ANSWERS ---
A1. Factory (registry maps a name to a channel constructor) + Strategy/Adapter
    (each channel implements the same send() behind its own transport). The
    dispatcher depends only on the interface. Open/Closed Principle.
A2. Determinism and speed: a scripted transport reproduces exact failure
    sequences with no real I/O or sleep, so retry logic is testable and the
    suite is instant and reliable.
A3. The window wraps midnight (start > end), so hour is inside iff
    hour >= start OR hour < end. Hour 5 < 6 => inside.
A4. No — an opt-out is an intentional user choice (silent skip), recorded as
    OPTED_OUT for audit; a failure is a transport problem recorded as
    RETRY/FAILED. Conflating them corrupts delivery metrics.
A5. RETRY, RETRY, SUCCESS — interim failures are RETRY, the final good attempt
    is SUCCESS; only that attempt's payload actually goes out.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional


class ChannelError(Exception):
    pass


class Channel(ABC):
    name: str = "base"

    @abstractmethod
    def format(self, recipient: str, message: str) -> str: ...

    def send(self, recipient: str, message: str) -> None:
        # TODO(you): delegate to the injected transport with format()
        raise NotImplementedError


class ChannelFactory:
    # TODO(you): registry-based create-by-name
    def register(self, name: str, ctor) -> None:
        raise NotImplementedError

    def create(self, name: str, transport=None) -> Channel:
        raise NotImplementedError


class TemplateEngine:
    def register(self, name: str, template: str) -> None:
        raise NotImplementedError

    def render(self, name: str, params: dict) -> str:
        # TODO(you): format template with params; error on missing template/param
        raise NotImplementedError


@dataclass
class UserPreferences:
    user_id: str
    recipient: str
    enabled_channels: set = field(default_factory=set)
    dnd_start: Optional[int] = None
    dnd_end: Optional[int] = None

    def is_opted_in(self, channel: str) -> bool:
        raise NotImplementedError

    def in_dnd(self, hour: int) -> bool:
        # TODO(you): handle both normal and midnight-wrap windows
        raise NotImplementedError


class NotificationService:
    def notify(self, prefs, channel_name, template_name, params) -> bool:
        # TODO(you): opt-out gate -> DND gate -> render -> retry loop -> observe
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefFakeClock:
    def __init__(self, hour: int = 12):
        self._hour = hour

    def hour(self) -> int:
        return self._hour

    def set_hour(self, hour: int) -> None:
        self._hour = hour


class _Transport:
    def __init__(self, script=None):
        self._script = list(script or [])
        self._i = 0
        self.sent = []

    def send(self, payload: str) -> None:
        ok = self._script[self._i] if self._i < len(self._script) else True
        self._i += 1
        if not ok:
            raise ChannelError("transient failure")
        self.sent.append(payload)


class _RefChannel(Channel):
    def __init__(self, transport=None):
        self.transport = transport or _Transport()

    def format(self, recipient, message):
        raise NotImplementedError

    def send(self, recipient, message):
        self.transport.send(self.format(recipient, message))


class _Email(_RefChannel):
    name = "email"

    def format(self, recipient, message):
        return f"EMAIL to <{recipient}>: {message}"


class _SMS(_RefChannel):
    name = "sms"

    def format(self, recipient, message):
        return f"SMS to +{recipient}: {message}"


class _Push(_RefChannel):
    name = "push"

    def format(self, recipient, message):
        return f"PUSH[{recipient}]: {message}"


class _WhatsApp(_RefChannel):
    name = "whatsapp"

    def format(self, recipient, message):
        return f"WA[{recipient}] {message}"


class _RefFactory:
    def __init__(self):
        self._reg = {}

    def register(self, name, ctor):
        self._reg[name] = ctor

    def create(self, name, transport=None):
        if name not in self._reg:
            raise ValueError(f"unknown channel: {name}")
        return self._reg[name](transport)

    @classmethod
    def default(cls):
        f = cls()
        f.register("email", _Email)
        f.register("sms", _SMS)
        f.register("push", _Push)
        return f


class _RefTemplates:
    def __init__(self):
        self._t = {}

    def register(self, name, template):
        self._t[name] = template

    def render(self, name, params):
        if name not in self._t:
            raise ValueError(f"unknown template: {name}")
        try:
            return self._t[name].format(**params)
        except KeyError as exc:
            raise ValueError(f"missing template param: {exc}") from exc


@dataclass
class _Prefs:
    user_id: str
    recipient: str
    enabled_channels: set = field(default_factory=set)
    dnd_start: Optional[int] = None
    dnd_end: Optional[int] = None

    def is_opted_in(self, channel):
        return channel in self.enabled_channels

    def in_dnd(self, hour):
        if self.dnd_start is None or self.dnd_end is None:
            return False
        if self.dnd_start <= self.dnd_end:
            return self.dnd_start <= hour < self.dnd_end
        return hour >= self.dnd_start or hour < self.dnd_end


class _Status(Enum):
    SUCCESS = auto()
    RETRY = auto()
    FAILED = auto()
    SUPPRESSED = auto()
    OPTED_OUT = auto()


@dataclass
class _Record:
    user_id: str
    channel: str
    status: _Status
    attempt: int
    detail: str = ""


class _AuditLog:
    def __init__(self):
        self.records = []

    def on_attempt(self, record):
        self.records.append(record)

    def statuses(self, channel=None):
        return [r.status for r in self.records
                if channel is None or r.channel == channel]


class _RefService:
    def __init__(self, factory, templates, max_attempts=3, clock=None):
        self._factory = factory
        self._templates = templates
        self._max = max_attempts
        self._clock = clock or _RefFakeClock()
        self._channels = {}
        self._observers = []

    def configure_channel(self, name, transport=None):
        ch = self._factory.create(name, transport)
        self._channels[name] = ch
        return ch

    def add_observer(self, obs):
        self._observers.append(obs)

    def _emit(self, rec):
        for o in self._observers:
            o.on_attempt(rec)

    def notify(self, prefs, channel_name, template_name, params):
        if not prefs.is_opted_in(channel_name):
            self._emit(_Record(prefs.user_id, channel_name, _Status.OPTED_OUT, 0))
            return False
        if prefs.in_dnd(self._clock.hour()):
            self._emit(_Record(prefs.user_id, channel_name, _Status.SUPPRESSED, 0))
            return False
        channel = self._channels.get(channel_name) or self.configure_channel(channel_name)
        message = self._templates.render(template_name, params)
        for attempt in range(1, self._max + 1):
            try:
                channel.send(prefs.recipient, message)
                self._emit(_Record(prefs.user_id, channel_name, _Status.SUCCESS, attempt))
                return True
            except ChannelError as exc:
                last = attempt == self._max
                status = _Status.FAILED if last else _Status.RETRY
                self._emit(_Record(prefs.user_id, channel_name, status, attempt, str(exc)))
        return False


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    factory = _RefFactory.default()
    tpl = _RefTemplates()
    tpl.register("ship", "Hi {name}, order {oid} shipped!")
    tpl.register("otp", "OTP {code}")
    clock = _RefFakeClock(hour=14)

    # happy path
    audit = _AuditLog()
    svc = _RefService(factory, tpl, 3, clock)
    svc.add_observer(audit)
    email_tp = _Transport()
    svc.configure_channel("email", email_tp)
    alice = _Prefs("u1", "alice@x.com", {"email", "sms"})
    assert svc.notify(alice, "email", "ship", {"name": "Alice", "oid": "O-1"}) is True
    assert audit.statuses("email") == [_Status.SUCCESS]
    assert email_tp.sent == ["EMAIL to <alice@x.com>: Hi Alice, order O-1 shipped!"]

    # opt-out skip
    assert svc.notify(alice, "push", "otp", {"code": "1"}) is False
    assert audit.statuses("push") == [_Status.OPTED_OUT]

    # retry then success
    a2 = _AuditLog()
    s2 = _RefService(factory, tpl, 3, clock)
    s2.add_observer(a2)
    sms_tp = _Transport(script=[False, False, True])
    s2.configure_channel("sms", sms_tp)
    bob = _Prefs("u2", "9198", {"sms"})
    assert s2.notify(bob, "sms", "otp", {"code": "9"}) is True
    assert a2.statuses("sms") == [_Status.RETRY, _Status.RETRY, _Status.SUCCESS]
    assert len(sms_tp.sent) == 1

    # retry exhausted
    a3 = _AuditLog()
    s3 = _RefService(factory, tpl, 2, clock)
    s3.add_observer(a3)
    s3.configure_channel("sms", _Transport(script=[False, False]))
    assert s3.notify(bob, "sms", "otp", {"code": "0"}) is False
    assert a3.statuses("sms") == [_Status.RETRY, _Status.FAILED]

    # DND with midnight wrap
    night = _RefFakeClock(hour=23)
    a4 = _AuditLog()
    s4 = _RefService(factory, tpl, 3, night)
    s4.add_observer(a4)
    s4.configure_channel("sms", _Transport())
    carol = _Prefs("u3", "9198", {"sms"}, dnd_start=22, dnd_end=6)
    assert carol.in_dnd(23) and carol.in_dnd(5) and not carol.in_dnd(12)
    assert s4.notify(carol, "sms", "otp", {"code": "5"}) is False
    assert a4.statuses("sms") == [_Status.SUPPRESSED]

    # unknown template / channel
    try:
        svc.notify(alice, "email", "nope", {})
        assert False
    except ValueError:
        pass
    try:
        factory.create("pigeon")
        assert False
    except ValueError:
        pass

    # EXTENSION: WhatsApp, zero dispatcher change
    factory.register("whatsapp", _WhatsApp)
    a5 = _AuditLog()
    s5 = _RefService(factory, tpl, 3, clock)
    s5.add_observer(a5)
    wa_tp = _Transport()
    s5.configure_channel("whatsapp", wa_tp)
    dave = _Prefs("u4", "9197", {"whatsapp"})
    assert s5.notify(dave, "whatsapp", "ship", {"name": "Dave", "oid": "O-9"}) is True
    assert a5.statuses("whatsapp") == [_Status.SUCCESS]
    assert wa_tp.sent == ["WA[9197] Hi Dave, order O-9 shipped!"]


if __name__ == "__main__":
    tests()
    print("All tests passed.")
