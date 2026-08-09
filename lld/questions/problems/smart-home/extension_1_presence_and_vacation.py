"""Extension 1 (SDE-1): a presence-aware lock device and a vacation-mode trigger.

What this adds
--------------
Two things that drop straight into seams the core already exposes:

1. `SmartLock` — a new `Device` subclass declaring `Capability.SWITCHABLE` (a lock is a
   two-state actuator; `power=True` means bolt thrown) plus `Capability.SENSOR` so it can
   also report a tamper reading. It overrides `initial_state` and `validate` exactly like
   `Light` and `Thermostat` do, so `Hub.set`, `Scene` rollback, and capability checking all
   work on it with no core change.
2. `AnyOf` — the disjunctive sibling of the core's `AllOf` composite, and `NotCondition`,
   its negation. Both implement `Condition.holds` and nothing else.
3. `AbsenceTrigger` — a `Trigger` that fires when a named sensor has been reporting "nobody
   home" for at least a configured span. It keeps one timestamp, reads the injected clock
   handed to it by `matches(event, now)`, and therefore stays deterministic under
   `ManualClock`.

Client-contract delta
---------------------
Purely additive. No existing signature, exception, or invariant changes:

* `SmartLock(device_id, name)` is a `Device`; `home.set(lock_id, {"power": True})` throws the
  bolt, `home.set(lock_id, {"brightness": 5})` still raises `UnsupportedCapabilityError`
  from the unchanged core check.
* `AnyOf(*conditions)` / `NotCondition(condition)` / `AbsenceTrigger(sensor_id, after=...)`
  are new names clients may use; nothing existing must be rewritten to keep working.
* `SmartLock.tamper` is a plain attribute readable via `device.get("tamper")`; it is not
  writable through `apply` because no capability owns the name — that is the core's rule,
  not a new one.

Zero lines of `solution.py` are touched: every hook used here is a documented seam
(`Device` subclassing, `Trigger`, `Condition`).
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from solution import (
    AllOf,
    Always,
    ApplyScene,
    Capability,
    Condition,
    Device,
    DeviceCommandError,
    DeviceState,
    Event,
    EventKind,
    Hub,
    Light,
    ManualClock,
    Rule,
    Scene,
    Sensor,
    SensorTrigger,
    SetDevice,
    TimeWindow,
    Trigger,
    UnsupportedCapabilityError,
)

# ---------------------------------------------------------------------------
# A new device, sitting in the Device seam
# ---------------------------------------------------------------------------


class SmartLock(Device):
    """A deadbolt. `power=True` is locked, and it also reports a tamper reading.

    Modelled as SWITCHABLE rather than a bespoke LOCKABLE capability on purpose: the core's
    capability table maps capabilities to *writable attribute names*, and a lock's single
    writable attribute is genuinely a two-state on/off. Inventing a capability would mean
    editing `CAPABILITY_ATTRIBUTES` in the core, which this tier forbids and which would buy
    nothing — a scene that says `{"power": True}` for the front door reads correctly today.
    """

    def __init__(self, device_id: str, name: str) -> None:
        super().__init__(device_id, name, (Capability.SWITCHABLE, Capability.SENSOR))

    def initial_state(self) -> DeviceState:
        return {"power": False, "reading": "quiet", "tamper": False}

    def validate(self, attribute: str, value: Any) -> Any:
        if attribute == "power" and not isinstance(value, bool):
            raise DeviceCommandError(f"lock state must be a bool, got {value!r}")
        return value

    def report_tamper(self, tampered: bool) -> None:
        """Physical-world input. Writes the read-only pair directly, as `Sensor` does."""
        self._state["tamper"] = tampered
        self._state["reading"] = "tamper" if tampered else "quiet"

    @property
    def locked(self) -> bool:
        return bool(self.get("power"))


# ---------------------------------------------------------------------------
# Two more condition combinators, sitting in the Condition seam
# ---------------------------------------------------------------------------


class AnyOf(Condition):
    """Disjunction. The core shipped `AllOf`; a house needs "or" just as often."""

    def __init__(self, *conditions: Condition) -> None:
        self._conditions = conditions

    def holds(self, home: Hub, event: Event) -> bool:
        return any(c.holds(home, event) for c in self._conditions)

    @property
    def describe(self) -> str:
        return "(" + " or ".join(c.describe for c in self._conditions) + ")"


class NotCondition(Condition):
    def __init__(self, condition: Condition) -> None:
        self._condition = condition

    def holds(self, home: Hub, event: Event) -> bool:
        return not self._condition.holds(home, event)

    @property
    def describe(self) -> str:
        return f"not {self._condition.describe}"


class DeviceIsOffline(Condition):
    """Reads the flag the core already keeps on every device."""

    def __init__(self, device_id: str) -> None:
        self._device_id = device_id

    def holds(self, home: Hub, event: Event) -> bool:
        return not home.device(self._device_id).online

    @property
    def describe(self) -> str:
        return f"{self._device_id} is offline"


# ---------------------------------------------------------------------------
# A trigger with memory, sitting in the Trigger seam
# ---------------------------------------------------------------------------


class AbsenceTrigger(Trigger):
    """Fires once when an occupancy sensor has read falsey for at least `after`.

    The trigger owns exactly one piece of state, `_empty_since`, which is the moment the
    house went quiet. It is set on the first falsey reading, cleared by any truthy one, and
    the comparison uses the `now` the engine hands in — the same injected clock everything
    else reads, so this is fully deterministic.
    """

    def __init__(self, device_id: str, after: timedelta) -> None:
        self._device_id = device_id
        self._after = after
        self._empty_since: datetime | None = None
        self._armed = True

    def matches(self, event: Event, now: datetime) -> bool:
        if event.kind is not EventKind.SENSOR or event.device_id != self._device_id:
            return False
        if event.value:
            self._empty_since = None
            self._armed = True
            return False
        if self._empty_since is None:
            self._empty_since = event.at
            return False
        if not self._armed or event.at - self._empty_since < self._after:
            return False
        self._armed = False                      # once per departure, not once per reading
        return True

    @property
    def describe(self) -> str:
        return f"{self._device_id} empty for {int(self._after.total_seconds() // 60)}min"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = ManualClock(datetime(2026, 5, 4, 18, 0))
    home = Hub(clock)

    front = home.add_device(SmartLock("lock.front", "front door"))
    back = home.add_device(SmartLock("lock.back", "back door"))
    porch = home.add_device(Light("light.porch", "porch light"))
    hall = home.add_device(Light("light.hall", "hallway"))
    home.add_device(Sensor("sensor.occupancy", "occupancy", initial=True))

    # -- 1. the new device honours every rule the core already enforces -------
    assert front.locked is False, front.locked
    assert front.get("reading") == "quiet", front.get("reading")
    changed = home.set("lock.front", {"power": True})
    assert changed == {"power": True}, changed
    assert front.locked is True, front.locked
    print(f"  {front.name} locked -> power={front.get('power')}")

    # A lock is not dimmable: the unchanged core check catches it.
    try:
        home.set("lock.front", {"brightness": 50})
        raise AssertionError("a lock must not accept brightness")
    except UnsupportedCapabilityError as exc:
        assert "not dimmable" in str(exc), str(exc)
        print(f"  UnsupportedCapabilityError: {exc}")

    try:
        home.set("lock.back", {"power": "yes"})
        raise AssertionError("a lock must not accept a string")
    except DeviceCommandError as exc:
        assert "must be a bool" in str(exc), str(exc)
        print(f"  DeviceCommandError: {exc}")

    # -- 2. the new device takes part in scenes, rollback included ------------
    home.add_scene(Scene("lockdown", {
        "lock.front": {"power": True},
        "lock.back": {"power": True},
        "light.porch": {"power": True, "brightness": 60},
    }))
    applied = home.apply_scene("lockdown")
    assert sorted(applied) == ["light.porch", "lock.back", "lock.front"], sorted(applied)
    assert back.locked is True and porch.get("brightness") == 60
    print(f"  scene 'lockdown': both locks thrown, porch at {porch.get('brightness')}%")

    # -- 3. AnyOf / NotCondition / DeviceIsOffline ---------------------------
    dusk = TimeWindow(time(17, 0), time(23, 0))
    guard = AnyOf(dusk, DeviceIsOffline("lock.back"))
    tamper_evt = Event(EventKind.SENSOR, "lock.front", "reading", "tamper", clock())
    assert guard.holds(home, tamper_evt) is True, "18:00 is inside 17:00-23:00"
    assert NotCondition(dusk).holds(home, tamper_evt) is False
    assert guard.describe == "(between 17:00 and 23:00 or lock.back is offline)", guard.describe

    clock.advance(hours=10)                               # 04:00, outside the dusk window
    assert dusk.holds(home, tamper_evt) is False
    assert guard.holds(home, tamper_evt) is False, "both disjuncts are false at 04:00"
    back.online = False
    assert guard.holds(home, tamper_evt) is True, "the offline disjunct now carries it"
    back.online = True
    clock.advance(hours=14)                               # back to 18:00 the next day
    print(f"  AnyOf: {guard.describe} -> {guard.holds(home, tamper_evt)}")

    # -- 4. the absence trigger, driven entirely by the injected clock -------
    away = home.engine.add(Rule(
        name="away-lockdown",
        trigger=AbsenceTrigger("sensor.occupancy", after=timedelta(minutes=20)),
        condition=NotCondition(AllOf(Always())),          # deliberately false: gate check
        action=ApplyScene("lockdown")))
    home.report("sensor.occupancy", False)                # t0: house goes quiet
    clock.advance(minutes=30)
    home.report("sensor.occupancy", False)                # trigger matches, condition blocks
    assert away.fired == 0, away.fired
    assert home.engine.stats.conditions_failed == 1, home.engine.stats.conditions_failed
    print(f"  trigger matched but the guard refused it "
          f"({home.engine.stats.conditions_failed} condition failure)")

    away.condition = Always()
    home.set("lock.front", {"power": False})
    home.set("lock.back", {"power": False})
    home.set("light.porch", {"power": False, "brightness": 0})
    home.report("sensor.occupancy", True)                 # somebody came back: trigger re-arms
    assert away.fired == 0, away.fired
    home.report("sensor.occupancy", False)                # they left again at this instant
    assert away.fired == 0, "20 minutes have not passed yet"
    clock.advance(minutes=19)
    home.report("sensor.occupancy", False)
    assert away.fired == 0, "19 < 20 minutes"
    clock.advance(minutes=2)
    home.report("sensor.occupancy", False)
    assert away.fired == 1, away.fired
    assert front.locked is True and back.locked is True
    assert porch.get("brightness") == 60, porch.get("brightness")
    print(f"  {away.trigger.describe} -> scene applied after 21min "
          f"(fired {away.fired}x)")

    # Once per departure: further empty reports must not re-apply.
    clock.advance(minutes=45)
    home.report("sensor.occupancy", False)
    assert away.fired == 1, away.fired
    print(f"  45 further empty reports later, still fired {away.fired}x")

    # -- 5. tamper on the lock, routed through the ordinary sensor rule path --
    alarm = home.engine.add(Rule(
        name="tamper-alarm",
        trigger=SensorTrigger("lock.front", lambda v: v == "tamper", label="reports tamper"),
        condition=AnyOf(TimeWindow(time(22, 0), time(6, 0)), DeviceIsOffline("lock.back")),
        action=SetDevice("light.hall", power=True, brightness=100)))
    # `Hub.report` insists on a `Sensor` instance, so the lock's own reading is delivered by
    # publishing on the bus the core already exposes — no core change, same event shape.
    front.report_tamper(True)
    assert front.get("tamper") is True, front.get("tamper")
    home.bus.publish(Event(EventKind.SENSOR, "lock.front", "reading", "tamper", clock()))
    assert alarm.fired == 0, "18:00 is outside 22:00-06:00 and the back lock is online"
    clock.advance(hours=5)                                # 23:00
    home.bus.publish(Event(EventKind.SENSOR, "lock.front", "reading", "tamper", clock()))
    assert alarm.fired == 1, alarm.fired
    assert hall.get("power") is True and hall.get("brightness") == 100
    print(f"  23:00 tamper -> hallway to {hall.get('brightness')}% "
          f"(alarm fired {alarm.fired}x)")

    stats = home.engine.stats
    assert stats.rules_fired == 2, stats
    assert stats.loops_prevented == 0, stats
    print(f"  engine: {stats.events_seen} events, {stats.rules_fired} firings, "
          f"{stats.conditions_failed} conditions failed")
    print("extension 1 ok")


if __name__ == "__main__":
    main()
