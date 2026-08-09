"""Extension 2 — breakout rooms layered over an existing `Meeting` without forking it.

What it adds
------------
`BreakoutManager` splits a live meeting into N child rooms and merges them back. The design
constraint that makes this interesting: a participant belongs to *exactly one* room at a time,
and every invariant the main meeting already enforces must survive both the split and the merge.

Composition over inheritance: a breakout room is itself a plain `Meeting` (same state machine,
same permission policy, same router), and `BreakoutManager` owns the assignment map plus the
`leave`/`join` choreography. No core class is subclassed and no core method is monkey-patched.

The invariants that had to be re-established, and how:

* **Exactly one room.** `assign()` moves a participant by `main.leave(uid)` then `room.join(p)`.
  Leaving is what releases the main room's screen-share slot and, for the host, triggers the
  core's successor promotion. The manager records the room id so a second assignment is refused.
* **The host must not orphan the main room.** The core promotes a successor when the host leaves.
  A host who breaks out therefore *hands over* the main room; `BreakoutManager` refuses to send
  the host into a breakout unless a successor exists, because "main room with an empty roster and
  a stale host_id" is a state the core never produces on its own.
* **Roles are room-scoped.** Whoever leads a breakout needs moderation powers there and must not
  gain them in the main room. The manager promotes the room lead to CO_HOST inside the child
  meeting only; on merge the participant is re-joined to main with their *original* main-room
  role, which the manager snapshots at split time.
* **Screen share is per room.** `exclusive_screen_share` is a per-`Meeting` flag, so four people
  sharing in four breakouts is legal while two sharing in one breakout is not — and the main
  room's sharer is cleared by `leave()` if the sharer breaks out.
* **Capacity is per room and still exact.** Merging back into a full main room fails loudly
  rather than silently dropping people; `merge()` reports who could not be returned.

Client-contract delta
---------------------
Additive. `Meeting` is untouched, so every existing caller behaves identically. New callers wrap
a live meeting: `BreakoutManager(main, clock=...)`, then `open_rooms`, `assign`, `merge`. Two
behaviours a caller must now understand:

1. While a participant is in a breakout, they are **absent from `main.roster`** and
   `main.routing_plan()` excludes their streams. Code that treated `main.roster` as "everyone in
   the call" must ask the manager instead (`manager.room_of(uid)`, `manager.everyone()`).
2. `merge()` is not guaranteed total: it returns the ids it could not return to the main room
   (capacity, or a meeting that ended underneath it). Callers must handle a partial merge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from solution import (
    EventLog,
    FakeClock,
    MediaRouter,
    Meeting,
    MeetingError,
    MeetingFullError,
    MeetingListener,
    MeetingState,
    Participant,
    Role,
    ScreenShareConflictError,
    SfuRouter,
    StandardMeetingPolicy,
    UnknownParticipantError,
)

MAIN_ROOM = "__main__"


class BreakoutError(MeetingError):
    """Raised when a breakout operation would violate the one-room-per-participant rule."""


@dataclass(frozen=True, slots=True)
class Placement:
    """Where a participant is right now, and what they were before the split."""

    user_id: str
    room_id: str
    main_role: Role


class BreakoutManager:
    """Owns the split/merge choreography and the single source of truth for room membership."""

    def __init__(
        self,
        main: Meeting,
        *,
        clock: Callable[[], float] | None = None,
        listener: MeetingListener | None = None,
        room_capacity: int = 20,
        router: MediaRouter | None = None,
    ) -> None:
        self._main = main
        self._clock = clock or main._clock
        self._listener = listener
        self._room_capacity = room_capacity
        self._router = router
        self._rooms: dict[str, Meeting] = {}
        self._placements: dict[str, Placement] = {}

    # -- opening / closing rooms -------------------------------------------

    def open_rooms(self, names: Sequence[str]) -> list[str]:
        """Create child meetings, each already LIVE and with no waiting room.

        A breakout has no lobby by construction: you are put there by a host who already admitted
        you into the main room, so a second admission gate would be theatre.
        """
        if self._main.state is MeetingState.ENDED:
            raise BreakoutError("cannot open breakouts on an ended meeting")
        opened: list[str] = []
        for name in names:
            if name in self._rooms or name == MAIN_ROOM:
                raise BreakoutError(f"room {name!r} already exists")
            room = Meeting(
                f"{self._main.id}/{name}",
                host_id=self._main.host_id,
                policy=self._main.policy,
                router=self._router or SfuRouter(),
                waiting_room=False,
                capacity=self._room_capacity,
                exclusive_screen_share=self._main.exclusive_screen_share,
                clock=self._clock,
            )
            # The room's nominal host is the main host, who is usually *not* in the room. The
            # core only materialises host_id when that person actually joins, so a room lead is
            # promoted to CO_HOST instead — enough to moderate, never enough to end the main call.
            room.state = MeetingState.LIVE
            if self._listener is not None:
                room.add_listener(self._listener)
            self._rooms[name] = room
            opened.append(name)
        return opened

    # -- movement -----------------------------------------------------------

    def assign(self, user_id: str, room_id: str, *, lead: bool = False) -> None:
        """Move a participant from the main room into a breakout. Exactly one room, always."""
        room = self._room(room_id)
        if user_id in self._placements:
            raise BreakoutError(
                f"{user_id!r} is already in {self._placements[user_id].room_id!r}"
            )
        participant = self._main._require_participant(user_id)
        if user_id == self._main.host_id and len(self._main.roster) < 2:
            raise BreakoutError(
                "the host cannot break out of a main room with no successor to hand it to"
            )
        original_role = participant.role
        self._main.leave(user_id)  # releases the share slot and promotes a successor if needed
        participant.admitted = False
        participant.role = Role.CO_HOST if lead else Role.ATTENDEE
        try:
            room.join(participant)
        except MeetingError:
            participant.role = original_role
            self._main.join(participant)
            raise
        self._placements[user_id] = Placement(user_id, room_id, original_role)

    def merge(self, room_id: str | None = None) -> list[str]:
        """Return breakout participants to the main room. Returns the ids that could not return.

        Deterministic order (room name, then join order, then id) so a capacity-limited merge
        fails for the same people on every run.
        """
        targets = sorted(self._rooms) if room_id is None else [room_id]
        stranded: list[str] = []
        for name in targets:
            room = self._room(name)
            movers = sorted(room.roster, key=lambda p: (p.joined_at, p.id))
            for participant in movers:
                placement = self._placements.get(participant.id)
                room.leave(participant.id)
                participant.admitted = False
                participant.sharing_screen = False
                participant.role = placement.main_role if placement else Role.ATTENDEE
                try:
                    self._main.join(participant)
                except MeetingError:
                    stranded.append(participant.id)
                    continue
                finally:
                    self._placements.pop(participant.id, None)
            room.state = MeetingState.ENDED  # a merged room is closed, not reusable
            del self._rooms[name]
        return stranded

    # -- queries ------------------------------------------------------------

    def room_of(self, user_id: str) -> str:
        placement = self._placements.get(user_id)
        if placement is not None:
            return placement.room_id
        if any(p.id == user_id for p in self._main.roster):
            return MAIN_ROOM
        raise UnknownParticipantError(f"{user_id!r} is in no room")

    def room(self, room_id: str) -> Meeting:
        return self._room(room_id)

    def everyone(self) -> dict[str, str]:
        """user_id -> room_id across the main room and every open breakout."""
        out = {p.id: MAIN_ROOM for p in self._main.roster}
        for name, room in self._rooms.items():
            for participant in room.roster:
                out[participant.id] = name
        return out

    def occupancy(self) -> Mapping[str, int]:
        counts = {MAIN_ROOM: len(self._main.roster)}
        counts.update({name: len(room.roster) for name, room in self._rooms.items()})
        return counts

    def _room(self, room_id: str) -> Meeting:
        try:
            return self._rooms[room_id]
        except KeyError:
            raise BreakoutError(f"no breakout room {room_id!r}") from None


def _build_main(log: EventLog, capacity: int = 10) -> Meeting:
    meeting = Meeting("m-break", host_id="ada", waiting_room=False, capacity=capacity,
                      router=SfuRouter(max_visible_tiles=6), policy=StandardMeetingPolicy(),
                      clock=FakeClock())
    meeting.add_listener(log)
    for index, (uid, name) in enumerate(
        [("ada", "Ada"), ("bob", "Bob"), ("cy", "Cy"), ("dot", "Dot"), ("eve", "Eve")]
    ):
        person = Participant(uid, name, downlink_kbps=9000)
        meeting.join(person)
        if index == 0:
            meeting.start("ada")
        meeting.unmute(uid, uid)
        meeting.set_video(uid, True)
    meeting.promote("ada", "bob", Role.CO_HOST)
    return meeting


def main() -> None:
    log = EventLog()
    meeting = _build_main(log)
    manager = BreakoutManager(meeting, clock=FakeClock(), listener=log, room_capacity=3)

    # --- 1. baseline: everyone is in the main room -------------------------
    assert sorted(p.id for p in meeting.roster) == ["ada", "bob", "cy", "dot", "eve"]
    assert manager.room_of("cy") == MAIN_ROOM
    base_plan = meeting.routing_plan()
    assert len(base_plan.for_subscriber("ada")) == 8, len(base_plan.for_subscriber("ada"))
    print(f"before split: main roster {len(meeting.roster)}, ada subscribes to "
          f"{len(base_plan.for_subscriber('ada'))} streams")

    # --- 2. split: a participant is in exactly one room --------------------
    manager.open_rooms(["alpha", "beta"])
    manager.assign("cy", "alpha", lead=True)
    manager.assign("dot", "alpha")
    manager.assign("eve", "beta", lead=True)
    assert manager.occupancy() == {MAIN_ROOM: 2, "alpha": 2, "beta": 1}, manager.occupancy()
    assert manager.room_of("cy") == "alpha" and manager.room_of("eve") == "beta"
    assert sorted(p.id for p in meeting.roster) == ["ada", "bob"]
    try:
        manager.assign("cy", "beta")
        raise AssertionError("a participant may not be in two rooms")
    except BreakoutError as exc:
        print(f"one room per participant enforced: {exc}")

    # --- 3. main-room media shrinks to exactly the people still in it ------
    split_plan = meeting.routing_plan()
    ada_streams = {s.stream_id for s in split_plan.for_subscriber("ada")}
    assert ada_streams == {"bob:mic", "bob:camera"}, ada_streams
    assert "cy" not in split_plan.uplink_kbps and "eve" not in split_plan.uplink_kbps
    alpha_plan = manager.room("alpha").routing_plan()
    cy_streams = {s.stream_id for s in alpha_plan.for_subscriber("cy")}
    assert cy_streams == {"dot:mic", "dot:camera"}, cy_streams
    print(f"routing follows the split: ada now receives {sorted(ada_streams)}; inside alpha, "
          f"cy receives {sorted(cy_streams)}")

    # --- 4. roles are room-scoped ------------------------------------------
    alpha = manager.room("alpha")
    assert alpha._require_participant("cy").role is Role.CO_HOST
    alpha.mute("cy", "dot")  # the room lead moderates inside alpha
    assert alpha._require_participant("dot").audio_muted is True
    try:
        alpha.end("cy")
        raise AssertionError("a room lead is co_host, not host: it must not be able to end")
    except MeetingError as exc:
        print(f"room lead moderates locally but cannot end: {type(exc).__name__}: {exc}")

    # --- 5. screen share is per room ---------------------------------------
    meeting.start_share("ada")
    alpha.start_share("cy")
    manager.room("beta").start_share("eve")
    assert meeting.sharer == "ada" and alpha.sharer == "cy" and manager.room("beta").sharer == "eve"
    try:
        alpha.promote("cy", "dot", Role.PRESENTER)  # the room lead grants sharing locally
        alpha.start_share("dot")
        raise AssertionError("exclusivity still holds inside a breakout")
    except ScreenShareConflictError as exc:
        print(f"three simultaneous shares in three rooms, still exclusive per room: {exc}")

    # --- 6. a sharer who breaks out releases the main room's slot ----------
    manager.assign("bob", "beta")
    assert meeting.sharer == "ada", meeting.sharer
    meeting.stop_share("ada")
    solo = _build_main(EventLog())
    solo_mgr = BreakoutManager(solo, clock=FakeClock())
    solo_mgr.open_rooms(["gamma"])
    solo.promote("ada", "cy", Role.PRESENTER)
    solo.start_share("cy")
    assert solo.sharer == "cy"
    solo_mgr.assign("cy", "gamma")
    assert solo.sharer is None, solo.sharer
    assert solo_mgr.room("gamma")._require_participant("cy").sharing_screen is False
    print("the main room's sharer broke out: main sharer released and the stale flag cleared")

    # --- 7. the host cannot orphan the main room ---------------------------
    lonely = Meeting("m-lonely", host_id="ada", waiting_room=False, clock=FakeClock())
    lonely.join(Participant("ada", "Ada"))
    lonely.start("ada")
    lonely_mgr = BreakoutManager(lonely, clock=FakeClock())
    lonely_mgr.open_rooms(["solo"])
    try:
        lonely_mgr.assign("ada", "solo")
        raise AssertionError("the last host must not be able to abandon the main room")
    except BreakoutError as exc:
        print(f"host cannot leave an empty main room behind: {exc}")

    # A host who *does* have a successor hands the main room over, per the core's own rule.
    handover = _build_main(EventLog())
    hand_mgr = BreakoutManager(handover, clock=FakeClock())
    hand_mgr.open_rooms(["delta"])
    hand_mgr.assign("ada", "delta")
    assert handover.host_id == "bob", handover.host_id
    assert handover._require_participant("bob").role is Role.HOST
    assert hand_mgr.room_of("ada") == "delta"
    print(f"host broke out with a successor present: main host is now {handover.host_id}")

    # --- 8. merge restores main-room roles, not breakout roles -------------
    assert meeting._require_participant("ada").role is Role.HOST
    stranded = manager.merge()
    assert stranded == [], stranded
    assert sorted(p.id for p in meeting.roster) == ["ada", "bob", "cy", "dot", "eve"]
    roles = {p.id: p.role for p in meeting.roster}
    assert roles["cy"] is Role.ATTENDEE, roles  # led alpha, but that power was room-scoped
    assert roles["bob"] is Role.CO_HOST, roles  # main-room role snapshotted at split time
    assert roles["ada"] is Role.HOST, roles
    assert manager.occupancy() == {MAIN_ROOM: 5}, manager.occupancy()
    assert manager.room_of("cy") == MAIN_ROOM
    print(f"after merge: roster {sorted(roles)} with roles "
          f"{ {k: v.value for k, v in sorted(roles.items())} }")

    # --- 9. mute state survives the round trip -----------------------------
    assert meeting._require_participant("dot").audio_muted is True, "muted in alpha, still muted"
    assert meeting._require_participant("eve").audio_muted is False
    merged_plan = meeting.routing_plan()
    assert "dot:mic" not in {s.stream_id for s in merged_plan.subscriptions}
    assert "dot:camera" in {s.stream_id for s in merged_plan.subscriptions}
    print("dot was muted inside alpha: still muted in main, mic stream gone, camera intact")

    # --- 10. merging into a full main room strands people, loudly ----------
    tight = _build_main(EventLog(), capacity=5)
    tight_mgr = BreakoutManager(tight, clock=FakeClock())
    tight_mgr.open_rooms(["eps"])
    tight_mgr.assign("cy", "eps")
    tight_mgr.assign("dot", "eps")
    assert len(tight.roster) == 3
    for filler in ("f1", "f2"):
        tight.join(Participant(filler, filler.upper()))
    assert len(tight.roster) == 5, len(tight.roster)
    try:
        tight.join(Participant("f3", "F3"))
        raise AssertionError("capacity must still be exact")
    except MeetingFullError:
        pass
    left_behind = tight_mgr.merge("eps")
    assert left_behind == ["cy", "dot"], left_behind
    assert len(tight.roster) == 5, len(tight.roster)
    print(f"main room filled up during the split: merge stranded {left_behind} instead of "
          f"silently exceeding capacity {tight.capacity}")

    # --- 11. the event log saw every move ----------------------------------
    assert log.count("left") >= 4 and log.count("joined") >= 4
    print(f"audit trail intact: {log.count('left')} leaves, {log.count('joined')} joins recorded")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
