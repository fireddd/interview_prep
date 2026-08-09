"""Extension 3 (Staff): the hub's state is a *belief*, and a command returns a receipt, not a delta.

What this adds
--------------
A `ShadowHome` layer in which every attribute has a `Belief` — a value, the moment it was
last *confirmed by the device*, and a `Confidence` (`CONFIRMED`, `STALE`, `PENDING`,
`UNKNOWN`) — and every write returns a `Receipt` whose status is queryable over time
(`DELIVERED`, `PENDING`, `LOST`, `UNKNOWN`, `FAILED`). Commands cross a `Transport` that can
lose the command, lose the acknowledgement, or refuse outright; `poll()` is the heartbeat
that turns belief back into knowledge and reports what changed behind the hub's back.

The tension
-----------
`solution.py` makes two promises that a real house cannot keep:

1. **`Hub.set` returns exactly what changed.** That is a statement of fact about the world,
   and it is only true because `Device` is an in-process object. Put a radio between the hub
   and the bulb and there is a third outcome besides "changed" and "raised": *sent, and we
   do not know*. A lost acknowledgement is indistinguishable from a lost command, and the
   two have opposite consequences.
2. **`Device.get` is the truth**, which `DeviceStateIs` and every scene rollback rely on.
   But the hub is not the only writer. Somebody flips the wall switch; a bulb loses power and
   comes back at 100%; a thermostat is turned down by hand. The hub's `_state` is then a
   memory of the last command it *believes* landed, and calling that "the state" is how a
   house comes to feel haunted: a condition reads a value that has been false for an hour and
   acts with total confidence.

So the contract question is unavoidable: **what does "the light is on" mean when the hub last
heard from the light an hour ago, and what should a command return when it cannot be
confirmed?**

The resolution and why
----------------------
*Do not weaken `Hub`.* `Hub` keeps its exact semantics and is re-read as what it always
really was: the model of **intent**, plus (in this file) the stand-in for the physical device
itself. The new layer owns **belief about the physical world** and is where the honest,
uglier types live. Concretely:

* **"On" is not a boolean, it is a boolean plus an age.** `believes(device, attr, expected)`
  is deliberately *tri-state*: `True`, `False`, or `None` for "I do not currently know". A
  belief older than the device's freshness window degrades from `CONFIRMED` to `STALE`, and
  `believes` answers `None` for anything not `CONFIRMED`. Callers that want the old
  two-valued behaviour must ask for it by name (`last_known`), which makes the assumption
  visible at the call site instead of hidden in the hub.
* **The stale-belief policy is per rule, not global**, because the right default genuinely
  differs: `KnownToBe` is fail-closed (do not unlock a door because we *think* it is locked),
  `LastKnownToBe` is fail-open (a porch light on a stale belief is a cheap mistake). A single
  global policy would be wrong for half the house.
* **A command returns a receipt.** `command()` never returns a delta, because a delta cannot
  express "maybe". `PENDING` is a first-class terminal-until-resolved state; the belief holds
  the *intended* value at `PENDING` confidence while retaining the last confirmed value, so a
  later contradiction is a reconciliation rather than a surprise. A pending receipt that is
  never confirmed within `ack_timeout` decays to `UNKNOWN` — it does not quietly become true.
* **Retry is gated on idempotence.** A `PENDING` absolute write ("brightness = 40") is safe to
  resend; a relative one ("brightness + 5", the core's `AdjustDevice`) is not, because the
  ambiguity is exactly whether it already applied. `retry()` refuses non-idempotent receipts.
* **Physical reality wins reconciliation, always.** A poll that finds a value the hub did not
  command overwrites the belief and republishes it on the core `EventBus` (chain `("wall",)`,
  a name no rule can have, so loop prevention is untouched). The house therefore reacts when
  it *learns*, not when the thing happened — which is the true semantics of a polled device,
  and stating it plainly is better than pretending events are instantaneous.

Client-contract delta
---------------------
For clients that adopt the shadow layer, three breaking changes, all deliberate:

* `shadow.command(...) -> Receipt` **replaces** `home.set(...) -> DeviceState`. There is no
  compatible signature, because the whole point is that the old return type cannot represent
  the common case.
* `shadow.believes(...) -> bool | None` **replaces** `device.get(...) == x`. The `None` is
  the deliverable; a client that ignores it has opted back into the haunted house.
* `DeviceOfflineError` is no longer the only failure. It survives for "we know the send
  failed"; ambiguity is reported as receipt status, not as an exception, because raising on
  "maybe" would force every caller to guess.

Unchanged: `Hub`, `Device`, `Scene`, `EventBus`, `AutomationEngine` and every invariant in
them. Rules and scenes written against the core still run; they simply act on intent, and
this file is explicit that intent is what they act on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Mapping

from solution import (
    AdjustDevice,
    Capability,
    Condition,
    Device,
    DeviceOfflineError,
    Event,
    EventKind,
    Hub,
    Light,
    ManualClock,
    Notify,
    Rule,
    SetDevice,
    SmartHomeError,
    SmartPlug,
    StateTrigger,
    Thermostat,
)

# ---------------------------------------------------------------------------
# Belief
# ---------------------------------------------------------------------------


class Confidence(Enum):
    """How much the hub's answer is worth."""

    CONFIRMED = "confirmed"      # the device reported this, recently enough to trust
    STALE = "stale"              # the device reported this, but too long ago
    PENDING = "pending"          # we commanded it and have not heard back
    UNKNOWN = "unknown"          # unreachable, or a pending command that timed out


@dataclass(frozen=True, slots=True)
class Belief:
    """An immutable answer to "what is this attribute?", with its provenance attached."""

    device_id: str
    attribute: str
    value: Any
    confidence: Confidence
    as_of: datetime
    confirmed_value: Any = None
    confirmed_at: datetime | None = None

    @property
    def trusted(self) -> bool:
        return self.confidence is Confidence.CONFIRMED

    def age(self, now: datetime) -> timedelta:
        return now - (self.confirmed_at or self.as_of)

    def __str__(self) -> str:
        return (f"{self.device_id}.{self.attribute}={self.value!r} "
                f"[{self.confidence.value}, as of {self.as_of:%H:%M}]")


@dataclass(slots=True)
class _Record:
    """The mutable interior of a belief. One per (device, attribute)."""

    device_id: str
    attribute: str
    value: Any
    confidence: Confidence
    as_of: datetime
    confirmed_value: Any = None
    confirmed_at: datetime | None = None
    pending_receipt: int | None = None
    pending_since: datetime | None = None

    def freeze(self) -> Belief:
        return Belief(self.device_id, self.attribute, self.value, self.confidence,
                      self.as_of, self.confirmed_value, self.confirmed_at)


# ---------------------------------------------------------------------------
# Transport and receipts
# ---------------------------------------------------------------------------


class Delivery(Enum):
    """What physically happened to a command on the wire.

    `ACK_LOST` and `COMMAND_LOST` are the pair that matters: the device ends up in different
    states, and the hub sees the identical silence. Everything else in this file follows from
    refusing to guess between them.
    """

    ACK = "ack"                      # applied, and we heard so
    ACK_LOST = "ack-lost"            # applied, and we heard nothing
    COMMAND_LOST = "command-lost"    # never applied, and we heard nothing
    REFUSED = "refused"              # never applied, and we know it


class ScriptedTransport:
    """Deterministic stand-in for a radio. Per device, a queue of outcomes; `ACK` when empty."""

    def __init__(self, script: Mapping[str, list[Delivery]] | None = None) -> None:
        self._script = {k: list(v) for k, v in (script or {}).items()}
        self.sent: list[tuple[str, dict[str, Any], Delivery]] = []

    def deliver(self, device: Device, settings: Mapping[str, Any]) -> Delivery:
        queue = self._script.get(device.device_id)
        outcome = queue.pop(0) if queue else Delivery.ACK
        if not device.online:
            outcome = Delivery.REFUSED
        self.sent.append((device.device_id, dict(settings), outcome))
        return outcome


class CommandStatus(Enum):
    DELIVERED = "delivered"      # confirmed applied
    PENDING = "pending"          # sent; may or may not have applied
    LOST = "lost"                # proved by a later poll not to have applied
    UNKNOWN = "unknown"          # pending past the deadline, still unresolved
    FAILED = "failed"            # known never to have left the hub


@dataclass(frozen=True, slots=True)
class Receipt:
    """What a command returns instead of a delta. Ask the shadow for its current status."""

    id: int
    device_id: str
    settings: Mapping[str, Any]
    sent_at: datetime
    idempotent: bool

    def __str__(self) -> str:
        inner = ", ".join(f"{k}={v!r}" for k, v in sorted(self.settings.items()))
        return f"#{self.id} {self.device_id} {{{inner}}} at {self.sent_at:%H:%M}"


class AmbiguousCommandError(SmartHomeError):
    """Raised only by `require_delivered`, for callers that genuinely cannot proceed on maybe."""


# ---------------------------------------------------------------------------
# The shadow
# ---------------------------------------------------------------------------


class ShadowHome:
    """Belief about physical devices, layered over the hub by composition.

    It holds a `Hub` rather than extending it: the hub's job (intent, scenes, rules, loop
    prevention) is orthogonal to and older than this one, and a subclass that overrode `set`
    to return a `Receipt` would break `SetDevice`, `ApplyScene` and every existing caller.
    """

    def __init__(self, home: Hub, transport: ScriptedTransport, *,
                 freshness: timedelta = timedelta(minutes=15),
                 ack_timeout: timedelta = timedelta(minutes=2)) -> None:
        self._home = home
        self._transport = transport
        self._freshness = freshness
        self._ack_timeout = ack_timeout
        self._records: dict[tuple[str, str], _Record] = {}
        self._status: dict[int, CommandStatus] = {}
        self._receipts: dict[int, Receipt] = {}
        self._next_id = 1
        self.surprises: list[str] = []
        self.log: list[str] = []

    # -- adoption -----------------------------------------------------------
    def adopt(self, device_id: str) -> None:
        """Seed beliefs from the device's current state, as if it had just reported in."""
        device = self._home.device(device_id)
        now = self._home.clock()
        for attribute, value in device.snapshot().items():
            self._records[(device_id, attribute)] = _Record(
                device_id, attribute, value, Confidence.CONFIRMED, now, value, now)

    # -- reading ------------------------------------------------------------
    def belief(self, device_id: str, attribute: str) -> Belief:
        now = self._home.clock()
        record = self._records.get((device_id, attribute))
        if record is None:
            return Belief(device_id, attribute, None, Confidence.UNKNOWN, now)
        self._decay(record, now)
        return record.freeze()

    def _decay(self, record: _Record, now: datetime) -> None:
        """Time alone changes what a belief is worth. Called on every read."""
        if record.confidence is Confidence.PENDING:
            if record.pending_since is not None and now - record.pending_since > self._ack_timeout:
                record.confidence = Confidence.UNKNOWN
                if record.pending_receipt is not None:
                    self._status[record.pending_receipt] = CommandStatus.UNKNOWN
                    self.log.append(
                        f"receipt #{record.pending_receipt} timed out: "
                        f"{record.device_id}.{record.attribute} is UNKNOWN")
            return
        if record.confidence is Confidence.CONFIRMED and record.confirmed_at is not None:
            if now - record.confirmed_at > self._freshness:
                record.confidence = Confidence.STALE

    def believes(self, device_id: str, attribute: str, expected: Any) -> bool | None:
        """Tri-state. `None` means "I do not know", and callers must handle it."""
        belief = self.belief(device_id, attribute)
        if not belief.trusted:
            return None
        return belief.value == expected

    def last_known(self, device_id: str, attribute: str) -> Any:
        """Two-valued, on purpose ugly to say. Use when acting on a guess is acceptable."""
        return self.belief(device_id, attribute).value

    def status(self, receipt: Receipt) -> CommandStatus:
        record = self._records.get((receipt.device_id, next(iter(receipt.settings))))
        if record is not None:
            self._decay(record, self._home.clock())
        return self._status[receipt.id]

    def explain(self, device_id: str, attribute: str) -> str:
        now = self._home.clock()
        belief = self.belief(device_id, attribute)
        if belief.confidence is Confidence.UNKNOWN:
            return f"{device_id}.{attribute}: unknown"
        minutes = int(belief.age(now).total_seconds() // 60)
        base = (f"{device_id}.{attribute} believed {belief.value!r} "
                f"({belief.confidence.value}); last confirmed {belief.confirmed_value!r} "
                f"{minutes} minutes ago")
        if belief.confidence is Confidence.PENDING:
            return base + " — a command is in flight and may or may not have landed"
        if belief.confidence is Confidence.STALE:
            return base + " — too old to act on without a fresh reading"
        return base

    # -- writing ------------------------------------------------------------
    def command(self, device_id: str, settings: Mapping[str, Any], *,
                idempotent: bool = True, chain: tuple[str, ...] = ()) -> Receipt:
        """Send a command. Returns a receipt whose status may change later."""
        device = self._home.device(device_id)
        now = self._home.clock()
        receipt = Receipt(self._next_id, device_id, dict(settings), now, idempotent)
        self._next_id += 1
        self._receipts[receipt.id] = receipt
        outcome = self._transport.deliver(device, settings)

        if outcome is Delivery.REFUSED:
            self._status[receipt.id] = CommandStatus.FAILED
            self.log.append(f"receipt #{receipt.id} FAILED: {device.name} refused the send")
            return receipt

        if outcome is Delivery.ACK:
            try:
                self._home.set(device_id, settings, chain=chain)
            except DeviceOfflineError:                    # raced offline between check and send
                self._status[receipt.id] = CommandStatus.FAILED
                return receipt
            self._confirm(device_id, settings, now)
            self._status[receipt.id] = CommandStatus.DELIVERED
            return receipt

        if outcome is Delivery.ACK_LOST:
            # The device really did apply it. The hub cannot know that, and must not publish
            # a state-changed event for something it did not hear.
            device.apply(settings)
        self._assume(device_id, settings, now, receipt)
        self._status[receipt.id] = CommandStatus.PENDING
        self.log.append(f"receipt #{receipt.id} PENDING: no acknowledgement from {device.name}")
        return receipt

    def retry(self, receipt: Receipt, *, chain: tuple[str, ...] = ()) -> Receipt:
        """Resend a pending command — only if resending it twice is harmless."""
        status = self.status(receipt)
        if status not in (CommandStatus.PENDING, CommandStatus.UNKNOWN, CommandStatus.LOST):
            raise SmartHomeError(f"receipt #{receipt.id} is {status.value}; nothing to retry")
        if not receipt.idempotent:
            raise SmartHomeError(
                f"receipt #{receipt.id} is not idempotent; resending a relative command "
                f"could double-apply it. Read the device and issue an absolute command.")
        return self.command(receipt.device_id, receipt.settings, idempotent=True, chain=chain)

    def require_delivered(self, receipt: Receipt) -> None:
        """For the callers who cannot proceed on 'maybe' — they must ask for the exception."""
        status = self.status(receipt)
        if status is not CommandStatus.DELIVERED:
            raise AmbiguousCommandError(f"{receipt} is {status.value}, not delivered")

    def _confirm(self, device_id: str, settings: Mapping[str, Any], now: datetime) -> None:
        for attribute, value in settings.items():
            record = self._records.setdefault(
                (device_id, attribute),
                _Record(device_id, attribute, value, Confidence.CONFIRMED, now))
            record.value = value
            record.confidence = Confidence.CONFIRMED
            record.as_of = now
            record.confirmed_value = value
            record.confirmed_at = now
            record.pending_receipt = None
            record.pending_since = None

    def _assume(self, device_id: str, settings: Mapping[str, Any], now: datetime,
                receipt: Receipt) -> None:
        for attribute, value in settings.items():
            record = self._records.setdefault(
                (device_id, attribute),
                _Record(device_id, attribute, value, Confidence.PENDING, now))
            record.value = value                          # optimistic, and labelled as such
            record.confidence = Confidence.PENDING
            record.as_of = now
            record.pending_receipt = receipt.id
            record.pending_since = now

    # -- reconciliation -----------------------------------------------------
    def poll(self, device_id: str) -> list[Belief]:
        """Ask the device what it actually is. This is the only source of knowledge.

        Physical reality wins every disagreement — a person at the wall switch has strictly
        more information than the hub's memory of a command it sent.
        """
        device = self._home.device(device_id)
        now = self._home.clock()
        if not device.online:
            for (owner, attribute), record in self._records.items():
                if owner == device_id:
                    record.confidence = Confidence.UNKNOWN
                    record.as_of = now
            self.log.append(f"poll {device_id}: unreachable, every belief is now UNKNOWN")
            return []

        events: list[Event] = []
        results: list[Belief] = []
        actual = device.snapshot()
        for attribute, value in actual.items():
            record = self._records.setdefault(
                (device_id, attribute),
                _Record(device_id, attribute, value, Confidence.CONFIRMED, now))
            previous_confirmed = record.confirmed_value
            if record.pending_receipt is not None:
                landed = value == record.value
                self._status[record.pending_receipt] = (
                    CommandStatus.DELIVERED if landed else CommandStatus.LOST)
                self.log.append(
                    f"poll resolved receipt #{record.pending_receipt}: "
                    f"{'landed' if landed else 'never landed'} "
                    f"({device_id}.{attribute}={value!r})")
            elif record.confirmed_at is not None and value != previous_confirmed:
                self.surprises.append(
                    f"{device_id}.{attribute} is {value!r}, hub believed "
                    f"{previous_confirmed!r} since {record.confirmed_at:%H:%M}")
                events.append(Event(EventKind.STATE_CHANGED, device_id, attribute, value,
                                    now, ("wall",)))
            record.value = value
            record.confidence = Confidence.CONFIRMED
            record.as_of = now
            record.confirmed_value = value
            record.confirmed_at = now
            record.pending_receipt = None
            record.pending_since = None
            results.append(record.freeze())

        for event in events:                              # the house learns, and only now reacts
            self._home.bus.publish(event)
        return results

    def divergences(self) -> list[str]:
        """Every attribute the hub is currently not entitled to an opinion about."""
        now = self._home.clock()
        out = []
        for record in self._records.values():
            self._decay(record, now)
            if record.confidence is not Confidence.CONFIRMED:
                out.append(f"{record.device_id}.{record.attribute} ({record.confidence.value})")
        return sorted(out)


# ---------------------------------------------------------------------------
# Conditions that must state their stale-belief policy
# ---------------------------------------------------------------------------


class KnownToBe(Condition):
    """Fail-closed: an unknown or stale belief is not a reason to act."""

    def __init__(self, shadow: ShadowHome, device_id: str, attribute: str,
                 expected: Any) -> None:
        self._shadow, self._device_id = shadow, device_id
        self._attribute, self._expected = attribute, expected

    def holds(self, home: Hub, event: Event) -> bool:
        answer = self._shadow.believes(self._device_id, self._attribute, self._expected)
        if answer is None:
            self._shadow.log.append(
                f"fail-closed: {self._device_id}.{self._attribute} is not confirmed")
            return False
        return answer

    @property
    def describe(self) -> str:
        return f"{self._device_id}.{self._attribute} is known to be {self._expected!r}"


class LastKnownToBe(Condition):
    """Fail-open: act on the last thing we heard, and say so in the log."""

    def __init__(self, shadow: ShadowHome, device_id: str, attribute: str,
                 expected: Any) -> None:
        self._shadow, self._device_id = shadow, device_id
        self._attribute, self._expected = attribute, expected

    def holds(self, home: Hub, event: Event) -> bool:
        belief = self._shadow.belief(self._device_id, self._attribute)
        if not belief.trusted:
            self._shadow.log.append(
                f"fail-open: acting on a {belief.confidence.value} belief that "
                f"{self._device_id}.{self._attribute}={belief.value!r}")
        return belief.value == self._expected

    @property
    def describe(self) -> str:
        return f"{self._device_id}.{self._attribute} was last known to be {self._expected!r}"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = ManualClock(datetime(2026, 5, 4, 7, 0))
    home = Hub(clock)
    transport = ScriptedTransport({
        "light.porch": [Delivery.ACK, Delivery.ACK_LOST],
        "light.kitchen": [Delivery.ACK, Delivery.COMMAND_LOST],
        "plug.heater": [Delivery.ACK],
    })
    shadow = ShadowHome(home, transport, freshness=timedelta(minutes=15),
                        ack_timeout=timedelta(minutes=2))

    porch = home.add_device(Light("light.porch", "porch light"))
    kitchen = home.add_device(Light("light.kitchen", "kitchen light"))
    under = home.add_device(Light("light.under", "under-cabinet"))
    heater = home.add_device(SmartPlug("plug.heater", "heater"))
    home.add_device(Thermostat("climate.main", "hall thermostat"))
    for device_id in ("light.porch", "light.kitchen", "light.under", "plug.heater"):
        shadow.adopt(device_id)

    # -- 1. the happy path still looks like the old world --------------------
    r1 = shadow.command("light.porch", {"power": True, "brightness": 60})
    assert shadow.status(r1) is CommandStatus.DELIVERED, shadow.status(r1)
    assert porch.get("brightness") == 60, porch.get("brightness")
    assert shadow.believes("light.porch", "brightness", 60) is True
    print(f"  acked command -> {shadow.belief('light.porch', 'brightness')}")

    # -- 2. the ack is lost: the command DID land, the hub cannot know -------
    clock.advance(minutes=1)
    r2 = shadow.command("light.porch", {"brightness": 20})
    assert shadow.status(r2) is CommandStatus.PENDING, shadow.status(r2)
    assert porch.get("brightness") == 20, "physically it applied"
    belief = shadow.belief("light.porch", "brightness")
    assert belief.confidence is Confidence.PENDING, belief
    assert belief.value == 20, belief                 # optimistic
    assert belief.confirmed_value == 60, belief       # but the last *known* value is kept
    assert shadow.believes("light.porch", "brightness", 20) is None, "pending is not knowledge"
    print(f"  ack lost -> {shadow.explain('light.porch', 'brightness')}")

    # -- 3. a poll resolves it: the command had landed after all -------------
    clock.advance(seconds=30)
    beliefs = shadow.poll("light.porch")
    assert shadow.status(r2) is CommandStatus.DELIVERED, shadow.status(r2)
    assert shadow.believes("light.porch", "brightness", 20) is True
    assert [b.confidence for b in beliefs] == [Confidence.CONFIRMED] * 2, beliefs
    print(f"  poll resolved #{r2.id}: {shadow.log[-1]}")

    # -- 4. the command is lost: identical silence, opposite reality ---------
    r3 = shadow.command("light.kitchen", {"power": True, "brightness": 80})
    assert shadow.status(r3) is CommandStatus.DELIVERED
    clock.advance(minutes=1)
    r4 = shadow.command("light.kitchen", {"brightness": 30})
    assert shadow.status(r4) is CommandStatus.PENDING, shadow.status(r4)
    assert kitchen.get("brightness") == 80, "physically nothing happened"
    assert shadow.belief("light.kitchen", "brightness").value == 30, "the hub is optimistic"
    assert shadow.believes("light.kitchen", "brightness", 30) is None
    print(f"  command lost -> receipt #{r4.id} is {shadow.status(r4).value}, "
          f"indistinguishable from #{r2.id} at this point")
    clock.advance(seconds=30)
    shadow.poll("light.kitchen")
    assert shadow.status(r4) is CommandStatus.LOST, shadow.status(r4)
    assert shadow.believes("light.kitchen", "brightness", 80) is True
    print(f"  the same poll told the two apart: #{r2.id}="
          f"{shadow.status(r2).value}, #{r4.id}={shadow.status(r4).value}")

    # -- 5. retry is allowed only where resending is harmless ---------------
    r5 = shadow.retry(r4)
    assert shadow.status(r5) is CommandStatus.DELIVERED, shadow.status(r5)
    assert kitchen.get("brightness") == 30, kitchen.get("brightness")
    relative = Receipt(9999, "light.kitchen", {"brightness": 35}, clock(), idempotent=False)
    shadow._receipts[relative.id] = relative
    shadow._status[relative.id] = CommandStatus.PENDING
    try:
        shadow.retry(relative)
        raise AssertionError("a relative command must not be blindly resent")
    except SmartHomeError as exc:
        assert "not idempotent" in str(exc), str(exc)
        print(f"  retry refused: {str(exc)[:88]}...")
    assert isinstance(AdjustDevice("light.kitchen", "brightness", 5), object)

    # -- 6. a pending command that nobody resolves decays to UNKNOWN --------
    transport._script["plug.heater"] = [Delivery.COMMAND_LOST]
    r6 = shadow.command("plug.heater", {"power": True})
    assert shadow.status(r6) is CommandStatus.PENDING
    clock.advance(minutes=3)                              # past the 2 minute ack timeout
    assert shadow.status(r6) is CommandStatus.UNKNOWN, shadow.status(r6)
    assert shadow.belief("plug.heater", "power").confidence is Confidence.UNKNOWN
    assert shadow.believes("plug.heater", "power", True) is None
    try:
        shadow.require_delivered(r6)
        raise AssertionError("an unknown command is not a delivered one")
    except AmbiguousCommandError as exc:
        print(f"  AmbiguousCommandError: {exc}")

    # -- 7. somebody uses the wall switch; the hub has no idea --------------
    print("== The bulb the hub cannot see ==")
    clock.advance(minutes=10)
    shadow.poll("light.kitchen")                          # 07:15:30-ish, everything fresh
    assert shadow.believes("light.kitchen", "power", True) is True
    kitchen.apply({"power": False, "brightness": 0})      # the wall switch: no hub involved
    assert shadow.believes("light.kitchen", "power", True) is True, \
        "the hub still believes the old value, and that is the bug being modelled"
    print(f"  wall switch flipped; hub still says: "
          f"{shadow.explain('light.kitchen', 'power')[:76]}...")

    # -- 8. what "the light is on" means an hour later ----------------------
    clock.advance(hours=1)
    belief = shadow.belief("light.kitchen", "power")
    assert belief.confidence is Confidence.STALE, belief
    assert belief.value is True, belief
    assert shadow.believes("light.kitchen", "power", True) is None, \
        "an hour-old belief is not an answer to 'is the light on'"
    assert shadow.last_known("light.kitchen", "power") is True, "the guess is still available"
    assert "too old to act on" in shadow.explain("light.kitchen", "power")
    print(f"  one hour on: {shadow.explain('light.kitchen', 'power')}")
    assert shadow.divergences() == ["light.kitchen.brightness (stale)",
                                    "light.kitchen.power (stale)",
                                    "light.porch.brightness (stale)",
                                    "light.porch.power (stale)",
                                    "light.under.brightness (stale)",
                                    "light.under.power (stale)",
                                    "plug.heater.power (unknown)"], shadow.divergences()

    # -- 9. the same staleness, two defensible policies ---------------------
    home.engine.add(Rule(
        name="porch-fail-closed",
        trigger=StateTrigger("light.under", "power"),
        condition=KnownToBe(shadow, "light.kitchen", "power", True),
        action=SetDevice("light.porch", power=True, brightness=5)))
    home.engine.add(Rule(
        name="notify-fail-open",
        trigger=StateTrigger("light.under", "power"),
        condition=LastKnownToBe(shadow, "light.kitchen", "power", True),
        action=Notify("kitchen light was left on")))
    home.set("light.under", {"power": True})
    assert home.engine.rule("porch-fail-closed").fired == 0, "stale belief must not unlock doors"
    assert home.engine.rule("notify-fail-open").fired == 1, "a notification on a guess is fine"
    assert home.notifications == ["kitchen light was left on"], home.notifications
    assert any("fail-closed" in line for line in shadow.log)
    assert any("fail-open" in line for line in shadow.log)
    print(f"  same stale belief: fail-closed rule fired "
          f"{home.engine.rule('porch-fail-closed').fired}x, fail-open rule fired "
          f"{home.engine.rule('notify-fail-open').fired}x")

    # -- 10. reconciliation: physical reality wins, and the house reacts now -
    mirror = home.engine.add(Rule(
        name="mirror-kitchen",
        trigger=StateTrigger("light.kitchen", "power"),
        action=SetDevice("light.under", power=False)))
    surprises_before = len(shadow.surprises)
    shadow.poll("light.kitchen")
    assert len(shadow.surprises) == surprises_before + 2, shadow.surprises
    assert "light.kitchen.power is False, hub believed True" in shadow.surprises[-2], \
        shadow.surprises[-2]
    assert shadow.believes("light.kitchen", "power", False) is True, "reality wins"
    assert mirror.fired == 1, mirror.fired
    assert under.get("power") is False, under.get("power")
    print(f"  poll found the truth: {shadow.surprises[-2]}")
    print(f"  the house reacted when it learned, not when it happened: "
          f"'mirror-kitchen' fired {mirror.fired}x")

    # -- 11. the "wall" chain entry cannot break loop prevention ------------
    assert home.engine.stats.loops_prevented == 0, home.engine.stats
    assert home.engine.trace[-1].startswith("mirror-kitchen fired"), home.engine.trace[-1]
    home.engine.add(Rule("mirror-back", StateTrigger("light.under", "power"),
                         SetDevice("light.kitchen", power=False)))
    under.apply({"power": True})                          # physical, the hub does not hear it
    kitchen.apply({"power": True})                        # the wall switch again
    shadow.poll("light.kitchen")
    assert home.engine.stats.loops_prevented >= 1, home.engine.stats
    print(f"  a wall-sourced cascade is still loop-checked: "
          f"{home.engine.stats.loops_prevented} suppressed")

    # -- 12. an unreachable device: every belief about it collapses ---------
    porch.online = False
    r12 = shadow.command("light.porch", {"power": False})
    assert shadow.status(r12) is CommandStatus.FAILED, shadow.status(r12)
    assert porch.get("power") is True, "a failed send changes nothing"
    shadow.poll("light.porch")
    assert shadow.belief("light.porch", "power").confidence is Confidence.UNKNOWN
    assert shadow.believes("light.porch", "power", True) is None
    print(f"  offline: send FAILED (unambiguous) and beliefs went UNKNOWN — "
          f"{len(shadow.divergences())} attributes the hub cannot speak for")

    porch.online = True
    shadow.poll("light.porch")
    assert shadow.believes("light.porch", "power", True) is True
    assert shadow.belief("light.porch", "brightness").confidence is Confidence.CONFIRMED
    print(f"  back online, one poll restored knowledge: "
          f"{shadow.belief('light.porch', 'brightness')}")

    statuses = sorted({s.value for s in shadow._status.values()})
    assert statuses == ["delivered", "failed", "lost", "pending", "unknown"], statuses
    assert len(home.devices_with(Capability.SWITCHABLE)) == 4
    print(f"  receipt statuses exercised: {', '.join(statuses)}")
    print("extension 3 ok")


if __name__ == "__main__":
    main()
