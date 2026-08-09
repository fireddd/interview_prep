# CricInfo

> Model a live cricket match as an append-only stream of ball events, and derive every scorecard,
> statistic and commentary line as a projection over that stream.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/cricinfo)

## Problem

Design the live-scoring core of a cricket information service. A scorer at the ground records one
ball at a time. From that single input stream, the system has to produce a running score, a
batting card per batter with runs, balls faced, fours, sixes and strike rate, a bowling card per
bowler with overs, runs conceded, wickets and economy, an over-by-over breakdown, a text
commentary feed, milestone alerts, and a cached scoreboard that a very large number of clients
poll.

The temptation is to model the scorecard as the primary object and mutate it as balls arrive. That
is the wrong way round, and the interviewer is watching for you to notice. The ball is the fact;
everything else is derived. Once you invert it — an immutable `BallEvent` appended to a log, with
every view as a fold over that log — a whole class of problems evaporates. Adding a new statistic
means adding a subscriber, not editing the scorer. Correcting a mis-recorded ball means appending
a reversal. Rebuilding after a crash means replaying. And the "how would you add X" follow-up,
whatever X is, has the same answer.

The domain rules are where the detail lives, and they are not decoration: a wide does not count as
a ball faced but does concede a run; a no-ball concedes a run and the batter still gets credit for
what they hit; byes and leg byes are runs against the team but not against the bowler; a run-out is
a wicket for the innings but not for the bowler. Each of those is a place where a naive
implementation quietly produces wrong numbers, and getting them right is what separates a design
that models cricket from one that counts integers.

## Requirements

### Functional

1. A match is scheduled between two squads in a format that sets the over limit.
2. The match moves SCHEDULED to LIVE to INNINGS_BREAK to LIVE to COMPLETED, or to ABANDONED; no
   other transition is legal and no ball may be recorded outside LIVE.
3. Each ball is recorded once with striker, non-striker, bowler, runs off the bat, optional extra
   and optional dismissal, and is appended immutably to a log.
4. Extras are handled correctly: wides and no-balls do not count as balls faced, byes and leg byes
   are not charged to the bowler.
5. Dismissals increment the innings wicket count; only bowler-credited dismissals appear in the
   bowling figures.
6. Balls group into overs; a completed over with no runs is a maiden.
7. An innings ends at ten wickets or the format's over limit, after which further balls are
   rejected.
8. Batting and bowling cards, run rate, and overs bowled are all derived, never separately
   maintained.
9. Subscribers receive every ball: commentary (with a pluggable generator), milestone alerts, and
   a cached scoreboard snapshot.
10. The match result is computed by the format.

### Non-functional

Reads vastly outnumber writes — one scorer, millions of viewers — so the design pushes work onto
the write path and keeps the polled read O(1) via `ScoreboardCache`. Appending the ball, folding
it into the innings and publishing it must be atomic, because the log is the source of truth for
every projection. The clock is injected so ball timestamps are deterministic. The whole match fits
comfortably in memory: a T20 innings is at most a few hundred events.

### Out of scope

Persistence, replication and the fan-out to actual clients. Test matches with follow-ons, declared
innings and multiple days. Duckworth-Lewis-Stern, rain interruptions and reduced overs. Powerplay
and fielding-restriction rules. Bowler quotas and the rule that a bowler may not bowl consecutive
overs — the model records who bowled, it does not police the rotation. Player career statistics
across matches. Ball-by-ball video, field placements, and wagon wheels.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Player` | Immutable squad member with a role. |
| `Role` | Closed set of player roles. |
| `Team` | Immutable squad. |
| `Extra` | Closed set of extras, carrying whether the ball counts and its penalty. |
| `Dismissal` | Closed set of dismissal types; knows whether the bowler is credited. |
| `BallEvent` | The immutable fact everything else is derived from. |
| `BattingCard` | Per-batter projection: runs, balls, boundaries, strike rate, dismissal. |
| `BowlingCard` | Per-bowler projection: balls, runs conceded, wickets, maidens, economy. |
| `Over` | A group of balls with one bowler; knows completeness and maiden status. |
| `Innings` | The fold: totals, wickets, overs, and both card collections. |
| `MatchFormat` | Interface: over limit plus how a result is decided. |
| `T20Format` | Twenty overs a side. |
| `OneDayFormat` | Fifty overs, same result rules. |
| `CommentaryGenerator` | Interface: render one ball as text. |
| `TerseCommentary` | Scorecard shorthand, as a data feed emits. |
| `ColourCommentary` | Broadcast phrasing with the match situation folded in. |
| `ScoreObserver` | Protocol for ball-stream subscribers. |
| `CommentaryFeed` | Observer rendering each ball through a generator. |
| `MilestoneWatcher` | Observer firing once per fifty, hundred and five-wicket haul. |
| `ScoreboardCache` | Observer maintaining the O(1) snapshot clients poll. |
| `MatchState` | Closed set of match states. |
| `Match` | Owns the event log and innings; the single write path and the publisher. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `record_ball(striker_id, non_striker_id, bowler_id, runs_off_bat=0, extra=Extra.NONE, extra_runs=0, dismissal=None, dismissed_id=None) -> BallEvent`
The single write path. Everything else in this contract is a read of what this produced.
- **Caller must** submit balls in the order they were bowled and supply player ids belonging to
  the match squads. Legal deliveries are numbered by the match, not by the caller.
- **Guarantees** the returned `BallEvent` is **immutable and permanent**. There is no edit and no
  delete anywhere in this API; a mis-recorded ball is corrected by appending a compensating event,
  which the caller must construct itself.
- **Guarantees** the append, the fold into the innings, and delivery to every subscriber happen
  atomically. No reader and no subscriber can observe an innings total that includes a ball not
  yet in the log, or a log entry not yet folded in.
- **Guarantees** the cricket rules are applied consistently everywhere the number appears: a wide
  or no-ball concedes runs and does **not** count as a ball faced or advance the over; byes and
  leg byes count against the team but not against the bowler; a run-out is an innings wicket but
  is not credited in the bowling figures. The caller states the facts; it does not do the
  accounting.
- **Guarantees** validation happens **before** the append, so a rejected ball never enters the log
  and leaves no trace in any projection.
- **Guarantees** every event carries a monotonic `sequence`, so a lagging consumer can detect a
  gap and re-read the log rather than silently missing a wicket.
- **Raises** `MatchNotLiveError` (the match is not in a state that accepts balls),
  `InningsCompleteError` (ten wickets or the over limit already reached),
  `UnknownPlayerError` (a player id is not in either squad). Nothing is recorded in any case.
- **No idempotency.** Submitting the same ball twice records it twice. Deduplication is the
  caller's problem and needs an idempotency key this API does not currently accept.

### `start_innings(batting, bowling) -> Innings` / `end_innings()` / `complete() -> str`
- **Guarantees** the match state machine is enforced at every step: no ball outside a live match,
  no resumption after completion, and abandonment reachable from any live state.
- `complete` **guarantees** the result string is computed by the configured format, so a T20 and
  an ODI decide the same scoreline the same way and the difference lives in one place.
- **Raises** `IllegalMatchTransitionError`, leaving the match exactly as it was.

### `scorecard() -> list[str]`
- **Guarantees** a **snapshot rendered on demand** from the projections — nothing is stored and
  nothing is cached at this level. Two consecutive calls during a live match legitimately differ.
- **Guarantees** every number here is derivable from the ball log. If the card and a replay of the
  log disagree, the log is right; that is what makes drift detectable rather than permanent.

### `transition_to(target)` — explicit state control for operators (abandonments, breaks).
**Raises** `IllegalMatchTransitionError` for anything the transition table forbids.

### `subscribe(observer) -> None`
- **Guarantees** every subscriber sees **every ball, exactly once, in order**. None is skipped and
  none is reordered.
- **Guarantees** delivery is **synchronous and inside the write lock**, so a slow subscriber
  stalls the scorer. That is the deliberate price of the ordering guarantee above.
- **Caller must** make handlers total: an observer that raises propagates into `record_ball`.

### Read-only views
`current_innings` and `name_of(player_id)`. `current_innings` is a **live object**, not a copy —
its totals move under a caller holding it, so read what you need in one go rather than comparing
two reads. `name_of` **raises** `UnknownPlayerError` rather than returning a placeholder.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — mutate the scorecard as balls arrive

A `Scorecard` object holds the total, the wickets and a row per player. The scorer calls
`add_runs(batter, bowler, 4)` and every counter moves. It is the obvious model: the scorecard is
what the viewer sees, so make it the thing you store.

**What breaks.** The scorer types 4 for a ball that went for 6. There is nothing to correct — the
totals absorbed the number and no record of the ball survives, so fixing it means hand-editing six
counters and hoping they were the right six.

### V2 — append-only ball log, recompute on read

`BallEvent` becomes the immutable fact, appended to a log. A correction is a reversal event rather
than an edit. Every card is a fold over the log, so nothing can disagree with anything else.

**What breaks.** Reads outnumber writes by about a million to one, and each poll now folds three
hundred events. Worse, commentary and milestone alerts want the same pass, so the read endpoint
grows a branch per derived view — and adding win probability means editing it again.

### V3 — fold on write, publish to subscribers

`Innings.apply` maintains running totals as each ball lands, so a scoreboard read is O(1).
`Match.record_ball` then publishes the ball to `ScoreObserver`s — `CommentaryFeed`,
`MilestoneWatcher`, `ScoreboardCache` — none of which know about each other.

**What breaks.** `BattingCard.apply`, `BowlingCard.apply` and `Innings.apply` each ask "does this
ball count?" and each answers it with its own `if extra == WIDE or ...` chain. Three definitions of
a ball, and they will drift — a leg bye charged to the bowler in one place and not the other. Balls
also keep folding in after the innings is over, because nothing gates the write path.

### V4 — rules in the enums, states in a table, one lock

`Extra` carries `counts_as_ball` and `penalty`; `Dismissal` carries `credited_to_bowler`. One fact,
one home, three consumers reading it. `_LEGAL` plus `transition_to` reduces `record_ball` to a
single state guard, and its `RLock` makes append, fold and publish one atomic step so no observer
ever sees a half-applied ball.

**What this costs.** The log and the fold are redundant by construction — you maintain both and
trust the fast one, replaying only to verify a suspected drift. Observers also run inline on the
scorer's thread, so a slow subscriber slows scoring.

## Design patterns

**Observer** is the spine of this design, not an add-on. `Match.record_ball` folds the ball into
the innings and then publishes it to every `ScoreObserver`. `CommentaryFeed`, `MilestoneWatcher`
and `ScoreboardCache` are three completely different derived views built from the same event with
no knowledge of each other, and adding a fourth — a win-probability model, a partnership tracker,
a push-notification sink — requires no change to any existing class. That is the property the
event-stream framing buys, and it is the answer to almost every follow-up.

**Strategy** appears twice. `CommentaryGenerator` varies by audience and language, and the demo
runs two feeds side by side over the identical stream. `MatchFormat` varies the over limit and the
result rule, which is genuinely all that differs between T20 and ODI at this level of modelling —
`OneDayFormat` subclassing `T20Format` is honest rather than lazy, because the behaviour really is
shared and only the constant differs.

**State machine** is `_LEGAL` plus `Match.transition_to`. A match has five states and a specific
graph — you can abandon from anywhere live, you can never resume from completed — and encoding it
as a table means `record_ball` needs a single guard rather than a chain of boolean checks.

**Enum-with-behaviour** is worth naming separately because it is where the domain rules live.
`Extra` carries `counts_as_ball` and `penalty` as members, and `Dismissal` carries
`credited_to_bowler`. The alternative is an `if extra == WIDE or extra == NO_BALL` chain repeated
in `BattingCard`, `BowlingCard` and `Innings`, which is exactly how these systems end up with
three subtly different definitions of "a ball".

## Key decisions and trade-offs

I chose to **make the ball the entity and everything else a projection**, rather than mutating a
scorecard in place. It costs a fold on every write and a little more code up front. It buys replay,
correction by appending a reversal rather than editing history, trivially added derived views, and
a single audit trail that explains any number on the screen. I would not flip this for any version
of the problem — it is the decision the whole design rests on — but I would add periodic snapshots
if a Test match's ten thousand balls made replay slow.

I chose to **put extras logic in the `Extra` enum** rather than in the scoring code. The rule "a
wide does not count as a ball faced but concedes a run" is one fact and it must have exactly one
home; three consumers read it (`BattingCard`, `BowlingCard`, `Innings`) and if each implements it
the three will drift. The cost is a slightly unusual enum with a custom `__init__`, which is worth
a sentence of explanation in the room.

I chose to **derive the score from the accumulated fold rather than recompute from the log on each
read**. `Innings.apply` maintains running totals, so a scoreboard read is O(1). Pure recomputation
from the log would be more obviously correct but O(n) per read, and reads outnumber writes by
perhaps a million to one here. The safety net is that the log is still complete, so any suspected
drift can be checked by replaying — keep both, use the fast one, verify with the slow one.

I chose to **let the bowling card charge byes and leg byes to nobody** rather than modelling a
separate extras bucket per bowler. It matches how cricket scorecards actually read: the bowler's
runs-conceded excludes them and the innings extras total includes them, so the two numbers do not
sum to the innings total, which surprises people until they see a real scorecard.

I chose **not to enforce bowler rotation** — that a bowler may not bowl consecutive overs, and that
a bowler has a quota. It is a legitimate rule and it is deliberately out of scope, because
enforcing it adds a validator that would obscure the event-stream point without teaching anything
new. Stating the cut is worth more than implementing it; the place it would go is a validator
chain in front of `record_ball`, which is also where no-ball free-hit logic belongs.

## Concurrency and failure modes

There is one writer in reality — the scorer — and many readers, so the lock in `Match` is not
about contending writes. It exists because appending to the log, folding into the innings and
notifying observers must appear atomic to a reader: a client that saw the innings total include a
ball that is not yet in the log would be reading a state that never existed, and any projection
rebuilt from the log at that moment would disagree with the live view. Validation (match live,
players known) happens *before* the lock and before the append, so a rejected ball never enters
the log at all — the demo asserts exactly this.

Observers are notified inside the lock and synchronously, which is the deliberate trade: it
guarantees every subscriber sees balls in order and none is skipped, at the cost of a slow
subscriber stalling the scorer. For a real deployment the commentary feed and the push fan-out
would sit behind a bounded queue with a sequence number, and `BallEvent.sequence` exists precisely
so a lagging consumer can detect a gap and re-read the log rather than silently missing a wicket.

What still breaks: a mis-recorded ball cannot be edited, only reversed by appending a compensating
event — the code does not implement that, and saying so is more honest than pretending mutation is
fine. `MilestoneWatcher` remembers what it has announced in its own state rather than deriving it,
so a rebuilt watcher replayed over the log would re-announce every fifty; making it idempotent
means keying announcements on the ball sequence that triggered them. Duplicate submission of the
same ball is not detected — the scorer's client should send an idempotency key, and `sequence`
should be assigned by the client rather than the match. And an innings that ends mid-over leaves an
`Over` object that is neither complete nor a maiden, which is correct but easy to mishandle in a
renderer.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A wide off which the batters run two. Three runs go to the team, three are
> charged to the bowler, the striker faces no ball and scores nothing, and the over does not
> advance. Get any one of those four wrong and every derived number — strike rate, economy, overs
> bowled, run rate — is quietly wrong for the rest of the innings.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Balls are recorded, the team total and wicket count move, and a scorecard can be printed.
- Extras and dismissals are enums and the ball is its own object, not a tuple of loose integers.

### Senior — expected
- The ball is the entity and every card, total and rate is a fold over the log — nothing is separately maintained and able to drift.
- Extras rules live in one place (the enum), not re-implemented in the batting card, the bowling card and the innings.
- A run-out increments the innings wicket count without appearing in the bowler's figures, because dismissal types know whether the bowler is credited.
- Appending, folding and publishing are one atomic step, so no subscriber ever sees a half-applied ball, and validation runs before the append so a rejected ball leaves no trace.

### Staff — differentiators
- Says corrections are appended as reversals rather than edits, and accepts what that costs — no mutation path at all, and a client-supplied idempotency key needed to make duplicate submission safe.
- Notices that milestone announcements held as subscriber state are not replay-safe, and that keying them on the triggering ball sequence is what makes a rebuilt projection idempotent.
- Names the read/write asymmetry explicitly — one scorer, millions of pollers — and chooses to pay on the write path with an O(1) cached snapshot, keeping the log as the slow verifier.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Making the scorecard the primary object and mutating it. Everything downstream gets harder:
corrections, new statistics, replay, and explaining where a number came from.

Counting a wide as a ball faced. It is the single most common domain error, and it corrupts strike
rate, over completion and the innings length all at once. The fix is to put the rule in one place.

Charging leg byes to the bowler. The bowler's economy is a performance measure and byes are the
keeper's problem; a scorecard where the bowlers' runs sum to the innings total is a scorecard that
has this wrong.

Crediting a run-out to the bowler. Wickets in the bowling figures and wickets in the innings total
are different counts, and conflating them is the second most common domain error.

Modelling `Over` as a fixed list of six balls. Wides and no-balls mean an over can contain any
number of deliveries; six *legal* balls is the completion condition.

Recomputing the whole scorecard on every client poll. The read path is the hot one here by a
factor of millions, and the cached snapshot updated on write is the entire performance story.

Building a god `Match` class that scores, formats commentary, decides results and renders. Each of
those is a separate reason to change, and the observers and strategies exist to keep them apart.

## Follow-up questions

1. **How do you correct a ball that was scored wrong?** Append a compensating event and replay,
   rather than mutating the log. That requires projections to be pure folds — which they are —
   and it is the clearest payoff of the event-stream model.
2. **How would you add a partnership tracker?** A new `ScoreObserver` keyed on the striker and
   non-striker pair. No existing class changes, which is the test of whether the seam is real.
3. **How do you support Test matches?** `MatchFormat` gains four innings and no over limit,
   `Innings` gains a declared flag, and the result rule handles draws and the follow-on. The ball
   event does not change at all.
4. **How do you handle rain and Duckworth-Lewis?** A `TargetPolicy` alongside `MatchFormat` that
   recomputes the target from overs remaining and wickets in hand. It is a strategy, and the data
   it needs (`legal_balls`, `wickets`) is already on `Innings`.
5. **How do you serve a million concurrent viewers?** The write path already produces one snapshot
   per ball; publish it to a CDN or a pub-sub fan-out keyed on match id, and let clients poll the
   cache rather than the match. `ScoreboardCache` is where that publish hooks in.
6. **How would you compute career statistics across matches?** Consume the same ball log into a
   per-player aggregate store. Because the events are immutable and sequenced, that consumer can
   be built later and backfilled by replaying every match.
7. **How do you enforce that a bowler cannot bowl consecutive overs?** A validator chain in front
   of `record_ball`, reading the previous over from the innings. Keeping validation out of the fold
   is what makes rules like this additive.
8. **What happens if two scorers submit the same ball?** Today it is counted twice. Move sequence
   assignment to the client as an idempotency key and reject a duplicate sequence at the append —
   a small change that the log-first structure makes possible at all.

## Complexity

Recording a ball is O(1) for the fold plus O(S) to notify S subscribers; `Over.runs` and
`Over.legal_balls` are O(6) at worst since an over holds a bounded number of deliveries.
Scoreboard reads are O(1) against the cache. Rendering the full scorecard is O(B + W) in batters
and bowlers per innings. A full replay from the log is O(N) in balls, which for a T20 innings is
about 130 events. Space is O(N) for the log plus O(B + W) per innings for the cards — the log
dominates, and it is small.

## Run it

```bash
python3 problems/cricinfo/solution.py
```

The demo bowls a first over containing a wide, a leg bye and two boundaries, then checks the three
numbers that the extras rules govern: the wide did not count as a ball faced, the leg byes were not
charged to the bowler, and the innings extras total is right. It prints the same balls through two
commentary generators, fires a fifty milestone exactly once, takes a bowled wicket and a run-out and
shows only one of them in the bowling figures, runs a second innings to a result, and finishes by
rejecting a ball after the match is complete, an illegal state transition, and a ball naming an
unknown player — asserting that the rejected ball never reached the log.
