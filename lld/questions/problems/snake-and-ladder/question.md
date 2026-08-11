# Snake & Ladder

> Build a Snake and Ladder engine where the board, the dice and the house rules are all data or
> strategy objects, so a game is fully deterministic and any variant is a constructor argument.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/snake-and-ladder)

## Problem


Snake and Ladder has no decisions in it. Players roll, they move, snakes drag them back, ladders
carry them forward, and the first to the last square wins. There is no strategy to model and no
opponent to reason about, which is precisely why it is asked in a design interview: with the
algorithm removed, the only thing left to grade is your object model and your handling of variation.

The variation is where the problem lives. Every family plays it differently. Do you have to land
exactly on 100, or does a roll past the end still win? Does a six grant another roll? Do three
sixes in a row cancel the turn? Are there one, two or three dice? Can a ladder drop you onto a
snake's head and chain? A candidate who hard-codes one answer to each of these writes a `Game.play`
with six boolean checks buried in it and then cannot answer "now support the other rule" without
editing that method. A candidate who sees the axes of variation puts dice behind an interface, the
end-of-board rule behind another, and the rest into a small rules record.

The second thing being tested is the board entity model. Beginners write two classes, `Snake` and
`Ladder`, that are identical except for which of the two numbers is bigger. They are one entity - a
directed edge - and the kind is a derived property. Getting that right takes ten seconds; getting it
wrong doubles the validation code and produces two collections that must be searched separately.
The board's real job is validation: a jump that leaves the board, two jumps starting on the same
square, or a jump from the winning square are all configuration bugs that should fail at
construction, not silently produce a game nobody can win.

## Requirements


### Functional

1. Support a board of configurable size with an arbitrary set of snakes and ladders supplied as
   data.
2. Reject invalid board configurations at construction: out-of-range jumps, self-loops, two jumps
   from the same square, a jump starting on the winning square.
3. Support two or more players taking turns in a fixed rotation, all starting off the board.
4. Roll dice through a pluggable interface so a game can use fair dice, loaded dice, or a fixed
   script for testing.
5. Apply at most one jump per landing, moving the player to the jump's destination.
6. Support both end-of-board rules: exact landing required, or a roll past the end still wins.
7. Support the extra-roll-on-maximum rule and the three-consecutive-maximums cancellation, where
   cancellation rolls the player back to where the turn began.
8. Declare a winner on reaching the final square, and refuse further turns after that.
9. Let observers watch every roll and the win without the game knowing who is listening.

### Non-functional

Deterministic given a seeded or scripted dice source - a game you cannot replay is a game you
cannot debug, and every assertion in the demo depends on this. Single-threaded: one game object is
owned by one loop, and the only shared mutable state (`Player.position`) never crosses a thread
boundary. The turn loop is capped so a misconfigured board or an impossible dice source fails loudly
instead of hanging.

### Out of scope

Networking, persistence, UI, and multi-table lobbies. Chained jumps (landing on a ladder's top that
happens to be a snake's head and continuing) are deliberately not supported; see the trade-offs.
Player-visible strategy does not exist in this game, so there is no bot interface.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Jump(start, end)`
- **Raises** `InvalidJumpError` when start equals end. Whether it is a snake or a ladder is
  **derived** from the sign, never supplied, so an "uphill snake" is not constructible.

### `Board(size=100, jumps=()) -> Board` and `Board.add_jump(jump) -> None`
Validation happens here, at build time, not at first use.
- **Raises** `InvalidJumpError` if either endpoint is off the board or the jump starts on the winning
  square; `BoardConflictError` if a jump already starts on that square. **Atomicity:** a rejected
  jump is not added, but jumps accepted before the failure remain — a partially built board is a
  usable board, so construct through the constructor if you want all-or-nothing.
- **Guarantees** after construction the board is **immutable in practice and safe to share** across
  any number of concurrent games. Nothing mutates it except `add_jump`.

### `Board.resolve(square) -> tuple[int, Jump | None]`
- **Guarantees** O(1) — a dict lookup, not a scan of two lists — and **at most one jump per landing**.
  Chaining is deliberately unsupported: if the destination is itself the head of another jump, the
  caller is *not* moved again. Two jumps pointing at each other would otherwise hang the turn loop.
- Pure: it computes, it does not move anybody.

### `Game.play_turn() -> Player`
One player's whole turn, including every extra roll the rules grant.
- **Guarantees** the ordering that matters: the finish rule is applied to `position + roll` **first**,
  and only then is the jump resolved on the square actually landed on. Reversing those two lets a
  ladder lift you past the final square and win from 97 with a two.
- **Guarantees** the three-consecutive-maximums rule is a *rollback*, not a stop: the player is
  returned to where the turn began, so any ladder climbed on the first two rolls of that turn is
  given back. This is one of two readings in the wild and it is the one implemented.
- **Guarantees** the turn passes only when the player did not roll the maximum — and does **not** pass
  at all on a win, so `current_player` after a win is still the winner.
- **Raises** `GameFinishedError` once someone has won. Anything a `Dice` or an observer raises
  propagates and can leave the turn half-applied; dispatch is synchronous and unguarded.

### `Game.play() -> Player`
- **Guarantees** termination. A board and dice combination that can never reach the last square —
  even-only dice under exact-finish on an odd final square — **raises** `GameStalledError` at the
  turn cap rather than looping forever. Loud and typed beats a hung process.

### Observers
`on_roll` receives a frozen `TurnEvent` carrying who, the roll, where they started, where the roll
landed them, where the jump left them, and whether the turn was cancelled — so `landed` and `final`
being different is how a watcher knows a jump fired.
- **Guarantees nothing about isolation.** Dispatch is synchronous and in registration order: a slow
  observer slows the game and a throwing one takes the turn down with it.

### Read-only views
`board.size`, `board.snakes`, `board.ladders`, `board.jump_at(square)`, `game.current_player`,
`game.winner`, `game.turns_played`, `player.position`, `player.has_started`.
- **Snapshot vs live:** `snakes` and `ladders` are freshly sorted copies, but `game.winner` and
  `Player` objects are **live** — a player's position changes under a caller holding the reference.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
