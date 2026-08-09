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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `FrameResult` | Enum: open, spare, strike, or still incomplete |
| `Frame` | One frame's rolls, its legality rules and its completion rule - but not its score |
| `TenthFrame` | Overrides completion and validation for the frame that genuinely differs |
| `ScoreCard` | Frozen value object: the rendered frames and the cumulative totals |
| `ScoringRule` | Abstract scoring walk over a whole card |
| `TenPinScoring` | Traditional bonus scoring: strike plus next two, spare plus next one |
| `WorldBowlingScoring` | Current-frame scoring used in international play: a strike is a flat 30 |
| `Game` | Ten frames for one bowler; routes rolls to the open frame and delegates arithmetic |
| `LaneStatus` | Enum: available, in use, under maintenance |
| `GameSession` | A party of bowlers; rotates the turn when the current frame closes |
| `Lane` | Owns one session, refuses to start when unavailable, frees itself when the game ends |
| `Alley` | Holds the lanes and hands them out atomically under a lock |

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

## Design evolution

### V1 — one flat list of rolls, scored by walking an index

`rolls: list[int]`, and a `score()` that walks it: a ten adds ten plus the next two entries and
steps one, otherwise take two.

**What breaks.** It only works on a *finished* card. Nothing in a flat list refuses 6 then 5 in
one frame, and the scoreboard must print frame 1's box while frame 2 is still being thrown — which
an index walk cannot do without guessing where the frames began.

### V2 — frames own their rolls and their legality

`Frame.add_roll` bounds the pin count and refuses a second ball that exceeds the rack;
`is_complete` is strike-or-two-balls, and `Game` routes each roll to `current_frame`.

**What breaks.** The tenth. `X 10 10` is a legal tenth and an impossible first — a mark there buys
a third ball and resets the rack, so `rolls[0] + rolls[1] > 10` is fine in one frame and a
violation in the other nine. One name, two machines.

### V3 — `TenthFrame` overrides the two things that differ

`add_roll` stays the template — bounds, completeness, then a `_validate` hook — and `TenthFrame`
supplies its own hook and `is_complete`, encoding the rack exactly: after `X 4` a third ball of 7
is refused, after `X 10` ten is legal.

**What breaks.** Scoring. A strike in frame 3 is worth ten plus the next two balls, sitting in
frame 4 or split across 4 and 5; after `X` then `3` its value does not need looking up — it does
not exist yet.

### V4 — scoring as a whole-card walk that stops early

`ScoringRule.cumulative(frames)` walks the card and `break`s the moment a frame's bonus balls are
missing, so the running total is a *shorter tuple* rather than a wrong number. As a strategy it
lets `WorldBowlingScoring` score identical frames differently.

**What it costs.** The card is re-walked on every roll, and the rule asks
`isinstance(frame, TenthFrame)` — the tenth's special case leaks out of the class built for it.

## Design patterns

**Strategy** for scoring. `ScoringRule` exists because two rule sets genuinely exist -
`TenPinScoring` is what a bowling alley uses and `WorldBowlingScoring` is what World Bowling
adopted so the running total is legible on television. The demo scores one set of rolls both ways
and gets 133 and 162, which is the concrete proof that the seam is load-bearing rather than
decorative. It also means `Game.score_card` can take a rule per call, so a card can be re-scored
under a different rule set without replaying a single ball.

**Template Method** on `Frame.add_roll`. The base method does the invariant part - range check,
completion check, append - and delegates the varying part to `_validate`, which `TenthFrame`
overrides. That is why the tenth frame's peculiar rack-reset rule lives in eight lines rather than
being an `if frame.number == 10` sprinkled through the game.

**Inheritance where it is actually justified.** `TenthFrame` overrides `is_complete`, `_validate`,
`is_spare` and `render` - four behaviours, not four data values - which is the bar this repo sets
for subclassing. A `Frame` with an `is_tenth` boolean would need that boolean tested in every one of
those methods.

**State** as enums at two levels: `FrameResult` for the card and `LaneStatus` for the alley. The
lane transitions available to in-use on start and back to available when the session finishes, and
`close_for_maintenance` refuses the illegal transition rather than silently allowing it.

## Key decisions and trade-offs

I chose to keep scoring off `Frame` entirely. It is the decision the whole design turns on: a
strike's value lives in the next two balls, so a frame that scores itself needs a reference to the
frames after it, and now every frame knows the card and the card knows every frame. Making scoring a
walk over an ordered sequence keeps `Frame` a value-ish object with one job. The cost is that
scoring is O(frames) rather than incremental, which for ten frames is irrelevant; if I were scoring
a stream of a million games I would keep a running total and patch it when bonus balls land.

I chose to have `cumulative` stop early rather than emit placeholder scores. A card after `X 3` has
no scorable frame at all - the strike needs one more ball - and returning `(13,)` or `(None, ...)`
would be a lie or a type problem. A short list means "these frames are final", which is exactly what
a real scoreboard shows: blank until the bonus arrives. The demo asserts the empty tuple because
that behaviour is the one candidates most often get wrong.

I chose `TenthFrame` as a subclass over a flag on `Frame`. The two differ in four behaviours, and
the alternative is conditional logic in each of them. The trade-off is that `TenPinScoring` has to
do an `isinstance` check to know not to apply bonus rules to the tenth - a type test in a scoring
walk is a smell I accept here because the alternative is a `bonus_applies` property on `Frame` that
exists only to serve one rule. If a third frame type appeared I would flip and make it a property.

I chose to lock only `Alley.reserve`. The lane, the session and the frames beneath it are reached by
exactly one party at a time, so locking them would be pattern decoration. Assignment is different:
scanning for an available lane and claiming it is check-then-act on shared state, and without the
lock two parties both see lane 3 free. The demo starts six threads on a barrier so they collide
deliberately and asserts that exactly four distinct lanes are granted.

I chose to free the lane automatically when the last bowler finishes rather than requiring an
explicit close. It makes the common path correct by default. The trade-off is that a party lingering
on a finished lane has no protection - a real alley wants an explicit checkout with a grace period,
which would be a fourth `LaneStatus` rather than a change to the model.

## Concurrency and failure modes

The contended resource is lane assignment and nothing else, which is worth saying explicitly because
the instinct is to lock the game. `Alley.reserve` holds the lock across the scan and the claim, so
the find-and-claim is atomic; `available` also takes it, so the count is a consistent snapshot
rather than a torn read. Everything below the lane is confined: a `GameSession` is reached only
through its lane, and its `Game` and `Frame` objects only through it.

What still breaks. `available` is a snapshot that is stale the instant it returns, so a caller that
checks it and then reserves can still be refused - the correct pattern is to call `reserve` and
handle `NoLaneAvailableError`, which is why the demo does exactly that rather than checking first.
There is no timeout or fairness in the reservation: six threads contending get whatever order the
OS gives them, and a queue of waiting parties would need a condition variable and a wait list rather
than an immediate exception. And the reservation is not durable - a crash between claiming a lane
and starting the session leaves a lane marked in use with a session nobody is bowling, which is the
generic hold-then-confirm failure and wants a lease with an expiry rather than a flag.

Within a game the failure modes are validation ones, and the tenth frame is where they hide. A roll
of 4 after `X 4` must be rejected only if it plus the previous ball exceeds the standing rack, while
a roll after `X X` faces a fresh rack and may legally be another ten. Getting that wrong lets 300 be
exceeded or forbids a legal game, and both bugs are invisible on ordinary cards.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The tenth frame's bonus balls. A mark buys a third ball, and whether that ball
> may be a ten depends on whether the rack was reset: legal after `X X`, illegal after `X 4`. Get it
> wrong in one direction and 300 can be exceeded; wrong in the other and a legal perfect game is
> refused. Both bugs are completely invisible on an ordinary card. Next to it sits the scoring half:
> a strike whose bonus balls have not been thrown must produce **no** running total, not a
> provisional one that changes later.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Ten frames accept rolls, strikes and spares score as ten plus the next balls, and a perfect game
  totals 300.
- Frames are objects that know their own rolls and completion rule, not a flat list of integers with
  index arithmetic — so "was that a spare" is a property, not a re-derivation.

### Senior — expected
- `score()` is **not** on `Frame`. A strike is worth balls that live two frames away, so scoring is a
  walk over the ordered card, and the frame owns only what it can see: legality and completion.
- The tenth frame is a subclass overriding completion, validation, spare detection and rendering —
  four behaviours, not four data values — rather than an `is_tenth` flag tested in each of them.
- Cumulative totals stop at the last frame whose bonus has actually landed; a running total that
  later changes is worse than a short one.
- Turn rotation asks the frame whether it closed rather than counting rolls, so a strike still ends
  the turn.

### Staff — differentiators
- Identifies lane assignment as the **only** contended operation and says why locking the game or the
  frame would signal not having found the contention — everything below the lane is confined to one
  party.
- Notices that a boolean lane status cannot express "claimed but maybe dead", and proposes a lease
  with an expiry for the crash between reserving and starting play.
- Accepts the `isinstance` check the tenth frame forces on the scoring walk, names it as a smell, and
  states the condition under which it would flip to a `bonus_applies` property — a third frame type.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Putting `score()` on `Frame`. It is the single most common structural error here, and it forces
every frame to hold a reference to the card.

Scoring from a flat list of rolls with index arithmetic. It works - it is the classic Uncle Bob
kata solution - but it throws away the frame objects that the lane, the scorecard renderer and the
validation all need, and it makes "was that a spare" a re-derivation rather than a property.

Treating the tenth frame as "two rolls, plus bonus rolls appended somewhere else". The bonus balls
belong to the tenth frame; putting them in an eleventh frame or a separate list means the card has
eleven cells and the perfect game has to be special-cased.

Scoring a strike before its bonus balls exist. Producing a running total that later changes is worse
than producing a short one.

Allowing the second ball of a frame to exceed the standing pins, or forbidding a legal third ball in
the tenth after two strikes.

Rotating turns by "every two rolls". A strike is one roll and still ends the turn; the turn passes
when the *frame* closes, which is why `GameSession` asks the frame and not the roll count.

Locking the game or the frame. There is no cross-thread access there, and it signals that the
candidate has not identified where contention actually is.

Checking `alley.available` before reserving. Classic check-then-act; the count is stale by the time
you use it.

## Follow-up questions

1. **How would you support candlepin or duckpin, with three balls a frame?** The frame's completion
   rule and the scoring rule both change, so it is a `Frame` subclass plus a `ScoringRule`
   implementation - which is precisely the pair of seams already in the design.
2. **How would you add handicap and league scoring?** Handicap is a per-bowler adjustment applied to
   a finished card, so it decorates `ScoringRule` rather than replacing it. League standings are an
   aggregate over `ScoreCard`s, which is why the card is a value object and not a live view.
3. **How would you make lane reservation fair under load?** Replace the immediate
   `NoLaneAvailableError` with a queue: parties wait on a condition variable, and a lane freeing up
   signals the longest waiter. That also gives you the data for a wait-time estimate.
4. **How do you handle a crash between reserving a lane and starting play?** Make the claim a lease
   with an expiry that a heartbeat renews, so an abandoned reservation frees itself. A boolean
   status cannot express "claimed but maybe dead".
5. **How would you feed this from real pinsetter hardware?** Rolls arrive as events with a lane id
   and a pin mask rather than a count, so `Lane.roll` takes an event and the pin mask enables split
   detection and foul handling. The event stream also needs idempotency - a duplicated sensor
   reading must not count twice - which means a sequence number per roll.
6. **How would you support pause and resume, or a bowler leaving mid-game?** `GameSession` needs a
   per-bowler status so `_advance` can skip them, and the completion test becomes "every active
   bowler is finished". That is a small change precisely because turn advancement is already asking
   a question rather than counting.
7. **How would you show a live scoreboard to twenty lanes?** Each roll produces an event; the
   scoreboard subscribes per lane and recomputes that card, which is cheap because scoring is a
   ten-element walk. Broadcasting the whole alley on every ball is the thing to avoid.
8. **How would you test the scoring machine?** The known-answer cases - 300, 150, 0, and the
   textbook 133 - plus property tests: the total never exceeds 300, the cumulative sequence is
   non-decreasing, and a card is only as long as the frames whose bonuses have landed.

## Complexity

Let f = 10 frames. `Frame.add_roll` is O(1). `TenPinScoring.cumulative` is O(f) frames, and each
frame's bonus lookup walks at most the next two frames' rolls, so it is O(f) overall with a small
constant - the `_following_rolls` generator is sliced to two elements and stops. Rendering a card is
O(f). `Game.roll` is O(f) as written because `current_frame` scans for the first incomplete frame;
caching the index would make it O(1) and is not worth it for ten frames. `GameSession.roll` is O(1)
plus the game's cost, and `_advance` is O(players). `Alley.reserve` is O(lanes) under the lock.
Space is O(f) rolls per bowler, O(players) per session, O(lanes) per alley.

## Run it

```bash
python3 problems/bowling-alley/solution.py
```

The demo scores a perfect game at 300, an all-spares game at 150, gutter and open games, and the
textbook mixed card at 133; shows a strike staying unscored until its bonus balls are thrown;
re-scores the same rolls under World Bowling rules for 162; rejects an over-count in a normal frame,
an illegal third ball on a standing rack in the tenth, a fourth ball, and a roll after the game ends;
rotates three bowlers on one lane so that a strike still ends the turn; then races six threads for
four lanes and asserts exactly four distinct lanes were granted and two parties turned away.
