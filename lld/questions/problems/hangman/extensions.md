# Extensions — Hangman

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Difficulty by letter entropy *(SDE-1)*

**Ask.** Players complain that "hard" just means "long". `banana` and `rhythm` are both six
letters and only one of them is actually hard: `a` and `n` hand over five of banana's six
positions, while rhythm gives up almost nothing to a common guess. Rate words by how much a
typical guess reveals, and serve `EASY`, `MEDIUM` and `HARD` from that rating instead of from the
length band.

**Requirements.**
1. A pure function `guess_difficulty(word) -> float` in `[0, 1]`, higher meaning harder, built
   from how much of the word the commonest English letters cover and how many distinct letters
   must be found. It must rate `rhythm` above `banana`.
2. A `WordSource` that sorts its pool by that rating once, splits it into terciles, and serves the
   tercile matching the requested `Difficulty`.
3. The lives dial on `Difficulty` is untouched — `HARD` still means four lives.
4. It must still compose with `NoRepeatSource` and still raise `NoWordAvailableError` rather than
   spinning or returning `None`.

**Contract delta.** None at the API level. One convention changes on purpose: a word served for
`HARD` is no longer guaranteed to sit inside `HARD`'s length band, because a four-letter word like
`jazz` genuinely is hard. The length band on the enum simply goes unused by this source.

**Why this tier.** `WordSource` is the seam and word rating is a property of the word, not of the
game — so this is one new class and zero edits to `HangmanGame`, `Session` or the enum.

Solution: [`extension_1_entropy_difficulty.py`](extension_1_entropy_difficulty.py)

## Extension 2 — Hot-seat multiplayer *(Senior)*

**Ask.** Three people round one screen, taking turns guessing at a single word. The word, the mask
and the lives are shared — one player's miss costs the party — but the credit and the blame are
per player, so the end screen can show who found what. Players may drop out mid-game.

**Requirements.**
1. Seat rotation over one `HangmanGame`, with every guess attributed and per-player hit / miss /
   repeat counts that reconcile exactly with the game's own totals.
2. A guess from the wrong player is rejected **before** the game is touched — it must not be able
   to spend the party's shared lives.
3. A guess the game itself refuses (malformed input, a guess after the end) must not pass the
   seat. A refused guess changes nothing, and that has to include the rotation.
4. `Outcome.REPEAT` is free by contract, so it cannot pass the seat on cost — but a rule where it
   never passes the seat lets one player hold it forever. Bound it.
5. Withdrawal moves the seat on the way out, rotation skips withdrawn players, and everyone
   leaving ends the game in a terminal state rather than leaving a table nobody can play.

**Contract delta.** `guess` / `guess_word` gain a leading `player` argument and a new
`NotYourTurnError`; both still return the game's own `GuessResult`, wrapped in a result that adds
attribution and whether the seat moved. `HangmanGame`'s own contract is unchanged — it never
learns that more than one person is playing. New guarantee: after any call that raises, the seat
is exactly where it was.

**Why this tier.** Turn ownership is a second invariant layered over the game's own, and the
interesting work is making the two impossible to disagree — which is an ordering question, not a
feature question. The free-repeat rule is a liveness trap of the same shape as `NoRepeatSource`'s
bounded retry loop.

Solution: [`extension_2_hot_seat.py`](extension_2_hot_seat.py)

## Extension 3 — Evil Hangman *(Staff)*

**Ask.** The host stops choosing a word. It holds every word of the right length as a live
candidate and, on each guess, keeps whichever family of candidates leaves it the most room —
conceding a letter only when the family that would reveal one is larger than the family that would
not. Players must not be able to tell from inside the game.

**Requirements.**
1. Partition the candidates by the pattern each guessed letter would produce, keep the largest
   family, break ties deterministically so the host is reproducible and therefore testable.
2. Every answer already given stays true for the rest of the game. Word length is fixed up front.
3. Decide what `guess_word` means when there is no word, and say so out loud.
4. An `audit()` that proves the final word is consistent with the whole transcript, plus a replay
   against an ordinary `HangmanGame` holding that word which must produce identical masks, lives,
   hits, misses and state.
5. `summary()` and the existing scorers keep working untouched.

**Contract delta.** `HangmanGame(word)` becomes `EvilHangmanGame(candidates)`. `summary().word` is
still a real word and still re-scorable, but it is the word the transcript *implies*, not one
chosen at the start. `guess_word` no longer wins on a correct guess unless it names the last
surviving candidate.

**The tension.** Three promises, and an adversarial host can keep any two: (1) a word is fixed at
construction and `summary().word` is it; (2) a correct whole-word guess wins immediately; (3) no
answer already given is ever contradicted. This implementation makes (3) absolute — it is the only
guarantee whose violation is indistinguishable from cheating — weakens (1) to "a word consistent
with every answer exists, and that is the one reported", and weakens (2) explicitly to "wins only
when it is the sole survivor", announced to the player before the game starts, because a silently
denied correct guess is not a hard mode, it is fraud. What is bought back is a *stronger* checkable
promise than the one given up: the transcript is provably indistinguishable from an honest game.

Solution: [`extension_3_evil_hangman.py`](extension_3_evil_hangman.py)
