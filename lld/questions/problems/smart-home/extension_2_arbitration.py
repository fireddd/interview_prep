"""Extension 2 (Senior): priority arbitration, so when two automations fight, the loser is knowable.

What this adds
--------------
The core happily lets a schedule set the ceiling to 70% and, a millisecond later, a movie
scene set it to 10%. Both writes succeed, both publish events, and the house ends up in
whichever state the last writer chose — with nothing anywhere recording that a fight
happened or who lost. This extension adds the missing state: a **claim table** keyed by
`(device_id, attribute)`, holding the source, priority, value and lease of whoever currently
owns that attribute, plus a **journal** of every decision.

New state and the rules over it
-------------------------------
* `Claim` — source, `Priority`, value, `at`, and an optional lease expiry read off the
  injected clock. No lease means "until somebody outranks me".
* `Arbiter.request(...)` — a write only lands if the requester's priority is `>=` the live
  claim's. Equal priority is last-writer-wins (a second motion rule may legitimately
  re-assert the same class of intent); strictly lower is refused.
* **Per-command atomicity.** If any attribute of a multi-attribute command is blocked, the
  whole command is refused. A light left `power=True` at the old brightness because only
  half the command won is precisely the haunted-house behaviour the core's scene rollback
  exists to prevent, so the same standard applies one level down.
* **Per-scene atomicity.** `Arbiter.request_scene` pre-flights every attribute of every
  device before the first write. If any of them is outranked, the scene is refused whole.
  And because `Hub.apply_scene` can still fail on an offline device *after* arbitration
  said yes, the claim table is rolled back with the devices: claims and state cannot
  disagree about whether a scene happened.

How it interacts with the invariants already in the core
--------------------------------------------------------
* **No-op suppression / loop prevention.** A refused write never reaches `Hub.set`, so it
  publishes no event and provokes no rule cascade. Refusals are therefore invisible to
  `AutomationEngine` — they cost zero chain depth and cannot themselves start a loop.
* **The causal chain still names the culprit.** Arbitrated actions take the rule chain the
  engine hands them and use `chain[-1]` as the claim source, so the claim table's "who owns
  the hallway light" answer is the same name that appears in `EngineStats` traces.
* **Leases need the injected clock**, not wall time, so every expiry in the demo below is
  reproducible.

Client-contract delta
---------------------
Additive but opt-in: clients that keep calling `home.set` / `home.apply_scene` directly
bypass arbitration entirely and behave exactly as before. That is deliberate — the arbiter
is an advisory layer for automations, not a lock on the device API, and pretending
otherwise would require changing `Hub`. Clients that opt in get:

* `Arbiter(home)` with `request`, `request_scene`, `release`, `holder`, `explain`, `journal`.
* `ArbitratedSet` / `ArbitratedApplyScene` — `Action`s usable anywhere `SetDevice` is.
* Return type change *for opt-in callers only*: `request` returns a `Verdict`
  (`accepted`, `changed`, `blocked_by`, `reason`) instead of the raw changed-dict, because
  "your write was refused" is not expressible as a delta and must not be a silent `{}`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import IntEnum
from typing import Any, Mapping

from solution import (
    Action,
    Always,
    Capability,
    DeviceState,
    Hub,
    Light,
    ManualClock,
    Rule,
    Scene,
    SceneApplyError,
    ScheduleTrigger,
    Sensor,
    SensorTrigger,
    SmartHomeError,
    SmartPlug,
    Thermostat,
)

# ---------------------------------------------------------------------------
# Priority
# ---------------------------------------------------------------------------


class Priority(IntEnum):
    """Who outranks whom. An IntEnum because the whole point is that these compare.

    SAFETY sits on top and MANUAL above the automations: a person standing in the room who
    just pressed a switch has more information than any schedule, and a smoke alarm has more
    than the person.
    """

    SCHEDULE = 10
    SCENE = 20
    MANUAL = 30
    SAFETY = 40


@dataclass(frozen=True, slots=True)
class Claim:
    """Who currently owns one attribute of one device, and until when."""

    source: str
    priority: Priority
    value: Any
    at: datetime
    expires_at: datetime | None = None

    def live(self, now: datetime) -> bool:
        return self.expires_at is None or now < self.expires_at

    def __str__(self) -> str:
        window = "indefinitely" if self.expires_at is None else f"until {self.expires_at:%H:%M}"
        return (f"{self.source!r} ({self.priority.name.lower()}, since "
                f"{self.at:%H:%M}, {window})")


@dataclass(frozen=True, slots=True)
class Decision:
    """One line of the audit trail. This is the thing that makes the loser knowable."""

    at: datetime
    source: str
    target: str                    # "device.attr" or "scene:<name>"
    outcome: str                   # applied | refused | preempted | expired-takeover
    detail: str

    def __str__(self) -> str:
        return f"{self.at:%H:%M} {self.source} -> {self.target}: {self.outcome} ({self.detail})"


@dataclass(slots=True)
class Verdict:
    """What the arbiter did with a request."""

    accepted: bool
    changed: dict[str, DeviceState] = field(default_factory=dict)
    blocked_by: dict[str, Claim] = field(default_factory=dict)
    reason: str = ""

    def __bool__(self) -> bool:                  # convenience, but tests assert .accepted
        return self.accepted


class ArbitrationRefused(SmartHomeError):
    """Raised only by the strict variants; the normal path returns a `Verdict`."""


# ---------------------------------------------------------------------------
# The arbiter
# ---------------------------------------------------------------------------


class Arbiter:
    """Composition over the hub: it decides, then delegates the actual write to `Hub`.

    It deliberately does not subclass `Hub` or monkey-patch `set`. Devices remain directly
    commandable — the emergency path, the test path, and the "I am holding the physical
    button" path all need that — and arbitration is a policy layer automations agree to use.
    """

    def __init__(self, home: Hub) -> None:
        self._home = home
        self._claims: dict[tuple[str, str], Claim] = {}
        self.journal: list[Decision] = []

    # -- inspection ---------------------------------------------------------
    def holder(self, device_id: str, attribute: str) -> Claim | None:
        claim = self._claims.get((device_id, attribute))
        if claim is None or not claim.live(self._home.clock()):
            return None
        return claim

    def explain(self, device_id: str, attribute: str) -> str:
        target = f"{device_id}.{attribute}"
        claim = self.holder(device_id, attribute)
        head = f"{target} held by {claim}" if claim else f"{target} unclaimed"
        losses = [d for d in self.journal
                  if d.target == target and d.outcome in ("refused", "preempted")]
        if not losses:
            return head
        return head + "; " + "; ".join(f"{d.source} {d.outcome} at {d.at:%H:%M}" for d in losses)

    def release(self, device_id: str, attribute: str, source: str) -> bool:
        """A source gives up its own claim. It may not release somebody else's."""
        claim = self._claims.get((device_id, attribute))
        if claim is None or claim.source != source:
            return False
        del self._claims[(device_id, attribute)]
        self._log(source, f"{device_id}.{attribute}", "released", "voluntary")
        return True

    # -- decisions ----------------------------------------------------------
    def _log(self, source: str, target: str, outcome: str, detail: str) -> None:
        self.journal.append(Decision(self._home.clock(), source, target, outcome, detail))

    def _blockers(self, device_id: str, settings: Mapping[str, Any],
                  priority: Priority) -> dict[str, Claim]:
        now = self._home.clock()
        blocked: dict[str, Claim] = {}
        for attribute in settings:
            claim = self._claims.get((device_id, attribute))
            if claim is None or not claim.live(now):
                continue
            if priority < claim.priority:
                blocked[attribute] = claim
        return blocked

    def _record(self, device_id: str, settings: Mapping[str, Any], source: str,
                priority: Priority, hold: timedelta | None) -> None:
        now = self._home.clock()
        expires = None if hold is None else now + hold
        for attribute, value in settings.items():
            previous = self._claims.get((device_id, attribute))
            target = f"{device_id}.{attribute}"
            if previous is not None and previous.source != source:
                if not previous.live(now):
                    self._log(source, target, "expired-takeover",
                              f"{previous.source}'s lease had run out")
                elif priority > previous.priority:
                    self._log(previous.source, target, "preempted",
                              f"outranked by {source!r} ({priority.name.lower()})")
                else:
                    self._log(previous.source, target, "preempted",
                              f"same priority, {source!r} wrote later")
            self._claims[(device_id, attribute)] = Claim(source, priority, value, now, expires)

    # -- writes -------------------------------------------------------------
    def request(self, device_id: str, settings: Mapping[str, Any], *, source: str,
                priority: Priority, hold: timedelta | None = None,
                chain: tuple[str, ...] = ()) -> Verdict:
        """Try to write. All attributes land or none do."""
        blocked = self._blockers(device_id, settings, priority)
        if blocked:
            detail = "; ".join(f"{a} held by {c}" for a, c in sorted(blocked.items()))
            for attribute in blocked:
                self._log(source, f"{device_id}.{attribute}", "refused", detail)
            return Verdict(False, blocked_by=blocked,
                           reason=f"{source!r} ({priority.name.lower()}) outranked: {detail}")
        changed = self._home.set(device_id, settings, chain=chain)
        self._record(device_id, settings, source, priority, hold)
        for attribute in settings:
            self._log(source, f"{device_id}.{attribute}", "applied",
                      f"={settings[attribute]!r}")
        return Verdict(True, changed={device_id: changed})

    def request_scene(self, name: str, *, source: str, priority: Priority,
                      hold: timedelta | None = None,
                      chain: tuple[str, ...] = ()) -> Verdict:
        """Pre-flight every attribute, then apply. A scene is still all of it or none of it."""
        scene = self._home.scene(name)
        blocked: dict[str, Claim] = {}
        for device_id in scene.device_ids():
            for attribute, claim in self._blockers(
                    device_id, scene.settings[device_id], priority).items():
                blocked[f"{device_id}.{attribute}"] = claim
        if blocked:
            detail = "; ".join(f"{t} held by {c}" for t, c in sorted(blocked.items()))
            self._log(source, f"scene:{name}", "refused", detail)
            return Verdict(False, blocked_by=blocked,
                           reason=f"scene {name!r} outranked on {sorted(blocked)}")

        saved = dict(self._claims)
        saved_journal = len(self.journal)
        for device_id in scene.device_ids():
            self._record(device_id, scene.settings[device_id], source, priority, hold)
        try:
            applied = self._home.apply_scene(name, chain=chain)
        except SceneApplyError as exc:
            # The hub rolled the devices back; the claim table must roll back with them,
            # or the house would be owned by a scene that never happened.
            self._claims = saved
            del self.journal[saved_journal:]
            self._log(source, f"scene:{name}", "refused", f"apply failed: {exc.cause}")
            return Verdict(False, reason=str(exc))
        self._log(source, f"scene:{name}", "applied", f"{len(applied)} devices")
        return Verdict(True, changed=applied)


# ---------------------------------------------------------------------------
# Actions that go through the arbiter
# ---------------------------------------------------------------------------


class ArbitratedSet(Action):
    """`SetDevice`, but it asks first. The rule's own name is the claim source."""

    def __init__(self, arbiter: Arbiter, device_id: str, priority: Priority,
                 hold: timedelta | None = None, **settings: Any) -> None:
        self._arbiter, self._device_id = arbiter, device_id
        self._priority, self._hold, self._settings = priority, hold, settings

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        source = chain[-1] if chain else "manual"
        self._arbiter.request(self._device_id, self._settings, source=source,
                              priority=self._priority, hold=self._hold, chain=chain)

    @property
    def describe(self) -> str:
        inner = ", ".join(f"{k}={v!r}" for k, v in sorted(self._settings.items()))
        return f"set {self._device_id} {inner} at {self._priority.name.lower()} priority"


class ArbitratedApplyScene(Action):
    def __init__(self, arbiter: Arbiter, scene_name: str, priority: Priority,
                 hold: timedelta | None = None) -> None:
        self._arbiter, self._scene_name = arbiter, scene_name
        self._priority, self._hold = priority, hold

    def execute(self, home: Hub, chain: tuple[str, ...]) -> None:
        source = chain[-1] if chain else "manual"
        self._arbiter.request_scene(self._scene_name, source=source, priority=self._priority,
                                    hold=self._hold, chain=chain)

    @property
    def describe(self) -> str:
        return f"apply scene {self._scene_name!r} at {self._priority.name.lower()} priority"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = ManualClock(datetime(2026, 5, 4, 17, 0))
    home = Hub(clock)
    arbiter = Arbiter(home)

    ceiling = home.add_device(Light("light.ceiling", "living room ceiling"))
    lamp = home.add_device(Light("light.lamp", "corner lamp"))
    stat = home.add_device(Thermostat("climate.main", "hall thermostat"))
    kettle = home.add_device(SmartPlug("plug.kettle", "kettle"))
    home.add_device(Sensor("sensor.motion", "living room motion", initial=False))
    home.add_device(Sensor("sensor.smoke", "smoke", initial=False))

    home.add_scene(Scene("movie", {
        "light.ceiling": {"power": True, "brightness": 10},
        "light.lamp": {"power": True, "brightness": 30},
    }))
    home.add_scene(Scene("evening", {
        "light.ceiling": {"power": True, "brightness": 70},
        "light.lamp": {"power": True, "brightness": 60},
    }))

    # -- 1. a schedule claims the lights ------------------------------------
    v1 = arbiter.request_scene("evening", source="dusk-lights", priority=Priority.SCHEDULE)
    assert v1.accepted is True, v1.reason
    assert ceiling.get("brightness") == 70, ceiling.get("brightness")
    holder = arbiter.holder("light.ceiling", "brightness")
    assert holder is not None and holder.source == "dusk-lights", holder
    assert holder.priority is Priority.SCHEDULE, holder
    print(f"  17:00 'dusk-lights' (schedule) took the lights: ceiling "
          f"{ceiling.get('brightness')}%, lamp {lamp.get('brightness')}%")

    # -- 2. a higher-priority scene preempts it, and the loss is on the record
    clock.advance(hours=3)                                # 20:00
    v2 = arbiter.request_scene("movie", source="movie-night", priority=Priority.SCENE,
                               hold=timedelta(hours=2))
    assert v2.accepted is True, v2.reason
    assert ceiling.get("brightness") == 10, ceiling.get("brightness")
    holder = arbiter.holder("light.ceiling", "brightness")
    assert holder is not None and holder.source == "movie-night", holder
    preemptions = [d for d in arbiter.journal if d.outcome == "preempted"]
    assert len(preemptions) == 4, [str(d) for d in preemptions]
    assert preemptions[0].source == "dusk-lights", preemptions[0]
    print(f"  20:00 'movie-night' (scene) preempted it: {preemptions[0]}")

    # -- 3. the loser is refused, not silently overwritten -------------------
    v3 = arbiter.request_scene("evening", source="dusk-lights", priority=Priority.SCHEDULE)
    assert v3.accepted is False, "a schedule must not outrank a live scene"
    assert sorted(v3.blocked_by) == ["light.ceiling.brightness", "light.ceiling.power",
                                     "light.lamp.brightness", "light.lamp.power"], v3.blocked_by
    assert ceiling.get("brightness") == 10, "the refusal must not have touched the device"
    assert "outranked" in v3.reason, v3.reason
    print(f"  the schedule tried again and lost: {v3.reason[:78]}...")

    # -- 4. a refused write publishes no event, so no rule can cascade on it --
    seen_before = home.engine.stats.events_seen
    v4 = arbiter.request("light.ceiling", {"brightness": 70}, source="dusk-lights",
                         priority=Priority.SCHEDULE)
    assert v4.accepted is False, v4.reason
    assert home.engine.stats.events_seen == seen_before, "a refusal is invisible to the engine"
    print(f"  a refused write cost the engine 0 events "
          f"({home.engine.stats.events_seen} seen, unchanged)")

    # -- 5. per-command atomicity: one blocked attribute refuses the command --
    arbiter.request("light.lamp", {"power": True}, source="hand", priority=Priority.MANUAL)
    seen_before = home.engine.stats.events_seen
    v5 = arbiter.request("light.lamp", {"power": False, "brightness": 5},
                         source="movie-night", priority=Priority.SCENE)
    assert v5.accepted is False, v5.reason
    assert sorted(v5.blocked_by) == ["power"], v5.blocked_by
    assert lamp.get("power") is True and lamp.get("brightness") == 30, lamp.snapshot()
    assert home.engine.stats.events_seen == seen_before
    print(f"  'power' was held by a hand, so brightness did not land either: "
          f"lamp {lamp.snapshot()}")

    # -- 6. equal priority is last-writer-wins, and that is logged too -------
    before = len([d for d in arbiter.journal if d.outcome == "preempted"])
    v6 = arbiter.request("light.ceiling", {"brightness": 25}, source="movie-dim",
                         priority=Priority.SCENE, hold=timedelta(hours=2))
    assert v6.accepted is True, v6.reason
    assert ceiling.get("brightness") == 25, ceiling.get("brightness")
    tie = [d for d in arbiter.journal if d.outcome == "preempted"][before]
    assert tie.source == "movie-night" and "same priority" in tie.detail, tie
    print(f"  equal priority resolved by recency: {tie}")

    # -- 7. leases expire, and the schedule gets its device back -------------
    assert arbiter.holder("light.lamp", "brightness") is not None
    clock.advance(hours=2, minutes=1)                     # 22:01: movie-night's 2h lease is up
    assert arbiter.holder("light.ceiling", "power") is None, "the lease has expired"
    v7 = arbiter.request("light.ceiling", {"brightness": 70}, source="dusk-lights",
                         priority=Priority.SCHEDULE)
    assert v7.accepted is True, v7.reason
    assert ceiling.get("brightness") == 70, ceiling.get("brightness")
    takeover = [d for d in arbiter.journal if d.outcome == "expired-takeover"]
    assert len(takeover) == 1 and takeover[0].source == "dusk-lights", takeover
    print(f"  22:01 lease expired: {takeover[0]}")

    # -- 8. safety outranks everything, including a manual hold --------------
    arbiter.request("light.ceiling", {"power": True, "brightness": 5}, source="hand",
                    priority=Priority.MANUAL, hold=timedelta(hours=8))
    assert ceiling.get("brightness") == 5, ceiling.get("brightness")
    fire = home.engine.add(Rule(
        name="smoke-full-brightness",
        trigger=SensorTrigger("sensor.smoke", lambda v: v is True, label="detects smoke"),
        action=ArbitratedSet(arbiter, "light.ceiling", Priority.SAFETY,
                             power=True, brightness=100),
        condition=Always()))
    home.report("sensor.smoke", True)
    assert fire.fired == 1, fire.fired
    assert ceiling.get("brightness") == 100, ceiling.get("brightness")
    holder = arbiter.holder("light.ceiling", "brightness")
    assert holder is not None and holder.priority is Priority.SAFETY, holder
    assert holder.source == "smoke-full-brightness", holder
    print(f"  smoke -> safety claim beat an 8h manual hold: ceiling "
          f"{ceiling.get('brightness')}%, held by {holder.source!r}")

    # -- 9. a scene refused as a whole leaves nothing half applied -----------
    v9 = arbiter.request_scene("movie", source="movie-night-2", priority=Priority.SCENE)
    assert v9.accepted is False, "safety still owns the ceiling"
    assert ceiling.get("brightness") == 100, ceiling.get("brightness")
    assert lamp.get("brightness") == 30, "the lamp must not move for a refused scene"
    print(f"  the movie scene was refused whole: lamp untouched at "
          f"{lamp.get('brightness')}%")

    # -- 10. claims roll back with a scene that fails mid-apply --------------
    home.add_scene(Scene("bedtime", {
        "climate.main": {"target_c": 17},
        "plug.kettle": {"power": True},
    }))
    kettle.online = False
    claims_before = dict(arbiter._claims)
    v10 = arbiter.request_scene("bedtime", source="bedtime-rule", priority=Priority.SCHEDULE)
    assert v10.accepted is False, "an offline device fails the scene"
    assert stat.get("target_c") == 18, stat.get("target_c")
    assert arbiter.holder("climate.main", "target_c") is None, "no claim from a failed scene"
    assert arbiter._claims == claims_before, "the claim table rolled back with the devices"
    failure = arbiter.journal[-1]
    assert failure.outcome == "refused" and "apply failed" in failure.detail, failure
    print(f"  scene failed mid-apply -> devices and claims both rolled back: {failure}")

    kettle.online = True
    v10b = arbiter.request_scene("bedtime", source="bedtime-rule", priority=Priority.SCHEDULE)
    assert v10b.accepted is True, v10b.reason
    assert stat.get("target_c") == 17 and kettle.get("power") is True
    holder = arbiter.holder("plug.kettle", "power")
    assert holder is not None and holder.source == "bedtime-rule", holder
    print(f"  with the kettle back online the same scene claimed cleanly: "
          f"target {stat.get('target_c')}C")

    # -- 11. a schedule rule going through the arbiter, on the injected clock -
    home.engine.add(Rule("wake-up", ScheduleTrigger(time(7, 0)),
                         ArbitratedApplyScene(arbiter, "evening", Priority.SCHEDULE)))
    clock.advance(hours=9)                                # 07:01 next morning
    home.tick()
    wake = home.engine.rule("wake-up")
    assert wake.fired == 1, wake.fired
    # Safety still holds the ceiling from step 8, so the scheduled scene loses cleanly.
    assert ceiling.get("brightness") == 100, ceiling.get("brightness")
    refusal = [d for d in arbiter.journal if d.target == "scene:evening"][-1]
    assert refusal.outcome == "refused" and refusal.source == "wake-up", refusal
    print(f"  07:01 'wake-up' fired and was refused, on the record: {refusal}")

    # -- 12. release hands the device back ----------------------------------
    assert arbiter.release("light.ceiling", "power", "dusk-lights") is False, \
        "a source cannot release somebody else's claim"
    assert arbiter.release("light.ceiling", "power", "smoke-full-brightness") is True
    assert arbiter.release("light.ceiling", "brightness", "smoke-full-brightness") is True
    v12 = arbiter.request("light.ceiling", {"power": True, "brightness": 40},
                          source="dusk-lights", priority=Priority.SCHEDULE)
    assert v12.accepted is True, v12.reason
    assert ceiling.get("brightness") == 40, ceiling.get("brightness")
    print(f"  safety released -> the schedule took it back at "
          f"{ceiling.get('brightness')}%")

    # -- 13. the whole point: the loser is knowable --------------------------
    story = arbiter.explain("light.ceiling", "brightness")
    assert story.startswith("light.ceiling.brightness held by 'dusk-lights'"), story
    assert "movie-night preempted" in story, story
    print(f"  explain(): {story[:110]}...")
    outcomes = {d.outcome for d in arbiter.journal}
    assert outcomes == {"applied", "refused", "preempted", "expired-takeover", "released"}, outcomes
    assert len(arbiter.journal) == 31, len(arbiter.journal)
    assert len(home.devices_with(Capability.DIMMABLE)) == 2
    print(f"  journal: {len(arbiter.journal)} decisions across {len(outcomes)} outcome kinds")
    print("extension 2 ok")


if __name__ == "__main__":
    main()
