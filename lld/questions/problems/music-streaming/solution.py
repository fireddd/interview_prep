"""Music Streaming (Spotify) — library browsing, playlists, and a playback queue.

Central abstraction: `PlaybackQueue`, which separates the *source* of tracks (a playlist or album)
from the *order* they are played in. Order is a `QueueStrategy` (sequential or seeded shuffle) and
what happens at the end is a `RepeatMode`, so shuffle-with-repeat-one is a composition, not a
special case. `Player` drives the queue and reports events to a listening-history observer.

Patterns: Strategy (QueueStrategy, Recommender), State machine (PlayerState), Observer
(PlaybackListener), Iterator-style cursor over the ordered track list.
"""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class StreamingError(Exception):
    """Base class for playback and library failures."""


class TrackNotFoundError(StreamingError):
    """Raised when a track id is not in the library."""


class EmptyQueueError(StreamingError):
    """Raised when playback is requested with nothing queued."""


class QueueExhaustedError(StreamingError):
    """Raised when advancing past the last track with repeat off."""


class PlaybackStateError(StreamingError):
    """Raised on an illegal player transition, e.g. resuming something that was never playing."""


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Track:
    track_id: str
    title: str
    artist: str
    album: str
    genre: str
    duration_s: int


class Library:
    """Read-mostly catalog with the three indexes a browse screen actually needs."""

    def __init__(self, tracks: Iterable[Track] = ()) -> None:
        self._tracks: dict[str, Track] = {}
        self._by_artist: dict[str, list[str]] = defaultdict(list)
        self._by_genre: dict[str, list[str]] = defaultdict(list)
        for track in tracks:
            self.add(track)

    def add(self, track: Track) -> Track:
        self._tracks[track.track_id] = track
        self._by_artist[track.artist].append(track.track_id)
        self._by_genre[track.genre].append(track.track_id)
        return track

    def get(self, track_id: str) -> Track:
        try:
            return self._tracks[track_id]
        except KeyError:
            raise TrackNotFoundError(f"no track {track_id!r}") from None

    def by_artist(self, artist: str) -> list[Track]:
        return [self._tracks[t] for t in self._by_artist.get(artist, ())]

    def by_genre(self, genre: str) -> list[Track]:
        return [self._tracks[t] for t in self._by_genre.get(genre, ())]

    def search(self, term: str) -> list[Track]:
        needle = term.lower()
        return [
            t for t in self._tracks.values()
            if needle in t.title.lower() or needle in t.artist.lower() or needle in t.album.lower()
        ]

    def __len__(self) -> int:
        return len(self._tracks)


class Playlist:
    """An ordered, user-owned list of track ids. Deliberately not a set: duplicates are legal."""

    def __init__(self, playlist_id: str, name: str, owner: str) -> None:
        self.playlist_id = playlist_id
        self.name = name
        self.owner = owner
        self._track_ids: list[str] = []

    def add(self, track_id: str, position: int | None = None) -> None:
        if position is None:
            self._track_ids.append(track_id)
        else:
            self._track_ids.insert(position, track_id)

    def remove(self, track_id: str) -> bool:
        if track_id in self._track_ids:
            self._track_ids.remove(track_id)
            return True
        return False

    @property
    def track_ids(self) -> list[str]:
        return list(self._track_ids)

    def __len__(self) -> int:
        return len(self._track_ids)


# ---------------------------------------------------------------------------
# Queue ordering (Strategy) and repeat behaviour
# ---------------------------------------------------------------------------


class QueueStrategy(ABC):
    """Turns a source track list into the order it will actually be played in."""

    @abstractmethod
    def order(self, track_ids: Sequence[str]) -> list[str]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class SequentialStrategy(QueueStrategy):
    def order(self, track_ids: Sequence[str]) -> list[str]:
        return list(track_ids)


class ShuffleStrategy(QueueStrategy):
    """Seeded so a session is reproducible: same seed, same shuffle, every time."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)

    def order(self, track_ids: Sequence[str]) -> list[str]:
        shuffled = list(track_ids)
        self._rng.shuffle(shuffled)
        return shuffled


class RepeatMode(Enum):
    OFF = "off"
    ONE = "one"    # the current track repeats forever until the user moves on
    ALL = "all"    # the queue wraps around


# ---------------------------------------------------------------------------
# Playback queue
# ---------------------------------------------------------------------------


class PlaybackQueue:
    """The ordered track list plus a cursor, an up-next override, and repeat semantics.

    Separating `_source` (what the user chose) from `_order` (how it will be played) is what
    makes toggling shuffle mid-session cheap and non-destructive: re-order, then re-find the
    currently playing track so it does not restart.
    """

    def __init__(self, strategy: QueueStrategy | None = None, repeat: RepeatMode = RepeatMode.OFF) -> None:
        self._source: list[str] = []
        self._order: list[str] = []
        self._cursor: int = -1
        self._up_next: list[str] = []
        self._strategy: QueueStrategy = strategy or SequentialStrategy()
        self.repeat = repeat

    # -- loading -----------------------------------------------------------
    def load(self, track_ids: Sequence[str]) -> None:
        if not track_ids:
            raise EmptyQueueError("cannot load an empty track list")
        self._source = list(track_ids)
        self._order = self._strategy.order(self._source)
        self._cursor = 0
        self._up_next.clear()

    def set_strategy(self, strategy: QueueStrategy) -> None:
        """Toggle shuffle without losing your place in the song you are listening to."""
        current = self.current
        self._strategy = strategy
        self._order = strategy.order(self._source)
        self._cursor = self._order.index(current) if current else -1

    def enqueue_next(self, track_id: str) -> None:
        """'Play next' — jumps the ordering entirely, ahead of whatever the strategy decided."""
        self._up_next.append(track_id)

    # -- cursor ------------------------------------------------------------
    @property
    def current(self) -> str | None:
        if 0 <= self._cursor < len(self._order):
            return self._order[self._cursor]
        return None

    @property
    def remaining(self) -> int:
        return len(self._up_next) + max(0, len(self._order) - self._cursor - 1)

    def upcoming(self, count: int = 3) -> list[str]:
        return (self._up_next + self._order[self._cursor + 1 :])[:count]

    def advance(self) -> str:
        """Next track, honouring 'play next' first, then repeat mode."""
        if not self._order:
            raise EmptyQueueError("queue is empty")
        if self.repeat is RepeatMode.ONE and self.current is not None:
            return self.current
        if self._up_next:
            track_id = self._up_next.pop(0)
            # Splice it in so 'previous' still works and the cursor stays meaningful.
            self._order.insert(self._cursor + 1, track_id)
            self._cursor += 1
            return track_id
        if self._cursor + 1 < len(self._order):
            self._cursor += 1
            return self._order[self._cursor]
        if self.repeat is RepeatMode.ALL:
            self._cursor = 0
            return self._order[0]
        raise QueueExhaustedError("end of queue with repeat off")

    def previous(self) -> str:
        if self._cursor <= 0:
            if self.repeat is RepeatMode.ALL and self._order:
                self._cursor = len(self._order) - 1
                return self._order[self._cursor]
            raise QueueExhaustedError("already at the start of the queue")
        self._cursor -= 1
        return self._order[self._cursor]

    def __len__(self) -> int:
        return len(self._order)


# ---------------------------------------------------------------------------
# Observers
# ---------------------------------------------------------------------------


class PlaybackListener(ABC):
    """Reacts to playback events. Must never be able to stall or fail the player."""

    @abstractmethod
    def on_play(self, user_id: str, track: Track, seconds_played: int) -> None: ...


class ListeningHistory(PlaybackListener):
    """Counts plays per track and per artist. Also the feature store for the recommender."""

    def __init__(self, scrobble_threshold: float = 0.5) -> None:
        self.plays: Counter[str] = Counter()
        self.artist_plays: Counter[str] = Counter()
        self.skips: Counter[str] = Counter()
        self._threshold = scrobble_threshold

    def on_play(self, user_id: str, track: Track, seconds_played: int) -> None:
        # A skip is not a play: counting it would poison every recommendation downstream.
        if seconds_played >= track.duration_s * self._threshold:
            self.plays[track.track_id] += 1
            self.artist_plays[track.artist] += 1
        else:
            self.skips[track.track_id] += 1


class RoyaltyMeter(PlaybackListener):
    """Second listener, to prove the fan-out: accrues payable seconds per artist."""

    def __init__(self) -> None:
        self.seconds: Counter[str] = Counter()

    def on_play(self, user_id: str, track: Track, seconds_played: int) -> None:
        self.seconds[track.artist] += seconds_played


# ---------------------------------------------------------------------------
# Recommendation seam
# ---------------------------------------------------------------------------


class Recommender(ABC):
    """The seam an ML model eventually replaces. Same signature, different intelligence."""

    @abstractmethod
    def recommend(self, library: Library, history: ListeningHistory, limit: int) -> list[Track]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class MoreOfTheSameArtistRecommender(Recommender):
    """Content-based: unheard tracks by the artists you play most."""

    def recommend(self, library: Library, history: ListeningHistory, limit: int) -> list[Track]:
        out: list[Track] = []
        for artist, _ in history.artist_plays.most_common():
            for track in library.by_artist(artist):
                if history.plays[track.track_id] == 0 and track not in out:
                    out.append(track)
                if len(out) == limit:
                    return out
        return out


class GenreAffinityRecommender(Recommender):
    """Broader: rank genres by listening share, then surface unheard tracks in the top genre."""

    def recommend(self, library: Library, history: ListeningHistory, limit: int) -> list[Track]:
        genre_score: Counter[str] = Counter()
        for track_id, count in history.plays.items():
            genre_score[library.get(track_id).genre] += count
        out: list[Track] = []
        for genre, _ in genre_score.most_common():
            for track in library.by_genre(genre):
                if history.plays[track.track_id] == 0 and track not in out:
                    out.append(track)
                if len(out) == limit:
                    return out
        return out


# ---------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------


class PlayerState(Enum):
    STOPPED = "stopped"
    PLAYING = "playing"
    PAUSED = "paused"


_LEGAL: dict[PlayerState, frozenset[PlayerState]] = {
    PlayerState.STOPPED: frozenset({PlayerState.PLAYING}),
    PlayerState.PLAYING: frozenset({PlayerState.PAUSED, PlayerState.STOPPED}),
    PlayerState.PAUSED: frozenset({PlayerState.PLAYING, PlayerState.STOPPED}),
}


@dataclass(slots=True)
class NowPlaying:
    track: Track
    position_s: int = 0


class Player:
    """Drives one user's queue and reports what was actually listened to.

    Thread safety: a UI thread issues transport commands while a playback thread reports
    progress, so state, cursor and position are guarded by one lock. The critical sections are
    trivially short, which is why a single lock is the right call rather than finer striping.
    """

    def __init__(self, user_id: str, library: Library, queue: PlaybackQueue) -> None:
        self.user_id = user_id
        self._library = library
        self._queue = queue
        self._state = PlayerState.STOPPED
        self._now: NowPlaying | None = None
        self._listeners: list[PlaybackListener] = []
        self._lock = threading.RLock()

    def subscribe(self, listener: PlaybackListener) -> None:
        self._listeners.append(listener)

    @property
    def state(self) -> PlayerState:
        with self._lock:
            return self._state

    @property
    def now_playing(self) -> NowPlaying | None:
        with self._lock:
            return self._now

    def _transition(self, target: PlayerState) -> None:
        if target not in _LEGAL[self._state]:
            raise PlaybackStateError(f"cannot go from {self._state.value} to {target.value}")
        self._state = target

    def play(self) -> Track:
        with self._lock:
            if self._state is PlayerState.PAUSED and self._now is not None:
                self._transition(PlayerState.PLAYING)
                return self._now.track
            track_id = self._queue.current
            if track_id is None:
                raise EmptyQueueError("nothing loaded")
            self._transition(PlayerState.PLAYING)
            self._now = NowPlaying(self._library.get(track_id))
            return self._now.track

    def pause(self) -> None:
        with self._lock:
            self._transition(PlayerState.PAUSED)

    def stop(self) -> None:
        with self._lock:
            self._flush()
            self._transition(PlayerState.STOPPED)
            self._now = None

    def progress(self, seconds: int) -> int:
        """Simulated playback tick. Real code gets this from the audio pipeline."""
        with self._lock:
            if self._state is not PlayerState.PLAYING or self._now is None:
                raise PlaybackStateError("progress reported while not playing")
            self._now.position_s = min(self._now.track.duration_s, self._now.position_s + seconds)
            return self._now.position_s

    def next_track(self) -> Track:
        """Skip or natural end. Either way the partial listen is reported before moving on."""
        with self._lock:
            self._flush()
            track_id = self._queue.advance()
            self._now = NowPlaying(self._library.get(track_id))
            if self._state is not PlayerState.PLAYING:
                self._state = PlayerState.PLAYING
            return self._now.track

    def previous_track(self) -> Track:
        with self._lock:
            self._flush()
            track_id = self._queue.previous()
            self._now = NowPlaying(self._library.get(track_id))
            self._state = PlayerState.PLAYING
            return self._now.track

    def _flush(self) -> None:
        """Report the finished listen exactly once. Caller must hold the lock."""
        if self._now is None:
            return
        for listener in self._listeners:
            listener.on_play(self.user_id, self._now.track, self._now.position_s)
        self._now = None


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

TRACKS = [
    Track("t1", "Kind of Blue", "Miles Davis", "Kind of Blue", "jazz", 200),
    Track("t2", "So What", "Miles Davis", "Kind of Blue", "jazz", 180),
    Track("t3", "Blue in Green", "Miles Davis", "Kind of Blue", "jazz", 160),
    Track("t4", "Take Five", "Dave Brubeck", "Time Out", "jazz", 220),
    Track("t5", "Clair de Lune", "Debussy", "Suite Bergamasque", "classical", 300),
    Track("t6", "Gymnopedie No 1", "Satie", "Gymnopedies", "classical", 210),
    Track("t7", "Reverie", "Debussy", "Suite Bergamasque", "classical", 240),
]


def demo() -> None:
    library = Library(TRACKS)
    print(f"library: {len(library)} tracks, {len(library.by_genre('jazz'))} jazz, "
          f"{len(library.by_genre('classical'))} classical")

    mix = Playlist("pl-1", "Evening Mix", owner="u-1")
    for track in library.by_genre("jazz"):
        mix.add(track.track_id)
    assert len(mix) == 4, len(mix)
    print(f"playlist {mix.name!r}: {[library.get(t).title for t in mix.track_ids]}")

    # --- sequential playback ----------------------------------------------
    queue = PlaybackQueue(SequentialStrategy(), repeat=RepeatMode.OFF)
    queue.load(mix.track_ids)
    player = Player("u-1", library, queue)
    history, royalties = ListeningHistory(), RoyaltyMeter()
    player.subscribe(history)
    player.subscribe(royalties)

    track = player.play()
    assert player.state is PlayerState.PLAYING and track.track_id == "t1", track
    player.progress(200)
    print(f"playing {track.title!r} by {track.artist}, position {player.now_playing.position_s}s")

    nxt = player.next_track()
    assert nxt.track_id == "t2", nxt
    assert history.plays["t1"] == 1, "a full listen scrobbles"
    print(f"advanced to {nxt.title!r}; t1 counted as a play")

    # --- a skip must not count as a play ----------------------------------
    player.progress(10)
    player.next_track()
    assert history.plays["t2"] == 0 and history.skips["t2"] == 1, (history.plays, history.skips)
    print("skipped t2 after 10s of 180s: recorded as a skip, not a play")

    # --- shuffle mid-session keeps the current track playing ---------------
    playing_now = queue.current
    queue.set_strategy(ShuffleStrategy(seed=42))
    assert queue.current == playing_now, f"shuffle restarted the track: {queue.current} != {playing_now}"
    print(f"toggled shuffle: still on {library.get(queue.current).title!r}, order is now "
          f"{[library.get(t).title for t in queue.upcoming(3)]}")

    # --- 'play next' jumps the ordering ------------------------------------
    queue.enqueue_next("t5")
    assert queue.upcoming(1) == ["t5"], queue.upcoming(1)
    jumped = player.next_track()
    assert jumped.track_id == "t5", jumped
    print(f"'play next' honoured ahead of the shuffle order: {jumped.title!r}")

    # --- repeat ONE holds position ----------------------------------------
    queue.repeat = RepeatMode.ONE
    before = queue.current
    player.progress(300)
    same = player.next_track()
    assert same.track_id == before, (same.track_id, before)
    assert history.plays["t5"] == 1, "the completed listen still scrobbles under repeat-one"
    print(f"repeat=ONE: next_track stayed on {same.title!r}, play still counted")
    queue.repeat = RepeatMode.OFF

    # --- edge case 1: falling off the end with repeat off ------------------
    drained = 0
    while True:
        try:
            player.progress(1)
            player.next_track()
            drained += 1
        except QueueExhaustedError as exc:
            print(f"queue exhausted after {drained} more advances: {exc}")
            break
    queue.repeat = RepeatMode.ALL
    wrapped = player.next_track()
    assert queue.current == wrapped.track_id, "wrap must leave the cursor on the new track"
    print(f"repeat=ALL wraps to {wrapped.title!r} at cursor position 0")

    # --- edge case 2: previous past the beginning --------------------------
    queue.repeat = RepeatMode.OFF
    while True:
        try:
            player.previous_track()
        except QueueExhaustedError as exc:
            print(f"rewound to the start: {exc}")
            break

    # --- edge case 3: illegal transitions ----------------------------------
    player.stop()
    assert player.state is PlayerState.STOPPED
    try:
        player.pause()
        raise AssertionError("pausing a stopped player must fail")
    except PlaybackStateError as exc:
        print(f"illegal transition blocked: {exc}")

    # --- edge case 4: empty queue ------------------------------------------
    try:
        PlaybackQueue().load([])
        raise AssertionError("loading an empty list must fail")
    except EmptyQueueError as exc:
        print(f"empty load rejected: {exc}")

    # --- a second, deliberate session so the two recommenders see different signals ---
    queue.load(["t6"])
    player.play()
    player.progress(210)
    player.stop()
    assert history.plays["t6"] == 1, history.plays
    print("second session: played 'Gymnopedie No 1' in full, classical now outweighs jazz")

    # --- the recommendation seam: two strategies, same history -------------
    for recommender in (MoreOfTheSameArtistRecommender(), GenreAffinityRecommender()):
        picks = recommender.recommend(library, history, limit=2)
        print(f"{recommender.name:<32} -> {[t.title for t in picks]}")
        assert all(history.plays[t.track_id] == 0 for t in picks), "never recommend what was played"

    top_artist, plays = history.artist_plays.most_common(1)[0]
    assert royalties.seconds[top_artist] > 0, "royalty meter saw the same events"
    print(f"history: {top_artist} played {plays}x; royalty meter accrued "
          f"{royalties.seconds[top_artist]}s for them")

    print("all playback invariants hold")


if __name__ == "__main__":
    demo()
