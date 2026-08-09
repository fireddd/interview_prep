"""Extension 1 (SDE-1): endless radio as a QueueStrategy, plus a SmartShuffle that
refuses to start on the track you just heard.

What it adds
------------
`RadioStrategy` and `NoRepeatArtistShuffle` are two new `QueueStrategy` implementations
that drop into the seam `PlaybackQueue` already exposes. `RadioStrategy` takes the loaded
source and appends recommender picks so the queue keeps going past the end of the playlist;
`NoRepeatArtistShuffle` is a seeded shuffle that spreads an artist's tracks apart instead of
letting a deterministic shuffle clump three Miles Davis tracks together.

Client-contract delta
---------------------
None. `PlaybackQueue.__init__` and `PlaybackQueue.set_strategy` already accept any
`QueueStrategy`, and both new strategies honour the one rule the queue relies on: the
returned order is a permutation-or-superset of the source containing every source id
exactly once, so `set_strategy` can still re-find `current` and the song does not restart.
No core file changes; existing callers are untouched.
"""

from __future__ import annotations

import random
from typing import Sequence

from solution import (
    TRACKS,
    GenreAffinityRecommender,
    Library,
    ListeningHistory,
    MoreOfTheSameArtistRecommender,
    PlaybackQueue,
    Player,
    Playlist,
    QueueExhaustedError,
    QueueStrategy,
    Recommender,
    RepeatMode,
    SequentialStrategy,
)


class RadioStrategy(QueueStrategy):
    """Sequential through the source, then keeps going with recommended tracks.

    The extra ids are appended *after* every source id, which is what keeps `set_strategy`
    honest: the currently playing track is still findable by index, and switching back to
    `SequentialStrategy` simply drops the tail.
    """

    def __init__(
        self,
        library: Library,
        history: ListeningHistory,
        recommender: Recommender,
        extra: int = 3,
    ) -> None:
        self._library = library
        self._history = history
        self._recommender = recommender
        self._extra = extra

    @property
    def name(self) -> str:
        return f"Radio({self._recommender.name})"

    def order(self, track_ids: Sequence[str]) -> list[str]:
        out = list(track_ids)
        seen = set(out)
        # Ask for more than we need; the recommender does not know what is already queued.
        for track in self._recommender.recommend(
            self._library, self._history, limit=self._extra + len(out)
        ):
            if track.track_id in seen:
                continue
            out.append(track.track_id)
            seen.add(track.track_id)
            if len(out) - len(track_ids) == self._extra:
                break
        return out


class NoRepeatArtistShuffle(QueueStrategy):
    """Seeded shuffle that spreads an artist's tracks apart instead of clumping them.

    Shuffle for variety, bucket by artist keeping the shuffled order inside each bucket,
    then emit greedily: always take from the artist with the most tracks left, skipping the
    artist we just played. That is the standard task-reordering greedy, and it achieves the
    theoretical minimum run length. It only ever reorders, so the permutation invariant
    `set_strategy` depends on holds by construction.
    """

    def __init__(self, library: Library, seed: int = 7) -> None:
        self._library = library
        self._seed = seed

    def order(self, track_ids: Sequence[str]) -> list[str]:
        shuffled = list(track_ids)
        random.Random(self._seed).shuffle(shuffled)

        buckets: dict[str, list[str]] = {}
        for tid in shuffled:
            buckets.setdefault(self._library.get(tid).artist, []).append(tid)
        # Deterministic tie-break: whoever showed up first in the shuffled list.
        rank = {artist: i for i, artist in enumerate(buckets)}

        out: list[str] = []
        previous: str | None = None
        while len(out) < len(shuffled):
            candidates = [a for a, ts in buckets.items() if ts and a != previous]
            if not candidates:
                # Only the just-played artist has tracks left; an adjacency is unavoidable.
                candidates = [a for a, ts in buckets.items() if ts]
            pick = min(candidates, key=lambda a: (-len(buckets[a]), rank[a]))
            out.append(buckets[pick].pop(0))
            previous = pick
        return out


def _max_artist_run(library: Library, ids: Sequence[str]) -> int:
    best = run = 0
    prev = None
    for tid in ids:
        current = library.get(tid).artist
        run = run + 1 if current == prev else 1
        prev = current
        best = max(best, run)
    return best


def main() -> None:
    library = Library(TRACKS)
    history = ListeningHistory()

    # --- a jazz playlist with a three-track artist clump ---------------------
    mix = Playlist("pl-1", "Jazz Mix", owner="u-1")
    for track in library.by_genre("jazz"):
        mix.add(track.track_id)
    assert mix.track_ids == ["t1", "t2", "t3", "t4"], mix.track_ids

    # --- baseline: the source order puts three Miles Davis tracks in a row ---
    baseline = PlaybackQueue(SequentialStrategy())
    baseline.load(mix.track_ids)
    baseline_order = [baseline.current] + baseline.upcoming(3)
    assert _max_artist_run(library, baseline_order) == 3, baseline_order

    # --- NoRepeatArtistShuffle drops into the same seam ----------------------
    queue = PlaybackQueue(NoRepeatArtistShuffle(library, seed=7), repeat=RepeatMode.OFF)
    queue.load(mix.track_ids)
    ordered = [queue.current] + queue.upcoming(3)
    assert sorted(ordered) == ["t1", "t2", "t3", "t4"], ordered
    assert _max_artist_run(library, ordered) == 2, ordered
    print(f"artist-spread shuffle order: {[library.get(t).title for t in ordered]}")

    # Only 1 of 4 tracks is not Miles Davis, so one adjacency is unavoidable;
    # what matters is that it beat the 3-in-a-row the naive order produces.
    assert [library.get(t).artist for t in ordered].count("Miles Davis") == 3

    # --- mid-session toggle still does not restart the song ------------------
    player = Player("u-1", library, queue)
    player.subscribe(history)
    playing = player.play()
    player.progress(playing.duration_s)
    player.next_track()
    before = queue.current
    queue.set_strategy(SequentialStrategy())
    assert queue.current == before, (queue.current, before)
    print(f"toggled back to sequential mid-track, still on {library.get(before).title!r}")

    # --- history so the recommender has a real signal ------------------------
    player.progress(library.get(before).duration_s)
    player.stop()
    assert history.plays["t2"] == 1 and history.plays[before] == 1, history.plays
    assert history.artist_plays["Miles Davis"] == 1, history.artist_plays

    # A classical listen too, so the two recommenders rank genres differently.
    queue.load(["t6"])
    player.play()
    player.progress(210)
    player.stop()
    assert history.plays["t6"] == 1, history.plays

    # --- radio: the queue outlives the playlist ------------------------------
    for recommender in (MoreOfTheSameArtistRecommender(), GenreAffinityRecommender()):
        strategy = RadioStrategy(library, history, recommender, extra=2)
        radio = PlaybackQueue(strategy)
        radio.load(["t2", "t4"])
        assert len(radio) == 4, len(radio)
        tail = radio.upcoming(3)[1:]
        assert len(tail) == 2 and all(t not in {"t2", "t4"} for t in tail), tail
        assert all(history.plays[t] == 0 for t in tail), "radio never queues what was played"
        print(f"{strategy.name:<40} tail -> {[library.get(t).title for t in tail]}")

    # --- radio with an empty recommendation pool degrades to sequential -------
    exhausted = ListeningHistory()
    for track in TRACKS:
        exhausted.plays[track.track_id] = 1
        exhausted.artist_plays[track.artist] += 1
    barren = PlaybackQueue(RadioStrategy(library, exhausted, MoreOfTheSameArtistRecommender()))
    barren.load(["t1", "t2"])
    assert len(barren) == 2, len(barren)
    barren.advance()
    try:
        barren.advance()
        raise AssertionError("radio with nothing to add must still exhaust")
    except QueueExhaustedError as exc:
        print(f"nothing left to recommend, queue ends honestly: {exc}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
