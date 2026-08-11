# Bowling Alley

> Build the ten-pin scoring machine - strikes, spares and the tenth frame - and the lane and
> session management that turns one scorecard into an alley with several parties bowling at once.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/bowling-alley)

## Problem


Ten frames, two balls each, ten pins. Knock them all down with the first ball and you have a strike,
worth ten plus your next two balls; clear them with the second and you have a spare, worth ten plus
your next one; otherwise you score what you knocked down. The tenth frame is different: a mark there
buys you extra balls, so a perfect game is twelve strikes and 300 points, not ten strikes.

The scoring is the classic part and it has one structural trap. It is natural to give `Frame` a
`score()` method, and it does not work: a strike's value depends on balls that have not been thrown
yet, possibly two frames away, and a frame cannot see them. Either you pass the whole card into the
frame - at which point it is not the frame's method - or you accept that scoring is a walk over the
card and put it somewhere that can see the whole card. That is the decomposition this problem is
testing. The frame owns what it *can* own: which rolls are legal, and when it is finished.

The second half of the question is usually asked as a follow-up and is where candidates run out of
material: an alley has twenty lanes, parties arrive, several bowlers share a lane and take turns,
and lanes go out of service. That is a different kind of problem - lifecycle and assignment rather
than arithmetic - and it is the only part with real contention. Two parties asking for a lane at the
same time must not get the same lane, which makes find-and-claim the one operation that needs a lock.

## Requirements


### Functional

1. Accept rolls into ten frames, rejecting impossible pin counts and frame totals over ten.
2. Handle the tenth frame's different rules: a strike or spare buys a third ball, and the rack
   resets appropriately.
3. Score strikes as ten plus the next two balls and spares as ten plus the next one, producing a
   running cumulative total.
4. Leave a frame unscored until its bonus balls have actually been thrown.
5. Support an alternative scoring rule set without changing the frames.
6. Render a scorecard with the conventional X and / marks.
7. Rotate turns between several bowlers on one lane, passing the turn when a frame closes.
8. Assign an available lane to an arriving party, atomically, and refuse when the alley is full.
9. Take a lane out of service, but not while a game is in progress.

### Non-functional

Lane assignment must be thread-safe: it is a find-and-claim over shared state and the whole point is
that two parties cannot be given the same lane. Nothing else locks - a game in progress is owned by
one lane, and a frame by one game. Scoring is a pure function of the frames, so a scorecard can be
computed at any point, including mid-game, without mutating anything. No I/O, no randomness, so
every score in the demo is asserted exactly.

### Out of scope

Pinsetter hardware and foul detection, handicaps and league scoring, reservations and pricing,
persistence, and the no-tap and low-ball variants. Candlepin and duckpin bowling use three balls per
frame and different scoring; they would be another `ScoringRule` plus a frame variant, and are
called out as a follow-up rather than built.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Game.roll(pins) -> Frame`
Routes the ball into whichever frame is still open and returns it.
- **Caller must** supply a pin count that is legal *for the standing rack*, which is not the same as
  0–10. In frames one to nine the two balls may not sum past ten. In the tenth the rack resets after
  a mark, so a ten on the third ball is legal after `X X` and illegal after `X 4`.
- **Guarantees** the roll is either fully accepted or fully rejected — a refused ball leaves the frame
  and the game exactly as they were, so the bowler simply rolls again.
- **Raises** `InvalidRollError` (impossible count, or over the standing rack), `FrameCompleteError`
  (the frame already has every ball it is entitled to), `GameCompleteError` (all ten frames closed).
  Three distinct conditions, three distinct types.

### `Game.score_card(rule=None) -> ScoreCard`
- **Guarantees** a frozen snapshot — rendered frame strings plus cumulative totals — that does not
  change when the game continues. Scoring is a pure walk over the frames and mutates nothing, so this
  is safe to call mid-game, repeatedly.
- **Guarantees the cumulative list stops early rather than lying.** A frame whose bonus balls have not
  been thrown yet produces **no entry at all**: after `X 3` the list is empty, not `(13,)` and not
  `(None, …)`. A short list means "these are final", which is exactly what a real scoreboard shows.
  Callers must not assume `len(cumulative) == 10`.
- Passing a rule scores the **same rolls** under different arithmetic without replaying a ball, which
  is how one card reads 133 traditionally and 162 under World Bowling.

### `GameSession.roll(pins) -> Frame`
- **Guarantees** the turn passes when the **frame** closes, not after a fixed number of balls — a
  strike is one roll and still ends the turn.
- **Guarantees** rotation skips bowlers who have already finished, so a fast player does not stall the
  party at the end.
- **Raises** `GameCompleteError` once every bowler is done, plus anything the underlying frame raises.

### `Alley.reserve(players, rule=None) -> Lane`
The one contended operation in the whole design.
- **Guarantees** find-and-claim is **atomic**: the scan for a free lane and the claim happen under one
  lock, so two parties can never be handed the same lane.
- **Guarantees** the returned lane already has a started session — there is no separate start step to
  race with.
- **Raises** `NoLaneAvailableError` immediately when every lane is busy. There is **no queue and no
  fairness**: contending threads get whatever order the OS gives them.

### `Lane.roll(pins) -> Frame` / `Lane.close_for_maintenance() -> None`
The lane frees itself automatically when the last bowler finishes — no explicit checkout, which makes
the common path correct and leaves a lingering party unprotected. `close_for_maintenance` **raises**
`LaneUnavailableError` on a lane mid-game rather than silently allowing the transition;
`Lane.roll` raises the same type when there is no session.

### Read-only views
`frame.is_strike`, `frame.is_spare`, `frame.is_complete`, `frame.result`, `frame.render()`,
`game.current_frame`, `game.is_complete`, `game.total`, `session.current_game`,
`session.is_complete`, `session.standings()`, `alley.available`.
- **Snapshot vs live:** `alley.available` is a consistent count taken under the lock and stale the
  moment it returns. Do not check it and then reserve — call `reserve` and handle
  `NoLaneAvailableError`. `current_frame` returns the **live** frame; adding rolls to it directly
  bypasses the game's completion check.
- **Nothing below the lane is thread-safe, deliberately.** A session, its games and its frames are
  reached by exactly one party; locking them would be decoration.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
