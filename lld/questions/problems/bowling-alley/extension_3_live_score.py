"""Extension 3 (Staff) — What is "the score" while the ball is still rolling?

`solution.py` already ships the seed of this problem and quietly picks a side. `TenPinScoring`
stops the running total at the last frame whose bonus balls have actually been thrown:

    play([10, 3]).score_card().cumulative == ()

That is the *right* answer for a record book and the *wrong* answer for the monitor hanging
over the lane, which has to show something after every ball. Frame 9 is the case that hurts:
throw a strike there and the bowler's displayed total freezes for up to three balls, then
jumps by up to thirty. Half the counter complaints at a real alley are this.

**The tension.** `ScoreCard.total` is documented as "the score", and one number cannot be both
of the things three different consumers need:

  * the pot-game desk needs a figure that is **never revised downward or upward** once shown,
    because money moves on it;
  * the overhead monitor needs a figure that is **current after every ball**, and is therefore
    necessarily revisable;
  * the tournament bracket needs to know whether a trailing bowler is **mathematically alive**,
    which neither of the first two answers.

Make `total` current and the desk's number becomes a rumour. Leave it settled and the monitor
looks broken. Both are defensible; picking one and calling it "the score" is not.

**The resolution.** Do not overload `total` — widen the contract instead. `live_score()` returns
a `LiveScore` interval, and the promise is about the *interval*, not any one number inside it:

    settled <= final_total <= maximum,          always, after every ball
    settled  is monotone non-decreasing         (safe for the desk)
    maximum  is monotone non-increasing         (safe for elimination)
    settled == projected == maximum             iff the game is over
    projected is an ESTIMATE and promises nothing beyond lying in the interval.

So `settled` keeps exactly the meaning `ScoreCard.total` already had — the existing contract is
preserved, not broken — and the new numbers arrive with their own, weaker, explicitly stated
guarantees. The uncertainty window `maximum - settled` is published, so a caller who wants a
single number can see how much it is worth.

**The approximation, stated.** `maximum` is computed by replaying the real rolls and then
continuing with strikes under the caller's own `ScoringRule`. That is exact for both shipped
rules but rests on an assumption the `ScoringRule` ABC does not currently state: *a strike is
never worth less than any other ball*. A rule with a penalty for over-marking would break it.
The assumption is named here rather than buried, and a rule that violates it must supply its
own bound.

Client contract delta: `ScoreCard`, `Game.total` and `ScoringRule` are untouched. New
`live_score()` / `Scoreboard`, and one new promise (the interval) that did not exist before.

    python3 problems/bowling-alley/extension_3_live_score.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    FRAMES_PER_GAME,
    MAX_PINS,
    Frame,
    Game,
    GameSession,
    ScoringRule,
    TenPinScoring,
    TenthFrame,
    WorldBowlingScoring,
)


@dataclass(frozen=True, slots=True)
class LiveScore:
    """Three answers and the reason they differ.

    `settled` is a promise, `maximum` is a promise, `projected` is a guess that is honest about
    being one. Callers pick by what they will do with the number.
    """

    settled: int
    projected: int
    maximum: int
    is_final: bool

    @property
    def uncertainty(self) -> int:
        return self.maximum - self.settled

    def __post_init__(self) -> None:
        if not self.settled <= self.projected <= self.maximum:
            raise AssertionError(f"interval violated: {self.settled}/{self.projected}/{self.maximum}")

    def render(self) -> str:
        if self.is_final:
            return f"{self.settled} final"
        return f"{self.settled} (proj {self.projected}, max {self.maximum}, ±{self.uncertainty})"


def _headroom(frame: Frame) -> int:
    """The largest pin count this frame will legally accept next. Mirrors `Frame._validate`."""
    if isinstance(frame, TenthFrame):
        if len(frame.rolls) == 1:
            return MAX_PINS if frame.rolls[0] == MAX_PINS else MAX_PINS - frame.rolls[0]
        if len(frame.rolls) == 2:
            if frame.rolls[0] == MAX_PINS and frame.rolls[1] != MAX_PINS:
                return MAX_PINS - frame.rolls[1]
        return MAX_PINS
    return MAX_PINS - frame.rolls[0] if frame.rolls else MAX_PINS


def rolls_of(game: Game) -> list[int]:
    return [pins for frame in game.frames for pins in frame.rolls]


def _continue_with(rolls: Sequence[int], rule: ScoringRule, target: int) -> int:
    """Replay the real rolls into a scratch game, then fill it out aiming for `target` pins.

    Going through `Game.roll` rather than doing arithmetic means the continuation obeys the
    same frame rules the real game does, and is scored by the same strategy - so this stays
    correct if someone adds an eleventh rule set tomorrow.
    """
    ghost = Game("ghost", rule)
    for pins in rolls:
        ghost.roll(pins)
    while not ghost.is_complete:
        frame = ghost.current_frame
        assert frame is not None
        ghost.roll(min(target, _headroom(frame)))
    return ghost.total


def live_score(game: Game, rule: ScoringRule | None = None) -> LiveScore:
    active = rule or game.rule
    rolls = rolls_of(game)
    settled = game.score_card(active).total
    if game.is_complete:
        return LiveScore(settled, settled, settled, is_final=True)
    maximum = _continue_with(rolls, active, MAX_PINS)
    pace = sum(rolls) // len(rolls) if rolls else 0
    projected = _continue_with(rolls, active, pace)
    # Pace is a guess and the interval is the promise, so clamp rather than let a low pace
    # report less than a number we have already guaranteed.
    projected = max(settled, min(projected, maximum))
    return LiveScore(settled, projected, maximum, is_final=False)


class Scoreboard:
    """Routes a session's numbers by who is asking. The whole point of the extension."""

    def __init__(self, session: GameSession, rule: ScoringRule | None = None) -> None:
        self.session = session
        self.rule = rule

    def _scores(self) -> dict[str, LiveScore]:
        return {g.player: live_score(g, self.rule) for g in self.session.games}

    def ledger(self) -> dict[str, int]:
        """The desk. Only numbers that can never move."""
        return {name: s.settled for name, s in self._scores().items()}

    def monitor(self) -> dict[str, str]:
        """The overhead screen. Current after every ball, and labelled as provisional."""
        return {name: s.render() for name, s in self._scores().items()}

    def decided(self) -> str | None:
        """Light the winner sign only when no one else can still catch them.

        Uses each bowler's own promise: the leader's floor against every rival's ceiling. This
        can only ever fire early, never wrongly - which is the only kind of early call an alley
        can afford to put on a sign.
        """
        scores = self._scores()
        if len(scores) < 2:
            return None
        leader = max(scores, key=lambda n: scores[n].settled)
        floor = scores[leader].settled
        if all(s.maximum < floor for name, s in scores.items() if name != leader):
            return leader
        return None


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    print("== 1. The frame-9 freeze, which is the whole complaint ==")
    game = Game("Ada")
    for pins in [9, 0] * 8:          # eight open frames, 72 pins
        game.roll(pins)
    assert game.score_card().total == 72
    game.roll(MAX_PINS)              # strike in the ninth
    frozen = live_score(game)
    print(f"  after the ninth-frame strike: {frozen.render()}")
    assert frozen.settled == 72, "the ledger cannot count a strike it has not seen paid"
    # By hand: eight open frames of 9 = 72. Only two frames remain, not three. Best case the
    # ninth is a strike backed by two more strikes (10 + 10 + 10 = 30) and the tenth is three
    # strikes (30). 72 + 30 + 30 = 132, and the window is 132 - 72 = 60.
    assert frozen.maximum == 72 + 30 + 30, frozen.maximum
    assert frozen.uncertainty == 60, frozen.uncertainty
    for pins in (10, 10):
        game.roll(pins)
    mid = live_score(game)
    print(f"  two balls later:              {mid.render()}")
    assert mid.settled == 102, mid.settled       # the ninth finally pays: 72 + 10 + 10 + 10
    assert mid.maximum == 132, mid.maximum
    game.roll(10)
    final = live_score(game)
    print(f"  after the last ball:          {final.render()}")
    assert final.is_final and final.settled == 132 and final.uncertainty == 0

    print("\n== 2. The interval holds after every single ball ==")
    script = [1, 4, 4, 5, 6, 4, 5, 5, 10, 0, 1, 7, 3, 6, 4, 10, 2, 8, 6]  # the README's 133
    tracked = Game("Grace")
    history: list[LiveScore] = [live_score(tracked)]
    for pins in script:
        tracked.roll(pins)
        history.append(live_score(tracked))
    result = tracked.total
    assert result == 133, result

    assert all(h.settled <= result <= h.maximum for h in history), "the interval must contain it"
    settleds = [h.settled for h in history]
    maxima = [h.maximum for h in history]
    assert settleds == sorted(settleds), "settled must never move backwards"
    assert maxima == sorted(maxima, reverse=True), "maximum must never move upwards"
    assert history[0].settled == 0 and history[0].maximum == 300
    assert history[-1].uncertainty == 0, "the window must close exactly at the end"
    widths = [h.uncertainty for h in history]
    print(f"  21 snapshots, final {result}")
    print(f"  settled  {settleds[:6]} ... {settleds[-3:]}")
    print(f"  maximum  {maxima[:6]} ... {maxima[-3:]}")
    print(f"  window   {widths[0]} -> {widths[len(widths) // 2]} -> {widths[-1]}")

    print("\n== 3. The bound is rule-relative, not hardcoded 300 ==")
    empty = Game("Alan", WorldBowlingScoring())
    assert live_score(empty).maximum == 300, "both shipped rules top out at 300"
    world_mid = Game("Alan", WorldBowlingScoring())
    for pins in [0, 0] * 5:
        world_mid.roll(pins)
    ceiling = live_score(world_mid).maximum
    print(f"  five gutter frames under WorldBowlingScoring: max still {ceiling}")
    assert ceiling == 150, ceiling  # 5 frames x 30, computed by the rule, not by this module
    tenpin_mid = Game("Alan")
    for pins in [0, 0] * 5:
        tenpin_mid.roll(pins)
    assert live_score(tenpin_mid).maximum == 150

    print("\n== 4. Two audiences, two numbers, at the same instant ==")
    session = GameSession(["Ada", "Grace"])
    for pins in [10, 9, 0]:          # Ada strikes, Grace opens
        session.roll(pins)
    board = Scoreboard(session)
    print(f"  ledger  {board.ledger()}")
    for name, line in board.monitor().items():
        print(f"  monitor {name:<6} {line}")
    assert board.ledger() == {"Ada": 0, "Grace": 9}, board.ledger()
    assert live_score(session.games[0]).maximum == 300
    print("  the desk shows Ada 0 and the monitor shows her leading - both are correct")

    print("\n== 5. The winner sign fires as early as it safely can, and not one ball sooner ==")
    duel = GameSession(["Ada", "Nil"])
    sign = Scoreboard(duel)
    scripts = {"Ada": [MAX_PINS] * 12, "Nil": [0, 0] * 10}
    declared_at: int | None = None
    ball = 0
    while not duel.is_complete:
        duel.roll(scripts[duel.current_game.player].pop(0))
        ball += 1
        winner = sign.decided()
        if winner is not None and declared_at is None:
            declared_at = ball
            print(f"  declared {winner} after ball {ball}")
        if winner is None:
            assert declared_at is None, "the sign must never be retracted"

    ada, nil = (live_score(g) for g in duel.games)
    assert declared_at is not None and sign.decided() == "Ada"
    assert ada.settled == 300 and nil.settled == 0
    assert declared_at < ball, f"declared on the last ball ({declared_at}/{ball}) - no use to anyone"
    print(f"  final: Ada {ada.settled}, Nil {nil.settled}; sign lit at ball "
          f"{declared_at} of {ball}")

    print("\n== 6. What the desk would have paid out on a projection ==")
    reckless = Game("Boyd")
    reckless.roll(MAX_PINS)
    optimistic = live_score(reckless).projected
    reckless.roll(0)
    reckless.roll(0)
    revised = live_score(reckless).projected
    print(f"  after a first-ball strike the projection said {optimistic}; "
          f"two gutters later it says {revised}")
    assert optimistic > revised, "a projection can and does move down"
    assert live_score(reckless).settled == 10, "the settled number only ever moved up"
    print("  settled went 0 -> 10 and never down; that difference is the whole contract")

    print(f"\nfinal window on a live game: {frozen.uncertainty} pins of honest ignorance")
    print("extension 3 ok")


if __name__ == "__main__":
    main()
