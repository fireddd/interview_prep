"""Extension 1 (SDE-1) — The bounce-back house rule.

The two shipped finish rules are the two extremes: `ExactFinish` freezes you until you roll the
exact number, `OvershootWins` hands you the game for any roll that is big enough. Most printed
boards use the third one — you walk to the last square and the surplus walks you back down.

`FinishRule` is already the seam, so this is one class and zero edits to `Game` or `Board`. The
part worth thinking about is not the arithmetic, it is the *ordering* the base contract already
fixes: the finish rule computes the square you land on, and only then does `Board.resolve` run.
So a bounce that lands you on a snake head bites you — on the classic board, 97 + 5 bounces to
98, and 98 is a snake down to 78. If a candidate implements bounce-back inside `Board.resolve`
or after the jump, that behaviour silently disappears.

Client contract delta: none. `FinishRule.advance` keeps its signature and stays pure, `Game`
is untouched, and `GameStalledError` still exists — bounce-back simply makes it much harder to
provoke, since every roll now moves you.

    python3 problems/snake-and-ladder/extension_1_bounce_back.py
"""
from __future__ import annotations

import random

from solution import (
    Board,
    CrookedDice,
    ExactFinish,
    FinishRule,
    Game,
    GameRules,
    GameStalledError,
    Jump,
    JumpKind,
    OvershootWins,
    Player,
    ScriptedDice,
    classic_board,
)


class BounceBack(FinishRule):
    """Overshooting the last square walks the surplus back down the board.

    97 + 5 on a hundred-square board is 100, then two more steps backwards: 98. One reflection
    is enough for any sane dice, and on a board too small to reflect into (the surplus would
    carry you off the front) the player simply does not move, which matches `ExactFinish`'s
    treatment of an impossible roll rather than inventing a third behaviour.
    """

    def advance(self, position: int, roll: int, last_square: int) -> int:
        target = position + roll
        if target <= last_square:
            return target
        bounced = 2 * last_square - target
        return bounced if bounced >= 1 else position


def main() -> None:
    board = classic_board()
    rule = BounceBack()

    # 1. Below the end nothing changes: all three rules agree.
    for position, roll in ((1, 4), (50, 6), (94, 6)):
        landed = rule.advance(position, roll, board.size)
        assert landed == ExactFinish().advance(position, roll, board.size) == position + roll
    print("no overshoot: bounce-back agrees with exact-finish on every square")

    # 2. The surplus walks back, and an exact roll still wins.
    assert rule.advance(97, 5, 100) == 98, "100 then two back"
    assert rule.advance(99, 6, 100) == 95
    assert rule.advance(96, 4, 100) == 100, "an exact roll must still finish"
    assert ExactFinish().advance(97, 5, 100) == 97 and OvershootWins().advance(97, 5, 100) == 100
    print("from 97 rolling 5: exact=97 (stuck), overshoot=100 (wins), bounce=98")

    # 3. The ordering the contract fixes: the bounce lands you, *then* the jump fires.
    #    98 is a snake on the classic board, so bouncing into it costs you twenty squares.
    landed = rule.advance(97, 5, board.size)
    final, jump = board.resolve(landed)
    assert jump == Jump(98, 78) and jump.kind is JumpKind.SNAKE
    assert final == 78, final
    print(f"97 rolls 5 -> bounces to {landed} -> snake {jump} -> ends on {final}")

    # 4. A tiny board where the bounce would carry you off the front: stay put.
    assert rule.advance(3, 6, 4) == 3
    assert rule.advance(2, 6, 4) == 2
    print("board of 4 squares, roll of 6 from square 3: no move rather than a negative square")

    # 5. Same board, same dice, three finish rules, three different game lengths — and the
    #    ordering between them is the point: bounce-back sits between the two extremes.
    script = [3, 6, 5, 5, 6, 1, 4, 6, 5, 2, 5, 5, 2, 4]
    outcomes = {}
    for finish in (ExactFinish(), OvershootWins(), BounceBack()):
        game = Game(
            classic_board(),
            [Player("Ada"), Player("Grace")],
            ScriptedDice(script),
            finish_rule=finish,
        )
        winner = game.play()
        outcomes[type(finish).__name__] = (winner.name, game.turns_played)
        print(f"  {type(finish).__name__:<13} {winner.name} wins on turn {game.turns_played}")
    assert outcomes["OvershootWins"] == ("Grace", 44), outcomes
    assert outcomes["BounceBack"] == ("Grace", 46), outcomes
    assert outcomes["ExactFinish"] == ("Grace", 70), outcomes

    # 6. What bounce-back does *not* fix. It is tempting to claim it rescues the crooked-dice
    #    deadlock, since every roll now moves you. It does not: reflecting square t off the end
    #    gives 2*N - t, and 2*N is even, so the bounce preserves parity exactly. Even-only dice
    #    on an odd last square still stall, and `GameStalledError` is still load-bearing.
    assert BounceBack().advance(10, 4, 11) == 8, "even square in, even square out"
    stalling = Game(
        Board(11),
        [Player("Ada"), Player("Grace")],
        CrookedDice(random.Random(42)),
        finish_rule=BounceBack(),
        rules=GameRules(turn_cap=80),
    )
    try:
        stalling.play()
    except GameStalledError as exc:
        print(f"crooked dice on 11 squares, bouncing: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a bounce cannot change the parity of your square")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
