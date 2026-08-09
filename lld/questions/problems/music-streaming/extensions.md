# Extensions — Music Streaming

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **The source is not the
order** — `PlaybackQueue` keeps `_source` (what the user chose) apart from `_order` (how it will
be played), which is why toggling shuffle mid-song re-finds the current track instead of
restarting it. And **the queue holds ids, the player resolves them** — `Player.next_track` calls
`library.get(track_id)` *after* the cursor has already moved, so anything that can make an id
unresolvable is a torn-state bug waiting to happen.

## Extension 1 — Endless radio, and a shuffle that stops clumping artists *(SDE-1)*

**Ask.** Two new orderings behind the seam the queue already exposes. `RadioStrategy` appends
recommender picks to the loaded source so the queue keeps going past the end of the playlist.
`NoRepeatArtistShuffle` is a seeded shuffle that spreads an artist's tracks apart, because a
four-track jazz playlist with three Miles Davis tracks in it shuffles into a Miles Davis block
about as often as not.

**Requirements.**
1. Both are `QueueStrategy` implementations and nothing else changes — no new queue method, no
   `Player` edit, no `PlaybackQueue` edit.
2. `RadioStrategy` never queues something already in the source and never queues something the
   history says was already played, and it must degrade honestly: when the recommender has
   nothing left to offer, the queue ends with `QueueExhaustedError` rather than pretending.
3. Deterministic. Seeded RNG, no wall clock, same output every run.

**Contract delta.** None. `PlaybackQueue.__init__` and `set_strategy` already take any
`QueueStrategy`, and both classes honour the one rule the queue silently depends on: the returned
list contains every source id exactly once, so `set_strategy` can still do
`self._order.index(current)` and the song does not restart.

**Why this tier.** This is the strategy seam working exactly as advertised, and the point of
doing it is what you notice on the way. The naive "shuffle, then swap any adjacent duplicate
artist forward" repair pass *fails* on the demo playlist — once the one Dave Brubeck track lands
at position 0, there is nothing left to swap in and you get three Miles Davis tracks in a row
anyway. The fix is to stop repairing and start constructing: bucket by artist, then always emit
from the artist with the most tracks remaining that is not the artist you just played. That is a
different algorithm reached by testing an assertion rather than a vibe, which is the entire skill
being examined at this tier.

`RadioStrategy` also quietly widens what "the queue" is. `set_strategy(SequentialStrategy())`
after a radio session drops the recommended tail, because `_source` never contained it — correct,
slightly surprising, and worth being able to explain.

Solution: [`extension_1_radio_mode.py`](extension_1_radio_mode.py)

## Extension 2 — Offline downloads with a licence that expires *(Senior)*

**Ask.** Download tracks to the device for offline playback. Each download carries a licence lease
with a deadline. A track that is playable now may not be playable in an hour, and the user may
lose connectivity in the middle of a queue.

**Requirements.**
1. A byte budget with a defensible eviction policy, and an oversized download refused rather than
   silently dropped.
2. Offline, `next_track()` skips forward over unplayable tracks and lands on the first playable
   one, logging why each was skipped. It must never remove anything from the queue.
3. A licence lapse must not read as a user skip.
4. Deterministic expiry: an injected clock, no `sleep`.

**Contract delta.** Additive on the transport surface, with two new obligations for callers.
`play()` and `next_track()` may raise `TrackUnavailableOfflineError` when everything remaining is
gated — a `StreamingError` but deliberately **not** a `QueueExhaustedError`, because "the queue
ran out" and "your licences lapsed" want different UI and different retry behaviour. And
`next_track()` may now advance the cursor by more than one position, so a client tracking
"track 3 of 12" by incrementing must switch to reading `queue.current`.

**Why this tier.** The licence lease is new state that collides with two existing invariants at
once, and both collisions have a wrong answer that looks right.

The first is the cursor. The tempting move is to filter unplayable ids out of the queue — and it
destroys `_source`, which is precisely the field the README's hard case depends on. Toggle shuffle
after a filtered load and the tracks that were merely *temporarily* unavailable are gone for good.
So `OfflinePlayer` gates without mutating: it walks the cursor forward using the public
`next_track`, leaving all five source ids in place. The demo toggles shuffle immediately after an
offline skip and asserts both the pinned cursor and `len(queue) == 5`.

The second is the observer fan-out, and it is the one that bites. `Player.next_track` calls
`_flush()` before it advances, so skipping over a gated track emits a real `on_play` event with
`position_s == 0` — which `ListeningHistory` faithfully records as a **skip**. Skips are a
negative taste signal that feeds every recommendation downstream, so a lapsed licence would
silently teach the recommender that the user dislikes Debussy. The fix is a `GateFilter` decorator
around each listener plus a small `LicenceGate` the player sets and clears, so the artefact event
is dropped before it reaches the history or the royalty meter. Composition again: subclassing
`Player` to suppress the flush would mean reaching past its private lock, and the observer
contract ("a listener must never stall or fail the player") holds either way.

Solution: [`extension_2_offline_downloads.py`](extension_2_offline_downloads.py)

## Extension 3 — A playlist is not a stable object *(Staff)*

**Ask.** Tracks leave the catalogue mid-playlist. Licensing lapses, rights differ by region, a
publisher pulls an album on a Tuesday. Decide what "play this playlist" means when it cannot mean
the same thing twice, and make the answer executable.

**Requirements.**
1. Same playlist, two regions, two different playable results — visible in the API rather than
   inferred from what came out of the speakers.
2. A withdrawal that lands *while the user is listening*, including a withdrawal of the track
   currently playing.
3. The user's playlist is never edited by any of this.
4. "Resolves to nothing here" and "you queued nothing" must be distinguishable errors.

**The tension.** `queue.load(playlist.track_ids)` encodes an assumption the business cannot
honour: that the ids in a playlist are all resolvable, forever, everywhere. When one is not, the
existing code does not fail cleanly — it tears. `Player.next_track` runs `_flush()`, then
`self._queue.advance()`, then `self._library.get(track_id)`. The cursor has already moved when
`get` raises `TrackNotFoundError`, so the queue reports `current == "t5"` while the player reports
`now_playing is None`, in `PLAYING` state, with no way to recover except reloading. The demo
reproduces exactly that in six lines before proposing anything, because the design is only
justified by the failure it removes.

Three answers exist. **Validate at load and trust it** — a snapshot with no version, which is just
the current bug with a longer fuse; the catalogue moves *during* the session, which is the whole
problem. **Resolve lazily, per track, at play time** — no torn state, but the up-next list becomes
a lie, the user watches tracks vanish one at a time with no explanation, and there is nothing to
compare against to answer "what changed?". Or **make the resolution a value**: `(playlist, region,
catalogue version) → ordered ids + exclusions + substitutions`, immutable, comparable, pinned.

The third is the only one that scales, and the reason is worth saying out loud. The other two try
to preserve the property "playing a playlist is reproducible", which is simply false — regional
rights make it false at the same instant, not just over time. A design that keeps promising it
will keep breaking. So the guarantee is renegotiated *downwards*, to something true:
**reproducible within a catalogue version, in a region.** `resolver.resolve(mix, "EU")` called
twice at the same version returns an equal value, and the demo asserts it. Across a version, the
two resolutions are two different objects and `eu.diff(later)` says what moved. The instability
now lives in the relation between two values instead of hiding inside a mutable playlist.

Everything else falls out of that. A resolution carries its `catalog_version`, so loading a stale
one is a `StaleResolutionError` rather than a silent replay of a world that no longer exists.
Substitution runs before exclusion — if the label licensed a different master for this region,
playing it is closer to the user's intent than a hole — and it is recorded, so the UI can say why
"Reverie" is playing. Duplicates survive resolution, because `Playlist` deliberately permits them
and quietly deduplicating would be a second silent rewrite of the user's list.

The sharpest constraint is `refresh()`. `PlaybackQueue` exposes no seek — the only sanctioned
cursor moves are `load`, `advance` and `previous` — so refresh reloads the survivors and *walks*
the cursor forward to the pinned track. That terminates only if the pinned track is guaranteed to
survive the re-resolution, which is why the currently playing track is **grandfathered** even when
its licence just lapsed. That is not a workaround dressed up as a policy: an in-flight stream is
already licensed and already paid out, `RoyaltyMeter` will bill for it, and cutting it mid-bar is
the worse product. The constraint and the product decision point the same way, which is usually
the sign that the abstraction is sitting in the right place. Once the grandfathered track stops
being current, the next refresh drops it for good, and the demo asserts both halves.

`Playlist.track_ids` survives all seven original ids across five rights changes. It is still the
user's intent; it is just no longer the thing that gets played.

Solution: [`extension_3_catalog_churn.py`](extension_3_catalog_churn.py)
