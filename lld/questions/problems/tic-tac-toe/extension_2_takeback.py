"""Extension 2 (Senior) — Player-facing takeback.

`Board.undo` already exists, and the base contract is explicit that it is *not* this feature:
it "guarantees nothing about turn order", so calling it from a game loop desynchronises
`Game._turn` from the board. A takeback is the missing policy layer around that mechanism:
how many plies come back, whether a finished game reopens, who is allowed to ask, and how
often.

Three things make it more than a wrapper around `undo`:

* **Turn/board atomicity.** The turn counter lives inside `Game` and is not writable through
  its public surface, so this subclasses `Game` rather than wrapping it — the one place where
  the base class genuinely cannot be extended by composition. Every request is validated in
  full *before* the first `undo`, so a denied takeback leaves the board, the turn and every
  budget exactly as they were.
* **Strategy state.** A `ScriptedStrategy` has already consumed its move. Rolling the board
  back without handing that move back to the script leaves the game unreplayable, so the
  takeback protocol notifies strategies in reverse order and any strategy may opt in via
  `on_takeback`.
* **Reopening a terminal game.** `Board.place` refuses to run once the state is terminal, but
  `Board.undo` does not, so a takeback can resurrect a won game. That is a policy choice, and
  it is off by default.

Client contract delta: `Game.play_turn`/`play` are unchanged. New: `undo_turn(player)` rolls
back whole plies and restores the turn, so after it returns `current_player is player`.
`Board.undo` keeps its old, narrower meaning for the search — the two must not be mixed
inside one turn. New errors `TakebackDeniedError` and `TakebackUnavailableError`, both
subclasses of `TicTacToeError`, and both leave the game untouched.

    python3 problems/tic-tac-toe/extension_2_takeback.py
"""
from __future__ import annotations

from typing import Sequence

from solution import (
    Board,
    Game,
    GameState,
    Mark,
    MinimaxStrategy,
    Move,
    Player,
    ScriptedStrategy,
    TicTacToeError,
)


class TakebackDeniedError(TicTacToeError):
    """The request was legal in shape but refused by policy (budget, or a closed game)."""


class TakebackUnavailableError(TicTacToeError):
    """There are not enough plies on the board to satisfy the request."""


class RewindableScripted(ScriptedStrategy):
    """A script that can be rewound, so a taken-back game still replays exactly.

    Reaches into `_queue`, which is the honest cost of the base class not exposing a
    push-front. The alternative — a fresh `ScriptedStrategy` rebuilt from `board.history`
    after every takeback — throws away the *unplayed* tail of the script.
    """

    def on_takeback(self, move: Move) -> None:
        self._queue.insert(0, move)


class TakebackGame(Game):
    """`Game` plus a takeback policy. Turn order stays this class's job, as before."""

    def __init__(
        self,
        board: Board,
        players: Sequence[Player],
        *,
        budget: int = 3,
        allow_after_end: bool = False,
    ) -> None:
        super().__init__(board, players)
        self._budget = {p.mark: budget for p in players}
        self._allow_after_end = allow_after_end

    def remaining_takebacks(self, player: Player) -> int:
        return self._budget[player.mark]

    def player(self, mark: Mark) -> Player:
        """The base class only exposes whoever is on move; a takeback needs to name either."""
        return next(p for p in self._players if p.mark is mark)

    def undo_turn(self, player: Player) -> tuple[tuple[Move, Mark], ...]:
        """Rewind until it is `player`'s turn again. Returns the plies removed, newest first.

        Rewinding to the *requester's* turn is the policy that makes this feel like a
        takeback rather than a rewind: against one opponent it is two plies, but it stays
        correct if the ply count ever changes, because the loop is driven by whose turn it
        is, not by the constant 2.
        """
        plies = self._plies_back_to(player)
        # -- validate everything first; nothing below this block may fail --------------
        if plies == 0:
            raise TakebackUnavailableError(f"{player.name} has not moved yet")
        if plies > self._board.move_count:
            raise TakebackUnavailableError(
                f"{player.name} needs {plies} plies back but only "
                f"{self._board.move_count} have been played"
            )
        if self._board.state is not GameState.IN_PROGRESS and not self._allow_after_end:
            raise TakebackDeniedError(f"game is over ({self._board.state.value})")
        if self._budget[player.mark] <= 0:
            raise TakebackDeniedError(f"{player.name} has no takebacks left")

        # -- commit: board and turn move together, or not at all ----------------------
        removed = []
        for _ in range(plies):
            move, mark = self._board.undo()
            removed.append((move, mark))
            self._turn -= 1
            self._notify(mark, move)
        self._budget[player.mark] -= 1
        assert self.current_player is player, "turn and board must not desynchronise"
        return tuple(removed)

    def _plies_back_to(self, player: Player) -> int:
        """How far back the requester's own last move is, counted in plies."""
        if player not in self._players:
            raise ValueError(f"{player.name} is not in this game")
        for depth, (_, mark) in enumerate(reversed(self._board.history), start=1):
            if mark is player.mark:
                return depth
        return 0

    def _notify(self, mark: Mark, move: Move) -> None:
        """Give the ply back to the strategy that produced it, so scripts stay in sync."""
        hook = getattr(self.player(mark).strategy, "on_takeback", None)
        if hook is not None:
            hook(move)


def _alternation_holds(game: Game) -> bool:
    """X moves on even ply counts, O on odd — the invariant winner attribution rests on."""
    expected = Mark.X if game.board.move_count % 2 == 0 else Mark.O
    return game.current_player.mark is expected


def main() -> None:
    script_x = [Move(0, 0), Move(1, 1), Move(2, 0), Move(2, 2)]
    script_o = [Move(0, 1), Move(0, 2), Move(1, 0)]
    human = Player("Ada", Mark.X, RewindableScripted(script_x))
    rival = Player("Linus", Mark.O, RewindableScripted(script_o))
    game = TakebackGame(Board(3), [human, rival], budget=2)

    for _ in range(4):
        game.play_turn()
    assert game.board.move_count == 4 and _alternation_holds(game)
    print(f"after 4 plies: {game.board.history[-1][0]} played, X to move")

    # 1. A takeback returns two plies and restores the turn *and* the scripts.
    removed = game.undo_turn(human)
    assert [m for m, _ in removed] == [Move(0, 2), Move(1, 1)], removed
    assert game.board.move_count == 2
    assert game.current_player is human and _alternation_holds(game)
    assert game.remaining_takebacks(human) == 1
    print(f"takeback -> removed {[str(m) for m, _ in removed]}, {human.name} to move again")

    # Replaying forward reproduces the identical position, because the scripts were rewound.
    game.play_turn()
    game.play_turn()
    assert game.board.history[-2:] == ((Move(1, 1), Mark.X), (Move(0, 2), Mark.O))
    print("replayed forward: identical position, so the script was genuinely rewound")

    # 2. Denials are total: nothing moves when a request is refused.
    game.undo_turn(human)  # burns the last of X's budget
    assert game.remaining_takebacks(human) == 0
    snapshot = (game.board.render(), game.board.move_count, game.current_player)
    try:
        game.undo_turn(human)
    except TakebackDeniedError as exc:
        print(f"budget exhausted: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("exhausted budget must be refused")
    assert (game.board.render(), game.board.move_count, game.current_player) == snapshot
    assert _alternation_holds(game)

    # 3. A player who has not moved yet cannot take back, and neither can an empty board.
    fresh = TakebackGame(Board(3), [Player("A", Mark.X, MinimaxStrategy()), rival])
    try:
        fresh.undo_turn(fresh.current_player)
    except TakebackUnavailableError as exc:
        print(f"nothing played yet: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("an empty board has nothing to take back")
    assert fresh.board.move_count == 0

    # 4. A finished game is closed by default, and reopening it is an explicit policy.
    def won_game(**policy: object) -> TakebackGame:
        x = Player("Ada", Mark.X, RewindableScripted([Move(0, 0), Move(1, 1), Move(2, 2)]))
        o = Player("Linus", Mark.O, RewindableScripted([Move(0, 1), Move(0, 2)]))
        g = TakebackGame(Board(3), [x, o], **policy)  # type: ignore[arg-type]
        g.play()
        return g

    strict = won_game()
    assert strict.board.state is GameState.WIN and strict.board.winner is Mark.X
    try:
        strict.undo_turn(strict.player(Mark.O))
    except TakebackDeniedError as exc:
        print(f"loser asks after mate: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a finished game must stay finished under the default policy")
    assert strict.board.state is GameState.WIN

    casual = won_game(allow_after_end=True)
    loser = casual.player(Mark.O)
    casual.undo_turn(loser)
    assert casual.board.state is GameState.IN_PROGRESS, "reopening must clear the win"
    assert casual.board.winner is None and casual.board.move_count == 3
    assert casual.current_player is loser and _alternation_holds(casual)
    print("friendly mode: the win is unwound, board back to 3 plies, O on move")

    # And the reopened game is a real game: O can now avoid the diagonal loss.
    casual.play_turn()
    assert casual.board.move_count == 4 and casual.board.state is GameState.IN_PROGRESS
    print(f"O replays {casual.board.history[-1][0]}, game live again")

    # 5. The search primitive still means what it meant: Board.undo does not touch the turn.
    solo = TakebackGame(Board(3), [human, rival])
    solo.play_turn()
    before = solo.current_player
    solo.board.place(Move(2, 1), Mark.O)
    solo.board.undo()
    assert solo.current_player is before and solo.board.move_count == 1
    assert _alternation_holds(solo)
    print("search probe (place+undo) leaves the turn untouched, as documented")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
