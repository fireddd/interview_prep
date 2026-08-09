# Tic Tac Toe

> Design a Tic Tac Toe engine that generalises to an N x N board, decides the winner in constant
> time per move, and lets a human and a bot share the same player interface.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/tic-tac-toe)

## Problem


Two players alternate placing marks on an N x N grid; the first to complete a full row, column or
either diagonal wins, and a full board with no such line is a draw. That is the whole rule set,
which is exactly why it is asked: there is nowhere to hide behind domain complexity, so the
interviewer reads your decomposition directly. The naive answer — a 3x3 list of characters and a
`check_winner()` that loops over eight hard-coded lines — works and teaches nobody anything.

The two things that make it a real design question are generalisation and player pluggability.
Generalising to N x N kills the hard-coded line list and invites the observation that you do not
need to rescan anything: a move can only complete a line that passes through the cell just played,
and there are at most four such lines. Keep a signed counter per line and the win check becomes
four increments and four comparisons, independent of N.

Player pluggability is where the follow-ups live. "Now add a bot." "Now make the bot perfect."
"Now let two bots play each other and replay a recorded game." All three are the same change if
move selection sits behind an interface from the start, and all three are a rewrite if the game
loop calls `input()` directly. The solution ships three strategies — scripted (the stand-in for a
human UI), random, and alpha-beta minimax — and the turn loop cannot tell them apart.

## Requirements


### Functional

1. Support an N x N board for any N >= 3, with N marks in a line as the win condition.
2. Alternate turns between exactly two players holding distinct marks.
3. Reject a move on an occupied cell, off the board, or after the game has ended, each with a
   distinct error.
4. Report the outcome as one of in-progress, win (with the winning player) or draw.
5. Detect a win in O(1) per move rather than by scanning the board.
6. Allow move selection to be supplied by a scripted sequence, a random chooser, or a search bot
   without changing the game loop.
7. Support undoing the last move, so a search algorithm can explore and unwind on one board.
8. Expose the move history so a finished game can be replayed or logged.

### Non-functional

Single-process and single-threaded: one board is owned by one game loop, so there is no shared
mutable state and no lock. Move application must be O(1) so that large boards stay cheap; the
minimax bot is the only expensive component and it is depth-limited on purpose. The engine must be
deterministic given a seeded RNG, because a game engine you cannot replay is a game engine you
cannot debug.

### Out of scope

Networking, persistence, rendering beyond an ASCII dump, matchmaking and rating. Also out of scope
is a K-in-a-row variant on an N x N board (gomoku); the counters as written assume K equals N, and
generalising them is one of the follow-ups rather than part of the core.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Board.place(move, mark) -> GameState`
- **Caller must** pass a move inside the grid, on an empty cell, while the board is still in
  progress. Alternation is not enforced here — `Board` will happily let one mark move twice; the
  turn order is `Game`'s job.
- **Guarantees** O(1) regardless of N. The returned `GameState` is the state of the whole board
  after this placement, derived from the four lines through the played cell rather than a rescan,
  and a `WIN` always means the mark just played won.
- **Raises** `OutOfBoundsError`, `CellOccupiedError`, `GameOverError` — three distinct types, not
  one. **Atomicity:** a rejected placement leaves the grid, the counters and the history exactly as
  they were, so a caller can retry with a different move.

### `Board.undo() -> tuple[Move, Mark]`
A search primitive, not a gameplay feature — the reason it is public at all is that a bot searches
on the live board instead of copying it.
- **Guarantees** an exact inverse of the last `place`, counters included: a board that has been
  placed and undone is indistinguishable from one that never saw the move.
- **Guarantees nothing about turn order.** It does not tell `Game` whose turn it is, so undoing a
  move the game loop made desynchronises the two. Player-facing undo is a different operation.
- **Raises** `TicTacToeError` on an empty history.

### `Game.play_turn() -> GameState`
- **Guarantees** exactly one placement by the current player, then the turn passes — and the turn
  passes **only** on success. If the chosen move is rejected the exception propagates and the same
  player is still to move, because a silently skipped turn breaks the alternation invariant that
  the winner attribution depends on.
- **Raises** `NoLegalMoveError` when a strategy cannot produce a move. It fails rather than blocking:
  a loop that waits forever on a player who never moves is the defining bug of the networked version.
- Also propagates anything `Board.place` raises, if a strategy returns an illegal move.

### `Game.play() -> GameResult`
Runs to a terminal state and returns a frozen result: the final state, the winning `Player` or
`None` on a draw, and the full `(move, mark)` history as a tuple.
- **Guarantees** the history plus the board size is the complete game — replaying it through scripted
  strategies reproduces it exactly. Nothing else needs to be persisted.

### Read-only views
`board.state`, `board.winner`, `board.move_count`, `board.is_full`, `board.history`,
`board[row, col]`, `board.legal_moves()` and `board.render()` are all derived from the current
position and cost O(1) except `legal_moves` and `render`, which are O(N²).
- **Snapshot vs live:** `Game.board` hands back the **live** board, not a copy, and so does the board
  passed to a move chooser. A caller that mutates it mutates the game. Treat `legal_moves()` as a
  snapshot and do not check-then-act across a turn boundary.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
