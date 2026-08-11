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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `JumpKind` | Enum distinguishing a snake from a ladder, derived rather than declared |
| `Jump` | Frozen directed edge between two squares; validates that it goes somewhere |
| `Board` | Owns size and jumps, validates every jump on insertion, resolves a landing square |
| `Dice` | Abstract roll source, plus `max_roll` for the extra-turn rule |
| `StandardDice` | N dice of S sides from an injected `random.Random` |
| `ScriptedDice` | Fixed, cycling sequence - what makes the demo deterministic |
| `CrookedDice` | Even-values-only variant, used to demonstrate an unwinnable configuration |
| `FinishRule` | Abstract end-of-board policy |
| `ExactFinish` | Overshooting the last square leaves you where you are |
| `OvershootWins` | Any roll reaching or passing the end wins |
| `TurnEvent` | Frozen record of one roll: who, from where, what they rolled, where they ended |
| `GameObserver` | Abstract listener for rolls and wins |
| `Narrator` | Prints a bounded human-readable commentary |
| `StatsCollector` | Aggregates roll and jump counts; same interface, different purpose |
| `Player` | Name and current square |
| `GameRules` | House rules as a frozen record instead of branches in the loop |
| `Game` | Turn order, extra rolls, cancellation, win detection, event dispatch |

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

## Design evolution

### V1 — two dicts and an inline die roll

`snakes = {16: 6, ...}`, `ladders = {1: 38, ...}`, and a loop doing `pos += randint(1, 6)` then
`pos = snakes.get(pos, ladders.get(pos, pos))`.

**What breaks.** A board where 47 is both a snake head and a ladder foot resolves by whichever
`get` you wrote first, and nothing says so. With `randint` inline you cannot reproduce the game
that exposed it.

### V2 — one validated jump map, dice behind an interface

A snake and a ladder are the same directed edge, so `Jump` derives `kind` from the sign of
`end - start` and `add_jump` rejects off-board targets, self-loops, two jumps from one square, and
anything starting on the winning square.

**What breaks.** A maximum roll grants another roll, so one turn is several moves — and cancelling
on the third six must undo *the whole turn*. A loop remembering only the previous position gives
the player two free sixes.

### V3 — the turn remembers where it started

`play_turn` captures `turn_start` before the first roll and restores it on cancellation, so the
extra-roll chain and the rollback compose. `FinishRule` and a frozen `GameRules` take the
remaining variants out of the loop.

**What breaks.** Even-only dice on an exact-finish board of 11 squares can never land on 11 — a
legal configuration that is unwinnable, and the loop spins forever.

### V4 — the loop reports, it does not print

Every roll becomes a frozen `TurnEvent`: `Narrator` prints a bounded commentary, `StatsCollector`
counts jumps across ten thousand games silently.

**What it costs.** Observers run inside the loop, so a slow one slows the game. And `resolve`
applies exactly one jump — land on 84 when 84 is also a snake head and you stay. Chaining needs a
terminating-cycle proof nobody asked for.

## Design patterns

**Strategy** appears twice, on the two axes that genuinely vary. `Dice` abstracts randomness, which
is what lets the same `Game` be a fair game in production and a deterministic fixture in a test -
`ScriptedDice` is not a toy, it is the reason the demo can assert an exact winning square.
`FinishRule` abstracts the end-of-board rule, the one house rule that changes the arithmetic rather
than just the flow, and `ExactFinish` versus `OvershootWins` are the two implementations that make
the seam real.

**Observer** decouples the game from anything watching it. `Game._emit` fans a `TurnEvent` out to a
list of `GameObserver`s, and the two implementations shipped could not be more different in purpose:
`Narrator` prints a bounded commentary, `StatsCollector` builds histograms. Neither is known to the
turn loop, which is the whole point - a websocket broadcaster or a replay recorder is a third class
and zero edits.

**Value Object** for `Jump` and `TurnEvent`: both frozen, both compared structurally, which is what
lets the demo assert `board.resolve(28) == (84, Jump(28, 84))` rather than reaching into fields.
Deriving `kind` from the numbers instead of storing it means a `Jump` cannot be internally
inconsistent.

**Rules as data** rather than a pattern name: `GameRules` is a frozen record of the flags the loop
consults. It is deliberately not a strategy interface, because these rules change a branch, not an
algorithm, and a `ThreeSixesPolicy` interface with one method would be ceremony. Knowing when *not*
to add an interface is as much of the signal as adding the two above.

## Key decisions and trade-offs

I chose one `Jump` entity over separate `Snake` and `Ladder` classes because they differ in the sign
of a subtraction, not in behaviour, and inheritance for data variation is the classic LLD smell.
`kind` is a computed property, so an "uphill snake" cannot be constructed. I would split them only
if they gained genuinely different behaviour - say, a snake that only bites players who have already
passed square fifty - and even then I would reach for a small rule object on the jump before a
subclass.

I chose to resolve at most one jump per landing rather than looping until the square is quiet. The
common printed boards never chain, and unbounded chaining is a hang waiting to happen: two jumps
pointing at each other is an infinite loop, and detecting the cycle costs a visited set on the hot
path. If a variant needed chaining I would implement it with an explicit iteration cap and validate
the jump graph for cycles at construction time, which is the right place for that check because the
board is immutable after building.

I chose to validate the board eagerly in `add_jump` instead of lazily at first use. A board with two
ladders from square 10 is a bug in whoever built the board, and failing at construction points at
them; failing mid-game points at the turn loop, which is innocent. The trade-off is that a board
cannot be built incrementally from an unordered source and repaired afterwards, which I consider a
feature.

I chose to model the three-sixes rule as a rollback to the position the turn started at, not merely
as "stop rolling". Those two readings both exist in the wild, and the rollback one is the reason the
turn loop remembers `turn_start` at all. Stating which reading you implemented is worth more than
picking the popular one, because the interviewer is checking whether you noticed there were two.

I chose a turn cap that raises `GameStalledError` over an infinite loop. Even-only dice on an
exact-finish board with an odd final square is genuinely unwinnable, and a real product would either
detect that at configuration time or bound the game. Raising is the honest middle: the failure is
loud, typed, and testable, which the demo relies on.

## Concurrency and failure modes

There is no contention here, and adding locks would be exactly the "patterns as decoration" mistake.
A `Game` owns its `Player` objects, one thread owns the `Game`, and `Board` is immutable after
construction, so it can be shared across as many games as you like without synchronisation. That
last point is worth saying out loud in the room: the board being read-only is what makes a
multi-table server easy, and the reason `Board` has no mutating method after `add_jump`.

The failure modes are configuration and liveness ones. An unwinnable board - the crooked-dice case,
or a board whose last squares are all snake heads under an exact-finish rule - produces a game that
never terminates, which the turn cap converts into a typed exception. A `Dice` implementation that
returns a value outside its declared range would break the extra-turn rule silently, which argues
for validating the roll in `Game` rather than trusting the strategy; I left it trusted because the
interface is internal, and I would tighten it the moment dice became a plugin point for untrusted
code. A slow or throwing observer takes the game loop down with it, since dispatch is synchronous
and unguarded - the fix is to catch per observer and log, or to hand events to a queue, and which
one you pick depends on whether an observer is allowed to be authoritative.

## Expectations by level

Target level: **SDE-1**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A landing square that is itself the head of another jump. Loop `resolve` until
> the square is quiet and two jumps pointing at each other hang the game forever; apply exactly one
> and you have made a rules decision you must be able to defend. Sitting next to it is the ordering
> trap: the finish rule must be applied before the jump is resolved, or a ladder carries a player
> past the last square and wins from 97 with a two.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Players take turns, roll, move, are dragged back by snakes and carried up by ladders, and the first
  to the last square wins.
- A snake and a ladder are **one** entity — a directed edge whose kind is derived from the sign — and
  the board is a map from square to jump, not two lists scanned on every landing.

### Senior — expected
- The board validates itself at construction: off-board endpoints, self-loops, two jumps from one
  square, and a jump starting on the winning square are four distinct rejections, not a mid-game
  surprise.
- Exactly one jump is applied per landing, and the reason is stated: unbounded chaining is an
  infinite loop, and detecting the cycle costs a visited set on the hot path.
- Dice and the end-of-board rule are injected, so exact-finish versus overshoot is a constructor
  argument and the whole game replays deterministically from a scripted sequence.
- The turn loop is bounded — an unwinnable configuration raises rather than hanging — and the
  three-sixes rule is implemented as one of its two readings, chosen out loud.

### Staff — differentiators
- Notices that a `Dice` returning a value outside its declared range would break the extra-turn rule
  silently, and says where validation belongs once dice become a plugin point rather than internal.
- Says that `Board` is read-only after construction and *therefore* shareable across a whole
  multi-table server, while a `Game` is confined to one thread — the split that makes the server easy.
- Names what synchronous observer dispatch costs: a slow watcher slows the game and a throwing one
  kills it, and picks between catch-per-observer and a queue based on whether an observer is allowed
  to be authoritative.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Two classes for snakes and ladders. It is the single most common answer and it doubles every piece
of validation and lookup code for no behavioural gain.

Scanning a list of snakes and a list of ladders on every landing. The board is a map from square to
jump; the lookup is O(1) and the two-list version is O(number of jumps) per move plus the bug where
a square appears in both lists.

Calling `random.randint` inline in the game loop. The game becomes untestable, and every assertion
in a demo has to weaken to "somebody won eventually".

Forgetting that overshoot and exact-finish are different games. Candidates implement one, and when
asked about the other, discover the rule is threaded through the move arithmetic.

Applying the jump before the finish rule. Landing must be computed first, then the jump resolved -
otherwise a player can be lifted past the last square and win from square 97 with a two.

Treating "three sixes" as "stop rolling" without rolling back, or forgetting to pass the turn after
the cancellation. The demo asserts the rollback explicitly because it is the detail people miss.

Letting players share a mutable position dictionary keyed by name. Two players called "Ada" then
share a token, which is a real bug in the lobby version of this problem; identity belongs to the
object.

## Follow-up questions

1. **How would you support chained jumps?** Loop `Board.resolve` with a visited set and an
   iteration cap, and validate the jump graph for cycles at construction. The validation belongs at
   build time because the board is immutable afterwards, so a board that passes can never hang.
2. **How would you add multiple tokens per player, as in Ludo?** `Player` gains a list of `Token`s
   and the turn loop gains a choice - which token to advance - which is the first real decision in
   the game and therefore the first place a `PlayerStrategy` interface earns its keep.
3. **How do you compute the expected number of turns to finish a board?** The game is an absorbing
   Markov chain over the squares: build the transition matrix from the dice distribution composed
   with the jump map, then solve for expected steps to absorption. That is also how you would check
   a generated board is fun rather than merely legal.
4. **How would you generate a random but fair board?** Sample jumps under constraints - no jump
   from the first or last square, no two jumps sharing an endpoint, a bounded snake-to-ladder ratio -
   then run the Markov analysis above and reject boards whose expected length is outside a target
   band.
5. **How would you make this a multiplayer server?** The `Board` is immutable and shareable; each
   `Game` is confined to one thread or actor and processes moves from a queue. Add a per-game
   sequence number so a duplicated network message cannot roll twice, and a per-turn timeout that
   auto-rolls for a disconnected player.
6. **A player disconnects mid-game - what happens?** Either skip their turn with a strike counter
   and remove them after N strikes, or substitute an auto-roller. Both are policies, so they belong
   in `GameRules` and the loop consults them, rather than in the network layer.
7. **How would you add power-ups, like a shield that blocks one snake?** Give `Player` a small
   inventory and let `Board.resolve` return the jump without applying it, so `Game` can ask the
   player's effects whether the jump stands. That keeps the board pure and puts the mutation in the
   loop where the rules already live.
8. **How would you replay a finished game?** Persist the board definition and the dice sequence;
   `ScriptedDice` replays it exactly. The `TurnEvent` stream is derived, so storing it is optional
   and only worth it if you need random access to a mid-game position.

## Complexity

Let n be the board size, j the number of jumps and p the number of players. `Board.add_jump` is
O(1) and construction is O(j). `Board.resolve` is O(1) - a dictionary lookup - which is the payoff
for the square-keyed map. A single roll is O(1) plus O(observers) for dispatch, and `Game.play_turn`
is O(1) amortised except in the pathological case where the dice keep returning the maximum, which
the consecutive-maximum rule bounds. A full game is O(t) rolls where t is the expected number of
turns, empirically a few dozen for a 100-square board with two players. Space is O(j) for the board,
O(p) for players, and O(1) for the game unless an observer chooses to accumulate.

## Run it

```bash
python3 problems/snake-and-ladder/solution.py
```

The demo builds a classic 100-square board and checks a ladder and a snake resolve correctly, plays
a fully deterministic game with scripted dice while two different observers watch it, contrasts the
exact-finish and overshoot rules on the same roll, chains extra rolls after a six, cancels a turn on
three sixes by rolling the player back, rejects four kinds of malformed board configuration, and
finally shows an unwinnable crooked-dice game failing loudly at the turn cap.
