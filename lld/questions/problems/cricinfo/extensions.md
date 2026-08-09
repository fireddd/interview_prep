# Extensions — CricInfo

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — The partnership board *(SDE-1)*

**Ask.** Every broadcast shows a statistic the scorecard here does not: how many runs the two
batters at the crease have put on *together*, and the fall-of-wicket line that closes each stand —
"2-21 (Rohit, 1.2 ov)". Add it without touching the scoring code.

**Requirements.**
1. A partnership is keyed on the *pair*, not on who is facing. Rotating the strike mid-over is the
   same stand, not a new one.
2. Extras count to the stand: a wide bowled while those two were together is a run on the board.
3. Balls count only legal deliveries, exactly as the batting card does.
4. The ball that takes a wicket credits its runs to the outgoing stand and *then* closes it — a
   wicket falls at the score after the ball, which is what the fall-of-wicket line has to say.
5. The unbroken stand is readable while it is still in progress.
6. The board must reconcile: partnerships sum to the innings total, and their balls to the innings'
   legal balls. A projection that disagrees with the fold is a bug in the projection.

**Contract delta.** None. `record_ball` keeps its signature, no existing projection changes, and a
match that never subscribes the board behaves identically. Three new reads appear on the new
observer — `current`, `completed`, `fall_of_wickets`.

**Why this tier.** `ScoreObserver` is already the seam for "a new derived view of the ball stream",
and `BallEvent` already carries both batters. The whole integration is one `match.subscribe(...)`
call. If you find yourself adding a `partnership` field to `Innings` or a counter to `apply`, the
Observer seam is not being used.

Solution: [`extension_1_partnerships.py`](extension_1_partnerships.py)

## Extension 2 — Four innings, declarations and the follow-on *(Senior)*

**Ask.** Make the model play a Test. Four innings, no over limit anyone reaches, declarations, the
follow-on, and the two result shapes limited-overs cricket cannot express: "won by an innings and
192 runs", and a match decided in three innings rather than four.

**Requirements.**
1. `TestFormat` computes results from **aggregates per team**, never from `innings[0]` versus
   `innings[1]` — after a follow-on the innings list is A, B, B, A.
2. Three closed innings can end a Test. A fourth is refused once the match is decided.
3. A declaration ends an innings that is neither all out nor out of overs. Declaring an innings that
   already ended itself is an error, and closure is otherwise *inferred* from state rather than
   asserted by the caller.
4. The follow-on is available only immediately after the second innings, and only to the side
   leading by the format's margin. Enforcing it anywhere else raises.
5. After a follow-on, the fourth innings goes back to the other side — alternation resumes.
6. `target()` is derived from the aggregates, not tracked; the ten-wicket rule stays inside
   `Innings`, where it already lives.
7. `T20Format` is unchanged and still decides its matches pairwise.

**Contract delta.** `Match` is untouched, but two things that were true for T20 stop being true.
**Innings no longer alternate**, so nothing may infer the bowling side from the innings index, and
`MatchFormat.result` is re-specified over team aggregates. And **"complete" and "closed" come
apart**: `Innings.is_complete` is derived — ten wickets or the over limit — and a declaration
satisfies neither, so closure lives in `TestMatchDirector`. The director becomes the only thing that
can answer "may another ball be bowled into this innings"; `Match` still enforces it by accident,
via `MatchNotLiveError` during the break.

**Why this tier.** It is not a new view of the stream — it is new state (closure, follow-on status,
innings order) that has to interact with invariants the core already enforces, and it has to do so
from the outside, by composition, without editing the fold. The interesting work is deciding what
`Innings` cannot be asked to know.

Solution: [`extension_2_follow_on.py`](extension_2_follow_on.py)

## Extension 3 — Amending a ball that has already been published *(Staff)*

**Ask.** The third umpire looks again: that six was a leg bye, that delivery was a no-ball, that
catch was not out. The ball happened minutes ago, its commentary line is on ten million phones, and
every score built on it is wrong. `BallEvent` is frozen, `Innings.apply` is a one-way fold with no
inverse, `MilestoneWatcher` remembers what it announced precisely so it can never announce it twice,
and `ScoreboardCache` holds one string with no notion of *which* score it is. Make a published score
correctable, and decide what "published" meant in the first place.

**Requirements.**
1. Corrections **append**. The scorer's original instruction stays on the log and stays readable;
   the amended log is a view over `directives + amendments`.
2. Applying a correction rebuilds the match by replaying the effective log into a fresh `Match`.
   No projection gets an inverse, because nothing is undone — it is re-folded.
3. Amendments are atomic bundles, and one that cannot be replayed (an unknown bowler, an innings
   that would overflow) commits nothing at all.
4. Position is derived, never dictated: `over_no`/`ball_in_over` may not be amended, and a late
   no-ball call renumbers every later ball in the over as a consequence.
5. Every score ever published survives as an immutable `Bulletin` carrying the set of balls it rests
   on. Bulletins are superseded, never rewritten or deleted, and a bulletin that does not rest on an
   amended ball is not superseded.
6. Clients poll `since(revision)` and learn that what they cached is stale.
7. Completion is not finality. Amendments are legal after `COMPLETED` and refused after `settle()`.

**Contract delta.** Three promises change.
**(a) A ball's identity is its position in the log, not its over notation** — anything that keyed on
`"0.3"` is broken, and `ball_uid` is the stable name.
**(b) A published score is a claim, not a fact.** `ScoreboardCache.snapshot` used to mean "the
score". A `Bulletin` means: *at revision r, on the basis of balls B, our best knowledge was this.*
**(c) Finality is a separate state from completion**, entered by an explicit act.

**The tension.** The problem's own design note says correction-by-reversal is cheap because the log
is an append-only sequence of immutable facts. It is half right, and the half that is wrong is the
expensive half. Re-folding the numbers is genuinely easy — the fold is pure, so a rebuild gives a
perfect scorecard for the amended log. What cannot be re-folded is everything that already **left
the building**: the commentary line read aloud, the fifty announced to ten million phones, the score
a client cached ninety seconds ago. `MilestoneWatcher._announced` is exactly the seam where this
bites: rebuild it and the fifty it announced simply ceases to exist, as though it had never been
said. A pure replay model quietly asserts that history is whatever the current log says it is.

That is the collision — **the ledger wants one true current score; the audience has already been
told an older one, and telling is irreversible.** Making the scorecard authoritative by rebuilding
it silently rewrites the past. Making the published record authoritative freezes an error.

The resolution splits authority by kind. *State* is always the re-fold: there is exactly one current
scorecard, derived, never patched, and a correction that cannot be replayed is rejected outright
rather than leaving the projections half-amended. *Speech* is append-only and immutable: bulletins
are never edited or deleted, only **superseded by a later bulletin that names the revisions it
corrects**, and a milestone that stops being true is republished as an explicit retraction rather
than allowed to vanish. The sharpest case in the demo is the six re-signalled as leg byes: the team
score does not move by a single run, and a correction is still published — because the false claim
was never about the number on the scoreboard, it was about whose fifty it was.

The strongest argument against is cost: an immutable publication ledger with per-bulletin basis sets
is far more expensive than one cached string, on the single most read-heavy path in the system. The
answer is that the ledger is write-side only. Readers still get one current bulletin in O(1); the
basis sets are consulted exactly when a correction lands, which happens a handful of times a match.
Paying at correction time to keep the hot path unchanged is the same trade the original design made
when it recomputed the cache on write.

Solution: [`extension_3_amendments.py`](extension_3_amendments.py)
