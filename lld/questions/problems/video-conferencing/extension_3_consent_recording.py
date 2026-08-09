"""Extension 3 — recording under per-participant, per-jurisdiction consent.

What it adds
------------
`ConsentLedger`, `RecordingSession` and `ConsentAwareRecorder` (a `MeetingListener`). Recording
stops being "flip a bit and capture everything" and becomes a promise the system can actually
keep: the recorder captures a stream only while a **valid, currently-held** consent covers that
stream's owner, and it can prove after the fact which seconds of which track were captured and
under which legal basis.

Three facts the core model does not have an opinion about, and this extension must:

* consent is **per participant**;
* the required consent *rule* is **per jurisdiction** (all-party vs one-party vs opt-out);
* time flows, so a participant who joins at t=40 has not consented to what happened at t=10, and
  a participant who revokes at t=80 cannot un-record t=0..80.

Client-contract delta
---------------------
This is the tier that renegotiates the contract, in three visible ways.

1. **`Permission.RECORD` is necessary but no longer sufficient.** In the core, a role holding
   RECORD can record. Here, `RecordingSession.start()` also demands that the jurisdiction's rule
   be satisfied by the *current* roster. A host with RECORD gets `ConsentRequiredError` in an
   all-party jurisdiction until every present participant has granted. Callers that assumed
   "permission check passed => recording started" must handle the new error.

2. **The recording is no longer a single blob; it is a set of per-participant intervals.**
   `RecordingSession.segments()` returns closed-open `[start, end)` intervals per user, and
   `manifest()` reports total captured seconds per user. There is no single "recording duration"
   that describes everyone, because two people in the same recording were legitimately captured
   for different windows.

3. **Revocation is forward-only, and the API says so.** `revoke()` closes the open interval at
   `now` and refuses to touch the past. The one thing it *can* do about the past is refuse to
   publish: `RecordingSession.export()` takes a `redact` set and omits those users' segments from
   the exported artefact while leaving the manifest's audit trail intact. So a revoker gets
   "you will not appear in the file that ships", not the lie of "it never happened".

The recorder installs via `Meeting.add_listener()` and reads state through public accessors; no
core class is modified or subclassed.

The tension
-----------
A recording is a *durable* artefact; consent is a *revocable* permission. The two cannot both be
absolute. If consent is truly authoritative over the whole artefact, then a single revoker at
minute 59 destroys an hour of other people's lawfully captured work — consent becomes a veto over
other people's data. If durability is truly authoritative, consent is decorative: "you may
withdraw" means nothing once bytes exist.

The resolution here: **consent governs capture and distribution; it does not govern history.**
Concretely — capture is gated at write time (nothing enters the artefact without a live consent),
revocation stops future capture immediately and never rewrites past segments, and the escape
hatch for the past is redaction at export, which removes a person from what ships while the
manifest still records that they were captured and later revoked. That last part is deliberate:
deleting the audit trail too would make the system unable to answer "were you recorded?", which
is the one question a revoker most deserves a true answer to. The cost we accept is that a
revoker's bytes exist on disk after revocation until export; we make that honest rather than
hiding it, because pretending otherwise is the failure mode that actually harms people.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Mapping, Sequence

from solution import (
    EventLog,
    Meeting,
    MeetingError,
    MeetingListener,
    Participant,
    Permission,
    Role,
    SfuRouter,
    StreamKind,
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ConsentError(MeetingError):
    """Base class for consent failures."""


class ConsentRequiredError(ConsentError):
    """Raised when the jurisdiction's rule is not satisfied by the current roster."""

    def __init__(self, jurisdiction: str, missing: Sequence[str]) -> None:
        super().__init__(f"{jurisdiction}: missing consent from {sorted(missing)}")
        self.jurisdiction = jurisdiction
        self.missing = tuple(sorted(missing))


class RecordingStateError(ConsentError):
    """Raised when a recording is started twice or stopped when not running."""


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


class ConsentState(Enum):
    UNKNOWN = "unknown"   # never asked, or asked and not answered
    GRANTED = "granted"
    DENIED = "denied"     # explicitly refused
    REVOKED = "revoked"   # granted once, withdrawn since


@dataclass(frozen=True, slots=True)
class ConsentEvent:
    """One immutable fact: at `at`, `user_id` moved to `state`. The ledger is append-only."""

    at: float
    user_id: str
    state: ConsentState


class ConsentLedger:
    """Append-only history of every consent decision, queryable at any point in time.

    Append-only is the whole design. A mutable `dict[str, bool]` cannot answer "was this person
    consenting at t=40?", and that question is the only one the recorder actually needs.
    """

    def __init__(self) -> None:
        self._events: list[ConsentEvent] = []

    def record(self, user_id: str, state: ConsentState, at: float) -> ConsentEvent:
        event = ConsentEvent(at, user_id, state)
        self._events.append(event)
        return event

    def state_at(self, user_id: str, at: float) -> ConsentState:
        latest = ConsentState.UNKNOWN
        for event in self._events:
            if event.user_id == user_id and event.at <= at:
                latest = event.state
        return latest

    def current(self, user_id: str) -> ConsentState:
        return self.state_at(user_id, float("inf"))

    def history(self, user_id: str) -> tuple[ConsentEvent, ...]:
        return tuple(e for e in self._events if e.user_id == user_id)

    def __len__(self) -> int:
        return len(self._events)


# ---------------------------------------------------------------------------
# Jurisdiction rules — the strategy seam this extension adds
# ---------------------------------------------------------------------------


class JurisdictionRule:
    """Decides whether recording may run, given who is present and what they have said.

    Deliberately a small object rather than an enum flag: the three real-world regimes disagree
    about the *default* for someone who has said nothing, and that is a policy, not a boolean.
    """

    name = "generic"

    def blockers(self, present: Sequence[str], ledger: ConsentLedger,
                 recorder_id: str) -> tuple[str, ...]:
        raise NotImplementedError

    def may_capture(self, user_id: str, ledger: ConsentLedger, at: float) -> bool:
        raise NotImplementedError


class AllPartyConsent(JurisdictionRule):
    """Two-party/all-party states: every present participant must have affirmatively granted."""

    name = "all_party"

    def blockers(self, present: Sequence[str], ledger: ConsentLedger,
                 recorder_id: str) -> tuple[str, ...]:
        return tuple(u for u in present if ledger.current(u) is not ConsentState.GRANTED)

    def may_capture(self, user_id: str, ledger: ConsentLedger, at: float) -> bool:
        return ledger.state_at(user_id, at) is ConsentState.GRANTED


class OnePartyConsent(JurisdictionRule):
    """One-party states: the recorder's own consent authorises the recording as a whole.

    Capture is still per participant, because a product that legally *may* record everyone should
    still honour an individual's explicit "no". Legality is the floor, not the ceiling.
    """

    name = "one_party"

    def blockers(self, present: Sequence[str], ledger: ConsentLedger,
                 recorder_id: str) -> tuple[str, ...]:
        return () if ledger.current(recorder_id) is ConsentState.GRANTED else (recorder_id,)

    def may_capture(self, user_id: str, ledger: ConsentLedger, at: float) -> bool:
        return ledger.state_at(user_id, at) not in (ConsentState.DENIED, ConsentState.REVOKED)


class NoticeAndOptOut(JurisdictionRule):
    """Notice-based regimes: silence is acquiescence once notice is given, but an explicit
    objection is binding and takes effect at the instant it is made."""

    name = "notice_opt_out"

    def blockers(self, present: Sequence[str], ledger: ConsentLedger,
                 recorder_id: str) -> tuple[str, ...]:
        return ()

    def may_capture(self, user_id: str, ledger: ConsentLedger, at: float) -> bool:
        return ledger.state_at(user_id, at) not in (ConsentState.DENIED, ConsentState.REVOKED)


# ---------------------------------------------------------------------------
# The recording artefact
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Segment:
    """A closed-open interval `[start, end)` of one user's media that was actually captured."""

    user_id: str
    kind: StreamKind
    start: float
    end: float | None = None

    @property
    def closed(self) -> bool:
        return self.end is not None

    def duration(self, now: float | None = None) -> float:
        finish = self.end if self.end is not None else (now if now is not None else self.start)
        return max(0.0, finish - self.start)

    def covers(self, at: float) -> bool:
        return self.start <= at < (self.end if self.end is not None else float("inf"))


@dataclass(frozen=True, slots=True)
class RecordingManifest:
    """What the artefact actually contains, plus why. Survives redaction on purpose."""

    meeting_id: str
    jurisdiction: str
    started_at: float
    ended_at: float | None
    captured_seconds: Mapping[str, float]
    segments: tuple[Segment, ...]
    redacted: tuple[str, ...] = ()
    never_captured: tuple[str, ...] = ()

    def covered(self, user_id: str, at: float) -> bool:
        return any(s.user_id == user_id and s.covers(at) for s in self.segments)


@dataclass(frozen=True, slots=True)
class Export:
    """The artefact as it ships: redacted users' media is gone, the audit trail is not."""

    manifest: RecordingManifest
    tracks: Mapping[str, tuple[tuple[float, float], ...]]

    def has_track(self, user_id: str) -> bool:
        return user_id in self.tracks


class RecordingSession:
    """A running recording: opens a segment when capture becomes lawful, closes it when it stops.

    The invariant, stated once and enforced in one place (`_sync`): at any instant, user U has an
    open segment if and only if U is present in the meeting AND the jurisdiction rule permits
    capturing U at that instant. Every public method just moves time forward and re-syncs.
    """

    def __init__(self, meeting: Meeting, rule: JurisdictionRule, ledger: ConsentLedger,
                 clock: Callable[[], float]) -> None:
        self._meeting = meeting
        self._rule = rule
        self._ledger = ledger
        self._clock = clock
        self._segments: list[Segment] = []
        self._open: dict[tuple[str, StreamKind], Segment] = {}
        self._started_at: float | None = None
        self._ended_at: float | None = None
        self._seen: set[str] = set()

    # -- lifecycle ----------------------------------------------------------

    @property
    def running(self) -> bool:
        return self._started_at is not None and self._ended_at is None

    def start(self, actor_id: str) -> float:
        if self.running:
            raise RecordingStateError("recording already running")
        if self._ended_at is not None:
            raise RecordingStateError("a stopped recording cannot be restarted")
        # Core permission first: the role table still decides *who may ask*.
        self._meeting._require(actor_id, Permission.RECORD)
        present = [p.id for p in self._meeting.roster]
        missing = self._rule.blockers(present, self._ledger, actor_id)
        if missing:
            raise ConsentRequiredError(self._rule.name, missing)
        now = self._clock()
        self._started_at = now
        self._sync(now)
        return now

    def stop(self, actor_id: str) -> float:
        if not self.running:
            raise RecordingStateError("no recording is running")
        self._meeting._require(actor_id, Permission.RECORD)
        now = self._clock()
        for segment in self._open.values():
            segment.end = now
        self._open.clear()
        self._ended_at = now
        return now

    # -- the clock ticks ----------------------------------------------------

    def tick(self) -> float:
        """Advance to now and reconcile capture with consent and presence. Idempotent."""
        now = self._clock()
        if self.running:
            self._sync(now)
        return now

    def _sync(self, now: float) -> None:
        roster = {p.id: p for p in self._meeting.roster}
        self._seen.update(roster)
        wanted: set[tuple[str, StreamKind]] = set()
        for user_id, participant in roster.items():
            if not self._rule.may_capture(user_id, self._ledger, now):
                continue
            for stream in participant.streams():
                wanted.add((user_id, stream.kind))
        for key in list(self._open):
            if key not in wanted:
                self._open.pop(key).end = now  # forward-only: we close, we never rewrite
        for key in sorted(wanted, key=lambda k: (k[0], k[1].value)):
            if key not in self._open:
                segment = Segment(key[0], key[1], now)
                self._open[key] = segment
                self._segments.append(segment)

    # -- consent transitions ------------------------------------------------

    def grant(self, user_id: str) -> float:
        now = self._clock()
        self._ledger.record(user_id, ConsentState.GRANTED, now)
        if self.running:
            self._sync(now)
        return now

    def deny(self, user_id: str) -> float:
        now = self._clock()
        self._ledger.record(user_id, ConsentState.DENIED, now)
        if self.running:
            self._sync(now)
        return now

    def revoke(self, user_id: str) -> float:
        """Stops future capture at `now`. Explicitly does not, and cannot, erase the past."""
        now = self._clock()
        self._ledger.record(user_id, ConsentState.REVOKED, now)
        if self.running:
            self._sync(now)
        return now

    # -- the artefact -------------------------------------------------------

    def segments(self, user_id: str | None = None) -> tuple[Segment, ...]:
        return tuple(s for s in self._segments if user_id is None or s.user_id == user_id)

    def captured_seconds(self, user_id: str) -> float:
        now = self._clock() if self.running else (self._ended_at or 0.0)
        return sum(s.duration(now) for s in self._segments if s.user_id == user_id)

    def manifest(self, *, redacted: Sequence[str] = ()) -> RecordingManifest:
        if self._started_at is None:
            raise RecordingStateError("recording never started")
        users = sorted({s.user_id for s in self._segments})
        never = tuple(sorted(self._seen - set(users)))
        return RecordingManifest(
            meeting_id=self._meeting.id,
            jurisdiction=self._rule.name,
            started_at=self._started_at,
            ended_at=self._ended_at,
            captured_seconds={u: self.captured_seconds(u) for u in users},
            segments=tuple(self._segments),
            redacted=tuple(sorted(redacted)),
            never_captured=never,
        )

    def export(self, *, redact: Sequence[str] = ()) -> Export:
        """Ship the artefact. Redacted users lose their media; the manifest keeps the record."""
        if self.running:
            raise RecordingStateError("stop the recording before exporting")
        blocked = set(redact)
        manifest = self.manifest(redacted=sorted(blocked))
        tracks: dict[str, tuple[tuple[float, float], ...]] = {}
        for segment in self._segments:
            if segment.user_id in blocked or segment.end is None:
                continue
            tracks.setdefault(segment.user_id, ())
            tracks[segment.user_id] += ((segment.start, segment.end),)
        return Export(manifest, tracks)


class ConsentAwareRecorder(MeetingListener):
    """Observer glue: any roster or media change re-syncs the running session.

    Registered with `Meeting.add_listener`, so the core keeps knowing nothing about recording.
    """

    RESYNC_EVENTS = frozenset(
        {"joined", "admitted", "left", "removed", "muted", "unmuted",
         "share_started", "share_stopped", "ended"}
    )

    def __init__(self, session: RecordingSession) -> None:
        self.session = session
        self.seen: list[tuple[str, str]] = []

    def on_event(self, meeting_id: str, event: str, detail: str) -> None:
        self.seen.append((event, detail))
        if event == "ended" and self.session.running:
            for segment in self.session._open.values():
                segment.end = self.session._clock()
            self.session._open.clear()
            self.session._ended_at = self.session._clock()
            return
        if event in self.RESYNC_EVENTS:
            self.session.tick()


class StepClock:
    """Deterministic clock: every read advances by exactly `step`. No sleeps anywhere."""

    def __init__(self, start: float = 0.0, step: float = 10.0) -> None:
        self.now = start
        self.step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value

    def freeze(self) -> float:
        return self.now


def _room(clock: Callable[[], float], *, ids: Sequence[str] = ("ada", "bob", "cy")) -> Meeting:
    meeting = Meeting("rec-1", host_id="ada", waiting_room=False, capacity=10,
                      router=SfuRouter(), clock=clock)
    for index, uid in enumerate(ids):
        person = Participant(uid, uid.title(), downlink_kbps=9000)
        meeting.join(person)
        if index == 0:
            meeting.start(uid)
        meeting.unmute(uid, uid)
        meeting.set_video(uid, True)
    return meeting


def main() -> None:
    # --- 1. all-party: RECORD permission is not enough ---------------------
    clock = StepClock(step=10.0)
    ledger = ConsentLedger()
    meeting = _room(clock)
    session = RecordingSession(meeting, AllPartyConsent(), ledger, clock)
    meeting.add_listener(ConsentAwareRecorder(session))

    assert meeting.policy.allows(Role.HOST, Permission.RECORD) is True
    try:
        session.start("ada")
        raise AssertionError("all-party consent must block a host who merely has RECORD")
    except ConsentRequiredError as exc:
        assert exc.missing == ("ada", "bob", "cy"), exc.missing
        print(f"host holds RECORD but recording refused: {exc}")

    session.grant("ada")
    session.grant("bob")
    try:
        session.start("ada")
        raise AssertionError("two of three is not all-party")
    except ConsentRequiredError as exc:
        assert exc.missing == ("cy",), exc.missing
        print(f"2 of 3 granted, still refused: {exc}")

    session.grant("cy")
    t0 = session.start("ada")
    assert session.running is True
    assert t0 == 60.0, t0
    print(f"all three granted: recording started at t={t0}")

    # --- 2. a mid-recording joiner has consented to nothing that came before
    meeting_ledger_before = len(ledger)
    late = Participant("dot", "Dot", downlink_kbps=9000)
    meeting.join(late)          # listener ticks the session
    meeting.unmute("dot", "dot")
    meeting.set_video("dot", True)
    session.tick()
    assert session.captured_seconds("dot") == 0.0, session.captured_seconds("dot")
    assert session.segments("dot") == (), session.segments("dot")
    join_time = session.grant("dot")
    session.tick()
    dot_segments = session.segments("dot")
    assert len(dot_segments) == 2, [(s.kind.value, s.start) for s in dot_segments]
    assert all(s.start >= join_time for s in dot_segments), \
        [(s.kind.value, s.start) for s in dot_segments]
    assert all(not s.covers(t0) for s in dot_segments), "dot must not appear at the start"
    assert len(ledger) == meeting_ledger_before + 1
    print(f"dot joined mid-recording: 0 captured seconds until granting at t={join_time}; "
          f"first segment starts at t={min(s.start for s in dot_segments)}, never at t={t0}")

    # --- 3. revocation is forward-only ------------------------------------
    session.tick()
    bob_before = session.captured_seconds("bob")
    assert bob_before > 0.0, bob_before
    revoke_at = session.revoke("bob")
    bob_segments = session.segments("bob")
    assert all(s.closed for s in bob_segments), [(s.kind.value, s.start, s.end) for s in bob_segments]
    assert all(s.end == revoke_at for s in bob_segments), \
        [(s.kind.value, s.end) for s in bob_segments]
    assert all(s.covers(t0) for s in bob_segments), "the past is still in the artefact"
    # Two tracks (mic + camera), each open from t0=60 to the revocation at t=160.
    assert revoke_at == 160.0, revoke_at
    frozen = session.captured_seconds("bob")
    assert frozen == 2 * (revoke_at - t0) == 200.0, frozen
    ada_then = session.captured_seconds("ada")
    session.tick()
    session.tick()
    assert session.captured_seconds("bob") == frozen, (frozen, session.captured_seconds("bob"))
    assert session.captured_seconds("ada") > ada_then, "ada is still being captured"
    print(f"bob revoked at t={revoke_at}: his segments closed there and stay closed "
          f"({frozen} captured seconds, unchanged after further ticks) — the past is not erasable")

    # --- 4. leaving stops capture too; the manifest names who was never captured
    meeting.leave("cy")
    session.tick()
    cy_segments = session.segments("cy")
    assert all(s.closed for s in cy_segments), "leaving closes the interval"
    end_at = session.stop("ada")
    assert session.running is False
    manifest = session.manifest()
    assert manifest.jurisdiction == "all_party"
    assert manifest.started_at == t0 and manifest.ended_at == end_at
    assert set(manifest.captured_seconds) == {"ada", "bob", "cy", "dot"}, manifest.captured_seconds
    assert manifest.covered("bob", t0) is True
    assert manifest.covered("bob", end_at - 1) is False
    assert manifest.covered("ada", end_at - 1) is True
    print(f"manifest: per-user captured seconds "
          f"{ {k: round(v, 1) for k, v in sorted(manifest.captured_seconds.items())} } — there is "
          f"no single recording duration, and that is the point")

    # --- 5. export: redaction removes media, never the audit trail ---------
    shipped = session.export(redact=["bob"])
    assert shipped.has_track("bob") is False, list(shipped.tracks)
    assert shipped.has_track("ada") is True
    assert shipped.manifest.redacted == ("bob",), shipped.manifest.redacted
    assert shipped.manifest.captured_seconds["bob"] == frozen, shipped.manifest.captured_seconds
    assert any(s.user_id == "bob" for s in shipped.manifest.segments)
    print(f"export redacting bob: tracks shipped for {sorted(shipped.tracks)}; the manifest still "
          f"records bob was captured for {shipped.manifest.captured_seconds['bob']}s and revoked")

    unredacted = session.export()
    assert unredacted.has_track("bob") is True
    assert sum(len(v) for v in unredacted.tracks.values()) > sum(
        len(v) for v in shipped.tracks.values()
    )
    try:
        session.start("ada")
        raise AssertionError("a stopped recording must not restart into the same artefact")
    except RecordingStateError as exc:
        print(f"artefact is sealed: {exc}")

    # --- 6. one-party jurisdiction: same code, different rule object -------
    clock2 = StepClock(step=10.0)
    ledger2 = ConsentLedger()
    room2 = _room(clock2)
    one = RecordingSession(room2, OnePartyConsent(), ledger2, clock2)
    room2.add_listener(ConsentAwareRecorder(one))
    try:
        one.start("ada")
        raise AssertionError("even one-party needs the recorder's own consent on file")
    except ConsentRequiredError as exc:
        assert exc.missing == ("ada",), exc.missing
    one.grant("ada")
    start2 = one.start("ada")
    one.tick()
    assert one.captured_seconds("bob") > 0.0, "silence is consent under one-party"
    deny_at = one.deny("cy")
    one.tick()
    cy_after = one.segments("cy")
    assert all(s.closed and s.end <= deny_at for s in cy_after), \
        [(s.kind.value, s.start, s.end) for s in cy_after]
    one.stop("ada")
    print(f"one-party: started at t={start2} on the recorder's consent alone; cy's explicit "
          f"objection at t={deny_at} still stopped cy's capture — legality is the floor, not the "
          f"ceiling")

    # --- 7. notice-and-opt-out: nobody blocks the start --------------------
    clock3 = StepClock(step=10.0)
    ledger3 = ConsentLedger()
    room3 = _room(clock3)
    notice = RecordingSession(room3, NoticeAndOptOut(), ledger3, clock3)
    room3.add_listener(ConsentAwareRecorder(notice))
    start3 = notice.start("ada")
    notice.tick()
    assert {s.user_id for s in notice.segments()} == {"ada", "bob", "cy"}
    objected = notice.revoke("cy")
    notice.tick()
    notice.tick()
    notice.stop("ada")
    m3 = notice.manifest()
    assert m3.covered("cy", start3) is True
    assert m3.covered("cy", objected + 1) is False
    assert m3.covered("ada", objected + 1) is True
    print(f"notice regime: capture began at t={start3} for everyone; cy opted out at t={objected} "
          f"and disappears from the artefact from that instant forward, not before")

    # --- 8. the recorder is an observer, not a fork of the core ------------
    log = EventLog()
    clock4 = StepClock(step=5.0)
    ledger4 = ConsentLedger()
    room4 = _room(clock4, ids=("ada", "bob"))
    room4.add_listener(log)
    watcher = ConsentAwareRecorder(
        RecordingSession(room4, NoticeAndOptOut(), ledger4, clock4)
    )
    room4.add_listener(watcher)
    watcher.session.start("ada")
    room4.mute("ada", "bob")
    watcher.session.tick()
    bob_mic = [s for s in watcher.session.segments("bob") if s.kind is StreamKind.MIC]
    assert len(bob_mic) == 1 and bob_mic[0].closed, [(s.start, s.end) for s in bob_mic]
    bob_cam = [s for s in watcher.session.segments("bob") if s.kind is StreamKind.CAMERA]
    assert len(bob_cam) == 1 and not bob_cam[0].closed
    room4.end("ada")
    assert watcher.session.running is False, "ending the meeting seals the recording"
    assert log.count("ended") == 1
    assert ("muted", "bob") in watcher.seen
    print("muting bob closed his mic segment while his camera kept recording; ending the meeting "
          "sealed the artefact through the plain listener seam")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
