"""Extension 2 (Senior): offline downloads with a per-track licence lease.

What it adds
------------
`DownloadCache` — a device-local store of downloaded tracks, each carrying a licence lease
that expires at a wall-clock deadline. `OfflinePlayer` composes the stock `Player` and gates
`play`/`next_track` on connectivity: online, everything is playable; offline, only tracks
with an unexpired lease are. A track that is playable now may not be playable in an hour,
which is new state that interacts with an existing invariant — the queue's cursor.

The interesting part is what happens when the gate says no mid-queue. The queue is not
rewritten (that would destroy the source order the shuffle seam depends on); instead
`OfflinePlayer.next_track` *skips forward* over unplayable tracks, reporting each one to a
`SkipReason` log, and the underlying `PlaybackQueue` cursor lands on the first playable
track. Toggling shuffle afterwards still finds `current`, because nothing was removed.

Client-contract delta
---------------------
Additive on the transport surface, with two new failure modes callers must handle:
  * `play()` and `next_track()` may raise `TrackUnavailableOfflineError` when *every*
    remaining track is unplayable. Previously the only end-of-queue error was
    `QueueExhaustedError`; the new error is a subclass of `StreamingError` but NOT of
    `QueueExhaustedError`, because "the queue ran out" and "your licences lapsed" want
    different UI.
  * `next_track()` may now advance by more than one position. Callers that assumed
    `next_track()` moves the cursor exactly once (e.g. a progress bar counting position in
    the playlist) must read `player.queue.current` rather than incrementing themselves.
`Player`, `PlaybackQueue` and the strategies are untouched; the clock is injected so the
expiry behaviour is deterministic and testable without sleeping.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from solution import (
    TRACKS,
    EmptyQueueError,
    Library,
    ListeningHistory,
    PlaybackListener,
    PlaybackQueue,
    Player,
    QueueExhaustedError,
    RepeatMode,
    RoyaltyMeter,
    SequentialStrategy,
    ShuffleStrategy,
    StreamingError,
    Track,
)


class TrackUnavailableOfflineError(StreamingError):
    """Raised when nothing left in the queue can legally be played on this device."""


class Clock:
    """Injected time source. Real code passes a wall clock; tests drive it by hand."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        self._now += seconds
        return self._now


@dataclass(frozen=True, slots=True)
class Lease:
    """A downloaded track's right to be played offline, and when that right lapses."""

    track_id: str
    expires_at: float
    bytes_on_disk: int

    def valid_at(self, now: float) -> bool:
        return now < self.expires_at


@dataclass(slots=True)
class SkipRecord:
    track_id: str
    reason: str


class DownloadCache:
    """Device-local downloads. Bounded by a byte budget, evicting the soonest-to-expire.

    Eviction order is deliberate: dropping the lease that dies first wastes the least
    remaining listening time, and it keeps the cache's contents stable across a session
    rather than churning whatever was least recently touched.
    """

    def __init__(self, clock: Clock, budget_bytes: int = 10_000) -> None:
        self._clock = clock
        self._budget = budget_bytes
        self._leases: dict[str, Lease] = {}
        self.evicted: list[str] = []

    @property
    def bytes_used(self) -> int:
        return sum(lease.bytes_on_disk for lease in self._leases.values())

    def download(self, track: Track, ttl_s: float, bytes_on_disk: int | None = None) -> Lease:
        size = bytes_on_disk if bytes_on_disk is not None else track.duration_s * 10
        if size > self._budget:
            raise StreamingError(f"{track.track_id!r} alone exceeds the {self._budget}B budget")
        lease = Lease(track.track_id, self._clock.now() + ttl_s, size)
        self._leases[track.track_id] = lease
        self._make_room()
        return lease

    def _make_room(self) -> None:
        # Expired leases are dead weight; reclaim them before evicting anything live.
        self.purge_expired()
        while self.bytes_used > self._budget:
            doomed = min(self._leases.values(), key=lambda l: (l.expires_at, l.track_id))
            del self._leases[doomed.track_id]
            self.evicted.append(doomed.track_id)

    def purge_expired(self) -> list[str]:
        now = self._clock.now()
        dead = [tid for tid, lease in self._leases.items() if not lease.valid_at(now)]
        for tid in dead:
            del self._leases[tid]
        return dead

    def is_playable(self, track_id: str) -> bool:
        lease = self._leases.get(track_id)
        return lease is not None and lease.valid_at(self._clock.now())

    def lease_for(self, track_id: str) -> Lease | None:
        return self._leases.get(track_id)

    def __len__(self) -> int:
        return len(self._leases)


class LicenceGate:
    """The set of track ids whose next playback event is a gate artefact, not a listen."""

    def __init__(self) -> None:
        self._pending: set[str] = set()

    def suppress(self, track_id: str) -> None:
        self._pending.add(track_id)

    def is_suppressed(self, track_id: str) -> bool:
        return track_id in self._pending

    def clear(self) -> None:
        self._pending.clear()


class GateFilter(PlaybackListener):
    """Decorator around any listener: drops events for tracks the licence gate refused.

    Without this, `Player._flush` reports a gated track with `position_s == 0`, which
    `ListeningHistory` faithfully records as a *skip* — and skips are a negative signal about
    the user's taste. A lapsed licence says nothing about taste, so the event must not reach
    the history or the royalty meter at all. Decorating rather than editing `Player` keeps
    the observer fan-out contract intact: listeners still cannot stall or fail the player.
    """

    def __init__(self, inner: PlaybackListener, gate: LicenceGate) -> None:
        self._inner = inner
        self._gate = gate

    def on_play(self, user_id: str, track: Track, seconds_played: int) -> None:
        if self._gate.is_suppressed(track.track_id):
            return
        self._inner.on_play(user_id, track, seconds_played)


@dataclass(slots=True)
class Connectivity:
    """One mutable flag, so the demo can pull the network out from under playback."""

    online: bool = True


class OfflinePlayer:
    """Wraps a `Player`, gating transport on licence availability. Composition, not a subclass.

    Subclassing `Player` would mean overriding `play`/`next_track` while relying on their
    lock, and the base class's lock is private. Wrapping keeps every base invariant intact:
    all state changes still go through the real `Player`, which still holds its own lock.
    """

    def __init__(
        self,
        player: Player,
        queue: PlaybackQueue,
        cache: DownloadCache,
        connectivity: Connectivity,
        gate: LicenceGate | None = None,
        on_skip: Callable[[SkipRecord], None] | None = None,
    ) -> None:
        self._player = player
        self._queue = queue
        self._cache = cache
        self._net = connectivity
        self._gate = gate or LicenceGate()
        self.skips: list[SkipRecord] = []
        self._on_skip = on_skip

    @property
    def player(self) -> Player:
        return self._player

    @property
    def queue(self) -> PlaybackQueue:
        return self._queue

    def playable(self, track_id: str) -> bool:
        return self._net.online or self._cache.is_playable(track_id)

    def _record_skip(self, track_id: str) -> None:
        lease = self._cache.lease_for(track_id)
        reason = "not downloaded" if lease is None else "licence expired"
        record = SkipRecord(track_id, reason)
        self.skips.append(record)
        # The player may already have this track loaded as "now playing"; make sure the
        # zero-second event it is about to emit never reaches the real listeners.
        self._gate.suppress(track_id)
        if self._on_skip is not None:
            self._on_skip(record)

    def play(self) -> Track:
        current = self._queue.current
        if current is None:
            raise EmptyQueueError("nothing loaded")
        if self.playable(current):
            return self._player.play()
        # Nothing has been reported yet, so this is a forward search, not a re-entry.
        self._record_skip(current)
        return self.next_track()

    def next_track(self) -> Track:
        """Advance past anything unplayable, logging each hop, until something plays."""
        while True:
            try:
                track = self._player.next_track()
            except QueueExhaustedError as exc:
                if self.skips:
                    raise TrackUnavailableOfflineError(
                        f"no playable track left offline; skipped "
                        f"{[s.track_id for s in self.skips]}"
                    ) from exc
                raise
            finally:
                # next_track() flushed whatever was loaded, including any gated track, so
                # the suppression has done its job and must not linger into a real listen.
                self._gate.clear()
            if self.playable(track.track_id):
                return track
            self._record_skip(track.track_id)

    # Everything else is the base player's job, verbatim.
    def progress(self, seconds: int) -> int:
        return self._player.progress(seconds)

    def stop(self) -> None:
        self._player.stop()


def main() -> None:
    clock = Clock(now=1_000.0)
    library = Library(TRACKS)
    net = Connectivity(online=True)
    cache = DownloadCache(clock, budget_bytes=6_500)

    # --- download three jazz tracks with different licence lengths ------------
    cache.download(library.get("t1"), ttl_s=3_600, bytes_on_disk=2_000)   # 1h
    cache.download(library.get("t2"), ttl_s=60, bytes_on_disk=2_000)      # 1min
    cache.download(library.get("t3"), ttl_s=7_200, bytes_on_disk=2_000)   # 2h
    assert len(cache) == 3 and cache.bytes_used == 6_000, (len(cache), cache.bytes_used)
    assert cache.evicted == [], cache.evicted
    print(f"downloaded 3 tracks, {cache.bytes_used}B of 6500B budget used")

    # --- the byte budget evicts the soonest-to-expire lease -------------------
    cache.download(library.get("t4"), ttl_s=7_200, bytes_on_disk=2_000)
    assert cache.evicted == ["t2"], cache.evicted
    assert not cache.is_playable("t2") and cache.is_playable("t4"), "t2 was the shortest lease"
    print("budget exceeded: evicted t2 (shortest remaining licence), kept t1/t3/t4")

    # --- re-download t2 with a short lease so we can watch it lapse -----------
    cache.download(library.get("t2"), ttl_s=300, bytes_on_disk=500)
    assert cache.is_playable("t2"), "just downloaded"
    assert len(cache) == 4 and cache.evicted == ["t2"], (len(cache), cache.evicted)
    assert cache.bytes_used == 6_500, cache.bytes_used

    queue = PlaybackQueue(SequentialStrategy(), repeat=RepeatMode.OFF)
    queue.load(["t1", "t2", "t3", "t5", "t4"])
    history, royalties = ListeningHistory(), RoyaltyMeter()
    gate = LicenceGate()
    base = Player("u-1", library, queue)
    base.subscribe(GateFilter(history, gate))
    base.subscribe(GateFilter(royalties, gate))
    offline = OfflinePlayer(base, queue, cache, net, gate)

    # --- online: t5 was never downloaded, and online that is irrelevant -------
    assert offline.playable("t5") is True, "online means everything plays"
    net.online = False
    assert offline.playable("t5") is False, "offline and undownloaded"
    net.online = True

    track = offline.play()
    assert track.track_id == "t1", track
    offline.progress(200)
    assert offline.next_track().track_id == "t2", "online, no skipping"
    assert history.plays["t1"] == 1, history.plays
    print("online playback is unchanged: t1 -> t2, no skips logged")
    assert offline.skips == [], offline.skips

    # --- go offline; t2's lease is still alive -------------------------------
    net.online = False
    offline.progress(180)
    assert offline.next_track().track_id == "t3", "t3 has a 2h lease"
    assert offline.skips == [], offline.skips
    print("network dropped mid-queue; t3 still plays on its 2h licence")

    # --- time passes: t2's 5min lease and t1's 1h lease both lapse ------------
    clock.advance(3_700)
    assert cache.is_playable("t3") and not cache.is_playable("t1"), "t1's hour is up"
    assert not cache.is_playable("t2"), "t2's 5 minutes are long gone"
    expired = cache.purge_expired()
    assert sorted(expired) == ["t1", "t2"], expired
    print(f"an hour later: leases lapsed for {sorted(expired)}, t3/t4 survive")

    # --- next_track skips t5 (never downloaded) and lands on t4 ---------------
    offline.progress(160)
    landed = offline.next_track()
    assert landed.track_id == "t4", landed
    assert [s.track_id for s in offline.skips] == ["t5"], offline.skips
    assert offline.skips[0].reason == "not downloaded", offline.skips[0]
    assert queue.current == "t4", queue.current
    print(f"skipped t5 ({offline.skips[0].reason}) and landed on {landed.title!r}")

    # --- the skip did not corrupt the source order ---------------------------
    assert history.plays["t5"] == 0 and history.skips["t5"] == 0, "a gated track is not a listen"
    playing = queue.current
    queue.set_strategy(ShuffleStrategy(seed=42))
    assert queue.current == playing, (queue.current, playing)
    assert len(queue) == 5, "gating never removed a track from the queue"
    queue.set_strategy(SequentialStrategy())
    assert queue.current == playing, (queue.current, playing)
    print("shuffle toggled after an offline skip: cursor held, all 5 source tracks intact")

    # --- everything remaining is unplayable: a distinct, catchable failure -----
    queue2 = PlaybackQueue(SequentialStrategy())
    queue2.load(["t3", "t5", "t6"])
    base2 = Player("u-2", library, queue2)
    offline2 = OfflinePlayer(base2, queue2, cache, net)
    assert offline2.play().track_id == "t3", "t3 is still licensed"
    offline2.progress(160)
    try:
        offline2.next_track()
        raise AssertionError("t5 and t6 are both unplayable offline")
    except TrackUnavailableOfflineError as exc:
        assert not isinstance(exc, QueueExhaustedError), "licence lapse != queue exhaustion"
        assert [s.track_id for s in offline2.skips] == ["t5", "t6"], offline2.skips
        print(f"all remaining tracks gated: {exc}")

    # --- an empty download cache offline fails on the very first track --------
    queue3 = PlaybackQueue(SequentialStrategy())
    queue3.load(["t5", "t6"])
    offline3 = OfflinePlayer(Player("u-3", library, queue3), queue3, cache, net)
    try:
        offline3.play()
        raise AssertionError("nothing in this queue is downloaded")
    except TrackUnavailableOfflineError:
        assert [s.track_id for s in offline3.skips] == ["t5", "t6"], offline3.skips
        print("play() on a fully-gated queue fails immediately, logging both skips")

    # --- back online, the same queue plays through ----------------------------
    net.online = True
    offline3.stop()  # the gated search left the player mid-transport; reset it first
    queue3.load(["t5", "t6"])
    assert offline3.play().track_id == "t5", "connectivity restores everything"
    print("reconnected: the same queue that was fully gated now plays from t5")

    # --- a track too big for the whole budget is refused, not silently dropped -
    try:
        cache.download(library.get("t5"), ttl_s=60, bytes_on_disk=99_999)
        raise AssertionError("oversized download must be refused")
    except StreamingError as exc:
        assert not isinstance(exc, TrackUnavailableOfflineError), exc
        print(f"oversized download refused: {exc}")

    assert royalties.seconds["Miles Davis"] == 540, royalties.seconds
    assert royalties.seconds["Debussy"] == 0, "a gated track accrues no royalty"
    print("extension 2 ok")


if __name__ == "__main__":
    main()
