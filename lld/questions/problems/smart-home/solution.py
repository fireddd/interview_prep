"""Smart Home Controller — capability-typed devices, atomic scenes, and rules that cannot loop.

Central abstractions: `Device` declares `Capability`s and refuses commands outside them; `Scene`
applies a set of device states atomically, rolling back everything it touched if one device
fails; and `AutomationEngine` runs trigger-condition-action `Rule`s over an `EventBus`, carrying
a causal chain on every event so a rule whose action re-triggers itself stops after one hop.

Patterns: Observer (EventBus), Command (Action), Strategy (Trigger and Condition), Memento
(snapshot/restore for scene rollback), Facade (Hub), and an injected clock for schedule triggers.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import Enum
from typing import Any, Callable, Iterable, Mapping, Sequence

MAX_CHAIN_DEPTH = 4

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SmartHomeError(Exception):
    """Base class for anything the hub refuses to do."""


class UnknownDeviceError(SmartHomeError):
    """No device with that id."""


class UnsupportedCapabilityError(SmartHomeError):
    """The device does not declare the capability this command needs."""


class DeviceCommandError(SmartHomeError):
    """The value is outside what the device accepts."""


class DeviceOfflineError(SmartHomeError):
    """The device did not answer. The most common failure in any real house."""


class SceneApplyError(SmartHomeError):
    """A scene failed part way through; every device it had already touched was rolled back."""

    def __init__(self, scene: str, device_id: str, cause: Exception, rolled_back: Sequence[str]):
        super().__init__(f"scene {scene!r} failed on {device_id}: {cause}; "
                         f"rolled back {list(rolled_back)}")
        self.scene = scene
        self.device_id = device_id
        self.cause = cause
        self.rolled_back = tuple(rolled_back)


# ---------------------------------------------------------------------------
# Clock
# ---------------------------------------------------------------------------

Clock = Callable[[], datetime]


class ManualClock:
    """The injected clock. Schedule triggers and cooldowns both read it; nothing else knows time."""

    __slots__ = ("_now",)

    def __init__(self, start: datetime) -> None:
        self._now = start

    def __call__(self) -> datetime:
        return self._now

    def advance(self, **kwargs: float) -> None:
        self._now += timedelta(**kwargs)


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------


class Capability(Enum):
    """What a device can do, declared rather than inferred from its class.

    Capabilities, not subclasses, are the right model here: a smart bulb is switchable and
    dimmable, a smart plug is only switchable, and a thermostat with a built-in occupancy sensor
    is both a thermostat and a sensor. Inheritance cannot express that without a lattice.
    """

    SWITCHABLE = "switchable"
    DIMMABLE = "dimmable"
    THERMOSTAT = "thermostat"
    SENSOR = "sensor"


#: Which writable attribute belongs to which capability. Data, so validation is one lookup.
CAPABILITY_ATTRIBUTES: dict[Capability, frozenset[str]] = {
    Capability.SWITCHABLE: frozenset({"power"}),
    Capability.DIMMABLE: frozenset({"brightness"}),
    Capability.THERMOSTAT: frozenset({"target_c", "mode"}),
    Capability.SENSOR: frozenset(),          # sensors report, they are not commanded
}

_ATTRIBUTE_OWNER: dict[str, Capability] = {
    attribute: capability
    for capability, attributes in CAPABILITY_ATTRIBUTES.items()
    for attribute in attributes
}

DeviceState = dict[str, Any]


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------


class Device(ABC):
    """A device, its declared capabilities, and its writable state.

    `snapshot`/`restore` are the memento pair that makes scene rollback possible. `restore`
    deliberately bypasses validation and the online check: it is replaying a state this device
    was already in, and refusing that would leave a half-applied scene behind.
    """

    def __init__(self, device_id: str, name: str, capabilities: Iterable[Capability]) -> None:
        self.device_id = device_id
        self.name = name
        self.capabilities = frozenset(capabilities)
        self.online = True
        self._state: DeviceState = dict(self.initial_state())

    @abstractmethod
    def initial_state(self) -> DeviceState: ...

    def validate(self, attribute: str, value: Any) -> Any:
        """Per-device range checking. Overridden where the device has an actual range."""
        return value

    # -- state --------------------------------------------------------------
    def get(self, attribute: str) -> Any:
        try:
            return self._state[attribute]
        except KeyError:
            raise UnsupportedCapabilityError(
                f"{self.name} has no attribute {attribute!r}") from None

    def snapshot(self) -> DeviceState:
        return dict(self._state)

    def restore(self, state: DeviceState) -> None:
        self._state = dict(state)

    def apply(self, settings: Mapping[str, Any]) -> DeviceState:
        """Write settings, returning only what actually changed.

        Returning the delta rather than the whole state is what lets the hub suppress no-op
        events, which is the cheapest of the three loop defences in this file.
        """
        if not self.online:
            raise DeviceOfflineError(f"{self.name} is not responding")
        validated: DeviceState = {}
        for attribute, value in settings.items():
            owner = _ATTRIBUTE_OWNER.get(attribute)
            if owner is None:
                raise UnsupportedCapabilityError(f"no device attribute {attribute!r}")
            if owner not in self.capabilities:
                raise UnsupportedCapabilityError(
                    f"{self.name} is not {owner.value}; cannot set {attribute!r}")
            validated[attribute] = self.validate(attribute, value)
        changed = {a: v for a, v in validated.items() if self._state.get(a) != v}
        self._state.update(changed)
        return changed

    def supports(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def __repr__(self) -> str:
        inner = ", ".join(f"{k}={v}" for k, v in sorted(self._state.items()))
        return f"{type(self).__name__}({self.name!r}, {inner})"


class Light(Device):
    """Switchable and dimmable. Brightness is kept even when off, like a real bulb's memory."""

    def __init__(self, device_id: str, name: str) -> None:
        super().__init__(device_id, name, (Capability.SWITCHABLE, Capability.DIMMABLE))

    def initial_state(self) -> DeviceState:
        return {"power": False, "brightness": 0}

    def validate(self, attribute: str, value: Any) -> Any:
        if attribute == "brightness":
            if not isinstance(value, int) or not 0 <= value <= 100:
                raise DeviceCommandError(f"brightness must be 0-100, got {value!r}")
        if attribute == "power" and not isinstance(value, bool):
            raise DeviceCommandError(f"power must be a bool, got {value!r}")
        return value


class SmartPlug(Device):
    """Switchable only. The device that proves capabilities beat subclassing: a plug is not a
    dimmer, and asking it to dim must fail loudly rather than be silently ignored."""

    def __init__(self, device_id: str, name: str) -> None:
        super().__init__(device_id, name, (Capability.SWITCHABLE,))

    def initial_state(self) -> DeviceState:
        return {"power": False}


class Thermostat(Device):
    MODES = ("off", "heat", "cool", "auto")

    def __init__(self, device_id: str, name: str) -> None:
        super().__init__(device_id, name, (Capability.THERMOSTAT, Capability.SENSOR))

    def initial_state(self) -> DeviceState:
        return {"target_c": 18, "mode": "auto", "reading": 18.0}

    def validate(self, attribute: str, value: Any) -> Any:
        if attribute == "target_c" and not 5 <= value <= 30:
            raise DeviceCommandError(f"target must be 5-30C, got {value!r}")
        if attribute == "mode" and value not in self.MODES:
            raise DeviceCommandError(f"mode must be one of {self.MODES}, got {value!r}")
        return value


class Sensor(Device):
    """A read-only device. `report` is the only way its value moves, and it is what the hub
    turns into an event."""

    def __init__(self, device_id: str, name: str, initial: Any = None) -> None:
        self._initial = initial
        super().__init__(device_id, name, (Capability.SENSOR,))

    def initial_state(self) -> DeviceState:
        return {"reading": self._initial}

    def set_reading(self, value: Any) -> Any:
        previous = self._state["reading"]
        self._state["reading"] = value
        return previous


# ---------------------------------------------------------------------------
# Events and the bus (Observer)
# ---------------------------------------------------------------------------


class EventKind(Enum):
    SENSOR = "sensor"
    STATE_CHANGED = "state-changed"
    TICK = "tick"


@dataclass(frozen=True, slots=True)
class Event:
    """Something happened. `chain` is the list of rules that caused it, and it is the whole
    loop-prevention mechanism: a rule that appears in the chain will not fire again on it."""

    kind: EventKind
    device_id: str
    attribute: str
    value: Any
    at: datetime
    chain: tuple[str, ...] = ()

    @property
    def depth(self) -> int:
        return len(self.chain)

    def caused_by(self, rule_name: str) -> Event:
        return Event(self.kind, self.device_id, self.attribute, self.value, self.at,
                     self.chain + (rule_name,))

    def __str__(self) -> str:
        via = f" via {'->'.join(self.chain)}" if self.chain else ""
        return f"{self.kind.value}:{self.device_id}.{self.attribute}={self.value!r}{via}"


Subscriber = Callable[[Event], None]


class EventBus:
    """Synchronous publish/subscribe, ordered, with subscriber failures isolated.

    Synchronous is the right default for a house: a motion event that turns on a light should be
    done before the function returns, and an async bus makes 'did the automation run' unanswerable.
    A subscriber that raises is logged and skipped rather than aborting the publish, because one
    broken automation must not stop the rest of the house working.
    """

    def __init__(self) -> None:
        self._subscribers: dict[EventKind, list[Subscriber]] = {}
        self.errors: list[str] = []

    def subscribe(self, kind: EventKind, handler: Subscriber) -> Subscriber:
        self._subscribers.setdefault(kind, []).append(handler)
        return handler

    def publish(self, event: Event) -> int:
        delivered = 0
        for handler in list(self._subscribers.get(event.kind, ())):
            try:
                handler(event)
                delivered += 1
            except SmartHomeError as exc:            # one bad automation must not break the bus
                self.errors.append(f"{event}: {exc}")
        return delivered


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Scene:
    """A named set of device states applied together. Order is fixed so failures are reproducible."""

    name: str
    settings: Mapping[str, Mapping[str, Any]]

    def device_ids(self) -> list[str]:
        return sorted(self.settings)


# ---------------------------------------------------------------------------
# Triggers, conditions, actions
# ---------------------------------------------------------------------------


class Trigger(ABC):
    """When does this rule wake up? Strategy, because the answer is a different kind of thing
    for a sensor, a device state change and a wall-clock time."""

    @abstractmethod
    def matches(self, event: Event, now: datetime) -> bool: ...

    @property
    def describe(self) -> str:
        return type(self).__name__


class SensorTrigger(Trigger):
    """Fires on a sensor reading, optionally filtered by a predicate on the value."""

    def __init__(self, device_id: str, predicate: Callable[[Any], bool] | None = None,
                 label: str = "") -> None:
        self._device_id = device_id
        self._predicate = predicate or (lambda _value: True)
        self._label = label

    def matches(self, event: Event, now: datetime) -> bool:
        return (event.kind is EventKind.SENSOR and event.device_id == self._device_id
                and self._predicate(event.value))

    @property
    def describe(self) -> str:
        return f"sensor {self._device_id}{' ' + self._label if self._label else ''}"


class StateTrigger(Trigger):
    """Fires when a device attribute changes. This is the trigger that can create loops."""

    def __init__(self, device_id: str, attribute: str) -> None:
        self._device_id = device_id
        self._attribute = attribute

    def matches(self, event: Event, now: datetime) -> bool:
        return (event.kind is EventKind.STATE_CHANGED and event.device_id == self._device_id
                and event.attribute == self._attribute)

    @property
    def describe(self) -> str:
        return f"state {self._device_id}.{self._attribute}"


class ScheduleTrigger(Trigger):
    """Fires the first tick at or after a wall-clock time of day, once per day.

    The state it keeps is one date: the last day it fired. That is what makes 'at 07:00' mean
    once a morning rather than every tick from 07:00 until midnight.
    """

    def __init__(self, at: time) -> None:
        self._at = at
        self._last_fired: datetime | None = None

    def matches(self, event: Event, now: datetime) -> bool:
        if event.kind is not EventKind.TICK:
            return False
        due = datetime.combine(now.date(), self._at)
        if now < due:
            return False
        if self._last_fired is not None and self._last_fired >= due:
            return False
        self._last_fired = now
        return True

    @property
    def describe(self) -> str:
        return f"daily at {self._at:%H:%M}"


class Condition(ABC):
    """A guard evaluated after the trigger. Separating the two is what makes rules readable:
    the trigger says when to look, the condition says whether to act."""

    @abstractmethod
    def holds(self, home: "Hub", event: Event) -> bool: ...

    @property
    def describe(self) -> str:
        return type(self).__name__


class Always(Condition):
    def holds(self, home: Hub, event: Event) -> bool:
        return True

    @property
    def describe(self) -> str:
        return "always"


class DeviceStateIs(Condition):
    def __init__(self, device_id: str, attribute: str, expected: Any) -> None:
        self._device_id, self._attribute, self._expected = device_id, attribute, expected

    def holds(self, home: Hub, event: Event) -> bool:
        return home.device(self._device_id).get(self._attribute) == self._expected

    @property
    def describe(self) -> str:
        return f"{self._device_id}.{self._attribute} == {self._expected!r}"


class TimeWindow(Condition):
    """Between two times of day, handling the overnight case where start > end."""

    def __init__(self, start: time, end: time) -> None:
        self._start, self._end = start, end

    def holds(self, home: Hub, event: Event) -> bool:
        now = home.clock().time()
        if self._start <= self._end:
            return self._start <= now < self._end
        return now >= self._start or now < self._end

    @property
    def describe(self) -> str:
        return f"between {self._start:%H:%M} and {self._end:%H:%M}"


class AllOf(Condition):
    """Composite. Two conditions is the common case and it should not need a new class."""

    def __init__(self, *conditions: Condition) -> None:
        self._conditions = conditions

    def holds(self, home: Hub, event: Event) -> bool:
        return all(c.holds(home, event) for c in self._conditions)

    @property
    def describe(self) -> str:
        return " and ".join(c.describe for c in self._conditions)


class Action(ABC):
    """Command object. Carries the causal chain so whatever it does is attributable."""

    @abstractmethod
    def execute(self, home: "Hub", chain: tuple[str, ...]) -> None: ...

    @property
    def describe(self) -> str:
        return type(self).__name__


class SetDevice(Action):
    def __init__(self, device_id: str, **settings: Any) -> None:
        self._device_id = device_id
        self._settings = settings

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        home.set(self._device_id, self._settings, chain=chain)

    @property
    def describe(self) -> str:
        inner = ", ".join(f"{k}={v!r}" for k, v in sorted(self._settings.items()))
        return f"set {self._device_id} {inner}"


class AdjustDevice(Action):
    """Relative change. Exists because it is the natural way to write a rule that loops."""

    def __init__(self, device_id: str, attribute: str, delta: int, ceiling: int = 100) -> None:
        self._device_id, self._attribute = device_id, attribute
        self._delta, self._ceiling = delta, ceiling

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        current = home.device(self._device_id).get(self._attribute)
        target = max(0, min(self._ceiling, current + self._delta))
        home.set(self._device_id, {self._attribute: target}, chain=chain)

    @property
    def describe(self) -> str:
        return f"adjust {self._device_id}.{self._attribute} by {self._delta:+d}"


class ApplyScene(Action):
    def __init__(self, scene_name: str) -> None:
        self._scene_name = scene_name

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        home.apply_scene(self._scene_name, chain=chain)

    @property
    def describe(self) -> str:
        return f"apply scene {self._scene_name!r}"


class Notify(Action):
    def __init__(self, message: str) -> None:
        self._message = message

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        home.notifications.append(self._message)

    @property
    def describe(self) -> str:
        return f"notify {self._message!r}"


# ---------------------------------------------------------------------------
# Rules and the engine
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Rule:
    """Trigger, condition, action — plus a cooldown, which every real automation needs."""

    name: str
    trigger: Trigger
    action: Action
    condition: Condition = field(default_factory=Always)
    cooldown: timedelta = timedelta(0)
    enabled: bool = True
    fired: int = 0
    last_fired: datetime | None = None

    def ready(self, now: datetime) -> bool:
        return (self.last_fired is None or self.cooldown == timedelta(0)
                or now - self.last_fired >= self.cooldown)

    def describe(self) -> str:
        return (f"{self.name}: when {self.trigger.describe} and {self.condition.describe} "
                f"then {self.action.describe}")


@dataclass(slots=True)
class EngineStats:
    events_seen: int = 0
    rules_fired: int = 0
    loops_prevented: int = 0
    depth_exceeded: int = 0
    cooldown_skips: int = 0
    conditions_failed: int = 0


class AutomationEngine:
    """Evaluates rules against events, with three independent defences against runaway loops.

    First, the causal chain: every event carries the rules that produced it, and a rule already in
    the chain will not fire again. That is what stops the direct self-trigger and the A-to-B-to-A
    cycle, and it is exact rather than heuristic. Second, a hard depth cap, which catches a long
    cycle of distinct rules that the chain check alone would happily walk. Third, the hub drops
    no-op writes, so a rule that sets a device to the value it already has produces no event at
    all. Any one of the three would prevent infinite recursion; together they also make the
    *reason* it stopped visible in `EngineStats`, which is what you actually need at 3am.
    """

    def __init__(self, home: Hub, max_depth: int = MAX_CHAIN_DEPTH) -> None:
        self._home = home
        self._max_depth = max_depth
        self._rules: list[Rule] = []
        self.stats = EngineStats()
        self.trace: list[str] = []

    def add(self, rule: Rule) -> Rule:
        self._rules.append(rule)
        return rule

    def rule(self, name: str) -> Rule:
        for rule in self._rules:
            if rule.name == name:
                return rule
        raise SmartHomeError(f"no rule {name!r}")

    @property
    def rules(self) -> list[Rule]:
        return list(self._rules)

    def on_event(self, event: Event) -> None:
        """The bus calls this. Everything about loop prevention lives in the next twenty lines."""
        self.stats.events_seen += 1
        now = self._home.clock()
        for rule in self._rules:
            if not rule.enabled or not rule.trigger.matches(event, now):
                continue
            if rule.name in event.chain:
                # The event this rule would react to was caused, directly or transitively, by
                # this same rule. Firing again is the definition of the loop.
                self.stats.loops_prevented += 1
                self.trace.append(f"loop suppressed: {rule.name} already in {event.chain}")
                continue
            if event.depth >= self._max_depth:
                self.stats.depth_exceeded += 1
                self.trace.append(f"depth cap hit at {rule.name} (chain {event.chain})")
                continue
            if not rule.ready(now):
                self.stats.cooldown_skips += 1
                continue
            if not rule.condition.holds(self._home, event):
                self.stats.conditions_failed += 1
                continue
            rule.fired += 1
            rule.last_fired = now
            self.stats.rules_fired += 1
            self.trace.append(f"{rule.name} fired on {event}")
            rule.action.execute(self._home, event.chain + (rule.name,))


# ---------------------------------------------------------------------------
# The hub
# ---------------------------------------------------------------------------


class Hub:
    """Facade over devices, scenes, the bus and the engine.

    One lock serialises every state-changing path — direct sets, sensor reports, scene
    application and the rule cascades they provoke. It is an `RLock` because a rule fired from
    inside `set` calls `set` again, and the whole cascade must be one critical section: a scene
    half-applied by one thread while another thread reads device state is exactly the bug that
    makes a smart home feel haunted.
    """

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.bus = EventBus()
        self.engine = AutomationEngine(self)
        self.notifications: list[str] = []
        self._devices: dict[str, Device] = {}
        self._scenes: dict[str, Scene] = {}
        self._lock = threading.RLock()
        for kind in (EventKind.SENSOR, EventKind.STATE_CHANGED, EventKind.TICK):
            self.bus.subscribe(kind, self.engine.on_event)

    # -- registry -----------------------------------------------------------
    def add_device(self, device: Device) -> Device:
        self._devices[device.device_id] = device
        return device

    def device(self, device_id: str) -> Device:
        try:
            return self._devices[device_id]
        except KeyError:
            raise UnknownDeviceError(f"no device {device_id!r}") from None

    def devices_with(self, capability: Capability) -> list[Device]:
        return [d for d in self._devices.values() if d.supports(capability)]

    def add_scene(self, scene: Scene) -> Scene:
        self._scenes[scene.name] = scene
        return scene

    def scene(self, name: str) -> Scene:
        try:
            return self._scenes[name]
        except KeyError:
            raise UnknownDeviceError(f"no scene {name!r}") from None

    # -- writes -------------------------------------------------------------
    def set(self, device_id: str, settings: Mapping[str, Any],
            chain: tuple[str, ...] = ()) -> DeviceState:
        """Write to a device and publish one event per attribute that actually changed."""
        with self._lock:
            device = self.device(device_id)
            changed = device.apply(settings)
            now = self.clock()
            for attribute, value in changed.items():
                self.bus.publish(Event(EventKind.STATE_CHANGED, device_id, attribute, value,
                                       now, chain))
            return changed

    def report(self, device_id: str, value: Any, chain: tuple[str, ...] = ()) -> Event:
        """A sensor produced a reading. This is the entry point the Observer wiring exists for."""
        with self._lock:
            device = self.device(device_id)
            if not isinstance(device, Sensor):
                raise UnsupportedCapabilityError(f"{device.name} is not a sensor")
            device.set_reading(value)
            event = Event(EventKind.SENSOR, device_id, "reading", value, self.clock(), chain)
            self.bus.publish(event)
            return event

    def tick(self) -> Event:
        """Give the schedule triggers a chance to fire at whatever time the clock now reads."""
        with self._lock:
            event = Event(EventKind.TICK, "clock", "tick", None, self.clock())
            self.bus.publish(event)
            return event

    # -- scenes -------------------------------------------------------------
    def apply_scene(self, name: str, chain: tuple[str, ...] = ()) -> dict[str, DeviceState]:
        """Apply every device state in the scene, or none of them.

        The rollback is a memento restore of the snapshots taken before the first write, applied
        in reverse order. It is best-effort by nature: if the rollback itself hits an offline
        device the house is left inconsistent, and the honest answer is that atomicity across
        independent physical devices is not achievable, only approximated.
        """
        scene = self.scene(name)
        with self._lock:
            snapshots: dict[str, DeviceState] = {}
            applied: dict[str, DeviceState] = {}
            pending_events: list[Event] = []
            now = self.clock()
            for device_id in scene.device_ids():
                device = self.device(device_id)
                snapshots[device_id] = device.snapshot()
                try:
                    changed = device.apply(scene.settings[device_id])
                except SmartHomeError as exc:
                    for done_id in reversed(list(applied)):
                        self.device(done_id).restore(snapshots[done_id])
                    self.device(device_id).restore(snapshots[device_id])
                    raise SceneApplyError(name, device_id, exc, list(applied)) from exc
                applied[device_id] = changed
                pending_events.extend(
                    Event(EventKind.STATE_CHANGED, device_id, attribute, value, now, chain)
                    for attribute, value in changed.items())
            # Events are published only once every device has committed, so no automation can
            # observe a scene that is half applied.
            for event in pending_events:
                self.bus.publish(event)
            return applied

    def snapshot(self) -> dict[str, DeviceState]:
        with self._lock:
            return {d.device_id: d.snapshot() for d in self._devices.values()}


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    clock = ManualClock(datetime(2026, 5, 4, 6, 30))
    home = Hub(clock)

    # --- 1. devices declare capabilities; commands are checked against them --
    print("== Capabilities are declared, and the hub checks commands against them ==")
    ceiling = home.add_device(Light("light.ceiling", "living room ceiling"))
    lamp = home.add_device(Light("light.lamp", "corner lamp"))
    hall = home.add_device(Light("light.hall", "hallway"))
    kettle = home.add_device(SmartPlug("plug.kettle", "kettle"))
    stat = home.add_device(Thermostat("climate.main", "hall thermostat"))
    motion = home.add_device(Sensor("sensor.motion", "hall motion", initial=False))
    home.add_device(Sensor("sensor.lux", "outdoor lux", initial=800))
    print(f"  {len(home.devices_with(Capability.SWITCHABLE))} switchable, "
          f"{len(home.devices_with(Capability.DIMMABLE))} dimmable, "
          f"{len(home.devices_with(Capability.SENSOR))} sensing devices")
    try:
        home.set("plug.kettle", {"brightness": 40})
        raise AssertionError("a plug is not dimmable")
    except UnsupportedCapabilityError as exc:
        print(f"  UnsupportedCapabilityError: {exc}")
    try:
        home.set("light.lamp", {"brightness": 140})
        raise AssertionError("140 is not a brightness")
    except DeviceCommandError as exc:
        print(f"  DeviceCommandError: {exc}")

    # --- 2. scenes apply atomically -----------------------------------------
    print("== A scene is all of it or none of it ==")
    home.add_scene(Scene("movie", {
        "light.ceiling": {"power": True, "brightness": 10},
        "light.lamp": {"power": True, "brightness": 35},
        "climate.main": {"target_c": 21, "mode": "heat"},
    }))
    home.apply_scene("movie")
    assert ceiling.get("brightness") == 10 and lamp.get("brightness") == 35
    assert stat.get("target_c") == 21
    print(f"  scene 'movie' applied: ceiling {ceiling.get('brightness')}%, "
          f"lamp {lamp.get('brightness')}%, thermostat {stat.get('target_c')}C")

    # --- 3. one device fails, the whole scene rolls back --------------------
    before = home.snapshot()
    home.add_scene(Scene("goodnight", {
        "light.ceiling": {"power": False, "brightness": 0},
        "light.lamp": {"power": False, "brightness": 0},
        "climate.main": {"target_c": 17},
    }))
    lamp.online = False                                  # the bulb dropped off the mesh
    try:
        home.apply_scene("goodnight")
        raise AssertionError("the scene must fail if a device does")
    except SceneApplyError as exc:
        print(f"  SceneApplyError: {exc}")
        assert exc.rolled_back == ("climate.main", "light.ceiling"), exc.rolled_back
    assert home.snapshot() == before, "a failed scene must leave no trace"
    print(f"  every device is back where it was: ceiling {ceiling.get('brightness')}%, "
          f"thermostat {stat.get('target_c')}C")
    lamp.online = True
    home.apply_scene("goodnight")
    assert ceiling.get("power") is False and stat.get("target_c") == 17
    print("  with the bulb back online the same scene applied cleanly")

    # --- 4. Observer: a sensor event drives a rule --------------------------
    print("== Rules are trigger, condition, action, driven by sensor events ==")
    night_light = home.engine.add(Rule(
        name="hall-light-on-motion",
        trigger=SensorTrigger("sensor.motion", lambda v: v is True, label="reports motion"),
        condition=AllOf(TimeWindow(time(22, 0), time(7, 0)),
                        DeviceStateIs("light.hall", "power", False)),
        action=SetDevice("light.hall", power=True, brightness=20),
        cooldown=timedelta(minutes=5)))
    print(f"  {night_light.describe()}")
    home.report("sensor.motion", True)
    assert hall.get("power") is True and hall.get("brightness") == 20
    print(f"  06:30 motion -> hallway on at {hall.get('brightness')}% "
          f"(inside the 22:00-07:00 window)")

    # --- 5. the condition is what stops it firing in daylight ---------------
    home.set("light.hall", {"power": False})
    clock.advance(hours=6)                               # 12:30
    home.report("sensor.motion", True)
    assert hall.get("power") is False, "the time window must gate the rule"
    assert home.engine.stats.conditions_failed >= 1
    print(f"  12:30 motion -> nothing; the condition failed "
          f"({home.engine.stats.conditions_failed} guarded firing so far)")

    # --- 6. cooldown: a corridor full of motion fires the rule once ---------
    clock.advance(hours=11)                              # 23:30, inside the window
    for _ in range(5):
        home.report("sensor.motion", True)
        clock.advance(seconds=20)
    assert night_light.fired == 2, night_light.fired
    assert home.engine.stats.cooldown_skips >= 1
    print(f"  5 motion reports in 100s fired the rule {night_light.fired - 1} more time; "
          f"{home.engine.stats.cooldown_skips} suppressed by the 5 minute cooldown")

    # --- 7. a schedule trigger on the injected clock ------------------------
    print("== A schedule trigger reads the same injected clock ==")
    home.add_scene(Scene("morning", {
        "light.ceiling": {"power": True, "brightness": 70},
        "climate.main": {"target_c": 20, "mode": "heat"},
        "plug.kettle": {"power": True},
    }))
    wake = home.engine.add(Rule("wake-up", ScheduleTrigger(time(7, 0)), ApplyScene("morning")))
    for _ in range(6):                                   # 23:30 -> 04:30, nothing due
        clock.advance(minutes=50)
        home.tick()
    assert wake.fired == 0 and kettle.get("power") is False, wake.fired
    clock.advance(hours=3)                               # 07:30 the next morning
    home.tick()
    home.tick()                                          # a second tick must not re-fire it
    assert wake.fired == 1, wake.fired
    assert kettle.get("power") is True and ceiling.get("brightness") == 70
    print(f"  07:30 tick fired 'wake-up' once ({wake.fired}), applying the morning scene: "
          f"kettle on, ceiling {ceiling.get('brightness')}%, target {stat.get('target_c')}C")

    # --- 8. loop prevention: a rule whose action re-triggers itself ---------
    print("== The rule that would recurse forever ==")
    creep = home.engine.add(Rule(
        name="brightness-creep",
        trigger=StateTrigger("light.lamp", "brightness"),
        action=AdjustDevice("light.lamp", "brightness", delta=5)))
    home.set("light.lamp", {"power": True, "brightness": 50})
    assert lamp.get("brightness") == 55, lamp.get("brightness")
    assert creep.fired == 1 and home.engine.stats.loops_prevented >= 1
    print(f"  {creep.describe()}")
    print(f"  set to 50 -> rule made it 55 and stopped; fired {creep.fired}x, "
          f"{home.engine.stats.loops_prevented} loop suppressed by the causal chain")

    # --- 9. the two-rule cycle is the same mechanism ------------------------
    home.engine.rule("brightness-creep").enabled = False
    home.engine.add(Rule("mirror-up", StateTrigger("light.lamp", "brightness"),
                         SetDevice("climate.main", target_c=23)))
    home.engine.add(Rule("mirror-back", StateTrigger("climate.main", "target_c"),
                         SetDevice("light.lamp", brightness=60)))
    prevented_before = home.engine.stats.loops_prevented
    home.set("light.lamp", {"brightness": 45})
    assert lamp.get("brightness") == 60 and stat.get("target_c") == 23
    assert home.engine.stats.loops_prevented == prevented_before + 1
    print(f"  A->B->A cycle: lamp {lamp.get('brightness')}%, target {stat.get('target_c')}C, "
          f"chain stopped after 2 hops")
    print(f"  trace: {home.engine.trace[-1]}")

    # --- 10. the depth cap catches long cycles of distinct rules ------------
    deep = Hub(ManualClock(datetime(2026, 5, 4, 9, 0)))
    chain_lights = [deep.add_device(Light(f"light.{i}", f"light {i}")) for i in range(6)]
    for index in range(5):
        deep.engine.add(Rule(f"relay-{index}",
                             StateTrigger(f"light.{index}", "brightness"),
                             SetDevice(f"light.{index + 1}", brightness=10 * (index + 2))))
    deep.set("light.0", {"brightness": 10})
    assert deep.engine.stats.depth_exceeded == 1, deep.engine.stats
    assert chain_lights[4].get("brightness") == 50 and chain_lights[5].get("brightness") == 0
    print(f"  a 5-rule relay with max_depth={MAX_CHAIN_DEPTH} stopped at "
          f"light.4: {deep.engine.trace[-1]}")

    # --- 11. concurrent sensors: the cascade is one critical section --------
    print("== Concurrency: sensor threads must not interleave inside a cascade ==")
    busy = Hub(ManualClock(datetime(2026, 5, 4, 23, 0)))
    counter = busy.add_device(Light("light.counter", "counter"))
    busy.add_device(Sensor("sensor.door", "door", initial=False))
    busy.engine.add(Rule("count-door", SensorTrigger("sensor.door"),
                         AdjustDevice("light.counter", "brightness", delta=1)))
    busy.set("light.counter", {"brightness": 0})

    def slam() -> None:
        for _ in range(25):
            busy.report("sensor.door", True)

    threads = [threading.Thread(target=slam) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert not any(t.is_alive() for t in threads), "every sensor thread must finish"
    assert busy.engine.rule("count-door").fired == 100, busy.engine.rule("count-door").fired
    assert counter.get("brightness") == 100, counter.get("brightness")
    print(f"  4 threads x 25 door events -> {counter.get('brightness')} increments, "
          f"no lost updates")

    # --- 12. what the engine has to say for itself --------------------------
    stats = home.engine.stats
    assert stats.rules_fired > 0 and stats.loops_prevented >= 2
    print(f"  engine: {stats.events_seen} events, {stats.rules_fired} firings, "
          f"{stats.loops_prevented} loops suppressed, {stats.depth_exceeded} depth caps, "
          f"{stats.cooldown_skips} cooldown skips, {stats.conditions_failed} conditions failed")
    print("all smart home invariants hold")


if __name__ == "__main__":
    demo()
