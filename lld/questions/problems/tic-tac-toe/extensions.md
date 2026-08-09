# Extensions — Tic Tac Toe

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Difficulty ladder *(SDE-1)*

**Ask.** Players complain that the bot is unbeatable and the only alternative is a bot that
plays at random. Ship three settings — easy, medium, hard — where medium looks like a
competent human: it takes a win when it sees one and blocks yours, but it does not see two
moves ahead. Easy should be medium with a shaky hand.

**Requirements.**
1. A rule-based strategy: take the winning cell, else block the opponent's winning cell, else
   prefer centre, then corners, then cells on a diagonal, then anything. Works for any N.
2. A blunder decorator: with a given probability, ignore the wrapped strategy and play a
   fallback move instead. It must wrap *any* strategy, including the perfect one.
3. Everything deterministic under a seeded `random.Random`.
4. Difficulty is chosen by constructing a strategy — no `if level == "easy"` inside the loop.

**Contract delta.** None. `Game.play_turn` is untouched, every strategy still returns a legal
move, and `NoLegalMoveError` still means what it meant.

**Why this tier.** `PlayerStrategy` is the seam and it is already load-bearing; the only new
idea is that the seam composes, so difficulty is a decorator rather than a flag. Note the probe
trick: `Board.place` deliberately does not enforce alternation, so a strategy may play the
opponent's mark and `undo` it to ask "would that win?".

Solution: [`extension_1_difficulty_ladder.py`](extension_1_difficulty_ladder.py)

## Extension 2 — Takeback *(Senior)*

**Ask.** Casual players want to take a move back. `Board.undo` already exists but is documented
as a *search* primitive that rolls back the board and not the turn — using it from the game
loop desynchronises the two. Build the player-facing operation on top of it, and decide the
policy that the mechanism deliberately leaves open.

**Requirements.**
1. `undo_turn(player)` rewinds whole plies until it is that player's turn again — two plies in
   a two-player game, but derived from whose turn it is rather than hard-coded.
2. Turn counter and board move together. A rejected request changes nothing: not the grid, not
   the turn, not the takeback budget.
3. A per-player budget, and a policy flag for whether a finished game may be reopened. Default:
   it may not.
4. Stateful strategies get their move back. A scripted player that has already popped a move
   must be rewound too, or the game stops being replayable.
5. Distinct errors for "nothing to take back" and "refused by policy", both leaving the game
   untouched.

**Contract delta.** `play_turn` and `play` unchanged. `Board.undo` keeps its narrow meaning and
must not be mixed with `undo_turn` inside a turn. New: `undo_turn`, `remaining_takebacks`, and
two new `TicTacToeError` subclasses. Reopening a terminal game becomes possible, which callers
that treated `WIN` as final need to know about.

**Why this tier.** It is the first place where two pieces of state — board history and turn
counter — must move as a unit, and it forces you to notice that strategies hold state too. The
turn counter is not writable through `Game`'s public surface, so this is also the honest case
for subclassing rather than wrapping.

Solution: [`extension_2_takeback.py`](extension_2_takeback.py)

## Extension 3 — K in a row *(Staff)*

**Ask.** Support gomoku: on an N x N board, K consecutive marks win, for any 3 <= K <= N. Keep
the existing game working exactly as it does today when K equals N.

**Requirements.**
1. `KBoard(n, k)` with K consecutive marks in any of the four axes as the win condition.
2. No wrap-around: cells at the end of one row are not adjacent to the start of the next.
3. `undo` stays an exact inverse, including whatever the win detection touched.
4. At `k == n`, behaviour is indistinguishable from `Board(n)` — prove it, do not claim it.
5. State the new complexity of `place` explicitly, and say what the old guarantee cost you.
6. Say what happens to the bot, and make the failure visible rather than silent.

**Contract delta.** `place` is O(K), no longer O(1). `WIN` means "K consecutive", so it is no
longer implied by any line counter and a caller cannot infer the winning line from a total.
Errors, atomicity, `undo` and every read-only view are unchanged.

**Why this tier.** The code is twenty lines; the work is deciding which published promise to
break and what to replace it with.

**The tension.** `place` promises O(1) *and* the signed counter that buys it assumes a win is a
full line — one accumulator per line can encode two marks only because |total| == n is
unreachable by a mixed line. Adjacency is not expressible in a sum: `XXXXOO` totals +2 and the
run of four is invisible. So the O(1) promise is the one that goes. `place` is renegotiated to
O(K) via a directional scan outward from the played cell, with K bounded by N; the counters
stay as a sound-but-incomplete fast path, so `undo` is inherited unchanged and the scan adds no
state. The second casualty is quieter: "depth-limited minimax" meant *exhaustive* minimax at
3x3. At K=4 on 6x6 every leaf at the horizon evaluates to 0.0, so the perfect bot degenerates to
"play the first empty cell" — asserted in the solution, because a bot that is silently
worthless is worse than one that is missing.

Solution: [`extension_3_k_in_a_row.py`](extension_3_k_in_a_row.py)
