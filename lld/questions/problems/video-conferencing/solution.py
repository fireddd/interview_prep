"""Video Conferencing — meeting lifecycle, role permissions, and an SFU-style routing plan.

Central abstraction: a `Meeting` is a state machine (SCHEDULED -> LIVE -> ENDED) that owns a
lobby, a roster of `Participant`s with roles, and a media layer. Media is deliberately not
plumbing: `MediaRouter.plan()` produces the per-subscriber subscription set plus the uplink and
downlink each participant pays, which is what makes SFU, mesh and MCU comparable in code.

Patterns: State (MeetingState transition table), Strategy (MediaRouter, PermissionPolicy,
ActiveSpeakerPolicy), Observer (MeetingListener), Command-ish permission checks, injected clock.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Mapping, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MeetingError(Exception):
    """Base class for every failure this module raises."""


class InvalidTransitionError(MeetingError):
    """Raised when the meeting is asked to move between states that do not connect."""

    def __init__(self, current: MeetingState, target: MeetingState) -> None:
        super().__init__(f"cannot move from {current.value} to {target.value}")
        self.current = current
        self.target = target


class PermissionDeniedError(MeetingError):
    """Raised when a participant attempts an action their role does not grant."""

    def __init__(self, user_id: str, permission: Permission) -> None:
        super().__init__(f"{user_id!r} lacks {permission.value}")
        self.user_id = user_id
        self.permission = permission


class NotAdmittedError(MeetingError):
    """Raised when someone in the lobby tries to act as if they were in the meeting."""


class UnknownParticipantError(MeetingError):
    """Raised for a participant id the meeting has never seen."""


class MeetingFullError(MeetingError):
    """Raised when the roster is at capacity."""


class ScreenShareConflictError(MeetingError):
    """Raised when a second participant tries to share while sharing is exclusive."""


# ---------------------------------------------------------------------------
# Closed sets
# ---------------------------------------------------------------------------


class MeetingState(Enum):
    SCHEDULED = "scheduled"
    LIVE = "live"
    LOCKED = "locked"  # live, but nobody new may join or be admitted
    ENDED = "ended"


class Role(Enum):
    HOST = "host"
    CO_HOST = "co_host"
    PRESENTER = "presenter"
    ATTENDEE = "attendee"


class Permission(Enum):
    START = "start"
    END = "end"
    ADMIT = "admit"
    LOCK = "lock"
    MUTE_OTHERS = "mute_others"
    REMOVE = "remove"
    SHARE_SCREEN = "share_screen"
    PROMOTE = "promote"
    RECORD = "record"
    UNMUTE_SELF = "unmute_self"


class StreamKind(Enum):
    CAMERA = "camera"
    MIC = "mic"
    SCREEN = "screen"


class Quality(Enum):
    """Simulcast layers. The SFU picks one per subscriber; the publisher sends all three."""

    LOW = 150
    MEDIUM = 500
    HIGH = 2000

    @property
    def kbps(self) -> int:
        return self.value


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MediaStream:
    """One publisher's track. A camera publishes three simulcast layers, a mic publishes one."""

    owner_id: str
    kind: StreamKind
    layers: tuple[Quality, ...] = (Quality.LOW, Quality.MEDIUM, Quality.HIGH)

    @property
    def stream_id(self) -> str:
        return f"{self.owner_id}:{self.kind.value}"

    @property
    def publish_kbps(self) -> int:
        """What the publisher uploads: every layer it is asked to produce."""
        return sum(layer.kbps for layer in self.layers)


@dataclass(frozen=True, slots=True)
class Subscription:
    """One subscriber receiving one stream at one chosen layer."""

    subscriber_id: str
    stream_id: str
    quality: Quality


@dataclass(frozen=True, slots=True)
class RoutingPlan:
    """The output of a routing topology: who receives what, and what everyone pays for it.

    Making the plan a value object rather than a side effect is the trick that makes SFU, mesh and
    MCU comparable — the demo asserts the uplink ratios instead of hand-waving about them.
    """

    topology: str
    subscriptions: tuple[Subscription, ...]
    uplink_kbps: Mapping[str, int]
    downlink_kbps: Mapping[str, int]
    server_mix_units: int = 0

    def for_subscriber(self, user_id: str) -> tuple[Subscription, ...]:
        return tuple(s for s in self.subscriptions if s.subscriber_id == user_id)


# ---------------------------------------------------------------------------
# Permission policy — the first strategy seam
# ---------------------------------------------------------------------------


class PermissionPolicy(ABC):
    """Maps a role to the set of things it may do. Two policies ship, and they are genuinely
    different products: a meeting where everyone can talk, and a webinar where they cannot."""

    @abstractmethod
    def permissions(self, role: Role) -> frozenset[Permission]: ...

    def allows(self, role: Role, permission: Permission) -> bool:
        return permission in self.permissions(role)

    @property
    def name(self) -> str:
        return type(self).__name__


_HOST_POWERS = frozenset(Permission)
_CO_HOST_POWERS = _HOST_POWERS - {Permission.END}
_PRESENTER_POWERS = frozenset(
    {Permission.SHARE_SCREEN, Permission.UNMUTE_SELF, Permission.RECORD}
)
_ATTENDEE_POWERS = frozenset({Permission.UNMUTE_SELF})


class StandardMeetingPolicy(PermissionPolicy):
    """Everyone may unmute; hosts and co-hosts moderate; only the host may end the meeting."""

    _TABLE = {
        Role.HOST: _HOST_POWERS,
        Role.CO_HOST: _CO_HOST_POWERS,
        Role.PRESENTER: _PRESENTER_POWERS,
        Role.ATTENDEE: _ATTENDEE_POWERS,
    }

    def permissions(self, role: Role) -> frozenset[Permission]:
        return self._TABLE[role]


class WebinarPolicy(PermissionPolicy):
    """Attendees are an audience: they cannot unmute themselves or share. Same roles, same code
    paths, one different table — which is exactly why the policy is an object."""

    _TABLE = {
        Role.HOST: _HOST_POWERS,
        Role.CO_HOST: _CO_HOST_POWERS,
        Role.PRESENTER: _PRESENTER_POWERS,
        Role.ATTENDEE: frozenset(),
    }

    def permissions(self, role: Role) -> frozenset[Permission]:
        return self._TABLE[role]


# ---------------------------------------------------------------------------
# Media routing — the second strategy seam
# ---------------------------------------------------------------------------


class MediaRouter(ABC):
    """Given the publishers and the subscribers, decide who receives which stream at which layer.

    This is the abstraction the whole media stack hangs off. Keeping it pure — inputs to a plan,
    no sockets — is what makes topology a configuration choice and makes it testable.
    """

    @abstractmethod
    def plan(self, streams: Sequence[MediaStream], subscribers: Sequence[Participant],
             spotlight: str | None) -> RoutingPlan: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class SfuRouter(MediaRouter):
    """Selective Forwarding Unit: each publisher uploads once, the server forwards per subscriber.

    The layer choice per subscriber is where an SFU earns its keep. The spotlight speaker gets the
    best layer that fits, everyone else gets the cheapest, and the sum is clamped to the
    subscriber's downlink budget by dropping tiles rather than by stalling the connection.
    """

    def __init__(self, max_visible_tiles: int = 4) -> None:
        self._max_tiles = max_visible_tiles

    def plan(self, streams: Sequence[MediaStream], subscribers: Sequence[Participant],
             spotlight: str | None) -> RoutingPlan:
        subscriptions: list[Subscription] = []
        downlink: dict[str, int] = defaultdict(int)
        uplink = {s.owner_id: 0 for s in streams}
        for stream in streams:
            uplink[stream.owner_id] += stream.publish_kbps  # published once, regardless of audience

        for subscriber in subscribers:
            budget = subscriber.downlink_kbps
            others = [s for s in streams if s.owner_id != subscriber.id]
            # Screen share first, then the spotlight speaker, then the rest: the ordering is the
            # product decision, and it is the only place ranking lives.
            others.sort(key=lambda s: (
                s.kind is not StreamKind.SCREEN,
                s.owner_id != spotlight,
                s.owner_id,
            ))
            tiles = 0
            for stream in others:
                if stream.kind is StreamKind.MIC:
                    quality = Quality.LOW  # audio is cheap and never dropped
                else:
                    if tiles >= self._max_tiles:
                        continue
                    tiles += 1
                    preferred = (Quality.HIGH if stream.owner_id == spotlight
                                 or stream.kind is StreamKind.SCREEN else Quality.LOW)
                    quality = self._fit(preferred, budget - downlink[subscriber.id], stream)
                    if quality is None:
                        continue
                downlink[subscriber.id] += quality.kbps
                subscriptions.append(Subscription(subscriber.id, stream.stream_id, quality))
        return RoutingPlan("SFU", tuple(subscriptions), uplink, dict(downlink))

    @staticmethod
    def _fit(preferred: Quality, remaining: int, stream: MediaStream) -> Quality | None:
        for quality in sorted(stream.layers, key=lambda q: -q.kbps):
            if quality.kbps <= preferred.kbps and quality.kbps <= remaining:
                return quality
        return None


class MeshRouter(MediaRouter):
    """Peer-to-peer: every publisher sends a copy to every subscriber. No server media cost, and
    an uplink bill that grows linearly with the room — which is why it dies past four people."""

    def plan(self, streams: Sequence[MediaStream], subscribers: Sequence[Participant],
             spotlight: str | None) -> RoutingPlan:
        subscriptions: list[Subscription] = []
        uplink: dict[str, int] = defaultdict(int)
        downlink: dict[str, int] = defaultdict(int)
        for stream in streams:
            # No server to transcode, so the publisher encodes one layer that every peer must
            # accept — the weakest link sets the quality for the whole room.
            quality = min(stream.layers, key=lambda q: abs(q.kbps - Quality.MEDIUM.kbps))
            for subscriber in subscribers:
                if subscriber.id == stream.owner_id:
                    continue
                subscriptions.append(Subscription(subscriber.id, stream.stream_id, quality))
                uplink[stream.owner_id] += quality.kbps
                downlink[subscriber.id] += quality.kbps
        return RoutingPlan("MESH", tuple(subscriptions), dict(uplink), dict(downlink))


class McuRouter(MediaRouter):
    """Multipoint Control Unit: the server decodes everything and sends one composited stream.

    Cheapest possible client bill and the only option for a dumb endpoint (a phone dial-in), paid
    for with server CPU per meeting and a layout every participant is stuck with.
    """

    MIX_STREAM = "mixed:composite"

    def plan(self, streams: Sequence[MediaStream], subscribers: Sequence[Participant],
             spotlight: str | None) -> RoutingPlan:
        uplink = {s.owner_id: Quality.MEDIUM.kbps for s in streams}
        subscriptions = tuple(
            Subscription(sub.id, self.MIX_STREAM, Quality.MEDIUM) for sub in subscribers
        )
        downlink = {sub.id: Quality.MEDIUM.kbps for sub in subscribers}
        return RoutingPlan("MCU", subscriptions, uplink, downlink, server_mix_units=len(streams))


# ---------------------------------------------------------------------------
# Active speaker — the third strategy seam
# ---------------------------------------------------------------------------


class ActiveSpeakerPolicy(ABC):
    """Turns a window of per-participant audio energy into at most one spotlight id."""

    @abstractmethod
    def observe(self, energies: Mapping[str, float], now: float) -> str | None: ...

    @property
    @abstractmethod
    def current(self) -> str | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class LoudestSpeakerPolicy(ActiveSpeakerPolicy):
    """Loudest wins, but only after leading by a margin for several consecutive windows.

    The hysteresis is the entire algorithm. Without it, a cough, a keyboard or a half-second
    "mhm" yanks the spotlight away mid-sentence, and the resulting flicker is the single most
    complained-about behaviour in every conferencing product.
    """

    def __init__(self, margin: float = 6.0, hold_windows: int = 3, floor: float = 10.0) -> None:
        self._margin = margin
        self._hold = hold_windows
        self._floor = floor
        self._current: str | None = None
        self._challenger: str | None = None
        self._streak = 0

    def observe(self, energies: Mapping[str, float], now: float) -> str | None:
        if not energies:
            return self._current
        loudest, level = max(energies.items(), key=lambda kv: (kv[1], kv[0]))
        if level < self._floor:
            return self._current  # silence never steals the spotlight
        if loudest == self._current:
            self._challenger, self._streak = None, 0
            return self._current
        incumbent = energies.get(self._current or "", 0.0)
        if level < incumbent + self._margin:
            self._challenger, self._streak = None, 0
            return self._current
        if loudest == self._challenger:
            self._streak += 1
        else:
            self._challenger, self._streak = loudest, 1
        if self._streak >= self._hold:
            self._current, self._challenger, self._streak = loudest, None, 0
        return self._current

    @property
    def current(self) -> str | None:
        return self._current


class PinnedSpeakerPolicy(ActiveSpeakerPolicy):
    """A host pin overrides the audio entirely. Decorates any other policy, so "pin" is not a
    special case threaded through the detector."""

    def __init__(self, inner: ActiveSpeakerPolicy) -> None:
        self._inner = inner
        self._pinned: str | None = None

    def pin(self, user_id: str | None) -> None:
        self._pinned = user_id

    def observe(self, energies: Mapping[str, float], now: float) -> str | None:
        detected = self._inner.observe(energies, now)  # keep tracking underneath the pin
        return self._pinned or detected

    @property
    def current(self) -> str | None:
        return self._pinned or self._inner.current


# ---------------------------------------------------------------------------
# Participants and observers
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Participant:
    """A person in the meeting (or in its lobby), plus their media and network state."""

    id: str
    name: str
    role: Role = Role.ATTENDEE
    downlink_kbps: int = 3000
    audio_muted: bool = True
    video_on: bool = False
    sharing_screen: bool = False
    admitted: bool = False
    joined_at: float = 0.0

    def streams(self) -> list[MediaStream]:
        out: list[MediaStream] = []
        if not self.audio_muted:
            out.append(MediaStream(self.id, StreamKind.MIC, (Quality.LOW,)))
        if self.video_on:
            out.append(MediaStream(self.id, StreamKind.CAMERA))
        if self.sharing_screen:
            out.append(MediaStream(self.id, StreamKind.SCREEN, (Quality.HIGH,)))
        return out


class MeetingListener(ABC):
    """Observer of meeting events — recording, transcription, analytics, the UI itself."""

    @abstractmethod
    def on_event(self, meeting_id: str, event: str, detail: str) -> None: ...


class EventLog(MeetingListener):
    """Concrete listener kept in memory so the demo can assert on the audit trail."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def on_event(self, meeting_id: str, event: str, detail: str) -> None:
        self.events.append((event, detail))

    def count(self, event: str) -> int:
        return sum(1 for e, _ in self.events if e == event)


# ---------------------------------------------------------------------------
# The meeting
# ---------------------------------------------------------------------------

_ALLOWED_TRANSITIONS: dict[MeetingState, frozenset[MeetingState]] = {
    MeetingState.SCHEDULED: frozenset({MeetingState.LIVE, MeetingState.ENDED}),
    MeetingState.LIVE: frozenset({MeetingState.LOCKED, MeetingState.ENDED}),
    MeetingState.LOCKED: frozenset({MeetingState.LIVE, MeetingState.ENDED}),
    MeetingState.ENDED: frozenset(),
}


class Meeting:
    """Lifecycle, roster, lobby, permissions and media, behind one lock.

    One lock rather than several: every mutation here touches the roster, and the roster is what
    the routing plan is computed from, so a finer-grained scheme would buy contention rather than
    throughput. The critical sections are all short — no I/O, no listener callbacks inside them.
    """

    def __init__(
        self,
        meeting_id: str,
        host_id: str,
        *,
        policy: PermissionPolicy | None = None,
        router: MediaRouter | None = None,
        speaker_policy: ActiveSpeakerPolicy | None = None,
        waiting_room: bool = True,
        capacity: int = 100,
        exclusive_screen_share: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.id = meeting_id
        self.host_id = host_id
        self.state = MeetingState.SCHEDULED
        self.policy = policy or StandardMeetingPolicy()
        self.router = router or SfuRouter()
        self.speaker_policy = speaker_policy or LoudestSpeakerPolicy()
        self.waiting_room = waiting_room
        self.capacity = capacity
        self.exclusive_screen_share = exclusive_screen_share
        self._clock = clock
        self._participants: dict[str, Participant] = {}
        self._lobby: dict[str, Participant] = {}
        self._listeners: list[MeetingListener] = []
        self._lock = threading.RLock()
        self._sharer: str | None = None

    # -- observers ----------------------------------------------------------

    def add_listener(self, listener: MeetingListener) -> None:
        with self._lock:
            self._listeners.append(listener)

    def _emit(self, event: str, detail: str = "") -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:  # outside the lock: a recorder may be slow
            listener.on_event(self.id, event, detail)

    # -- lifecycle ----------------------------------------------------------

    def _transition(self, target: MeetingState) -> None:
        if target not in _ALLOWED_TRANSITIONS[self.state]:
            raise InvalidTransitionError(self.state, target)
        self.state = target

    def start(self, actor_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.START, allow_lobby=True)
            self._transition(MeetingState.LIVE)
            host = self._participants.get(actor_id) or self._lobby.pop(actor_id, None)
            if host is not None:
                host.admitted = True
                self._participants[host.id] = host
        self._emit("started", actor_id)

    def lock(self, actor_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.LOCK)
            self._transition(MeetingState.LOCKED)
        self._emit("locked", actor_id)

    def unlock(self, actor_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.LOCK)
            self._transition(MeetingState.LIVE)
        self._emit("unlocked", actor_id)

    def end(self, actor_id: str) -> None:
        with self._lock:
            if self.state is MeetingState.ENDED:
                # State before permission: an ended meeting has no roster to authorise against,
                # and "you are not in this meeting" would be a misleading way to say "it is over".
                raise InvalidTransitionError(self.state, MeetingState.ENDED)
            self._require(actor_id, Permission.END)
            self._transition(MeetingState.ENDED)
            self._participants.clear()
            self._lobby.clear()
            self._sharer = None
        self._emit("ended", actor_id)

    # -- joining ------------------------------------------------------------

    def join(self, participant: Participant) -> bool:
        """Returns True if admitted straight into the meeting, False if parked in the lobby."""
        with self._lock:
            if self.state is MeetingState.ENDED:
                raise InvalidTransitionError(self.state, MeetingState.LIVE)
            if self.state is MeetingState.LOCKED:
                raise MeetingError(f"meeting {self.id!r} is locked")
            if len(self._participants) >= self.capacity:
                raise MeetingFullError(f"meeting {self.id!r} is at capacity {self.capacity}")
            participant.joined_at = self._clock()
            is_host = participant.id == self.host_id
            if is_host:
                participant.role = Role.HOST
            if self.waiting_room and not is_host:
                participant.admitted = False
                self._lobby[participant.id] = participant
                admitted = False
            else:
                participant.admitted = True
                self._participants[participant.id] = participant
                admitted = True
        self._emit("joined" if admitted else "lobby", participant.id)
        return admitted

    def admit(self, actor_id: str, user_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.ADMIT)
            if self.state is MeetingState.LOCKED:
                raise MeetingError("cannot admit while the meeting is locked")
            participant = self._lobby.pop(user_id, None)
            if participant is None:
                raise UnknownParticipantError(f"{user_id!r} is not in the lobby")
            if len(self._participants) >= self.capacity:
                self._lobby[user_id] = participant
                raise MeetingFullError(f"meeting {self.id!r} is at capacity {self.capacity}")
            participant.admitted = True
            self._participants[user_id] = participant
        self._emit("admitted", user_id)

    def deny(self, actor_id: str, user_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.ADMIT)
            if self._lobby.pop(user_id, None) is None:
                raise UnknownParticipantError(f"{user_id!r} is not in the lobby")
        self._emit("denied", user_id)

    def leave(self, user_id: str) -> None:
        with self._lock:
            participant = self._participants.pop(user_id, None) or self._lobby.pop(user_id, None)
            if participant is None:
                raise UnknownParticipantError(user_id)
            if self._sharer == user_id:
                self._sharer = None
                participant.sharing_screen = False
            # The host leaving must not orphan the meeting: promote the longest-present co-host,
            # then anyone else. A meeting with no host cannot be ended or moderated.
            if user_id == self.host_id and self._participants:
                successor = min(
                    self._participants.values(),
                    key=lambda p: (p.role is not Role.CO_HOST, p.joined_at, p.id),
                )
                successor.role = Role.HOST
                self.host_id = successor.id
                promoted = successor.id
            else:
                promoted = ""
        self._emit("left", user_id)
        if promoted:
            self._emit("host_reassigned", promoted)

    # -- moderation ---------------------------------------------------------

    def promote(self, actor_id: str, user_id: str, role: Role) -> None:
        with self._lock:
            self._require(actor_id, Permission.PROMOTE)
            target = self._require_participant(user_id)
            if role is Role.HOST:
                raise MeetingError("transfer_host is a separate operation, not a promotion")
            target.role = role
        self._emit("role_changed", f"{user_id}->{role.value}")

    def mute(self, actor_id: str, user_id: str) -> None:
        with self._lock:
            if actor_id != user_id:
                self._require(actor_id, Permission.MUTE_OTHERS)
            self._require_participant(user_id).audio_muted = True
        self._emit("muted", user_id)

    def unmute(self, actor_id: str, user_id: str) -> None:
        with self._lock:
            if actor_id == user_id:
                self._require(actor_id, Permission.UNMUTE_SELF)
            else:
                self._require(actor_id, Permission.MUTE_OTHERS)
            self._require_participant(user_id).audio_muted = False
        self._emit("unmuted", user_id)

    def set_video(self, user_id: str, on: bool) -> None:
        with self._lock:
            self._require_participant(user_id).video_on = on

    def remove(self, actor_id: str, user_id: str) -> None:
        with self._lock:
            self._require(actor_id, Permission.REMOVE)
            self._require_participant(user_id)
        self.leave(user_id)
        self._emit("removed", user_id)

    # -- screen share -------------------------------------------------------

    def start_share(self, user_id: str) -> None:
        with self._lock:
            self._require(user_id, Permission.SHARE_SCREEN)
            if self.exclusive_screen_share and self._sharer not in (None, user_id):
                raise ScreenShareConflictError(f"{self._sharer!r} is already sharing")
            self._require_participant(user_id).sharing_screen = True
            self._sharer = user_id
        self._emit("share_started", user_id)

    def stop_share(self, user_id: str) -> None:
        with self._lock:
            participant = self._require_participant(user_id)
            participant.sharing_screen = False
            if self._sharer == user_id:
                self._sharer = None
        self._emit("share_stopped", user_id)

    @property
    def sharer(self) -> str | None:
        with self._lock:
            return self._sharer

    # -- media --------------------------------------------------------------

    def observe_audio(self, energies: Mapping[str, float]) -> str | None:
        with self._lock:
            live = {k: v for k, v in energies.items()
                    if k in self._participants and not self._participants[k].audio_muted}
            return self.speaker_policy.observe(live, self._clock())

    def routing_plan(self) -> RoutingPlan:
        """Recomputed on demand from current roster state — no incremental cache to go stale."""
        with self._lock:
            participants = list(self._participants.values())
            streams = [s for p in participants for s in p.streams()]
            spotlight = self._sharer or self.speaker_policy.current
            router, policy_participants = self.router, participants
        return router.plan(streams, policy_participants, spotlight)

    # -- helpers ------------------------------------------------------------

    def _require(self, actor_id: str, permission: Permission, *, allow_lobby: bool = False) -> None:
        """Authorisation in one place: known, admitted (unless waived), and role-permitted.

        The lobby lookup happens even when it is not allowed, so someone waiting to be let in
        gets `NotAdmittedError` rather than the misleading "we have never heard of you".
        """
        participant = self._participants.get(actor_id) or self._lobby.get(actor_id)
        if participant is None:
            raise UnknownParticipantError(f"{actor_id!r} is not in meeting {self.id!r}")
        if not participant.admitted and not allow_lobby:
            raise NotAdmittedError(f"{actor_id!r} is still in the lobby")
        if not self.policy.allows(participant.role, permission):
            raise PermissionDeniedError(actor_id, permission)

    def _require_participant(self, user_id: str) -> Participant:
        try:
            return self._participants[user_id]
        except KeyError:
            raise UnknownParticipantError(f"{user_id!r} is not in meeting {self.id!r}") from None

    @property
    def roster(self) -> list[Participant]:
        with self._lock:
            return list(self._participants.values())

    @property
    def lobby(self) -> list[str]:
        with self._lock:
            return sorted(self._lobby)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 0.5
        return self.now


def demo() -> None:
    clock = FakeClock()
    log = EventLog()
    meeting = Meeting("m-42", host_id="ada", waiting_room=True, capacity=5,
                      router=SfuRouter(max_visible_tiles=3), clock=clock)
    meeting.add_listener(log)

    # --- 1. lifecycle: you cannot join a meeting that ended, or end one twice
    assert meeting.state is MeetingState.SCHEDULED
    host = Participant("ada", "Ada", downlink_kbps=6000)
    assert meeting.join(host) is True, "the host skips the lobby"
    meeting.start("ada")
    assert meeting.state is MeetingState.LIVE
    print(f"meeting {meeting.id} is {meeting.state.value}; host {host.name} joined as "
          f"{host.role.value}")

    # --- 2. waiting room ---------------------------------------------------
    bob = Participant("bob", "Bob", downlink_kbps=3000)
    cy = Participant("cy", "Cy", downlink_kbps=2600)  # laptop on hotel wifi, tight budget
    dot = Participant("dot", "Dot")
    for guest in (bob, cy, dot):
        assert meeting.join(guest) is False, "guests land in the lobby"
    assert meeting.lobby == ["bob", "cy", "dot"]
    print(f"waiting room holds {meeting.lobby}; nobody is in the meeting but the host")

    try:
        meeting.admit("bob", "cy")
        raise AssertionError("an unadmitted attendee cannot admit anyone")
    except NotAdmittedError as exc:
        print(f"lobby guest cannot moderate: {exc}")

    meeting.admit("ada", "bob")
    meeting.admit("ada", "cy")
    meeting.deny("ada", "dot")
    assert meeting.lobby == [] and {p.id for p in meeting.roster} == {"ada", "bob", "cy"}
    print(f"host admitted bob and cy, denied dot -> roster {sorted(p.id for p in meeting.roster)}")

    # --- 3. roles and permissions -----------------------------------------
    try:
        meeting.mute("bob", "cy")
        raise AssertionError("an attendee must not mute others")
    except PermissionDeniedError as exc:
        print(f"permission enforced: {exc}")

    meeting.promote("ada", "bob", Role.CO_HOST)
    meeting.mute("bob", "cy")
    assert meeting._require_participant("cy").audio_muted
    print("after promotion to co_host, bob can mute cy — same call, different role table")

    webinar = Meeting("w-1", host_id="ada", policy=WebinarPolicy(), waiting_room=False, clock=clock)
    webinar.join(Participant("ada", "Ada"))
    webinar.start("ada")
    webinar.join(Participant("zed", "Zed"))
    try:
        webinar.unmute("zed", "zed")
        raise AssertionError("webinar attendees cannot unmute themselves")
    except PermissionDeniedError:
        print("same code, WebinarPolicy: an attendee cannot even unmute themselves")

    # --- 4. exclusive screen share ----------------------------------------
    meeting.start_share("ada")
    assert meeting.sharer == "ada"
    try:
        meeting.start_share("bob")
        raise AssertionError("a second sharer must conflict")
    except ScreenShareConflictError as exc:
        print(f"screen share is exclusive: {exc}")
    meeting.stop_share("ada")
    meeting.start_share("bob")
    assert meeting.sharer == "bob"
    print("ada stopped, bob took over the share")

    # --- 5. active speaker with hysteresis --------------------------------
    for participant in meeting.roster:
        participant.audio_muted = False
        participant.video_on = True
    speaker_policy = LoudestSpeakerPolicy(margin=6.0, hold_windows=3, floor=10.0)
    meeting.speaker_policy = speaker_policy
    for _ in range(3):
        meeting.observe_audio({"ada": 40.0, "bob": 12.0, "cy": 11.0})
    assert speaker_policy.current == "ada", speaker_policy.current
    print(f"active speaker after 3 loud windows: {speaker_policy.current}")

    meeting.observe_audio({"ada": 40.0, "bob": 55.0, "cy": 11.0})  # bob coughs once
    assert speaker_policy.current == "ada", "one loud window must not steal the spotlight"
    print("bob spiked for a single window: spotlight stayed on ada (hysteresis)")

    for _ in range(3):
        meeting.observe_audio({"ada": 20.0, "bob": 55.0, "cy": 11.0})
    assert speaker_policy.current == "bob"
    print(f"bob held the lead for 3 consecutive windows: spotlight moved to {speaker_policy.current}")

    pinned = PinnedSpeakerPolicy(speaker_policy)
    pinned.pin("cy")
    meeting.speaker_policy = pinned
    assert meeting.observe_audio({"ada": 90.0, "bob": 90.0, "cy": 1.0}) == "cy"
    print("host pinned cy: the decorator overrides audio entirely, detection keeps running beneath")
    pinned.pin(None)
    meeting.speaker_policy = speaker_policy

    # --- 6. SFU routing plan and per-subscriber layer selection -----------
    plan = meeting.routing_plan()
    assert plan.topology == "SFU"
    ada_up = plan.uplink_kbps["ada"]
    assert ada_up == MediaStream("ada", StreamKind.CAMERA).publish_kbps + Quality.LOW.kbps, ada_up
    cy_subs = plan.for_subscriber("cy")
    assert plan.downlink_kbps["cy"] <= cy.downlink_kbps, (plan.downlink_kbps["cy"], cy.downlink_kbps)
    screen_sub = next(s for s in cy_subs if s.stream_id.endswith("screen"))
    assert screen_sub.quality is Quality.HIGH, "the screen share outranks camera tiles"
    cy_view_of_bob = next(s for s in cy_subs if s.stream_id == "bob:camera")
    ada_view_of_bob = next(s for s in plan.for_subscriber("ada") if s.stream_id == "bob:camera")
    assert cy_view_of_bob.quality is Quality.LOW and ada_view_of_bob.quality is Quality.HIGH
    print(f"SFU: ada uploads {ada_up} kbps once regardless of audience; cy receives "
          f"{plan.downlink_kbps['cy']} kbps within its {cy.downlink_kbps} budget")
    print(f"  same publisher, two layers: ada sees bob:camera at {ada_view_of_bob.quality.name}, "
          f"cy at {cy_view_of_bob.quality.name}")
    print(f"  cy's subscriptions: {[(s.stream_id, s.quality.name) for s in cy_subs]}")

    # --- 7. the same roster under three topologies, at two sizes ----------
    def plan_for(size: int, router: MediaRouter) -> RoutingPlan:
        """Everyone on camera and unmuted, generous downlink, so topology is the only variable."""
        room = Meeting(f"cmp-{size}", host_id="p0", waiting_room=False, capacity=size,
                       router=router, clock=FakeClock())
        for index in range(size):
            person = Participant(f"p{index}", f"P{index}", downlink_kbps=100_000)
            room.join(person)
            if index == 0:
                room.start("p0")
            room.unmute(person.id, person.id)
            room.set_video(person.id, True)
        return room.routing_plan()

    sfu_small, sfu_large = plan_for(3, SfuRouter(8)), plan_for(8, SfuRouter(8))
    mesh_small, mesh_large = plan_for(3, MeshRouter()), plan_for(8, MeshRouter())
    mcu_large = plan_for(8, McuRouter())

    assert sfu_small.uplink_kbps["p1"] == sfu_large.uplink_kbps["p1"], "SFU uplink is flat in N"
    assert mesh_large.uplink_kbps["p1"] == 7 * (mesh_small.uplink_kbps["p1"] // 2), "mesh is O(N)"
    assert mesh_large.uplink_kbps["p1"] > sfu_large.uplink_kbps["p1"], "mesh loses by 8 people"
    assert mcu_large.server_mix_units == 16 and sfu_large.server_mix_units == 0
    assert max(mcu_large.downlink_kbps.values()) == Quality.MEDIUM.kbps, "one composited stream"
    for label, small, large in (("SFU", sfu_small, sfu_large), ("MESH", mesh_small, mesh_large)):
        print(f"  {label:<5} publisher uplink at 3 people {small.uplink_kbps['p1']:>5} kbps, "
              f"at 8 people {large.uplink_kbps['p1']:>5} kbps")
    print(f"  MCU   publisher uplink {mcu_large.uplink_kbps['p1']} kbps, every client receives "
          f"{max(mcu_large.downlink_kbps.values())} kbps, server mixes "
          f"{mcu_large.server_mix_units} streams")

    # --- 8. capacity and locking ------------------------------------------
    meeting.lock("ada")
    try:
        meeting.join(Participant("eve", "Eve"))
        raise AssertionError("a locked meeting must refuse joins")
    except MeetingError as exc:
        print(f"locked meeting: {exc}")
    meeting.unlock("ada")

    # --- 9. host leaving reassigns rather than orphaning -------------------
    meeting.leave("ada")
    assert meeting.host_id == "bob" and meeting._require_participant("bob").role is Role.HOST
    assert log.count("host_reassigned") == 1
    print(f"host left: {meeting.host_id} promoted automatically (was co_host), meeting survives")

    # --- 10. invalid transitions ------------------------------------------
    meeting.end("bob")
    assert meeting.state is MeetingState.ENDED and meeting.roster == []
    try:
        meeting.end("bob")
        raise AssertionError("ending twice must fail")
    except InvalidTransitionError as exc:
        print(f"terminal state is terminal: {type(exc).__name__}: {exc}")
    try:
        meeting.join(Participant("late", "Late"))
        raise AssertionError("joining an ended meeting must fail")
    except InvalidTransitionError:
        pass

    # --- 11. concurrent admits must respect capacity exactly --------------
    race = Meeting("m-99", host_id="host", capacity=4, clock=FakeClock())
    race.join(Participant("host", "Host"))
    race.start("host")
    guests = [Participant(f"g{i}", f"G{i}") for i in range(12)]
    for guest in guests:
        race.join(guest)
    admitted: list[str] = []
    admit_lock = threading.Lock()

    def admitter(ids: Iterable[str]) -> None:
        for user_id in ids:
            try:
                race.admit("host", user_id)
            except (MeetingFullError, UnknownParticipantError):
                continue
            with admit_lock:
                admitted.append(user_id)

    threads = [threading.Thread(target=admitter, args=([g.id for g in guests],)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(admitted) == 3, len(admitted)  # capacity 4, host already inside
    assert len(set(admitted)) == 3, "nobody may be admitted twice"
    assert len(race.roster) == 4
    print(f"4 threads racing to admit 12 guests into a 4-seat meeting: exactly "
          f"{len(admitted)} admitted, roster {len(race.roster)}/{race.capacity}")

    print(f"event log recorded {len(log.events)} meeting events")
    print("all video conferencing invariants hold")


if __name__ == "__main__":
    demo()
