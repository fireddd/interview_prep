"""Extension 2 (Senior) — Shields, and what a cancelled turn does to them.

Players collect shields; a shield absorbs one snake bite and is spent doing it. Ladders are
never blocked, and a shield you never needed is never spent.

The mechanism is easy. The invariant is not: `Game.play_turn` guarantees that three maximum
rolls in a row is a **rollback**, not a stop — "the player is returned to where the turn began,
so any ladder climbed on the first two rolls of that turn is given back". A shield spent on
roll one of a cancelled turn is exactly that kind of mid-turn effect, so it has to come back
too, or the rollback is only half a rollback and players learn to farm bites by rolling sixes.
Shield consumption is therefore **turn-scoped**, not roll-scoped, and the ledger has to be
keyed by turn number — the referee is told about a cancellation *after* the spend it has to
reverse, and only the turn number ties the two together.

Where to hook. `Board.resolve` is the only place that decides whether a jump applies, so the
inventory has to be consulted there; `GameObserver` is the only thing told about turn
boundaries and cancellations, so the refund has to be driven from there. `PowerUpReferee` is
therefore both. Neither seam alone is enough, and that is the honest finding — the follow-up's
suggested design ("`resolve` returns the jump without applying it, and `Game` asks the player's
effects") is the version you would build with the loop in hand.

Client contract delta, and it is not free:

* `WardedBoard.resolve` is **no longer pure and no longer shareable**. The base board promises
  "immutable in practice and safe to share across any number of concurrent games" and that
  `resolve` is "pure: it computes, it does not move anybody". A warded board spends a shield as
  a side effect and reads whose turn it is, so it belongs to exactly one `Game`. Construction
  takes a callable back to that game, which is the visible price of the change.
* Everything else holds: `resolve` is still O(1) and still applies at most one jump, the
  `TurnEvent` stream is unchanged (an absorbed bite reports `jump=None`, because none fired),
  and a game with no shields behaves exactly like the base game — asserted below over a full
  seeded game.

    python3 problems/snake-and-ladder/extension_2_power_ups.py
"""
from __future__ import annotations

from collections import Counter
from typing import Callable, Iterable, Sequence

from solution import (
    Board,
    Dice,
    Game,
    GameObserver,
    GameRules,
    Jump,
    JumpKind,
    Player,
    ScriptedDice,
    TurnEvent,
    classic_board,
)


class PowerUpReferee(GameObserver):
    """Owns the shield inventory and the turn-scoped ledger that makes a rollback total.

    Two responsibilities that look separable but are not: deciding whether a bite lands needs
    the inventory, and refunding needs the record of which spends belong to the turn being
    cancelled. Splitting them means two objects sharing one ledger.
    """

    def __init__(self, shields: dict[str, int] | None = None) -> None:
        self._shields = Counter(shields or {})
        self._spent: dict[int, Counter[str]] = {}  # turn -> player -> spends, pruned as turns end
        self.absorbed = 0

    def shields(self, player: Player | str) -> int:
        return self._shields[player if isinstance(player, str) else player.name]

    def grant(self, player: Player | str, count: int = 1) -> None:
        self._shields[player if isinstance(player, str) else player.name] += count

    # -- resolve-time decision ------------------------------------------------

    def absorbs(self, player: Player, jump: Jump, turn: int) -> bool:
        """Spend a shield if this jump is a snake and the player has one. Once per landing."""
        if jump.kind is not JumpKind.SNAKE or self._shields[player.name] <= 0:
            return False
        self._shields[player.name] -= 1
        self._spent.setdefault(turn, Counter())[player.name] += 1
        self.absorbed += 1
        return True

    # -- observer: turn boundaries and the rollback ---------------------------

    def on_roll(self, event: TurnEvent) -> None:
        if event.cancelled:
            self._refund(event.turn, event.player)
        for finished in [t for t in self._spent if t < event.turn]:
            del self._spent[finished]  # a turn that ended normally keeps its spends

    def on_win(self, player: Player, turn: int) -> None:
        self._spent.clear()

    def _refund(self, turn: int, name: str) -> None:
        refund = self._spent.pop(turn, Counter()).pop(name, 0)
        if refund:
            self._shields[name] += refund
            self.absorbed -= refund


class WardedBoard(Board):
    """A board that asks the referee before letting a snake bite.

    Subclasses `Board` because the turn loop calls `resolve` directly and there is no
    interception point in between. The callable back to the game is what binds this board to
    one game; the base board takes no such argument precisely because it is shareable.
    """

    def __init__(
        self,
        size: int,
        jumps: Iterable[Jump],
        referee: PowerUpReferee,
        game: Callable[[], Game],
    ) -> None:
        super().__init__(size, jumps)
        self._referee = referee
        self._game = game

    @classmethod
    def wrapping(
        cls, board: Board, referee: PowerUpReferee, game: Callable[[], Game]
    ) -> WardedBoard:
        """Re-hang an existing jump set behind a ward, so `classic_board()` still composes."""
        return cls(board.size, board.snakes + board.ladders, referee, game)

    def resolve(self, square: int) -> tuple[int, Jump | None]:
        jump = self.jump_at(square)
        if jump is not None:
            game = self._game()
            if self._referee.absorbs(game.current_player, jump, game.turns_played):
                return square, None  # no jump fired, so no jump is reported
        return super().resolve(square)


def warded_game(
    referee: PowerUpReferee,
    board: Board,
    players: Sequence[Player],
    dice: Dice,
    **kwargs: object,
) -> Game:
    """Tie the knot: the board needs the game (whose turn is it) and the game needs the board."""
    box: list[Game] = []
    warded = WardedBoard.wrapping(board, referee, lambda: box[0])
    game = Game(warded, players, dice, observers=[referee], **kwargs)  # type: ignore[arg-type]
    box.append(game)
    return game


def _play_until(game: Game, player: Player) -> None:
    while game.current_player is not player:
        game.play_turn()


def main() -> None:
    seen: list[TurnEvent] = []

    class Recorder(GameObserver):
        def on_roll(self, event: TurnEvent) -> None:
            seen.append(event)

    # 1. A shield eats a snake, and the event stream reports no jump — because none fired.
    referee = PowerUpReferee({"Ada": 1})
    ada, grace = Player("Ada"), Player("Grace")
    game = warded_game(referee, Board(50, [Jump(8, 2), Jump(12, 30)]), [ada, grace],
                       ScriptedDice([2, 1]))
    game.observers.append(Recorder())
    ada.position = 6
    game.play_turn()
    assert ada.position == 8, ada.position
    assert referee.shields(ada) == 0 and referee.absorbed == 1
    assert seen[-1].landed == 8 and seen[-1].final == 8 and seen[-1].jump is None
    print(f"Ada lands on snake head 8 holding a shield: stays on {ada.position}, 0 shields left")

    # 2. Without one, the same square costs six.
    _play_until(game, ada)
    ada.position = 6
    game.play_turn()
    assert ada.position == 2, ada.position
    assert referee.absorbed == 1, "no second absorb — the shield was already spent"
    print(f"same square, no shield: Ada slides to {ada.position}")

    # 3. Ladders are never blocked, and an unused shield is never spent.
    referee.grant(ada)
    _play_until(game, ada)
    ada.position = 10
    game.play_turn()
    assert ada.position == 30, ada.position
    assert referee.shields(ada) == 1, "a ladder must not consume a shield"
    print(f"Ada climbs the ladder to {ada.position} with her shield intact")

    # 4. The hard part: three maximums cancel the turn, so a shield spent inside it comes back.
    referee = PowerUpReferee({"Ada": 1})
    ada, grace = Player("Ada"), Player("Grace")
    greedy = warded_game(referee, Board(50, [Jump(8, 2)]), [ada, grace],
                         ScriptedDice([6, 6, 6, 1]), rules=GameRules(max_consecutive_max=3))
    ada.position = 2
    greedy.play_turn()
    assert ada.position == 2, "position must roll back to where the turn began"
    assert referee.shields(ada) == 1, "and so must the shield spent on the first roll of it"
    assert referee.absorbed == 0, "as far as the game is concerned the absorb never happened"
    print("6-6-6 cancels the turn: Ada is back on square 2 with her shield refunded")

    # 5. A spend inside a turn that completes normally is final. The ledger is scoped to the
    #    turn, not to the player, so later turns must not resurrect it.
    referee = PowerUpReferee({"Ada": 1})
    ada, grace = Player("Ada"), Player("Grace")
    kept = warded_game(referee, Board(50, [Jump(8, 2)]), [ada, grace],
                       ScriptedDice([6, 1, 1, 1]), rules=GameRules(max_consecutive_max=3))
    ada.position = 2
    kept.play_turn()  # 2 -> 8 absorbed, extra roll of 1 ends the turn on 9
    assert ada.position == 9, ada.position
    assert referee.shields(ada) == 0 and referee.absorbed == 1
    kept.play_turn()
    kept.play_turn()
    assert referee.shields(ada) == 0, "the ledger is discarded, not replayed, at a turn boundary"
    print("a shield spent in a turn that finished stays spent as the game rolls on")

    # 6. Zero shields anywhere means the warded game is the base game, move for move.
    script = [3, 6, 5, 5, 6, 1, 4, 6, 5, 2, 5, 5, 2, 4]
    plain = Game(classic_board(), [Player("Ada"), Player("Grace")], ScriptedDice(script))
    plain_winner = plain.play()

    quiet = PowerUpReferee()
    warded = warded_game(quiet, classic_board(), [Player("Ada"), Player("Grace")],
                         ScriptedDice(script))
    warded_winner = warded.play()
    assert (plain_winner.name, plain.turns_played) == ("Grace", 70)
    assert (warded_winner.name, warded.turns_played) == ("Grace", 70)
    assert warded_winner.position == plain_winner.position == 100
    assert quiet.absorbed == 0
    print(f"no shields: the warded game matches the base game exactly, {warded.turns_played} turns")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
