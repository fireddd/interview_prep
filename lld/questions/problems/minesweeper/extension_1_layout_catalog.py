"""Extension 1 (SDE-1): arbitrary board layouts by density, and exact replay of a random board.

What it adds
------------
1. `LayoutSpec` - a value object for "any rows x cols with N mines", including
   `from_density` (5x5 at 20% -> 5 mines) and `from_difficulty` so the three built-in
   presets stay the single source of truth for the classic sizes. It builds a `Game`
   the same way `Game.new` does, just without being limited to the `Difficulty` enum.
2. `RecordingPlacer` - a Decorator over `MinePlacer` that remembers the layout its inner
   placer produced, so a random game a player reported can be handed back as a
   `FixedMinePlacer` and replayed cell for cell.

Client-contract delta
---------------------
None. No core type changes behaviour, no core method is overridden. `LayoutSpec` only
calls the public `Board(rows, cols, mine_count, placer)` constructor, and `RecordingPlacer`
satisfies the existing `MinePlacer.place` signature, so it can sit anywhere a placer can -
including inside `FirstClickSafePlacer`, where it records the post-relocation layout.
Additions only: `LayoutSpec`, `PRESETS`, `RecordingPlacer`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Sequence

from solution import (
    Board,
    CellState,
    Difficulty,
    FirstClickSafePlacer,
    FixedMinePlacer,
    Game,
    MinePlacer,
    MinesweeperError,
    Position,
    RandomMinePlacer,
    TooManyMinesError,
)


@dataclass(frozen=True, slots=True)
class LayoutSpec:
    """Any board size the client wants, validated once, up front."""

    rows: int
    cols: int
    mines: int

    def __post_init__(self) -> None:
        if self.rows < 1 or self.cols < 1:
            raise MinesweeperError("grid must have at least one cell")
        if self.mines < 1:
            raise MinesweeperError("a board with no mines is not a game")
        if self.mines >= self.rows * self.cols:
            raise TooManyMinesError(
                f"{self.mines} mines do not fit in {self.rows * self.cols} cells"
            )

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def density(self) -> float:
        return self.mines / self.cells

    @classmethod
    def from_density(cls, rows: int, cols: int, density: float) -> LayoutSpec:
        if not 0.0 < density < 1.0:
            raise MinesweeperError(f"density {density} must be strictly between 0 and 1")
        return cls(rows, cols, max(1, round(rows * cols * density)))

    @classmethod
    def from_difficulty(cls, difficulty: Difficulty) -> LayoutSpec:
        return cls(difficulty.rows, difficulty.cols, difficulty.mines)

    def board(self, placer: MinePlacer) -> Board:
        return Board(self.rows, self.cols, self.mines, placer)

    def game(self, placer: MinePlacer, clock: Callable[[], float] | None = None) -> Game:
        board = self.board(placer)
        return Game(board) if clock is None else Game(board, clock)


PRESETS: dict[str, LayoutSpec] = {
    "beginner": LayoutSpec.from_difficulty(Difficulty.BEGINNER),
    "intermediate": LayoutSpec.from_difficulty(Difficulty.INTERMEDIATE),
    "expert": LayoutSpec.from_difficulty(Difficulty.EXPERT),
    # Sizes the enum has no room for, expressed as a density instead of a magic number.
    "pocket": LayoutSpec.from_density(5, 5, 0.16),
    "wide": LayoutSpec.from_density(8, 24, 0.20),
}


class RecordingPlacer(MinePlacer):
    """Decorator: pass placement through, but keep the layout so it can be replayed."""

    def __init__(self, inner: MinePlacer) -> None:
        self._inner = inner
        self._last: tuple[Position, ...] | None = None

    def place(self, rows: int, cols: int, count: int, safe: frozenset[Position]) -> set[Position]:
        mines = self._inner.place(rows, cols, count, safe)
        self._last = tuple(sorted(mines))
        return mines

    @property
    def recorded(self) -> tuple[Position, ...]:
        if self._last is None:
            raise MinesweeperError("nothing recorded yet: the board has not been armed")
        return self._last

    def as_fixed(self) -> FixedMinePlacer:
        return FixedMinePlacer(self.recorded)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def _play(game: Game, script: Sequence[tuple[str, Position]]) -> None:
    for action, pos in script:
        if action == "reveal":
            game.reveal(pos)
        else:
            game.flag(pos)


def main() -> None:
    print("== 1. A layout is a size plus a mine count, derived or explicit ==")
    pocket = PRESETS["pocket"]
    assert pocket.rows == 5 and pocket.cols == 5, "pocket is a 5x5"
    assert pocket.mines == 4, f"round(25 * 0.16) is 4, got {pocket.mines}"
    assert PRESETS["wide"].mines == 38, f"round(192 * 0.20) is 38, got {PRESETS['wide'].mines}"
    assert LayoutSpec.from_difficulty(Difficulty.EXPERT) == LayoutSpec(16, 30, 99)
    assert abs(PRESETS["beginner"].density - 10 / 81) < 1e-12
    print(f"  pocket={pocket.rows}x{pocket.cols}/{pocket.mines}  "
          f"wide={PRESETS['wide'].rows}x{PRESETS['wide'].cols}/{PRESETS['wide'].mines}")

    print("\n== 2. Impossible layouts are rejected before a Board exists ==")
    for label, thunk in (
        ("mines exceed cells", lambda: LayoutSpec(2, 2, 4)),
        ("zero mines", lambda: LayoutSpec(4, 4, 0)),
        ("density out of range", lambda: LayoutSpec.from_density(4, 4, 1.5)),
    ):
        try:
            thunk()
        except MinesweeperError as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:
            raise AssertionError(f"{label} should have raised")

    print("\n== 3. A 7x9 density board plays like any other board ==")
    spec = LayoutSpec.from_density(7, 9, 0.15)
    assert spec.mines == 9, f"round(63 * 0.15) is 9, got {spec.mines}"
    recorder = RecordingPlacer(RandomMinePlacer(random.Random(2026)))
    live = spec.game(FirstClickSafePlacer(recorder), FakeClock())
    script: list[tuple[str, Position]] = [
        ("reveal", Position(3, 4)),
        ("flag", Position(0, 0)),
    ]
    _play(live, script)
    still_hidden = next(
        Position(r, c)
        for r in range(spec.rows)
        for c in range(spec.cols)
        if live.board[Position(r, c)].is_hidden and not live.board[Position(r, c)].is_mine
    )
    script.append(("reveal", still_hidden))
    _play(live, script[-1:])
    print(live.board.render())
    assert live.board.mine_count == 9, "density mine count survives placement"
    assert live.board.flags_placed == 1
    assert live.board.mines_remaining == 8
    assert live.board[Position(3, 4)].state is CellState.REVEALED
    assert live.board.revealed_safe > 1, "the first click cascaded"

    print("\n== 4. The recorded layout replays the same board exactly ==")
    assert len(recorder.recorded) == 9, "the recorder captured every mine"
    replay = spec.game(recorder.as_fixed(), FakeClock())
    _play(replay, script)
    assert replay.board.render(reveal_all=True) == live.board.render(reveal_all=True), \
        "replayed board must be identical, mines and numbers alike"
    assert replay.board.revealed_safe == live.board.revealed_safe
    assert replay.status is live.status
    assert sorted(c.position for c in replay.board.mines()) == list(recorder.recorded)
    print(f"  replayed {len(recorder.recorded)} mines and "
          f"{replay.board.revealed_safe} revealed cells identically "
          f"(status={replay.status.value})")

    print("\n== 5. Recording sits under first-click safety, not over it ==")
    # Recording the inner placer would capture the pre-relocation layout; recording the
    # decorated result is what actually hits the grid.
    for seed in range(20):
        rec = RecordingPlacer(FirstClickSafePlacer(RandomMinePlacer(random.Random(seed))))
        game = PRESETS["beginner"].game(rec, FakeClock())
        first = Position(seed % 9, (seed * 5) % 9)
        game.reveal(first)
        placed = set(rec.recorded)
        assert len(placed) == 10, f"seed {seed} placed {len(placed)} mines, expected 10"
        assert first not in placed, f"seed {seed} put a mine under the first click"
        neighbourhood = {n.position for n in game.board.neighbours(first)}
        assert not (placed & neighbourhood), f"seed {seed} left a mine in the safe zone"
    print("  20/20 beginner boards: recorded layout is the post-relocation one, 10 mines each")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
