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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Mark` | Enum of the two marks, with `opponent` so nobody writes a ternary at each call site |
| `Move` | Frozen value object for a row/column pair |
| `GameState` | Enum of the three terminal-or-not outcomes |
| `Board` | Grid plus signed line counters; validates and applies moves, detects wins in O(1), supports undo |
| `PlayerStrategy` | Abstract move chooser: the single seam where human, bot and replay differ |
| `ScriptedStrategy` | Replays a fixed move list; stands in for a blocking human UI |
| `RandomStrategy` | Picks uniformly from the legal moves using an injected `random.Random` |
| `MinimaxStrategy` | Depth-limited negamax with alpha-beta pruning, played on the live board via undo |
| `Player` | Binds a name and a mark to a strategy |
| `Game` | Owns turn order only; delegates rules to `Board` and choices to strategies |
| `GameResult` | Frozen summary of state, winner and the move list |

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

## Design evolution

### V1 — eight hard-coded winning triples

A 3x3 list of lists; after each move check the eight triples. Nine cells, so scanning is free.

**What breaks.** N x N. The triples become 2N+2 generated lines, and checking them reads the whole
board: a 12x12 move re-derives 26 line totals from 144 cells to learn about the four lines it
touched.

### V2 — signed counters per line

X adds +1 to every line it touches and O adds -1, so a line is won when `_rows`, `_cols`, `_diag`
or `_anti` reaches +n or -n. `place` becomes four increments and four comparisons.

**What breaks.** Those counters are derived state beside `_cells`, and minimax unwinds thousands
of times. Copying the board per node keeps them honest but allocates an n x n grid at each one;
mutating `_cells` and missing a counter reports a win nobody played.

### V3 — undo as a board operation

`_history` records `(move, mark)`; `undo` pops it, applies the inverse delta to the same four
counters, and clears `_winner`. They can drift only if `place` and `undo` disagree.

**What breaks.** `Game` now has to know *how* each player decides. A loop branching on
human-vs-random-vs-bot is edited every time a new bot appears.

### V4 — one move-chooser interface

`PlayerStrategy.choose_move(board, mark)` is the only seam: scripted stands in for a human at a
keyboard, random takes an injected RNG so games replay, minimax subtracts depth so it prefers a
win in two over a win in four.

**What it costs.** The board is passed mutable — minimax places and undoes on the very board it
was asked to evaluate, and a strategy that fails to unwind corrupts the live game. The counters
also assume K equals N, which is why gomoku stays a named follow-up.

## Design patterns

**Strategy** is the load-bearing pattern. `PlayerStrategy` has one method, and `Game.play_turn`
calls it without knowing whether the answer came from a script, a coin flip or a game-tree search.
This is what makes "add an easy/medium/hard difficulty" a matter of adding classes, and it is why
the demo can run twenty full bot-versus-random games without a single `input()` call.

**Value Object** for `Move` and `GameResult`: both are frozen dataclasses with slots. Moves are
hashable, so they can key a transposition table later, and comparing them is structural, which is
what lets the demo assert `blocked == Move(0, 2)` instead of poking at fields.

**Memento/Command in miniature** — `Board.place` records `(move, mark)` and `Board.undo` reverses
exactly the four counter updates it made. That is what allows `MinimaxStrategy` to search on the
real board rather than deep-copying a grid at every node, which is the difference between a search
that finishes instantly and one that allocates a few hundred thousand boards.

## Key decisions and trade-offs

I chose signed integer counters over a set of winning lines because the counter version is O(1) per
move with O(N) memory, while the line-set version is O(N) per move and needs the lines enumerated
up front. The cost is that the trick only works when the win length equals the board size: X adding
+1 and O adding -1 to the same accumulator relies on a mixed line never reaching magnitude N. If I
needed gomoku (five in a row on 15x15), I would flip to a directional scan outward from the placed
cell, which is O(K) per move and handles any K.

I chose to let the search mutate the shared board and undo, rather than pass immutable board
copies. Undo is four subtractions; a copy is N squared allocations. The trade-off is that `Board`
is no longer append-only, and a strategy that forgets to undo corrupts the game — so `undo` is
documented as a search primitive, not a gameplay feature. If I ever ran strategies concurrently or
on a thread pool, I would flip to immutable boards immediately, because shared mutation across
threads is not worth the allocation savings.

I chose a `ScriptedStrategy` over an `input()`-driven `HumanPlayer` because the whole engine stays
testable and the demo stays deterministic. A real CLI is a fourth strategy that blocks on stdin;
the point is that the engine never learns about I/O. I would only fold I/O into the loop if the
game needed timeouts per move, at which point the loop needs to know a move can fail to arrive.

I chose to keep `Game` almost empty — turn order and nothing else. It is tempting to have `Game`
own validation, scoring and rendering, and for 3x3 that god class is only sixty lines. But the
moment you add a second variant (misere rules, three players, a timer), the class with four reasons
to change is the one that breaks, so I split it before it grows.

## Concurrency and failure modes

There is no concurrency here and adding locks would be noise: a `Board` has exactly one owner, the
`Game` that mutates it on a single thread. Saying that out loud is the correct answer to "is this
thread safe" — thread safety by confinement, not by mutex.

The failure modes that do exist are structural. A strategy that mutates the board it was handed
(placing a move rather than returning one) corrupts the game silently; the honest fix is to pass a
read-only board view to `choose_move` and keep `place`/`undo` on a narrower interface that only the
`Game` and the search hold. A `ScriptedStrategy` whose queue runs dry raises `NoLegalMoveError`
rather than hanging, which matters because a game loop that blocks forever on a dead player is the
most common bug in the networked version. And if a strategy returns a move that is illegal, the
board rejects it and the exception propagates: the loop does not silently skip the turn, because a
skipped turn breaks the alternation invariant that everything else depends on.

## Expectations by level

Target level: **SDE-1**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The O(1) win check has to survive `undo`. `place` bumps up to four signed line
> counters — row, column, and each diagonal the cell sits on — and `undo` must reverse exactly those
> four and nothing else, or a minimax search unwinds into a board that reports a winner nobody
> played. The same trick silently encodes an assumption: a signed accumulator holds two marks and
> assumes the win length equals N.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Two players alternate on an N x N grid; rows, columns, both diagonals and the drawn board are all
  detected, and an occupied cell is refused.
- Marks, moves and outcomes are an enum, a frozen value object and an enum — not characters, tuples
  and a bool. `place` returns the three-way state, because continue/win/draw does not fit in a bool.

### Senior — expected
- A move can only complete a line through its own cell, so the win check is four increments and four
  comparisons and stays O(1) at N = 12 — no rescan, and no hard-coded list of eight lines.
- `undo` is the exact inverse of `place`, counters included, so the search runs on one board instead
  of allocating a copy per node — and the asymmetry is documented: it rolls back the board, not the
  turn.
- Off-board, occupied and game-already-over are three distinct exceptions, and a rejected move leaves
  both the board and the turn untouched rather than burning the player's go.
- Move selection is behind one interface from the first line, so scripted replay, random and
  depth-limited minimax are three classes and zero edits to the turn loop.

### Staff — differentiators
- Says out loud where the counter trick stops: it encodes exactly two signs and assumes K = N, so
  three players or gomoku needs a `(mark, count)` per line with a spoiled sentinel, or a directional
  scan outward from the played cell.
- Notices that handing the live `Board` to a move chooser lets a strategy *place* instead of return,
  and proposes a read-only view with `place`/`undo` on a narrower interface only the game and the
  search hold.
- Answers "is it thread safe" with confinement — one board, one owner, one thread — rather than
  reaching for a lock, and names what a networked version actually adds: a move sequence number so a
  duplicated message cannot apply twice, plus a per-move timeout and a forfeit path.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×1 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Hard-coding the eight winning lines. It passes the 3x3 test and collapses on the first follow-up.

Rescanning the board after every move. It is only nine cells, so it feels free, but the interviewer
is asking about N x N precisely to see whether you notice that a move can only affect the lines
through its own cell.

Storing the grid as a flat string and doing regex matching on it. Cute, unmaintainable, and it
makes undo and diagonal handling far harder than the counters do.

Building a `HumanPlayer` that reads stdin inside the game loop. It couples the engine to a console,
makes tests impossible, and it is the reason so many candidates cannot demo their own solution.

Writing minimax that deep-copies the board per node, then being surprised the 4x4 case hangs. The
copy is not the problem in isolation; the missing alpha-beta pruning and the missing depth limit
are. State that 3x3 is exactly solvable and anything larger needs a heuristic evaluation.

Letting `place` return a bool. Three outcomes (continue, win, draw) do not fit in a bool, and the
`GameState` enum is what stops the caller from inventing its own encoding.

## Follow-up questions

1. **How would you support K in a row on an N x N board?** Replace the counters with a directional
   scan: from the placed cell walk outward in each of the four axes counting same-mark neighbours,
   and win if any axis reaches K. That is O(K) per move and subsumes the current rule at K = N.
2. **How do you handle three or more players?** The signed-counter trick dies immediately, since it
   encodes exactly two signs. Move to a per-line `(mark, count)` pair that resets to a "spoiled"
   sentinel as soon as two different marks appear on the line, then generalise `Game` to rotate
   over a player list instead of toggling.
3. **How would you make the bot playable on 5x5 where the tree is too big?** Keep the depth limit
   and add a heuristic evaluation for non-terminal leaves (open lines weighted by how many of your
   marks they hold), plus move ordering and a transposition table keyed by the board hash.
4. **How would you add an undo feature for players, not just the search?** The mechanism exists;
   the missing part is policy. Decide whether undo reverses one ply or two, whether it is allowed
   after the game ends, and whether a bot may undo. Wrap it in a `Game.undo_turn` that also rolls
   back `_turn`, which the search-level `Board.undo` deliberately does not touch.
5. **How would you persist and replay a game?** The move history plus the board size is the entire
   state, so serialise `(n, [(row, col, mark)])`. Replay is a `ScriptedStrategy` per side fed from
   the log, which is a nice demonstration that the strategy seam was worth having.
6. **Two clients play over a network — what changes?** The board becomes shared mutable state, so
   it needs a lock or a single-threaded actor owning it, plus a move sequence number so a duplicated
   or reordered message cannot apply twice. Add a per-move timeout and a forfeit path.
7. **How would you test the perfect player?** Assert the invariant rather than specific moves: a
   perfect player must never lose, so play it against an exhaustive or randomised opponent over
   many seeded games and assert zero losses. The demo does exactly this over twenty games.

## Complexity

Let n be the board size. `Board.place` and `Board.undo` are O(1) time; `legal_moves` is O(n^2);
board memory is O(n^2) for cells plus O(n) for counters. `RandomStrategy.choose_move` is O(n^2).
`MinimaxStrategy.choose_move` is O(b^d) in the worst case where b is the number of empty cells and
d the depth limit; alpha-beta cuts this to roughly O(b^(d/2)) with good move ordering, which is why
the full 3x3 tree searches in milliseconds. A full game is O(n^2) moves.

## Run it

```bash
python3 problems/tic-tac-toe/solution.py
```

The demo plays a scripted 3x3 game to a diagonal win, shows the O(1) win check finding a column on
a 12x12 board, proves the minimax bot never loses across twenty seeded games against a random
opponent, checks that it blocks an immediate threat, then walks the error cases: occupied cell,
off-board move, drawn board, and a move attempted after the game has closed.
