# Music Streaming (Spotify)

> Browse a music library, build playlists, and drive a playback queue whose ordering and repeat
> behaviour are policies rather than if-statements.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/music-streaming)

## Problem

Design the client-side object model of a music streaming service. A user browses a library of
tracks by artist, album or genre, saves some into a playlist, hits play, and then does all the
things people actually do: shuffle, skip, hit repeat, queue a song to play next, go back one, and
pause halfway through to answer the door.

The library and playlists are straightforward containers. The playback queue is not. Almost every
candidate models it as a list plus an index, and then discovers that shuffle destroys the original
order, that toggling shuffle mid-song restarts the song, that "play next" has nowhere to live
because it is neither the sequential order nor the shuffled one, and that repeat-one interacts with
skip in a way the index does not express. The design that survives separates three things that
look like one: the *source* the user chose, the *order* it will be played in, and the *cursor*
into that order. Shuffle then becomes a function from source to order, repeat becomes a rule about
what happens when the cursor runs out, and "play next" becomes a small override list consulted
before either.

The second half of the problem is the listening record. Everything downstream — recommendations,
royalties, "your top artists this year" — is built from events the player emits, and the single
most important rule is that a skip is not a play. Counting a three-second listen as a play poisons
every recommendation the user will ever see. That makes the player an event source with subscribers,
and it makes the recommender a strategy behind an interface, because the naive heuristic you ship
first is not the model you ship later.

## Requirements

### Functional

1. Store tracks with artist, album, genre and duration; browse by artist and by genre and search
   across title, artist and album.
2. Create playlists as ordered lists of track ids, allowing duplicates, with insertion at a
   position and removal.
3. Load a source list into a playback queue, ordered by a pluggable strategy (sequential or
   seeded shuffle).
4. Toggle the ordering strategy mid-session without restarting the currently playing track.
5. Support "play next": a track that jumps ahead of whatever order the strategy produced.
6. Support repeat off, repeat one and repeat all, with correct interaction between repeat and
   skip.
7. Drive playback through a state machine — stopped, playing, paused — rejecting illegal
   transitions.
8. Move forward and backward through the queue, raising a specific error at either end when
   repeat is off.
9. Emit a playback event for every finished listen, and count it as a play only if enough of the
   track was heard; otherwise count it as a skip.
10. Produce recommendations through a pluggable recommender that never suggests something already
    played.

### Non-functional

Shuffle must be reproducible: the RNG is seeded, so a session replays identically, which is what
makes the queue testable at all. The player is driven by a UI thread and reported to by a playback
thread, so its state, cursor and position are guarded. Playback events must be emitted exactly
once per listen — double-counting is worse than not counting, because it silently skews every
derived number. Listeners must never be able to stall or fail playback.

### Out of scope

Audio decoding, buffering, bitrate adaptation and offline caching. Licensing and geographic
availability. Social features, collaborative playlists and following. Persistence and cross-device
sync of the queue, which is a genuinely hard distributed problem in the real product. The
recommender here is two deliberate heuristics standing in for a model, not an attempt at one.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Track` | Immutable catalog entry: title, artist, album, genre, duration. |
| `Library` | Track store with artist, genre and free-text search indexes. |
| `Playlist` | An ordered, user-owned list of track ids that permits duplicates. |
| `QueueStrategy` | Strategy interface turning a source list into a play order. |
| `SequentialStrategy` | Preserves the source order. |
| `ShuffleStrategy` | Seeded shuffle, so a session is reproducible. |
| `RepeatMode` | Closed set: off, one, all. |
| `PlaybackQueue` | Source, order, cursor, up-next overrides, and the advance/previous semantics. |
| `PlaybackListener` | Observer interface for finished listens. |
| `ListeningHistory` | Counts plays and skips per track and per artist; the recommender's feature store. |
| `RoyaltyMeter` | Second listener accruing payable seconds per artist. |
| `Recommender` | Strategy interface for suggestions. |
| `MoreOfTheSameArtistRecommender` | Content-based: unheard tracks by your most-played artists. |
| `GenreAffinityRecommender` | Ranks genres by listening share, then surfaces unheard tracks. |
| `PlayerState` | Closed set: stopped, playing, paused. |
| `NowPlaying` | The current track and its playback position. |
| `Player` | Transport controls, the state machine, and the event flush that reports listens. |
| `StreamingError` | Base exception; `TrackNotFoundError`, `EmptyQueueError`, `QueueExhaustedError` and `PlaybackStateError` specialise it. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `play() -> Track`
- **Guarantees** resuming from `PAUSED` continues the same track at the same position — it does
  **not** restart it, and it does not re-emit the listen.
- **Raises** `EmptyQueueError` when nothing is loaded, `PlaybackStateError` for an illegal
  transition. The two are distinct: one means "no content", the other means "wrong state".

### `pause() -> None` / `stop() -> None`
- `pause` is a state change only: position is preserved and **nothing is reported**. A user
  answering the door has not finished listening.
- `stop` **does** report the partial listen, then clears the current track. This asymmetry is
  deliberate and is the thing a caller must know: pause is a suspension, stop is an end.
- **Raises** `PlaybackStateError` naming both states.

### `progress(seconds) -> int`
Returns the new position, clamped to the track's duration so it can never exceed it.
- **Raises** `PlaybackStateError` if reported while not playing, rather than silently accruing
  seconds against a track that is paused or stopped. Silently accepting it is how royalty numbers
  drift.

### `next_track() -> Track` / `previous_track() -> Track`
- **Guarantees the finished listen is reported exactly once, before the cursor moves.** Not zero
  times, not twice. Everything downstream — recommendations, charts, royalties — is derived from
  these events, and a double-count is worse than a miss because it is silent and permanent.
- **Guarantees** the listener is told how many seconds were actually heard, and **not** whether
  that counts as a play. Deciding a ten-second listen is a skip is a subscriber's policy, not the
  transport's, which is why two subscribers can apply two different thresholds to one event.
- **Guarantees** "play next" entries are consumed ahead of the strategy's order, and are spliced
  into the order so `previous_track` can walk back through them. There is no track you can reach
  forwards and not backwards.
- **Guarantees** repeat-one holds position on `next_track` while **still reporting the listen** —
  the listen is not swallowed just because the cursor did not move.
- **Raises** `QueueExhaustedError` at either end with repeat off; with repeat-all it wraps instead.
  Running off the end is a normal outcome the caller must handle, not an error condition.

### `subscribe(listener) -> None`
- **Guarantees** a listener sees every finished listen, in order.
- **Does not guarantee** isolation: listeners are invoked synchronously inside the transport lock,
  so a slow one stalls playback and a raising one aborts a skip *after* the listen has been
  reported but *before* the cursor moved. That is a stated weakness of this boundary.

### `PlaybackQueue.load(track_ids)` / `set_strategy(strategy)` / `enqueue_next(track_id)`
- `load` takes a **snapshot** of the source list. Editing the underlying playlist afterwards does
  not disturb the session — deliberate, and it means the user can be playing a stale order.
- `set_strategy` **guarantees the currently playing track is not restarted**: the order is rebuilt
  and the cursor re-finds the same track. This is the single behaviour that separates a shuffle
  button that feels right from one that visibly reboots your song.
  - **Honest limit:** the cursor is re-found by track id, so a source list containing the same
    track twice resolves to the first occurrence. Toggling shuffle during the second copy jumps
    you to the first.
- `enqueue_next` affects **this session only** and never edits the saved playlist. Queuing a song
  is not a library mutation.
- **Raises** `EmptyQueueError` from `load` on an empty list — an empty queue is rejected at the
  door rather than becoming a player that mysteriously refuses to start.

### Read-only views
`state`, `now_playing`, `queue.current`, `queue.remaining`, `queue.upcoming(count)`,
`Library.get/by_artist/by_genre/search`, and each listener's own accessors.
- `now_playing` returns the **live** record, not a copy: its position changes under the caller.
- `upcoming` is a snapshot of intent, not a promise — a `enqueue_next` or a strategy swap
  invalidates it immediately.
- `Library` is **read-only after construction** and carries no lock. Concurrent reads are safe;
  there is no supported way to mutate it while a player is running.

## Design evolution

### V1 — the playlist is the queue

`Player` holds a `Playlist` and an integer cursor; `next_track` is `cursor += 1`. For sequential
listening nothing about this is wrong.

**What breaks.** Shuffle. The obvious implementation shuffles the playlist's own list, so hitting
shuffle on "Evening Mix" permanently rewrites the order the user saved.

### V2 — shuffle a private copy

The player copies `track_ids` and permutes the copy, leaving the saved playlist alone.

**What breaks.** Toggle shuffle 30 seconds into "Take Five" and the cursor is still index 3 — but
index 3 in a new permutation is a different song, so your track visibly restarts as something
else. The cursor's real meaning is *a track*, not a position.

### V3 — source and order held apart

`PlaybackQueue` keeps `_source` (what the user chose) and `_order` (how it plays), with
`QueueStrategy` producing the second from the first; `set_strategy` re-orders and re-finds the
current track by id. "Play next" gets its own `_up_next`, spliced into `_order` when consumed so
no track is reachable forwards but not backwards.

**What breaks.** The ordering is right and the *listening* is a lie: a counter bumped once per
`next_track` records a 10-second bail out of a 180-second track as a play, and every
recommendation derives from that counter.

### V4 — the transport reports seconds, subscribers judge them

`Player._flush` emits `(user, track, seconds_played)` exactly once before the cursor moves —
including under repeat-one, where the cursor does not move but the listen ended. Policy lives in
the subscriber: `ListeningHistory` applies a 0.5 threshold, `RoyaltyMeter` bills every second.

**What it costs.** Listeners run inside the transport lock, so a slow one stalls playback. And the
shuffle re-find is by track id, so a source list holding the same track twice resolves to the
first copy.

## Design patterns

**Strategy** appears twice, on the two things that genuinely vary. `QueueStrategy` decides
ordering; `SequentialStrategy` and `ShuffleStrategy` are interchangeable and the queue never
branches on which one it holds. `Recommender` is the seam where a real model eventually lands —
the two implementations here differ meaningfully in what they surface from identical history,
which the demo prints side by side. Notably, `RepeatMode` is *not* a strategy: it is a three-value
enum consulted at one point in `advance`, and making it three classes would be pattern-as-decoration
for behaviour that is genuinely a small branch.

**Observer** appears as `PlaybackListener`. `Player._flush` fans out to `ListeningHistory` and
`RoyaltyMeter`, neither of which the player knows anything about. This is the correct boundary
because the set of things interested in "a track finished" grows forever — analytics, royalties,
recommendations, social status, the year-in-review feature — and none of them should be able to
change the transport code.

**State machine** governs `Player`. `_LEGAL` maps each `PlayerState` to its permitted successors
and `_transition` raises `PlaybackStateError` naming both states. The demo pauses a stopped player
to show it rejected. Without this, pause-while-stopped silently leaves the player in a state where
`progress` reports against a track that is not playing.

**Cursor over a materialised order** is the shape of `PlaybackQueue`, and it is what the whole
design rests on. `_source` is what the user chose, `_order` is the strategy's output, `_cursor`
indexes into `_order`, and `_up_next` is an override list consulted before either. `set_strategy`
re-orders and then re-finds the current track by identity, which is why toggling shuffle does not
restart the song — the single behaviour that most cleanly separates a design that thought about
this from one that did not.

## Key decisions and trade-offs

I chose to keep `_source` and `_order` as separate lists rather than shuffling in place. Shuffling
in place is one line shorter and makes un-shuffling impossible — the original order is gone, so
turning shuffle off leaves the user in a random order forever. The cost is one extra list per
queue, which is nothing next to the audio buffers. I would only collapse them for a queue that can
never change ordering mid-session, which is not how any real player works.

I chose `set_strategy` to preserve the currently playing track by re-finding it in the new order,
rather than resetting the cursor to zero. This is the difference between a shuffle button that
feels correct and one that visibly restarts your song, and it costs one `index` call. The trade-off
is that it assumes track ids are unique within the order, which is false for a playlist containing
the same track twice — `index` finds the first occurrence, so shuffling during the second copy of
a repeated track jumps you to the first. Fixing that properly means the cursor addressing a queue
entry object rather than a bare id, which is the change I would make the moment duplicates
mattered.

I chose to splice `_up_next` entries into `_order` when they are consumed rather than playing them
outside the list. If "play next" tracks played outside the order, `previous` could not reach them
and the cursor would mean two different things depending on how you arrived. Splicing keeps one
coherent history to walk backwards through. The cost is that the played order diverges from what
the strategy produced, which is exactly what the user asked for.

I chose to have the player report listens on transition rather than continuously. `_flush` fires
in `next_track`, `previous_track` and `stop`, and it clears `_now` immediately so a listen can
never be reported twice. The trade-off is that a listen in progress when the process dies is lost
entirely — real clients heartbeat partial progress to the server for exactly this reason, and that
would be an additional event type rather than a change to this one.

I chose to gate scrobbling on a fraction of duration rather than a fixed number of seconds. A
fixed threshold treats a ninety-second interlude and a nine-minute track identically, which
distorts history in favour of short tracks. The trade-off is that a fraction under-counts very long
tracks, which is why the real service uses "thirty seconds or half the track, whichever comes
first" — a rule that belongs in `ListeningHistory`, where it is one constructor argument away.

I chose a single `RLock` in `Player` and no lock at all in `PlaybackQueue` or `Library`. The queue
is only ever touched through the player in normal operation, and the library is read-only after
construction. Putting a lock in each would be the reflexive-locking mistake; the honest cost is
that the demo mutates the queue directly, which a real client would not.

## Concurrency and failure modes

The shared mutable state that matters is inside `Player`: the state enum, the `NowPlaying`
position, and by extension the queue cursor. Two threads touch it — a UI thread issuing transport
commands and a playback thread reporting progress — so every public method takes one `RLock`. The
race that matters is `next_track` running concurrently with `progress`: without the lock, the
progress update can land on a `NowPlaying` that `_flush` has already reported and discarded, either
losing the listen or attributing seconds to the wrong track. `_flush` sets `_now` to `None` under
the same lock as the fan-out, which is what makes exactly-once reporting hold.

`RLock` rather than `Lock` because `play` and `next_track` both call `_transition`, and reentrancy
keeps the internal helpers callable without a second, lock-free copy of each.

What still breaks. Listeners run synchronously inside the lock, so a slow one stalls the transport
and a raising one aborts a skip after the listen has been reported but before the cursor moved —
the fix is to collect events under the lock and dispatch outside it, or to hand them to a queue
drained by a worker. `PlaybackQueue` is unguarded, so direct manipulation from another thread while
the player advances is a real race that the current structure does not prevent; making the queue
private to the player and exposing only transport methods would close it. The `_source`-to-`_order`
mapping assumes unique ids, as noted above, so duplicate tracks in a playlist misbehave under a
mid-session shuffle. A listen in flight when the process dies is lost. And nothing here handles the
cross-device case at all: two clients driving the same account's queue would need a server-side
authoritative cursor with version numbers, which is a different problem entirely.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The user hits shuffle in the middle of a song. The list-plus-index design shuffles in place and resets the cursor, so the current track restarts *and* the original order is gone — shuffle can never be turned off again. Every unit test passes; the bug is a one-star review.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Tracks can be browsed, put in a playlist, loaded into a queue, and played through with next and previous.
- Player state is an enum with guarded transitions, not a pair of `is_playing` / `is_paused` booleans that admits a nonsense fourth state.

### Senior — expected
- The source list, the play order and the cursor are three separate things, so toggling shuffle re-orders without restarting the current track or losing the original order.
- Repeat is consulted at **one** place, so repeat-one behaves identically whether a track ends naturally or the user hits next.
- "Play next" lives on the queue as an override and is spliced into the order when consumed — it never edits the saved playlist, and `previous` can still reach it.
- A finished listen is reported exactly once, with the seconds actually heard, before the cursor moves.

### Staff — differentiators
- Says unprompted that a skip must not count as a play, and that the *threshold* belongs in the subscriber rather than the transport — which is why royalties and recommendations can disagree about the same event.
- Notices that re-finding the cursor by track id breaks for a playlist containing the same track twice, and names the fix (address queue entries, not ids).
- Argues that `RepeatMode` should stay an enum rather than becoming a third Strategy, and can say what distinguishes a seam worth paying for from pattern-as-decoration.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Shuffling the list in place. It destroys the ability to turn shuffle off, and the bug only shows
up when someone tries it.

Resetting the cursor to zero when the ordering changes. The user's current song restarts, which is
a bug report even though every unit test passes.

Making repeat a special case inside skip and another special case inside natural-end. They are the
same transition and should go through one `advance`, otherwise repeat-one works when a track
finishes and not when the user hits next, or vice versa.

Counting every started track as a play. This is the mistake with the longest blast radius: it does
not break playback, it quietly corrupts every recommendation, chart and royalty number derived from
history, and nobody notices for months.

Modelling "play next" as an insertion into the playlist. The playlist is a saved user object;
queueing a song for this session must not edit it. Keeping the override on the queue rather than
the source is the fix.

Letting the player call the recommender directly. Recommendation is a read-side concern computed
from history; wiring it into the transport path couples the thing that must be fast to the thing
that will eventually be a network call to a model server.

Modelling player state as a pair of booleans. `is_playing` and `is_paused` admits four states of
which one is nonsense, and the nonsense one is reachable.

## Follow-up questions

1. **How do you make shuffle feel random rather than be random?** True uniform shuffle clusters
   the same artist together and users report it as broken. The fix is a constrained shuffle that
   spreads artists apart — a new `QueueStrategy` implementation, with no change anywhere else,
   which is the payoff for making ordering a strategy in the first place.
2. **How would you sync the queue across devices?** The queue becomes server-side state with a
   version number; each client sends transport commands and receives the authoritative cursor.
   Conflicts resolve last-writer-wins on the version, and the local queue becomes a cache.
3. **How do you support gapless playback and crossfade?** The player needs to prefetch the next
   track before the current one ends, which means `PlaybackQueue.upcoming(1)` is consulted early
   and the player holds two decoders. The queue interface already supports it; the transport does
   not.
4. **How would a real recommender plug in here?** It implements `Recommender` and reads
   `ListeningHistory` as its feature store. In production the call becomes an RPC, so the interface
   also needs a timeout and a fallback to the local heuristic — which is precisely why having two
   implementations already matters.
5. **How do you handle a track becoming unavailable mid-queue?** `advance` should skip it and emit
   an event rather than raise, which means the queue needs a availability check against the
   library on each advance and a policy for what "unavailable" means.
6. **What if a playlist is edited while it is playing?** The queue holds a snapshot in `_source`,
   so the current session is unaffected — deliberate, but it means the user sees a stale order.
   Reacting live requires the queue to observe the playlist and re-order while preserving the
   cursor, which is `set_strategy` generalised.
7. **How would you implement "radio" — an infinite queue seeded by a track?** The queue stops being
   a finite list and becomes a generator: when `remaining` drops below a threshold, ask the
   recommender for more and append. `advance` barely changes, which is a good sign about the
   decomposition.
8. **How do you count a play for royalty purposes versus for recommendation purposes?** They are
   different thresholds on the same event, which is exactly why both are separate listeners rather
   than one counter. `RoyaltyMeter` accrues raw seconds; `ListeningHistory` applies a threshold.
9. **How would you support offline playback?** The library becomes a cache with a sync layer, and
   the playback events queue locally until reconnection. The observer boundary means the buffering
   listener is one more implementation of `PlaybackListener`.

## Complexity

Let `N` be the library size, `Q` the queue length, `A` the tracks by one artist and `G` the tracks
in one genre.

`Library.get`, `by_artist` and `by_genre` are O(1) lookup plus O(result) materialisation.
`search` is O(N) — a linear scan, which is the operation the search-index problem replaces with an
inverted index.

`PlaybackQueue.load` is O(Q) for the strategy's ordering (`ShuffleStrategy` is O(Q) for a
Fisher-Yates pass). `advance` and `previous` are O(1) except when consuming an up-next entry, where
the list splice is O(Q). `set_strategy` is O(Q) to re-order plus O(Q) for the `index` call that
re-finds the current track. `upcoming(k)` is O(Q) because it builds the concatenated tail before
slicing; a real implementation would slice lazily.

Player transport methods are O(1) plus O(listeners) for the flush. `MoreOfTheSameArtistRecommender`
is O(distinct artists played times A) in the worst case, and `GenreAffinityRecommender` is
O(distinct tracks played + distinct genres times G) — both effectively bounded by the limit, since
they return as soon as they have enough.

Space is O(N) for the library plus O(N) across its two indexes, O(playlist length) per playlist,
O(Q) for source and order (twice the queue, deliberately), and O(distinct tracks played) for
history.

## Run it

```bash
python3 problems/music-streaming/solution.py
```

The demo builds a jazz playlist, plays a track to completion and asserts it scrobbles, then skips
one after ten seconds and asserts it is recorded as a skip rather than a play. It toggles shuffle
mid-session and asserts the current track did not restart, queues a track with "play next" and
shows it jumping ahead of the shuffle order, and demonstrates repeat-one holding position while
still counting the listen. It then drains the queue to trigger `QueueExhaustedError`, wraps with
repeat-all, rewinds past the start, and shows an illegal pause-from-stopped rejected by the state
machine. It closes by running both recommenders over the same listening history to show them
returning different suggestions, and confirms both observers saw the same events.
