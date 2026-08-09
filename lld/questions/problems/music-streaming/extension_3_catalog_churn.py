"""Extension 3 (Staff): the catalogue is not stable, so a playlist is not a stable object.

What it adds
------------
`RightsCatalog` (a versioned availability layer over `Library`), `PlaylistResolution` (an
immutable value: what *this* playlist meant, in *this* region, at *this* catalogue version),
`PlaylistResolver`, and `ResolvedSession`, which owns a `PlaybackQueue` built from a
resolution and can re-resolve mid-session without losing the song you are listening to.

Client-contract delta
---------------------
This is a renegotiation, not an addition.

  BEFORE: `queue.load(playlist.track_ids)` — a playlist is a list of ids, the library can
          answer `get()` for all of them, and playing the same playlist twice plays the
          same tracks. `Player.next_track()` is total: it either returns a track or raises
          `QueueExhaustedError`.

  AFTER:  you cannot load a playlist. You load a `PlaylistResolution`, obtained from
          `PlaylistResolver.resolve(playlist, region)`. A resolution is pinned to a
          catalogue version and a region and carries its own exclusions and substitutions.
          Two resolutions of the same playlist may differ, and the API makes that visible
          (`Resolution.diff`) instead of hiding it.
          `ResolvedSession.refresh()` is new and may shrink the queue underneath the
          caller; `session.queue` is still the stock `PlaybackQueue`, but callers must stop
          caching `len(queue)` or `upcoming()` across a refresh.
          `Playlist.track_ids` remains the user's *intent*; it is no longer the thing that
          gets played.

Nothing in solution.py changes. `Player`, `PlaybackQueue` and the strategies are used
exactly as written, including the shuffle-preserving `set_strategy` seam.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from solution import (
    TRACKS,
    EmptyQueueError,
    Library,
    ListeningHistory,
    PlaybackQueue,
    Player,
    Playlist,
    QueueStrategy,
    RepeatMode,
    SequentialStrategy,
    ShuffleStrategy,
    StreamingError,
    Track,
    TrackNotFoundError,
)


class RightsError(StreamingError):
    """Base for availability failures — distinct from 'this id was never in the library'."""


class TrackWithdrawnError(RightsError):
    """The track exists but is not licensed in this region at this catalogue version."""


class PlaylistUnplayableError(RightsError):
    """Every track in the playlist resolved away. There is nothing to load."""


class StaleResolutionError(RightsError):
    """A resolution was loaded that the catalogue has since moved past."""


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Rights:
    """Which regions may stream a track, and what to play instead where they may not."""

    regions: frozenset[str]
    substitute: str | None = None
    note: str = ""


class RightsCatalog:
    """A versioned availability layer composed over `Library`.

    `Library` stays a read-mostly catalogue of *what exists*; this answers *what may be
    played, where, right now*. Keeping them separate matters because a withdrawn track must
    still be resolvable by id — history, royalties and "why did this disappear?" screens all
    need the metadata of something you are no longer allowed to stream.

    `version` increments on every rights change. It is the only handle a resolution needs to
    know it has gone stale, which is cheaper and far more honest than diffing track lists.
    """

    def __init__(self, library: Library, rights: Mapping[str, Rights] | None = None) -> None:
        self._library = library
        self._rights: dict[str, Rights] = dict(rights or {})
        self.version = 1
        self.log: list[str] = []

    @property
    def library(self) -> Library:
        return self._library

    def _bump(self, message: str) -> int:
        self.version += 1
        self.log.append(f"v{self.version}: {message}")
        return self.version

    def grant(self, track_id: str, regions: Iterable[str], substitute: str | None = None) -> int:
        self._library.get(track_id)  # fails loudly if the id is simply wrong
        self._rights[track_id] = Rights(frozenset(regions), substitute)
        return self._bump(f"granted {track_id} in {sorted(self._rights[track_id].regions)}")

    def withdraw(self, track_id: str, region: str, *, substitute: str | None = None,
                 note: str = "") -> int:
        current = self._rights.get(track_id, Rights(frozenset()))
        self._rights[track_id] = Rights(
            current.regions - {region},
            substitute if substitute is not None else current.substitute,
            note or current.note,
        )
        return self._bump(f"withdrew {track_id} in {region}" + (f" ({note})" if note else ""))

    def available(self, track_id: str, region: str) -> bool:
        rights = self._rights.get(track_id)
        return rights is not None and region in rights.regions

    def substitute_for(self, track_id: str, region: str) -> str | None:
        rights = self._rights.get(track_id)
        if rights is None or rights.substitute is None:
            return None
        return rights.substitute if self.available(rights.substitute, region) else None

    def note_for(self, track_id: str) -> str:
        rights = self._rights.get(track_id)
        return rights.note if rights else "no rights on file"

    def resolve(self, track_id: str, region: str) -> Track:
        """Metadata plus a licence check. `Library.get` alone answers only half the question."""
        track = self._library.get(track_id)  # TrackNotFoundError if the id is bogus
        if not self.available(track_id, region):
            raise TrackWithdrawnError(f"{track_id!r} is not licensed in {region}")
        return track


# ---------------------------------------------------------------------------
# Resolution: the value that replaces "a playlist's track ids"
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlaylistResolution:
    """What a playlist meant, in one region, at one catalogue version. Immutable and comparable.

    Equality is structural, so "did this playlist change?" is `a != b`, and "how?" is
    `a.diff(b)`. That is the whole point of making this a value: the instability lives in
    the *relation* between two resolutions rather than inside a mutable playlist object.
    """

    playlist_id: str
    region: str
    catalog_version: int
    track_ids: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...] = ()          # (track_id, reason)
    substitutions: tuple[tuple[str, str], ...] = ()     # (original, replacement)

    def __len__(self) -> int:
        return len(self.track_ids)

    def diff(self, other: PlaylistResolution) -> dict[str, list[str]]:
        mine, theirs = set(self.track_ids), set(other.track_ids)
        return {
            "gained": sorted(theirs - mine),
            "lost": sorted(mine - theirs),
            "reordered": [] if self.track_ids == other.track_ids else list(other.track_ids),
        }


class PlaylistResolver:
    """Turns a `Playlist` (intent) into a `PlaylistResolution` (something playable).

    Substitution before exclusion is a product call, not an accident: if the label licensed a
    different master for this region, playing it is closer to the user's intent than a hole
    in the queue. Duplicates in the source survive, because `Playlist` deliberately allows
    them and dropping them would silently rewrite the user's list.
    """

    def __init__(self, catalog: RightsCatalog) -> None:
        self._catalog = catalog

    def resolve(self, playlist: Playlist, region: str) -> PlaylistResolution:
        kept: list[str] = []
        excluded: list[tuple[str, str]] = []
        substitutions: list[tuple[str, str]] = []
        for track_id in playlist.track_ids:
            try:
                self._catalog.library.get(track_id)
            except TrackNotFoundError:
                excluded.append((track_id, "not in catalogue"))
                continue
            if self._catalog.available(track_id, region):
                kept.append(track_id)
                continue
            replacement = self._catalog.substitute_for(track_id, region)
            if replacement is not None:
                kept.append(replacement)
                substitutions.append((track_id, replacement))
                continue
            excluded.append((track_id, self._catalog.note_for(track_id) or f"unlicensed in {region}"))
        return PlaylistResolution(
            playlist.playlist_id,
            region,
            self._catalog.version,
            tuple(kept),
            tuple(excluded),
            tuple(substitutions),
        )


# ---------------------------------------------------------------------------
# Session: a queue that can be re-resolved without restarting the song
# ---------------------------------------------------------------------------


class ResolvedSession:
    """Owns a stock `PlaybackQueue` built from a resolution, and can re-resolve in place.

    The hard part is `refresh`. `PlaybackQueue` exposes no seek — by design; the only
    sanctioned cursor moves are `load` (to the start), `advance` and `previous`. So refresh
    reloads the surviving ids and then *walks* the cursor forward to the pinned track using
    the public `advance`. That only terminates if the pinned track is guaranteed to survive
    the re-resolution, which is exactly why the currently playing track is grandfathered
    even when its licence has just lapsed: an in-flight stream is already paid for, and
    yanking it would be both a worse product and an unimplementable cursor move.
    """

    def __init__(
        self,
        user_id: str,
        catalog: RightsCatalog,
        resolver: PlaylistResolver,
        resolution: PlaylistResolution,
        strategy: QueueStrategy | None = None,
        repeat: RepeatMode = RepeatMode.OFF,
    ) -> None:
        if not resolution.track_ids:
            raise PlaylistUnplayableError(
                f"playlist {resolution.playlist_id!r} resolves to nothing in "
                f"{resolution.region}: {list(resolution.excluded)}"
            )
        if resolution.catalog_version != catalog.version:
            raise StaleResolutionError(
                f"resolution pinned to v{resolution.catalog_version}, catalogue is at "
                f"v{catalog.version}"
            )
        self._catalog = catalog
        self._resolver = resolver
        self.resolution = resolution
        self.queue = PlaybackQueue(strategy or SequentialStrategy(), repeat=repeat)
        self.queue.load(list(resolution.track_ids))
        # The session owns the queue for its whole life and only ever mutates it through the
        # public API, so the Player's reference to it never goes stale.
        self._player = Player(user_id, catalog.library, self.queue)
        self.grandfathered: list[str] = []
        self.dropped: list[tuple[str, str]] = []

    # -- refresh -----------------------------------------------------------
    def refresh(self, playlist: Playlist) -> PlaylistResolution:
        """Re-resolve against the current catalogue, preserving the current track."""
        pinned = self.queue.current
        fresh = self._resolver.resolve(playlist, self.resolution.region)
        surviving = list(fresh.track_ids)
        if pinned is not None and pinned not in surviving:
            # In-flight stream: keep it, at its original position in the old order.
            index = min(self._old_index(pinned), len(surviving))
            surviving.insert(index, pinned)
            self.grandfathered.append(pinned)
        for track_id, reason in fresh.excluded:
            if track_id != pinned:
                self.dropped.append((track_id, reason))
        if not surviving:
            raise PlaylistUnplayableError(
                f"nothing left of {playlist.playlist_id!r} in {self.resolution.region}"
            )

        repeat, self.queue.repeat = self.queue.repeat, RepeatMode.OFF
        self.queue.load(surviving)   # keeps the strategy the user last chose
        self._seek_to(pinned)
        self.queue.repeat = repeat
        self.resolution = fresh
        return fresh

    def _old_index(self, track_id: str) -> int:
        try:
            return self.resolution.track_ids.index(track_id)
        except ValueError:
            return 0

    def _seek_to(self, track_id: str | None) -> None:
        if track_id is None:
            return
        while self.queue.current != track_id:
            self.queue.advance()  # repeat is OFF here, so this cannot loop forever

    # -- convenience -------------------------------------------------------
    @property
    def player(self) -> Player:
        return self._player

    def titles(self, ids: Sequence[str]) -> list[str]:
        return [self._catalog.library.get(t).title for t in ids]


def main() -> None:
    library = Library(TRACKS)

    # t7 'Reverie' is the licensed EU substitute for t5 'Clair de Lune'.
    catalog = RightsCatalog(library)
    for track in TRACKS:
        catalog.grant(track.track_id, ["US", "EU"])
    catalog.grant("t5", ["US", "EU"], substitute="t7")
    baseline_version = catalog.version

    resolver = PlaylistResolver(catalog)
    mix = Playlist("pl-1", "Everything", owner="u-1")
    for track in TRACKS:
        mix.add(track.track_id)
    assert len(mix) == 7, len(mix)

    # --- the failure this extension exists to prevent -------------------------
    # A queue holding an id the player's library cannot resolve tears the player: the
    # cursor advances, then `Library.get` raises, and now_playing is None while the queue
    # insists a track is current.
    narrowed = Library([t for t in TRACKS if t.track_id != "t5"])
    torn_queue = PlaybackQueue(SequentialStrategy())
    torn_queue.load(["t4", "t5", "t6"])
    torn = Player("u-0", narrowed, torn_queue)
    torn.play()
    torn.progress(220)
    try:
        torn.next_track()
        raise AssertionError("t5 is not in this library")
    except TrackNotFoundError as exc:
        assert torn_queue.current == "t5", torn_queue.current
        assert torn.now_playing is None, torn.now_playing
        print(f"raw player torn by a vanished track: queue.current='t5' but now_playing is "
              f"None ({exc})")

    # --- same playlist, two regions, two different things ---------------------
    catalog.withdraw("t5", "EU", note="publisher pulled EU rights")
    catalog.withdraw("t2", "EU", note="sample clearance lapsed")
    us = resolver.resolve(mix, "US")
    eu = resolver.resolve(mix, "EU")
    assert len(us) == 7, us.track_ids
    assert us.excluded == () and us.substitutions == (), us
    assert eu.track_ids == ("t1", "t3", "t4", "t7", "t6", "t7"), eu.track_ids
    assert eu.substitutions == (("t5", "t7"),), eu.substitutions
    assert eu.excluded == (("t2", "sample clearance lapsed"),), eu.excluded
    assert us != eu, "the same playlist is two different things in two regions"
    print(f"US resolves to {len(us)} tracks; EU to {len(eu)} "
          f"(t2 excluded, t5 substituted by t7 — note the duplicate t7, intentional)")

    # --- a resolution is reproducible while the catalogue holds still ---------
    assert resolver.resolve(mix, "EU") == eu, "same version + same region => same resolution"
    print(f"re-resolving at v{catalog.version} gives an identical value: playback is "
          f"reproducible *within* a catalogue version, not across one")

    # --- play the EU resolution ----------------------------------------------
    history = ListeningHistory()
    session = ResolvedSession("u-1", catalog, resolver, eu, SequentialStrategy())
    player = session.player
    player.subscribe(history)
    track = player.play()
    assert track.track_id == "t1", track
    player.progress(200)
    assert session.player.next_track().track_id == "t3", "t2 was never in this queue"
    assert history.plays["t1"] == 1, history.plays
    print(f"EU session plays {session.titles(list(eu.track_ids))[:3]}... t2 simply never "
          f"appears, so it can never be a 'skip'")

    # --- the catalogue moves while the user is listening ----------------------
    catalog.withdraw("t4", "EU", note="album delisted")
    catalog.withdraw("t3", "EU", note="artist estate dispute")  # currently playing
    assert session.queue.current == "t3", session.queue.current
    fresh = session.refresh(mix)
    assert fresh.catalog_version == catalog.version, fresh
    assert session.queue.current == "t3", "the in-flight stream is grandfathered"
    assert session.grandfathered == ["t3"], session.grandfathered
    assert sorted(t for t, _ in session.dropped) == ["t2", "t4"], session.dropped
    assert "t4" not in session.queue.upcoming(10), session.queue.upcoming(10)
    print(f"mid-session withdrawal: t4 vanished from up-next, t3 grandfathered because it "
          f"is already streaming; up next {session.titles(session.queue.upcoming(2))}")

    # --- and the shuffle seam still works after a refresh ---------------------
    pinned = session.queue.current
    session.queue.set_strategy(ShuffleStrategy(seed=42))
    assert session.queue.current == pinned, (session.queue.current, pinned)
    session.queue.set_strategy(SequentialStrategy())
    assert session.queue.current == pinned, (session.queue.current, pinned)
    print("shuffle toggled on the refreshed queue: still on "
          f"{library.get(pinned).title!r}, source order intact")

    # --- finish the grandfathered track; it never comes back ------------------
    player.progress(160)
    nxt = session.player.next_track()
    assert nxt.track_id in {"t7", "t6"}, nxt
    assert history.plays["t3"] == 1, "the grandfathered listen still scrobbles and pays out"
    session.refresh(mix)
    assert "t3" not in session.queue.upcoming(10), session.queue.upcoming(10)
    print("once t3 stopped being current, the next refresh dropped it for good")

    # --- 'play this playlist' twice, two different results --------------------
    later = resolver.resolve(mix, "EU")
    assert later != eu, "same playlist, same region, different answer"
    delta = eu.diff(later)
    assert delta["lost"] == ["t3", "t4"], delta
    assert delta["gained"] == [], delta
    print(f"diff of two resolutions of pl-1 in EU: lost={delta['lost']}, "
          f"gained={delta['gained']}")

    # --- a stale resolution cannot be loaded ---------------------------------
    try:
        ResolvedSession("u-2", catalog, resolver, eu)
        raise AssertionError("eu was pinned to an older catalogue version")
    except StaleResolutionError as exc:
        print(f"stale resolution refused rather than silently replayed: {exc}")

    # --- a playlist that resolves to nothing is not an empty queue ------------
    solo = Playlist("pl-2", "Just Clair de Lune", owner="u-1")
    solo.add("t5")
    catalog.grant("t5", ["US"])  # drop the EU substitute entirely
    empty = resolver.resolve(solo, "EU")
    assert empty.track_ids == (), empty
    assert empty.excluded == (("t5", "unlicensed in EU"),), empty.excluded
    try:
        ResolvedSession("u-3", catalog, resolver, empty)
        raise AssertionError("nothing resolves in EU")
    except PlaylistUnplayableError as exc:
        assert not isinstance(exc, EmptyQueueError), "'unlicensed here' is not 'you queued nothing'"
        print(f"fully-withdrawn playlist rejected with a rights error, not an empty-queue "
              f"error: {exc}")

    # --- the user's intent is untouched throughout ----------------------------
    assert len(mix) == 7, "resolution never edits the playlist the user built"
    assert mix.track_ids[1] == "t2", mix.track_ids
    assert catalog.version > baseline_version, (catalog.version, baseline_version)
    print(f"playlist still holds all {len(mix)} ids the user chose across "
          f"{catalog.version - baseline_version} rights changes")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
