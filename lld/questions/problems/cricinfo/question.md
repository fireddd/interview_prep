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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
