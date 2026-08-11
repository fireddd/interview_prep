"""Bowling alley: the frame scoring machine, plus lanes and game sessions.

Central abstraction: `Frame`, which owns roll validation and completion, with `TenthFrame`
overriding both because the tenth genuinely behaves differently. Scoring is deliberately not on
the frame - a strike is worth the next two balls, which the frame cannot see - so it lives in a
`ScoringRule` strategy that walks the whole card. Above that, `GameSession` rotates players on a
`Lane`, and `Alley` hands out lanes under a lock.
Patterns: Strategy (`ScoringRule`), Template Method (`Frame.add_roll` / `_validate`), State enums
for lane and game lifecycle, Value Object (`ScoreCard`), lock around lane assignment.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from itertools import islice
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterator, Sequence

MAX_PINS = 10
FRAMES_PER_GAME = 10

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class BowlingError(Exception):
    """Base class for bowling rule violations."""


class InvalidRollError(BowlingError):
    """The pin count is impossible for this frame."""


class FrameCompleteError(BowlingError):
    """The frame already has all the rolls it is entitled to."""


class GameCompleteError(BowlingError):
    """The game is finished; no more rolls are accepted."""


class LaneUnavailableError(BowlingError):
    """The lane is in use or under maintenance."""


class NoLaneAvailableError(BowlingError):
    """Every lane in the alley is busy."""


# ---------------------------------------------------------------------------
# Frames
# ---------------------------------------------------------------------------


class FrameResult(Enum):
    OPEN = "open"
    SPARE = "spare"
    STRIKE = "strike"
    INCOMPLETE = "incomplete"


class Frame:
    """One frame's rolls, and the rules about what may be rolled into it.

    Note what is *not* here: the frame's score. A strike is worth ten plus the next two balls,
    which live in later frames, so scoring is a whole-card operation and belongs to a rule.
    """

    __slots__ = ("number", "rolls")

    def __init__(self, number: int) -> None:
        self.number = number
        self.rolls: list[int] = []

    # -- template method ----------------------------------------------------

    def add_roll(self, pins: int) -> None:
        if not 0 <= pins <= MAX_PINS:
            raise InvalidRollError(f"{pins} is not a legal pin count")
        if self.is_complete:
            raise FrameCompleteError(f"frame {self.number} is finished")
        self._validate(pins)
        self.rolls.append(pins)

    def _validate(self, pins: int) -> None:
        if self.rolls and self.rolls[0] + pins > MAX_PINS:
            raise InvalidRollError(
                f"frame {self.number}: {self.rolls[0]} + {pins} exceeds {MAX_PINS} pins"
            )

    # -- queries ------------------------------------------------------------

    @property
    def is_strike(self) -> bool:
        return bool(self.rolls) and self.rolls[0] == MAX_PINS

    @property
    def is_spare(self) -> bool:
        return len(self.rolls) >= 2 and not self.is_strike \
            and self.rolls[0] + self.rolls[1] == MAX_PINS

    @property
    def is_complete(self) -> bool:
        return self.is_strike or len(self.rolls) == 2

    @property
    def result(self) -> FrameResult:
        if not self.is_complete:
            return FrameResult.INCOMPLETE
        if self.is_strike:
            return FrameResult.STRIKE
        return FrameResult.SPARE if self.is_spare else FrameResult.OPEN

    def render(self) -> str:
        if not self.rolls:
            return ""
        if self.is_strike:
            return "X"
        first = "-" if self.rolls[0] == 0 else str(self.rolls[0])
        if len(self.rolls) == 1:
            return first
        if self.is_spare:
            return first + "/"
        return first + ("-" if self.rolls[1] == 0 else str(self.rolls[1]))


class TenthFrame(Frame):
    """The tenth is a different machine: a mark buys extra balls and the rack can reset.

    This is the case where subclassing is right - `is_complete` and `_validate` are genuinely
    different behaviour, not different data.
    """

    __slots__ = ()

    @property
    def is_complete(self) -> bool:
        if len(self.rolls) < 2:
            return False
        if self.is_strike or self.rolls[0] + self.rolls[1] == MAX_PINS:
            return len(self.rolls) == 3
        return True

    def _validate(self, pins: int) -> None:
        if len(self.rolls) == 1:
            if not self.is_strike and self.rolls[0] + pins > MAX_PINS:
                raise InvalidRollError(f"tenth frame: {self.rolls[0]} + {pins} exceeds the rack")
            return
        if len(self.rolls) == 2:
            # A fresh rack stands unless the second ball left pins standing after a strike.
            if self.rolls[0] == MAX_PINS and self.rolls[1] != MAX_PINS \
                    and self.rolls[1] + pins > MAX_PINS:
                raise InvalidRollError(f"tenth frame: {self.rolls[1]} + {pins} exceeds the rack")

    @property
    def is_spare(self) -> bool:
        return len(self.rolls) >= 2 and not self.is_strike \
            and self.rolls[0] + self.rolls[1] == MAX_PINS

    def _fresh_rack(self, index: int) -> bool:
        """Whether ball `index` was thrown at ten standing pins, which drives the mark shown."""
        if index == 0:
            return True
        if index == 1:
            return self.rolls[0] == MAX_PINS
        return self.rolls[1] == MAX_PINS or self.rolls[0] + self.rolls[1] == MAX_PINS

    def render(self) -> str:
        marks = []
        for index, pins in enumerate(self.rolls):
            if pins == MAX_PINS and self._fresh_rack(index):
                marks.append("X")
            elif index and not self._fresh_rack(index) and self.rolls[index - 1] + pins == MAX_PINS:
                marks.append("/")
            else:
                marks.append("-" if pins == 0 else str(pins))
        return "".join(marks)


# ---------------------------------------------------------------------------
# Strategy: how a card is scored
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScoreCard:
    frames: tuple[str, ...]
    cumulative: tuple[int, ...]

    @property
    def total(self) -> int:
        return self.cumulative[-1] if self.cumulative else 0

    def render(self) -> str:
        cells = " ".join(f"{f:>3}" for f in self.frames)
        runs = " ".join(f"{c:>3}" for c in self.cumulative)
        return f"  {cells}\n  {runs}"


class ScoringRule(ABC):
    """Two rule sets exist in the real world, so this is a strategy and not a static method."""

    @abstractmethod
    def cumulative(self, frames: Sequence[Frame]) -> list[int]: ...

    @staticmethod
    def _following_rolls(frames: Sequence[Frame], index: int) -> Iterator[int]:
        """Rolls after `index`, lazily. Callers take one or two via `islice` and stop there —
        `list(...)[:2]` would read the same but walks every remaining frame first, which is the
        difference between constant bonus lookup and quadratic scoring."""
        for frame in frames[index + 1:]:
            yield from frame.rolls


class TenPinScoring(ScoringRule):
    """Traditional scoring: a strike is worth ten plus the next two balls, a spare ten plus one."""

    def cumulative(self, frames: Sequence[Frame]) -> list[int]:
        totals: list[int] = []
        running = 0
        for index, frame in enumerate(frames):
            if not frame.is_complete:
                break
            if isinstance(frame, TenthFrame):
                running += sum(frame.rolls)
            elif frame.is_strike:
                bonus = list(islice(self._following_rolls(frames, index), 2))
                if len(bonus) < 2:
                    break  # the bonus balls have not been thrown yet
                running += MAX_PINS + sum(bonus)
            elif frame.is_spare:
                bonus = list(islice(self._following_rolls(frames, index), 1))
                if not bonus:
                    break
                running += MAX_PINS + bonus[0]
            else:
                running += sum(frame.rolls)
            totals.append(running)
        return totals


class WorldBowlingScoring(ScoringRule):
    """The current-frame rule set used in international competition.

    A strike is a flat 30, a spare is 10 plus the next ball, an open frame is its pins. It exists
    to make the running total legible on television - and here, to prove the seam is real.
    """

    STRIKE_VALUE = 30

    def cumulative(self, frames: Sequence[Frame]) -> list[int]:
        totals: list[int] = []
        running = 0
        for index, frame in enumerate(frames):
            if not frame.is_complete:
                break
            if frame.is_strike:
                running += self.STRIKE_VALUE
            elif frame.is_spare:
                if isinstance(frame, TenthFrame):
                    running += MAX_PINS + frame.rolls[2]
                else:
                    bonus = list(islice(self._following_rolls(frames, index), 1))
                    if not bonus:
                        break
                    running += MAX_PINS + bonus[0]
            else:
                running += sum(frame.rolls)
            totals.append(running)
        return totals


# ---------------------------------------------------------------------------
# A single player's game
# ---------------------------------------------------------------------------


class Game:
    """Ten frames for one bowler. Owns roll routing; delegates arithmetic to the rule."""

    def __init__(self, player: str, rule: ScoringRule | None = None) -> None:
        self.player = player
        self.rule = rule or TenPinScoring()
        self.frames: list[Frame] = [
            TenthFrame(n) if n == FRAMES_PER_GAME else Frame(n)
            for n in range(1, FRAMES_PER_GAME + 1)
        ]

    @property
    def current_frame(self) -> Frame | None:
        return next((f for f in self.frames if not f.is_complete), None)

    @property
    def is_complete(self) -> bool:
        return self.current_frame is None

    def roll(self, pins: int) -> Frame:
        frame = self.current_frame
        if frame is None:
            raise GameCompleteError(f"{self.player} has finished the game")
        frame.add_roll(pins)
        return frame

    def score_card(self, rule: ScoringRule | None = None) -> ScoreCard:
        active = rule or self.rule
        return ScoreCard(
            frames=tuple(f.render() for f in self.frames),
            cumulative=tuple(active.cumulative(self.frames)),
        )

    @property
    def total(self) -> int:
        return self.score_card().total


# ---------------------------------------------------------------------------
# Sessions, lanes and the alley
# ---------------------------------------------------------------------------


class LaneStatus(Enum):
    AVAILABLE = "available"
    IN_USE = "in_use"
    MAINTENANCE = "maintenance"


class GameSession:
    """A party of bowlers taking turns. The turn passes when the current frame closes."""

    def __init__(self, players: Sequence[str], rule: ScoringRule | None = None) -> None:
        if not players:
            raise BowlingError("a session needs at least one player")
        self.games = [Game(name, rule) for name in players]
        self._turn = 0

    @property
    def current_game(self) -> Game:
        return self.games[self._turn]

    @property
    def is_complete(self) -> bool:
        return all(g.is_complete for g in self.games)

    def roll(self, pins: int) -> Frame:
        if self.is_complete:
            raise GameCompleteError("every bowler has finished")
        game = self.current_game
        frame = game.roll(pins)
        if frame.is_complete:
            self._advance()
        return frame

    def _advance(self) -> None:
        for step in range(1, len(self.games) + 1):
            candidate = (self._turn + step) % len(self.games)
            if not self.games[candidate].is_complete:
                self._turn = candidate
                return

    def standings(self) -> list[tuple[str, int]]:
        return sorted(((g.player, g.total) for g in self.games), key=lambda kv: -kv[1])


class Lane:
    def __init__(self, number: int) -> None:
        self.number = number
        self.status = LaneStatus.AVAILABLE
        self.session: GameSession | None = None

    def start(self, players: Sequence[str], rule: ScoringRule | None = None) -> GameSession:
        if self.status is not LaneStatus.AVAILABLE:
            raise LaneUnavailableError(f"lane {self.number} is {self.status.value}")
        self.session = GameSession(players, rule)
        self.status = LaneStatus.IN_USE
        return self.session

    def roll(self, pins: int) -> Frame:
        if self.session is None:
            raise LaneUnavailableError(f"lane {self.number} has no session")
        frame = self.session.roll(pins)
        if self.session.is_complete:
            self.status = LaneStatus.AVAILABLE
        return frame

    def close_for_maintenance(self) -> None:
        if self.status is LaneStatus.IN_USE:
            raise LaneUnavailableError(f"lane {self.number} is mid-game")
        self.status = LaneStatus.MAINTENANCE


class Alley:
    """Assigns lanes. This is the one contended resource, so it is the only thing that locks."""

    def __init__(self, lane_count: int) -> None:
        self.lanes = [Lane(n) for n in range(1, lane_count + 1)]
        self._lock = threading.Lock()

    def reserve(self, players: Sequence[str], rule: ScoringRule | None = None) -> Lane:
        # Find-and-claim must be atomic, or two parties get the same lane.
        with self._lock:
            for lane in self.lanes:
                if lane.status is LaneStatus.AVAILABLE:
                    lane.start(players, rule)
                    return lane
        raise NoLaneAvailableError("all lanes are busy")

    @property
    def available(self) -> int:
        with self._lock:
            return sum(1 for lane in self.lanes if lane.status is LaneStatus.AVAILABLE)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def play(rolls: Sequence[int], player: str = "Ada", rule: ScoringRule | None = None) -> Game:
    game = Game(player, rule)
    for pins in rolls:
        game.roll(pins)
    return game


def demo() -> None:
    print("== 1. A perfect game is twelve strikes and 300 points ==")
    perfect = play([10] * 12)
    print(perfect.score_card().render())
    assert perfect.total == 300 and perfect.is_complete
    assert len(perfect.frames[-1].rolls) == 3, "a tenth-frame strike buys two more balls"

    print("\n== 2. Ten spares of five, plus a five, is 150 ==")
    all_spares = play([5] * 21)
    print(all_spares.score_card().render())
    assert all_spares.total == 150

    print("\n== 3. A gutter game is zero, and an open game is just the pins ==")
    gutter = play([0] * 20)
    ones = play([1] * 20)
    print(f"  twenty gutters -> {gutter.total}; twenty single pins -> {ones.total}")
    assert gutter.total == 0 and ones.total == 20

    print("\n== 4. The textbook mixed game scores 133 ==")
    mixed_rolls = [1, 4, 4, 5, 6, 4, 5, 5, 10, 0, 1, 7, 3, 6, 4, 10, 2, 8, 6]
    mixed = play(mixed_rolls)
    print(mixed.score_card().render())
    marks = [f.result.value for f in mixed.frames]
    print(f"  frame results: {', '.join(marks[:5])} ...")
    assert mixed.total == 133, f"expected 133, got {mixed.total}"

    print("\n== 5. The running total only advances once the bonus balls exist ==")
    partial = play([10, 3])
    card = partial.score_card()
    print(f"  after X then 3: frames={card.frames[:2]} cumulative={card.cumulative}")
    assert card.cumulative == (), "a strike cannot be scored until two more balls are thrown"
    partial.roll(4)
    print(f"  after the second ball of frame 2: cumulative={partial.score_card().cumulative}")
    assert partial.score_card().cumulative == (17, 24)

    print("\n== 6. The same rolls under a different rule set ==")
    world = mixed.score_card(WorldBowlingScoring())
    print(f"  TenPinScoring        -> {mixed.total}")
    print(f"  WorldBowlingScoring  -> {world.total}")
    assert world.total != mixed.total, "two rule sets, two totals"
    assert play([10] * 12, rule=WorldBowlingScoring()).total == 300, "both agree on perfection"

    print("\n== 7. Illegal rolls are refused frame by frame ==")
    game = Game("Grace")
    game.roll(6)
    for label, pins, expected in [("6 + 5 in one frame", 5, InvalidRollError),
                                  ("eleven pins", 11, InvalidRollError)]:
        try:
            game.roll(pins)
        except expected as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} must be rejected")
    tenth = TenthFrame(10)
    tenth.add_roll(10)
    tenth.add_roll(4)
    try:
        tenth.add_roll(7)  # 4 + 7 on a partially cleared rack
    except InvalidRollError as exc:
        print(f"  tenth frame 4 + 7 on a standing rack: {type(exc).__name__}: {exc}")
    tenth.add_roll(6)
    assert tenth.is_complete and sum(tenth.rolls) == 20
    try:
        tenth.add_roll(1)
    except FrameCompleteError as exc:
        print(f"  a fourth ball in the tenth: {type(exc).__name__}: {exc}")
    try:
        perfect.roll(10)
    except GameCompleteError as exc:
        print(f"  rolling after the game ends: {type(exc).__name__}: {exc}")

    print("\n== 8. A lane rotates a party of bowlers frame by frame ==")
    alley = Alley(lane_count=4)
    lane = alley.reserve(["Ada", "Grace", "Alan"])
    print(f"  reserved lane {lane.number}, alley now has {alley.available} free")
    session = lane.session
    assert session is not None
    order: list[str] = []
    # Each bowler has their own roll queue; the session decides whose ball is next.
    scripted = {"Ada": [9, 0] * 10, "Grace": [10] * 12, "Alan": [7, 0] * 10}
    while not session.is_complete:
        bowler = session.current_game.player
        if not order or order[-1] != bowler:
            order.append(bowler)
        lane.roll(scripted[bowler].pop(0))
    print(f"  turn order began: {' '.join(order[:6])}")
    for name, total in session.standings():
        print(f"  {name:<6} {total}")
    assert order[:3] == ["Ada", "Grace", "Alan"], "a strike still ends the turn"
    assert session.is_complete and lane.status is LaneStatus.AVAILABLE
    assert dict(session.standings())["Grace"] == 300

    print("\n== 9. Six parties race for four lanes ==")
    busy = Alley(lane_count=4)
    granted: list[int] = []
    refused: list[str] = []
    barrier = threading.Barrier(6)

    def party(name: str) -> None:
        barrier.wait()
        try:
            granted.append(busy.reserve([name]).number)
        except NoLaneAvailableError:
            refused.append(name)

    threads = [threading.Thread(target=party, args=(f"party{i}",)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"  lanes granted: {sorted(granted)}; parties turned away: {len(refused)}")
    assert sorted(granted) == [1, 2, 3, 4], "no lane may be handed out twice"
    assert len(refused) == 2 and busy.available == 0

    print("\n== 10. A lane mid-game cannot be taken out of service ==")
    try:
        busy.lanes[0].close_for_maintenance()
    except LaneUnavailableError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    free = Alley(2).lanes[0]
    free.close_for_maintenance()
    try:
        free.start(["walk-in"])
    except LaneUnavailableError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\nAll bowling invariants held.")


if __name__ == "__main__":
    demo()
