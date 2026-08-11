# Extensions — Bowling Alley

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — No-tap nights *(SDE-1)*

**Ask.** Thursday is 9-pin no-tap. Knock down nine on a fresh rack and the pinsetter sweeps the
last pin and marks it a strike, so twelve nines is a 300. The alley also runs 8-pin no-tap for
birthday parties, so the threshold has to be a setting, not a constant. Everything else about the
night — turn rotation, the tenth frame, illegal-roll rejection — must behave exactly as it does on
a normal night.

**Requirements.**
1. A frame closes as soon as the first ball reaches the threshold; the bowler does not get a
   second ball.
2. A threshold ball scores as ten, and so does a threshold ball counted as somebody else's bonus.
   Twelve nines is 300, not 279.
3. The card renders a threshold ball as `X`, including in the tenth.
4. The tenth still buys its extra balls off a mark and still refuses a pin count the standing
   rack cannot supply.
5. Threshold is a constructor parameter. Nothing in `solution.py` may be edited.

**Contract delta.** None. `Game.roll`, `score_card()` and `ScoreCard.total` mean exactly what they
meant before; a no-tap game just ends frames sooner and scores nines as marks.

**Why this tier.** `ScoringRule` is already the seam for "what a card is worth", so the arithmetic
is a third strategy beside `TenPinScoring` and `WorldBowlingScoring`. The interesting wrinkle is
that no-tap *also* changes when a frame ends, which is frame behaviour and not scoring behaviour —
so `Frame.is_strike` gets subclassed rather than injected. Noticing which half goes where is the
exercise.

Solution: [`extension_1_no_tap.py`](extension_1_no_tap.py)

## Extension 2 — League night *(Senior)*

**Ask.** Tuesday the alley is a league. Teams bowl a three-game series; each bowler carries a
handicap worth 80% of the gap between their average and a 220 basis; points are one per game won
plus one for total pinfall. Afterwards the series is *certified*, which is the moment averages
move. Ten lanes finish within a minute of each other and all post into one league book.

**Requirements.**
1. A bowler's handicap is fixed when the series opens, from the average they entered the night
   with. It must not drift between game 1 and game 3.
2. A bowler with fewer than a configured number of games has no established average and bowls
   scratch.
3. Both numbers are reported: the scratch score the pins actually produced, and the handicapped
   score the league scores on.
4. Certification requires a finished series and may happen exactly once. An unfinished series is
   refused; a second attempt on a certified series is refused.
5. Concurrent certification from multiple lanes must post every series exactly once — no lost
   updates to a member's running totals, no double-posts.

**Contract delta.** Additive. `Game` and `GameSession` are used unchanged; a series is a container
of sessions, not a new kind of game. The handicap deliberately never enters `ScoringRule`, so
`score_card()` keeps meaning "what the pins say".

**Why this tier.** Certification is a one-way lifecycle transition guarding a running sum, so the
compare-and-set on the series state and the read-modify-write on the member record have to share a
critical section — check outside the lock and two lanes both pass. The frozen handicap is the
ordering trap: it is computed from a number the series is itself about to change.

Solution: [`extension_2_league_night.py`](extension_2_league_night.py)

## Extension 3 — What "the score" is while the ball is rolling *(Staff)*

**Ask.** The overhead monitor has to show a number after every ball. Today it shows
`ScoreCard.total`, which stops at the last frame whose bonus balls exist — so a strike in the ninth
freezes the display for up to three balls and then jumps by thirty, and the counter fields
complaints all night. Meanwhile the pot-game desk pays out on a number that must never be revised,
and the tournament bracket wants to light the winner sign the instant a trailing bowler is
mathematically dead. Decide what the system promises.

**Requirements.**
1. A live figure available after every ball, including immediately after a mark.
2. A figure the desk can pay out on that is never revised in either direction.
3. Enough information to answer "can this bowler still be caught?" without inventing a bound.
4. State the guarantee for each number. A number offered without a guarantee is worse than no
   number.
5. The bound must come from the active `ScoringRule`, not from a hardcoded 300 — the answer has to
   survive `WorldBowlingScoring` and any rule added later.
6. `ScoreCard`, `Game.total` and `ScoringRule` may not change meaning.

**Contract delta.** `ScoreCard.total` keeps its exact current meaning and becomes the *settled*
number. New `live_score()` returns a `LiveScore` interval, and one new promise appears that did not
exist before: `settled <= final <= maximum` after every ball, with the window closing to zero
exactly when the game ends.

**The tension.** `ScoreCard.total` is documented as "the score", and one number cannot be both
never-revised (what money needs) and always-current (what a screen needs). `solution.py` silently
picked never-revised by truncating the cumulative list — correct for a record book, wrong for a
monitor. The resolution is to stop overloading `total`: publish an interval whose *endpoints* are
promises (`settled` monotone up, `maximum` monotone down) and whose interior `projected` is
declared an estimate that guarantees nothing beyond lying inside. The uncertainty window is
published so a caller who insists on one number can see what it is worth. The remaining
approximation is named rather than buried: `maximum` replays the real rolls and continues with
strikes, which is exact for both shipped rules but assumes a strike is never worth less than
another ball — an assumption the `ScoringRule` ABC does not currently state, so a rule that
violates it owes its own bound.

Solution: [`extension_3_live_score.py`](extension_3_live_score.py)
