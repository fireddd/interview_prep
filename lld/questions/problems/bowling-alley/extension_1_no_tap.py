"""Extension 1 (SDE-1) — No-tap nights.

Thursday is 9-pin no-tap: knock down nine on a fresh rack and the pinsetter sweeps the
tenth, scoring it as a strike. Twelve nines is a 300.

Two seams matter here and only one of them already exists.

`ScoringRule` is the real seam: no-tap arithmetic is a whole-card walk over frames, so
`NoTapScoring` is just another strategy alongside `TenPinScoring` and `WorldBowlingScoring`.
The frame *machinery*, though, is not parameterised — `Frame.is_strike` hardcodes
`rolls[0] == MAX_PINS`, and `Game` constructs its own frame list. So the frames are
subclassed rather than injected. That is worth noticing: the design put the strategy seam
where the arithmetic varies, but a no-tap night also changes *when a frame ends*, which is
frame behaviour, not scoring behaviour. Subclassing is the honest fix and it still costs
zero edits to `solution.py`.

The threshold is a parameter, so 8-pin no-tap comes free.

Client contract delta: none. `Game.roll`, `score_card()` and `ScoreCard.total` behave exactly
as documented; a no-tap game simply ends frames sooner and scores nines as marks.

    python3 problems/bowling-alley/extension_1_no_tap.py
"""
from __future__ import annotations

from typing import Sequence

from solution import (
    FRAMES_PER_GAME,
    MAX_PINS,
    Frame,
    Game,
    GameSession,
    InvalidRollError,
    ScoringRule,
    TenPinScoring,
    TenthFrame,
)


# ---------------------------------------------------------------------------
# Frames that clear early
# ---------------------------------------------------------------------------


class NoTapFrame(Frame):
    """A frame where `threshold` pins on a fresh rack counts as a strike.

    Only `is_strike` moves. `is_complete`, `result` and `render` are all written in terms of
    it in the base class, so they follow for free — which is the payoff of the template method.
    """

    __slots__ = ("threshold",)

    def __init__(self, number: int, threshold: int = 9) -> None:
        super().__init__(number)
        self.threshold = threshold

    @property
    def is_strike(self) -> bool:
        return bool(self.rolls) and self.rolls[0] >= self.threshold

    def fresh_rack(self, index: int) -> bool:
        """Was ball `index` thrown at ten standing pins? In frames 1-9, only the first."""
        return index == 0


class NoTapTenthFrame(TenthFrame):
    """The tenth under no-tap: a nine still buys the extra balls, and still resets the rack."""

    __slots__ = ("threshold",)

    def __init__(self, number: int, threshold: int = 9) -> None:
        super().__init__(number)
        self.threshold = threshold

    @property
    def is_strike(self) -> bool:
        return bool(self.rolls) and self.rolls[0] >= self.threshold

    def fresh_rack(self, index: int) -> bool:
        if index == 0:
            return True
        if index == 1:
            return self.rolls[0] >= self.threshold
        # Ball three stands on a fresh rack unless ball two left pins up after a mark.
        if self.is_strike:
            return self.rolls[1] >= self.threshold
        return self.rolls[0] + self.rolls[1] == MAX_PINS

    def _validate(self, pins: int) -> None:
        # Rewritten rather than inherited: the base version compares against MAX_PINS, which
        # is exactly the constant no-tap relaxes.
        if len(self.rolls) == 1:
            if not self.is_strike and self.rolls[0] + pins > MAX_PINS:
                raise InvalidRollError(f"tenth frame: {self.rolls[0]} + {pins} exceeds the rack")
            return
        if len(self.rolls) == 2 and not self.fresh_rack(2):
            if self.rolls[1] + pins > MAX_PINS:
                raise InvalidRollError(f"tenth frame: {self.rolls[1]} + {pins} exceeds the rack")

    def render(self) -> str:
        marks = []
        for index, pins in enumerate(self.rolls):
            if self.fresh_rack(index) and pins >= self.threshold:
                marks.append("X")
            elif index and not self.fresh_rack(index) and self.rolls[index - 1] + pins == MAX_PINS:
                marks.append("/")
            else:
                marks.append("-" if pins == 0 else str(pins))
        return "".join(marks)


# ---------------------------------------------------------------------------
# The scoring strategy
# ---------------------------------------------------------------------------


class NoTapScoring(ScoringRule):
    """Ten-pin arithmetic over *effective* ball values.

    The one idea in the whole rule: a ball that clears a fresh rack is worth ten, whatever the
    pinfall was. That matters twice over — for the frame itself and for the bonus balls a strike
    or spare drags in from later frames. Score the raw pins and twelve nines comes to 279.
    """

    def __init__(self, threshold: int = 9) -> None:
        self.threshold = threshold

    def _effective(self, frame: Frame, index: int) -> int:
        pins = frame.rolls[index]
        fresh = getattr(frame, "fresh_rack", None)
        on_fresh_rack = fresh(index) if fresh else index == 0
        return MAX_PINS if on_fresh_rack and pins >= self.threshold else pins

    def cumulative(self, frames: Sequence[Frame]) -> list[int]:
        values = [[self._effective(f, i) for i in range(len(f.rolls))] for f in frames]
        totals: list[int] = []
        running = 0
        for index, frame in enumerate(frames):
            if not frame.is_complete:
                break
            tail = [v for later in values[index + 1:] for v in later]
            if isinstance(frame, TenthFrame):
                running += sum(values[index])
            elif frame.is_strike:
                if len(tail) < 2:
                    break  # the bonus balls have not been thrown yet
                running += MAX_PINS + sum(tail[:2])
            elif frame.is_spare:
                if not tail:
                    break
                running += MAX_PINS + tail[0]
            else:
                running += sum(values[index])
            totals.append(running)
        return totals


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------


class NoTapGame(Game):
    """A `Game` whose frames clear early. Replaces the frame list; touches nothing else."""

    def __init__(self, player: str, threshold: int = 9, rule: ScoringRule | None = None) -> None:
        super().__init__(player, rule or NoTapScoring(threshold))
        self.threshold = threshold
        self.frames = [
            NoTapTenthFrame(n, threshold) if n == FRAMES_PER_GAME else NoTapFrame(n, threshold)
            for n in range(1, FRAMES_PER_GAME + 1)
        ]


class NoTapSession(GameSession):
    """Same turn rotation, no-tap games. `GameSession` only ever talks to `Game`'s interface."""

    def __init__(self, players: Sequence[str], threshold: int = 9) -> None:
        super().__init__(players)
        self.games = [NoTapGame(name, threshold) for name in players]


def play(rolls: Sequence[int], threshold: int = 9, player: str = "Ada") -> NoTapGame:
    game = NoTapGame(player, threshold)
    for pins in rolls:
        game.roll(pins)
    return game


def main() -> None:
    print("== 1. Twelve nines is a no-tap 300 ==")
    perfect = play([9] * 12)
    print(perfect.score_card().render())
    assert perfect.is_complete, "a nine must close the frame"
    assert perfect.total == 300, perfect.total
    assert perfect.score_card().frames == ("X",) * 9 + ("XXX",), perfect.score_card().frames

    print("\n== 2. The bonus balls convert too ==")
    # Scored with the stock rule, the same card is 279: it reads is_strike from the frame
    # (so the marks land) but adds the raw 9s as bonus pins.
    naive = perfect.score_card(TenPinScoring()).total
    print(f"  NoTapScoring -> {perfect.total};  TenPinScoring over the same frames -> {naive}")
    assert naive == 279, naive

    print("\n== 3. Eight is still an open frame on a nine-pin night ==")
    game = play([8, 1, 9, 0, 0])
    card = game.score_card()
    print(f"  frames={card.frames[:3]} cumulative={card.cumulative}")
    assert game.frames[0].rolls == [8, 1], "an 8 buys a second ball"
    assert card.frames[1] == "X" and game.frames[1].rolls == [9], "a 9 does not"
    assert card.cumulative == (9, 19, 19), card.cumulative  # 9, then 10 + two gutters

    print("\n== 4. Threshold is a parameter: twelve eights is a 300 on an 8-pin night ==")
    eights = play([8] * 12, threshold=8)
    assert eights.total == 300, eights.total
    strict = eights.score_card(NoTapScoring(threshold=9)).total
    assert strict == 258, strict  # marks still land, but no ball converts to ten
    print(f"  8-pin no-tap: {eights.total};  the same card judged at threshold 9: {strict}")

    print("\n== 5. The tenth still refuses impossible racks ==")
    tenth = NoTapTenthFrame(10, threshold=9)
    tenth.add_roll(9)   # strike, rack resets
    tenth.add_roll(4)   # six left standing
    try:
        tenth.add_roll(7)
    except InvalidRollError as exc:
        print(f"  4 + 7 on a standing rack: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("4 + 7 must be rejected")
    tenth.add_roll(6)
    assert tenth.is_complete and tenth.render() == "X4/", tenth.render()
    spare_tenth = NoTapTenthFrame(10, threshold=9)
    for pins in (7, 3, 9):
        spare_tenth.add_roll(pins)
    assert spare_tenth.render() == "7/X", spare_tenth.render()
    print(f"  a 7/9 tenth renders {spare_tenth.render()!r} and scores {sum([10, 10])}")

    print("\n== 6. A party rotates exactly as before ==")
    session = NoTapSession(["Ada", "Grace"], threshold=9)
    scripted = {"Ada": [9] * 12, "Grace": [7, 2] * 10}
    order: list[str] = []
    while not session.is_complete:
        bowler = session.current_game.player
        if not order or order[-1] != bowler:
            order.append(bowler)
        session.roll(scripted[bowler].pop(0))
    print(f"  turn order began: {' '.join(order[:4])}")
    assert order[:4] == ["Ada", "Grace", "Ada", "Grace"], "a no-tap 9 ends the turn"
    assert dict(session.standings()) == {"Ada": 300, "Grace": 90}

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
