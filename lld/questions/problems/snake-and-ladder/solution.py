"""Snake and Ladder: board entities, dice strategies and a configurable turn loop.

Central abstraction: `Board`, a validated map from square to `Jump` (a snake or a ladder is the
same entity with opposite direction), plus a `Game` that owns turn order and nothing else.
Everything that varies is an interface: `Dice` (fair, loaded, scripted), `FinishRule` (must land
exactly vs overshoot wins) and `GameObserver` (narration, statistics).
Patterns: Strategy (dice, finish rule), Observer (turn events), Value Object (`Jump`), Builder-ish
validated construction, Enum for the closed set of jump kinds.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SnakeAndLadderError(Exception):
    """Base class for configuration and rule violations."""


class InvalidJumpError(SnakeAndLadderError):
    """A snake or ladder that cannot exist on this board."""


class BoardConflictError(SnakeAndLadderError):
    """Two jumps start on the same square, so the destination would be ambiguous."""


class GameStalledError(SnakeAndLadderError):
    """The turn cap was hit without anyone reaching the final square."""


class GameFinishedError(SnakeAndLadderError):
    """A turn was played after the game already had a winner."""


# ---------------------------------------------------------------------------
# Board entities
# ---------------------------------------------------------------------------


class JumpKind(Enum):
    SNAKE = "snake"
    LADDER = "ladder"


@dataclass(frozen=True, slots=True)
class Jump:
    """A snake and a ladder are one entity: a directed edge between two squares.

    Modelling them as two classes buys nothing - they differ in a sign, not in behaviour.
    """

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start == self.end:
            raise InvalidJumpError(f"jump at {self.start} goes nowhere")

    @property
    def kind(self) -> JumpKind:
        return JumpKind.LADDER if self.end > self.start else JumpKind.SNAKE

    @property
    def delta(self) -> int:
        return self.end - self.start

    def __str__(self) -> str:
        arrow = "->" if self.kind is JumpKind.LADDER else "~>"
        return f"{self.start}{arrow}{self.end}"


class Board:
    """Owns the squares and the jumps, and answers exactly one question: where do I land."""

    def __init__(self, size: int = 100, jumps: Iterable[Jump] = ()) -> None:
        if size < 4:
            raise SnakeAndLadderError("a board needs at least four squares")
        self.size = size
        self._jumps: dict[int, Jump] = {}
        for jump in jumps:
            self.add_jump(jump)

    def add_jump(self, jump: Jump) -> None:
        if not (1 <= jump.start <= self.size and 1 <= jump.end <= self.size):
            raise InvalidJumpError(f"{jump} leaves a board of {self.size} squares")
        if jump.start == self.size:
            raise InvalidJumpError("nothing may start on the winning square")
        if jump.start in self._jumps:
            raise BoardConflictError(f"square {jump.start} already has {self._jumps[jump.start]}")
        self._jumps[jump.start] = jump

    def jump_at(self, square: int) -> Jump | None:
        return self._jumps.get(square)

    def resolve(self, square: int) -> tuple[int, Jump | None]:
        """Apply at most one jump. Chaining is deliberately not supported - see the README."""
        jump = self._jumps.get(square)
        return (jump.end, jump) if jump else (square, None)

    @property
    def snakes(self) -> list[Jump]:
        return sorted((j for j in self._jumps.values() if j.kind is JumpKind.SNAKE),
                      key=lambda j: j.start)

    @property
    def ladders(self) -> list[Jump]:
        return sorted((j for j in self._jumps.values() if j.kind is JumpKind.LADDER),
                      key=lambda j: j.start)


# ---------------------------------------------------------------------------
# Strategy: dice
# ---------------------------------------------------------------------------


class Dice(ABC):
    """The randomness seam. Tests inject a script; the real game injects a seeded RNG."""

    @abstractmethod
    def roll(self) -> int: ...

    @property
    @abstractmethod
    def max_roll(self) -> int:
        """The value that grants another turn under the standard rules."""


class StandardDice(Dice):
    def __init__(self, rng: random.Random, sides: int = 6, count: int = 1) -> None:
        if sides < 2 or count < 1:
            raise SnakeAndLadderError("bad dice configuration")
        self._rng, self._sides, self._count = rng, sides, count

    def roll(self) -> int:
        return sum(self._rng.randint(1, self._sides) for _ in range(self._count))

    @property
    def max_roll(self) -> int:
        return self._sides * self._count


class ScriptedDice(Dice):
    """Deterministic replay of a fixed sequence, cycling if it runs out."""

    def __init__(self, values: Sequence[int], sides: int = 6) -> None:
        if not values:
            raise SnakeAndLadderError("scripted dice need at least one value")
        self._values, self._index, self._sides = list(values), 0, sides

    def roll(self) -> int:
        value = self._values[self._index % len(self._values)]
        self._index += 1
        return value

    @property
    def max_roll(self) -> int:
        return self._sides


class CrookedDice(Dice):
    """The classic variant: only even numbers, so square 99 is unreachable from an odd square."""

    def __init__(self, rng: random.Random, sides: int = 6) -> None:
        self._rng, self._sides = rng, sides

    def roll(self) -> int:
        return self._rng.choice([n for n in range(2, self._sides + 1, 2)])

    @property
    def max_roll(self) -> int:
        return self._sides


# ---------------------------------------------------------------------------
# Strategy: what happens when the roll overshoots the last square
# ---------------------------------------------------------------------------


class FinishRule(ABC):
    @abstractmethod
    def advance(self, position: int, roll: int, last_square: int) -> int: ...


class ExactFinish(FinishRule):
    """You must land exactly on the final square; otherwise you do not move at all."""

    def advance(self, position: int, roll: int, last_square: int) -> int:
        target = position + roll
        return target if target <= last_square else position


class OvershootWins(FinishRule):
    """A roll past the end still wins - the friendlier house rule, and it ends games sooner."""

    def advance(self, position: int, roll: int, last_square: int) -> int:
        return min(position + roll, last_square)


# ---------------------------------------------------------------------------
# Observer: anything that wants to watch the game
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TurnEvent:
    turn: int
    player: str
    roll: int
    origin: int
    landed: int
    final: int
    jump: Jump | None
    cancelled: bool = False


class GameObserver(ABC):
    def on_roll(self, event: TurnEvent) -> None: ...
    def on_win(self, player: Player, turn: int) -> None: ...


class Narrator(GameObserver):
    """Prints a readable commentary. One of two observers, to prove the seam is real."""

    def __init__(self, limit: int = 8) -> None:
        self._limit, self._printed = limit, 0

    def on_roll(self, event: TurnEvent) -> None:
        if self._printed >= self._limit:
            return
        self._printed += 1
        if event.cancelled:
            print(f"  t{event.turn:>2} {event.player}: three sixes, turn cancelled -> {event.final}")
            return
        tail = f" {event.jump.kind.value} {event.jump}" if event.jump else ""
        stuck = " (overshoot, stays)" if event.final == event.origin and not event.jump else ""
        print(f"  t{event.turn:>2} {event.player}: rolls {event.roll}, "
              f"{event.origin} -> {event.final}{tail}{stuck}")

    def on_win(self, player: Player, turn: int) -> None:
        print(f"  {player.name} reaches the last square on turn {turn}")


class StatsCollector(GameObserver):
    """Aggregates instead of printing: same interface, completely different purpose."""

    def __init__(self) -> None:
        self.rolls = Counter[int]()
        self.jumps = Counter[JumpKind]()
        self.turns = 0

    def on_roll(self, event: TurnEvent) -> None:
        self.turns += 1
        self.rolls[event.roll] += 1
        if event.jump:
            self.jumps[event.jump.kind] += 1


# ---------------------------------------------------------------------------
# Players and rules
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Player:
    name: str
    position: int = 0

    @property
    def has_started(self) -> bool:
        return self.position > 0


@dataclass(frozen=True, slots=True)
class GameRules:
    """House rules as data, not as branches scattered through the loop."""

    extra_turn_on_max: bool = True
    max_consecutive_max: int = 3  # three sixes in a row cancels the whole turn
    turn_cap: int = 2000


# ---------------------------------------------------------------------------
# The turn loop
# ---------------------------------------------------------------------------


class Game:
    def __init__(
        self,
        board: Board,
        players: Sequence[Player],
        dice: Dice,
        finish_rule: FinishRule | None = None,
        rules: GameRules | None = None,
        observers: Sequence[GameObserver] = (),
    ) -> None:
        if len(players) < 2:
            raise SnakeAndLadderError("need at least two players")
        self.board = board
        self.players = list(players)
        self.dice = dice
        self.finish_rule = finish_rule or ExactFinish()
        self.rules = rules or GameRules()
        self.observers = list(observers)
        self.winner: Player | None = None
        self._turn = 0
        self._next = 0

    @property
    def current_player(self) -> Player:
        return self.players[self._next]

    def play_turn(self) -> Player:
        """One player's turn, including any extra rolls the rules grant."""
        if self.winner is not None:
            raise GameFinishedError(f"{self.winner.name} already won")
        player = self.current_player
        self._turn += 1
        turn_start = player.position
        consecutive = 0

        while True:
            roll = self.dice.roll()
            consecutive = consecutive + 1 if roll == self.dice.max_roll else 0
            if consecutive >= self.rules.max_consecutive_max:
                player.position = turn_start
                self._emit(TurnEvent(self._turn, player.name, roll, turn_start,
                                     turn_start, turn_start, None, cancelled=True))
                break

            origin = player.position
            landed = self.finish_rule.advance(origin, roll, self.board.size)
            final, jump = self.board.resolve(landed)
            player.position = final
            self._emit(TurnEvent(self._turn, player.name, roll, origin, landed, final, jump))

            if final == self.board.size:
                self.winner = player
                for observer in self.observers:
                    observer.on_win(player, self._turn)
                return player
            if not (self.rules.extra_turn_on_max and roll == self.dice.max_roll):
                break

        self._next = (self._next + 1) % len(self.players)
        return player

    def play(self) -> Player:
        while self.winner is None:
            if self._turn >= self.rules.turn_cap:
                raise GameStalledError(f"no winner after {self._turn} turns")
            self.play_turn()
        return self.winner

    def _emit(self, event: TurnEvent) -> None:
        for observer in self.observers:
            observer.on_roll(event)

    @property
    def turns_played(self) -> int:
        return self._turn


def classic_board() -> Board:
    """The jumps most printed boards use; kept out of `Board` so the model stays data-driven."""
    snakes = [(16, 6), (47, 26), (49, 11), (56, 53), (62, 19), (64, 60), (87, 24), (93, 73),
              (95, 75), (98, 78)]
    ladders = [(1, 38), (4, 14), (9, 31), (21, 42), (28, 84), (36, 44), (51, 67), (71, 91),
               (80, 100)]
    return Board(100, [Jump(a, b) for a, b in snakes + ladders])


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    print("== 1. A classic board has 10 snakes and 9 ladders ==")
    board = classic_board()
    print(f"snakes:  {' '.join(str(j) for j in board.snakes[:5])} ...")
    print(f"ladders: {' '.join(str(j) for j in board.ladders[:5])} ...")
    assert len(board.snakes) == 10 and len(board.ladders) == 9
    assert board.resolve(28) == (84, Jump(28, 84)), "square 28 must lift you to 84"
    assert board.resolve(87)[0] == 24, "square 87 must bite you down to 24"
    assert board.resolve(3) == (3, None)

    print("\n== 2. Scripted dice make the whole game deterministic ==")
    narrator = Narrator(limit=6)
    stats = StatsCollector()
    game = Game(
        classic_board(),
        [Player("Ada"), Player("Grace")],
        ScriptedDice([1, 3, 4, 2, 5, 3, 6, 2, 4, 1, 5, 2, 3, 4, 6, 1, 2, 5]),
        observers=[narrator, stats],
    )
    winner = game.play()
    print(f"  winner={winner.name} at square {winner.position} after {game.turns_played} turns")
    print(f"  observer 2 saw {stats.turns} rolls, "
          f"{stats.jumps[JumpKind.LADDER]} ladders and {stats.jumps[JumpKind.SNAKE]} snakes")
    assert winner.position == 100
    assert stats.turns > 0 and sum(stats.rolls.values()) == stats.turns

    print("\n== 3. Exact finish vs overshoot: the same roll, two outcomes ==")
    small = Board(20, [])
    for rule in (ExactFinish(), OvershootWins()):
        landed = rule.advance(18, 5, small.size)
        print(f"  {type(rule).__name__:<13} from 18 rolling 5 -> {landed}")
    assert ExactFinish().advance(18, 5, 20) == 18, "overshoot must not move you"
    assert OvershootWins().advance(18, 5, 20) == 20, "house rule lets you finish"

    print("\n== 4. Rolling the maximum grants another roll ==")
    chain = Game(Board(30), [Player("Ada"), Player("Grace")],
                 ScriptedDice([6, 6, 2, 1]), rules=GameRules(max_consecutive_max=99))
    chain.play_turn()
    print(f"  Ada rolled 6, 6, 2 in one turn and stands on {chain.players[0].position}")
    assert chain.players[0].position == 14, "6 + 6 + 2 in a single turn"
    assert chain.current_player.name == "Grace", "turn passes only after a non-max roll"

    print("\n== 5. Three sixes in a row cancels the whole turn ==")
    greedy = Game(Board(50), [Player("Ada"), Player("Grace")], ScriptedDice([6, 6, 6, 1]))
    greedy.players[0].position = 10
    greedy.play_turn()
    print(f"  Ada rolled 6, 6, 6 and is back on {greedy.players[0].position}")
    assert greedy.players[0].position == 10, "the turn must be rolled back, not just stopped"

    print("\n== 6. Bad boards are rejected at construction time ==")
    cases = [
        ("jump off the board", lambda: Board(50, [Jump(10, 80)]), InvalidJumpError),
        ("two jumps from one square", lambda: Board(50, [Jump(10, 20), Jump(10, 5)]),
         BoardConflictError),
        ("jump from the winning square", lambda: Board(50, [Jump(50, 5)]), InvalidJumpError),
        ("jump to itself", lambda: Jump(7, 7), InvalidJumpError),
    ]
    for label, thunk, expected in cases:
        try:
            thunk()
        except expected as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} should have raised")

    print("\n== 7. Crooked dice cannot finish an exact-finish board on an odd square ==")
    crooked = Game(Board(11), [Player("Cheat"), Player("Honest")],
                   CrookedDice(random.Random(42)), rules=GameRules(turn_cap=60))
    try:
        crooked.play()
    except GameStalledError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("even-only dice can never land exactly on square 11")

    print("\n== 8. A finished game refuses further turns ==")
    done = Game(Board(10), [Player("Ada"), Player("Grace")], ScriptedDice([5, 5]),
                finish_rule=OvershootWins())
    done.play()
    try:
        done.play_turn()
    except GameFinishedError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\nAll snake-and-ladder invariants held.")


if __name__ == "__main__":
    demo()
