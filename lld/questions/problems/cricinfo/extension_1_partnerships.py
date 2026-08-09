"""Extension 1 — the partnership board *(SDE-1)*.

Adds the statistic every broadcast graphic shows and the scorecard in `solution.py` does not: how
many runs the two batters at the crease have put on *together*, and the fall-of-wicket line that
closes each stand ("2-21 (Rohit, 1.2 ov)").

It is a pure projection. A partnership is a fold over the same `BallEvent` stream the scorecard
folds, keyed on the unordered pair at the crease, closed by a dismissal. `PartnershipBoard` is a
`ScoreObserver` and nothing else, so it drops into `Match.subscribe` with zero core changes.

Client-contract delta: **none**. `record_ball` keeps its signature and its return type, no existing
projection changes, and a match that never subscribes the board behaves exactly as before. The only
addition is three new reads on the new observer — `current`, `completed`, `fall_of_wickets`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from solution import (
    BallEvent,
    Dismissal,
    Extra,
    Innings,
    Match,
    Player,
    Role,
    T20Format,
    Team,
)


@dataclass(slots=True)
class Partnership:
    """One stand. `batters` is the unordered pair, because who is on strike changes every single
    ball and must not start a new partnership when it does."""

    wicket_no: int
    batters: frozenset[str]
    runs: int = 0
    balls: int = 0
    dots: int = 0
    ended_by: str | None = None          # player_id dismissed, or None while unbroken
    team_score_at_end: int | None = None
    overs_at_end: str | None = None

    @property
    def is_unbroken(self) -> bool:
        return self.ended_by is None

    @property
    def run_rate(self) -> float:
        return round(self.runs / (self.balls / 6), 2) if self.balls else 0.0

    def apply(self, ball: BallEvent) -> None:
        # Extras belong to the stand: a wide that comes off the pair's presence at the crease is
        # still a run on the board, which is why this reads `total_runs` and not `runs_off_bat`.
        self.runs += ball.total_runs
        if ball.is_legal_delivery:
            self.balls += 1
            if ball.total_runs == 0:
                self.dots += 1


@dataclass(frozen=True, slots=True)
class FallOfWicket:
    wicket_no: int
    team_score: int
    batter_id: str
    overs: str
    dismissal: Dismissal

    def render(self, name_of: Callable[[str], str]) -> str:
        return f"{self.wicket_no}-{self.team_score} ({name_of(self.batter_id)}, {self.overs} ov)"


class PartnershipBoard:
    """Observer. Opens a stand the first time it sees a pair, credits every ball to it, and closes
    it on the ball that takes a wicket — the runs off that ball count to the outgoing stand, which
    is how a scorecard reads: the wicket falls *at* the score after the ball."""

    def __init__(self, name_of: Callable[[str], str]) -> None:
        self._name_of = name_of
        self.completed: list[Partnership] = []
        self.fall_of_wickets: list[FallOfWicket] = []
        self._current: Partnership | None = None
        self._wickets = 0

    @property
    def current(self) -> Partnership | None:
        return self._current

    @property
    def highest(self) -> Partnership | None:
        stands = self.completed + ([self._current] if self._current else [])
        return max(stands, key=lambda p: p.runs) if stands else None

    def on_ball(self, ball: BallEvent, innings: Innings) -> None:
        pair = frozenset({ball.striker_id, ball.non_striker_id})
        if self._current is None or self._current.batters != pair:
            self._current = Partnership(self._wickets + 1, pair)
        self._current.apply(ball)
        if ball.dismissal is not None:
            self._wickets += 1
            self._current.ended_by = ball.dismissed_id
            self._current.team_score_at_end = innings.runs
            self._current.overs_at_end = innings.overs_bowled
            self.completed.append(self._current)
            self.fall_of_wickets.append(
                FallOfWicket(
                    self._wickets,
                    innings.runs,
                    ball.dismissed_id or ball.striker_id,
                    innings.overs_bowled,
                    ball.dismissal,
                )
            )
            self._current = None

    def render(self) -> list[str]:
        lines = []
        for stand in self.completed + ([self._current] if self._current else []):
            who = " & ".join(sorted(self._name_of(p) for p in stand.batters))
            tail = "unbroken" if stand.is_unbroken else f"broken at {stand.team_score_at_end}"
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(stand.wicket_no, "th")
            lines.append(
                f"  {stand.wicket_no}{suffix} wkt: {who} {stand.runs} ({stand.balls}b) — {tail}"
            )
        return lines


# ---------------------------------------------------------------------------


def _squad(team_id: str, name: str, names: list[str]) -> Team:
    roles = [Role.BATTER, Role.BATTER, Role.ALL_ROUNDER, Role.BOWLER]
    return Team(
        team_id,
        name,
        tuple(Player(f"{team_id}{i}", n, roles[i % len(roles)]) for i, n in enumerate(names)),
    )


def main() -> None:
    ticks = iter(float(i) for i in range(1, 400))
    india = _squad("i", "India", ["Rohit", "Gill", "Kohli", "Bumrah"])
    aus = _squad("a", "Australia", ["Head", "Smith", "Maxwell", "Starc"])

    match = Match("m1", india, aus, T20Format(), clock=lambda: next(ticks))
    board = PartnershipBoard(match.name_of)
    match.subscribe(board)  # the whole integration: one existing seam, no core change
    innings = match.start_innings(india, aus)

    # --- opening stand: Rohit & Gill, ended by a bowled --------------------------
    match.record_ball("i0", "i1", "a3", runs_off_bat=4)
    match.record_ball("i0", "i1", "a3", extra=Extra.WIDE)
    match.record_ball("i0", "i1", "a3", runs_off_bat=1)
    match.record_ball("i1", "i0", "a3", runs_off_bat=2)      # strike rotated
    match.record_ball("i1", "i0", "a3", dismissal=Dismissal.BOWLED)

    first = board.completed[0]
    print(f"1st wicket: {first.runs} off {first.balls} balls, RR {first.run_rate}")
    assert first.runs == 8, "4 + 1 wide + 1 + 2 + 0"
    assert first.balls == 4, "the wide is not a ball of the partnership either"
    assert first.dots == 1 and first.ended_by == "i1"
    assert first.batters == frozenset({"i0", "i1"}), "rotating strike is not a new stand"

    # --- second stand: Kohli in, Rohit still there, ended by a run-out -----------
    match.record_ball("i2", "i0", "a3", runs_off_bat=6)
    match.record_ball("i2", "i0", "a3", runs_off_bat=4)      # over 0 complete
    match.record_ball("i2", "i0", "a2", extra=Extra.LEG_BYE, extra_runs=2)
    match.record_ball("i2", "i0", "a2", runs_off_bat=1, dismissal=Dismissal.RUN_OUT,
                      dismissed_id="i0")

    second = board.completed[1]
    print(f"2nd wicket: {second.runs} off {second.balls} balls")
    assert second.runs == 13, "6 + 4 + 2 leg byes + 1"
    assert second.balls == 4 and second.dots == 0
    assert second.ended_by == "i0", "the run-out took the non-striker"

    # --- the unbroken stand -----------------------------------------------------
    match.record_ball("i2", "i3", "a2", runs_off_bat=3)
    assert board.current is not None
    print(f"current: {board.current.runs} ({board.current.balls}b), unbroken="
          f"{board.current.is_unbroken}")
    assert board.current.runs == 3 and board.current.is_unbroken

    # --- the board must reconcile with the innings it projects -------------------
    total = sum(p.runs for p in board.completed) + board.current.runs
    print(f"partnerships sum to {total}, innings has {innings.runs}")
    assert total == innings.runs == 24, "a projection that disagrees with the fold is a bug"
    assert sum(p.balls for p in board.completed) + board.current.balls == innings.legal_balls == 9

    fow = [f.render(match.name_of) for f in board.fall_of_wickets]
    print(f"fall of wickets: {' , '.join(fow)}")
    assert fow == ["1-8 (Gill, 0.4 ov)", "2-21 (Rohit, 1.2 ov)"]
    assert board.fall_of_wickets[1].dismissal is Dismissal.RUN_OUT

    highest = board.highest
    assert highest is not None and highest.runs == 13 and highest.wicket_no == 2
    print("board:")
    for line in board.render():
        print(line)

    # --- and the untouched core still behaves exactly as before ------------------
    assert len(match.log) == 10 and innings.wickets == 2
    assert innings.batting_cards["i2"].runs == 14, "scorecard untouched by the new projection"

    print("extension 1 ok")


if __name__ == "__main__":
    main()
