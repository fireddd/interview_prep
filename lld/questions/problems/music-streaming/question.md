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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
