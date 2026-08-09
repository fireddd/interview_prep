"""Extension 2 (Senior): a lives-based safety net that turns the first N booms into flags.

What it adds
------------
`SafetyNet`, a wrapper around `Game` that gives the player a budget of lives. Clicking a
mine while lives remain does not end the game: the net spends a life, marks that mine
FLAGGED through the board's own `toggle_flag`, and the game continues. When the budget is
exhausted the net stops intervening and the core rules apply unchanged - the next mine
click loses, and every mine is exposed.

This is new mutable state (`lives_remaining`, the list of averted positions) sitting on top
of state the core already maintains, so the interesting work is keeping the two consistent:

* Flag bookkeeping. An averted mine is flagged via `Game.flag`, never by assigning
  `cell.state`, so `Board._flags`, `flags_placed` and `mines_remaining` stay correct. Every
  auto-flag is a true mine, so the corner counter stays honest - and it can still go
  negative from the player's own wrong flags, exactly as before.
* Win detection. Auto-flagging never increments `revealed_safe`, so a rescued game is won
  the same way as any other: by opening every safe cell. Lives change the cost of a
  mistake, not the definition of winning.
* Arming. Peeking at a cell requires the mines to exist, so if the very first click is
  intercepted the net arms the board itself (`Board.arm`) and the game stays READY. The
  timer therefore starts on the first click that actually opens a cell, which is the
  behaviour you want: a rescued click did not open anything.
* Chording. The net re-implements `chord` on top of its own `reveal` rather than delegating
  to `Game.chord`, because a chord fired over a misplaced flag is the most common way to
  hit a mine, and it would otherwise slip past the net.

Client-contract delta
---------------------
Core is untouched: `SafetyNet` composes a `Game` and calls only public methods
(`reveal`, `flag`, `board.arm`, `board.neighbours`, `board[...]`). New guarantee for clients
that opt in: while `lives_remaining > 0`, `reveal` never transitions the game to LOST;
instead it returns an empty list and appends to `averted`. New failure mode: none - all
existing errors (`CellNotRevealableError`, `GameOverError`, `OutOfBoundsError`) still surface
unchanged. Clients using `Game` directly see no difference.
One honest wart inherited from the core: after a real loss `Game._finish` reveals every mine,
including the ones the net flagged, so `flags_placed` is stale once the game is LOST. That
counter is only meaningful while the game is live, which was already true.
"""

from __future__ import annotations

import random

from solution import (
    Board,
    Cell,
    CellNotRevealableError,
    CellState,
    Difficulty,
    FirstClickSafePlacer,
    FixedMinePlacer,
    Game,
    GameStatus,
    MinesweeperError,
    Position,
    RandomMinePlacer,
)


class OutOfLivesError(MinesweeperError):
    """Raised only by `SafetyNet.spend_life_for`, never by ordinary play."""


class SafetyNet:
    """Composition over `Game`: same verbs, one extra resource."""

    def __init__(self, game: Game, lives: int) -> None:
        if lives < 0:
            raise MinesweeperError(f"lives must not be negative, got {lives}")
        self._game = game
        self._lives = lives
        self._averted: list[Position] = []

    # -- delegated queries --------------------------------------------------

    @property
    def game(self) -> Game:
        return self._game

    @property
    def board(self):  # noqa: ANN201 - the core Board, unchanged
        return self._game.board

    @property
    def status(self) -> GameStatus:
        return self._game.status

    @property
    def is_over(self) -> bool:
        return self._game.is_over

    @property
    def elapsed(self) -> float:
        return self._game.elapsed

    # -- the new state ------------------------------------------------------

    @property
    def lives_remaining(self) -> int:
        return self._lives

    @property
    def lives_spent(self) -> int:
        return len(self._averted)

    @property
    def averted(self) -> tuple[Position, ...]:
        return tuple(self._averted)

    # -- actions ------------------------------------------------------------

    def flag(self, position: Position) -> CellState:
        return self._game.flag(position)

    def reveal(self, position: Position) -> list[Cell]:
        if self._game.is_over or self._lives == 0:
            return self._game.reveal(position)  # core rules, including the loss
        cell = self.board[position]
        if not cell.is_hidden:
            return self._game.reveal(position)  # let the core raise CellNotRevealableError
        if self._game.status is GameStatus.READY:
            # Mines do not exist until the board is armed, so there is nothing to peek at.
            self.board.arm(position)
        if not self.board[position].is_mine:
            return self._game.reveal(position)
        self.spend_life_for(position)
        return []

    def spend_life_for(self, position: Position) -> None:
        """Convert one mine into a flag at the cost of a life."""
        if self._lives <= 0:
            raise OutOfLivesError(f"no lives left to rescue {position}")
        cell = self.board[position]
        if not cell.is_mine:
            raise MinesweeperError(f"{position} is not a mine; a life would be wasted")
        self._lives -= 1
        self._averted.append(position)
        self._game.flag(position)  # through the board, so the flag counter stays right

    def chord(self, position: Position) -> list[Cell]:
        """Same rule as `Game.chord`, but every opening goes through the net."""
        cell = self.board[position]
        if cell.state is not CellState.REVEALED or not cell.adjacent_mines:
            raise CellNotRevealableError(f"{position} is not an open numbered cell")
        neighbours = list(self.board.neighbours(position))
        flags = sum(1 for n in neighbours if n.state is CellState.FLAGGED)
        if flags != cell.adjacent_mines:
            return []
        opened: list[Cell] = []
        for neighbour in neighbours:
            if neighbour.is_hidden:
                opened.extend(self.reveal(neighbour.position))
                if self.is_over:
                    break
        return opened


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


MINES_5X5 = [Position(0, 4), Position(2, 2), Position(4, 0)]


def _net(lives: int) -> SafetyNet:
    return SafetyNet(
        Game(Board(5, 5, len(MINES_5X5), FixedMinePlacer(MINES_5X5)), FakeClock()), lives
    )


def main() -> None:
    print("== 1. Clicking a mine with a life in hand flags it instead of losing ==")
    net = _net(lives=2)
    net.reveal(Position(0, 0))
    assert net.status is GameStatus.IN_PROGRESS
    before_counter = net.board.mines_remaining
    assert before_counter == 3, f"counter starts at the mine count, got {before_counter}"
    opened = net.reveal(Position(2, 2))  # a mine
    print(net.board.render())
    assert opened == [], "a rescued click opens nothing"
    assert net.status is GameStatus.IN_PROGRESS, "the net kept the game alive"
    assert net.lives_remaining == 1 and net.lives_spent == 1
    assert net.averted == (Position(2, 2),)
    assert net.board[Position(2, 2)].state is CellState.FLAGGED
    assert net.board.flags_placed == 1
    assert net.board.mines_remaining == 2, "the auto-flag moved the corner counter"
    print(f"  lives {net.lives_remaining}/2 left, counter {before_counter} -> "
          f"{net.board.mines_remaining}")

    print("\n== 2. The rescued cell is flagged, so the core refuses to reveal it ==")
    try:
        net.reveal(Position(2, 2))
    except CellNotRevealableError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:
        raise AssertionError("a flagged cell must not be revealable")
    assert net.lives_remaining == 1, "a refused click costs nothing"

    print("\n== 3. An intercepted first click arms the board without starting the clock ==")
    early = _net(lives=1)
    assert early.status is GameStatus.READY
    early.reveal(Position(2, 2))  # first click is straight onto a mine
    assert early.status is GameStatus.READY, "nothing was opened, so the game has not started"
    assert early.elapsed == 0.0, f"timer must be idle, got {early.elapsed}"
    assert early.lives_remaining == 0 and early.averted == (Position(2, 2),)
    assert early.board.flags_placed == 1
    early.reveal(Position(0, 0))
    assert early.status is GameStatus.IN_PROGRESS
    assert early.elapsed > 0.0, "the first opening click starts the timer"
    print(f"  status READY -> {early.status.value}, elapsed now {early.elapsed:.1f}")

    print("\n== 4. Chording over a wrong flag is caught too ==")
    chord_net = SafetyNet(
        Game(Board(3, 3, 2, FixedMinePlacer([Position(0, 0), Position(0, 2)])), FakeClock()),
        lives=1,
    )
    chord_net.reveal(Position(2, 0))
    chord_net.flag(Position(0, 0))
    chord_net.flag(Position(0, 1))  # wrong: (0,1) is safe, the mine at (0,2) is unflagged
    assert chord_net.board[Position(1, 1)].adjacent_mines == 2
    rescued = chord_net.chord(Position(1, 1))
    assert rescued == [], "the only hidden neighbour was the unflagged mine"
    assert chord_net.status is GameStatus.IN_PROGRESS, "a bad chord no longer ends the game"
    assert chord_net.averted == (Position(0, 2),)
    assert chord_net.board.flags_placed == 3
    assert chord_net.board.mines_remaining == -1, "two mines, three flags: the counter goes negative"
    print(f"  bad chord cost a life; counter reads {chord_net.board.mines_remaining} "
          f"with {chord_net.board.flags_placed} flags on 2 mines")

    print("\n== 5. Out of lives, the core rules return exactly as they were ==")
    doomed = _net(lives=1)
    doomed.reveal(Position(0, 0))
    doomed.reveal(Position(2, 2))  # spends the last life
    assert doomed.lives_remaining == 0
    doomed.reveal(Position(4, 0))  # a mine, unprotected
    assert doomed.status is GameStatus.LOST, "with no lives the net is transparent"
    assert all(m.state is CellState.REVEALED for m in doomed.board.mines()), \
        "the core still exposes every mine on a loss"
    try:
        doomed.reveal(Position(1, 1))
    except MinesweeperError as exc:
        print(f"  after the loss: {type(exc).__name__}: {exc}")
    else:
        raise AssertionError("play after the loss must be refused")

    print("\n== 6. A rescued game is still won by opening every safe cell ==")
    winner = _net(lives=3)
    winner.reveal(Position(0, 0))
    for r in range(5):
        for c in range(5):
            pos = Position(r, c)
            if winner.is_over:
                break
            if winner.board[pos].is_hidden:
                winner.reveal(pos)
        if winner.is_over:
            break
    assert winner.status is GameStatus.WON, f"expected WON, got {winner.status.value}"
    # Row-major clicking walks into (0,4) and (2,2); the cascade that opens the last safe
    # cell wins the game before (4,0) is ever touched, so the third mine stays unflagged.
    assert winner.lives_spent == 2, f"expected 2 lives spent, got {winner.lives_spent}"
    assert winner.lives_remaining == 1
    assert winner.board.flags_placed == 2
    assert winner.board.mines_remaining == 1, "winning does not flag the mines for you"
    assert winner.board.revealed_safe == winner.board.safe_cells == 22
    print(f"  won with {winner.lives_spent} lives spent, "
          f"{winner.board.revealed_safe}/{winner.board.safe_cells} safe cells open, "
          f"counter still reading {winner.board.mines_remaining}")

    print("\n== 7. 30 seeded beginner boards: the net never lets a life go to waste ==")
    for seed in range(30):
        rng = random.Random(seed)
        placer = FirstClickSafePlacer(RandomMinePlacer(random.Random(seed)))
        board = Board(Difficulty.BEGINNER.rows, Difficulty.BEGINNER.cols,
                      Difficulty.BEGINNER.mines, placer)
        run = SafetyNet(Game(board, FakeClock()), lives=4)
        cells = [Position(r, c) for r in range(9) for c in range(9)]
        rng.shuffle(cells)
        for pos in cells:
            if run.is_over or run.lives_remaining == 0:
                break
            if run.board[pos].is_hidden:
                run.reveal(pos)
        assert run.status is not GameStatus.LOST, f"seed {seed} lost while lives remained"
        assert all(run.board[p].is_mine for p in run.averted), \
            f"seed {seed} spent a life on a safe cell"
        assert len(set(run.averted)) == run.lives_spent, f"seed {seed} rescued a cell twice"
        assert run.board.flags_placed == run.lives_spent, \
            f"seed {seed}: {run.board.flags_placed} flags for {run.lives_spent} rescues"
        assert run.lives_remaining + run.lives_spent == 4
    print("  30/30 boards: every averted cell was a real mine and the flag counter matched")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
