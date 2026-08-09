"""Extension 2 — four innings, declarations and the follow-on *(Senior)*.

`solution.py` assumes a limited-overs shape: two innings, alternating sides, and a result read off
`innings[0]` versus `innings[1]`. Test cricket keeps the ball stream and breaks every one of those
assumptions. This extension adds:

* `TestFormat` — four innings, an effectively unlimited over cap, and a result computed from
  *aggregates per team* rather than by index, so it can also say "won by an innings and 192 runs".
* `TestMatchDirector` — a composition wrapper over `Match` that owns innings *closure*. It knows the
  three ways an innings ends (all out, declared, overs exhausted), enforces the alternation rule,
  and enforces the follow-on rule (available only immediately after the second innings, only to the
  side that leads by the format's margin).

Client-contract delta. `Match` is untouched and still owns the ball stream, the log and the state
machine, but two promises that were true for T20 no longer are:

1. **Innings no longer alternate.** After a follow-on the same side bats twice in a row, so nothing
   may infer the bowling side from the innings index. `MatchFormat.result` is re-specified over team
   aggregates; `T20Format` keeps its old pairwise rule and is unaffected.
2. **"Complete" and "closed" come apart.** `Innings.is_complete` is derived — ten wickets or the
   over limit — and a declaration satisfies neither. Closure therefore lives in the director, not in
   `Innings`, and the director is the only thing that may answer "may another ball be bowled into
   this innings". The invariant it must uphold is the one `Match` already enforces by accident: a
   closed innings takes no further balls (`MatchNotLiveError` until the next one is opened).

New reads: `director.aggregate`, `lead`, `target`, `follow_on_available`, `is_decided`, `result`.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import Enum

from solution import (
    CricketError,
    Dismissal,
    Innings,
    InningsCompleteError,
    Match,
    MatchFormat,
    MatchNotLiveError,
    MatchState,
    Player,
    Role,
    Team,
)


class DeclarationError(CricketError):
    """Declared an innings that had already ended itself."""


class FollowOnUnavailableError(CricketError):
    """Enforced a follow-on where the rules do not allow one."""


class InningsOrderError(CricketError):
    """Opened an innings out of turn, or a fifth one."""


# ---------------------------------------------------------------------------
# Format
# ---------------------------------------------------------------------------


class TestFormat(MatchFormat):
    """Five days, four innings, no over limit that anyone reaches. The cap is kept finite so
    `Innings.is_complete` keeps its meaning; 450 overs is a day's play times five and then some."""

    name = "TEST"
    overs_per_innings = 450
    innings_count = 4

    def __init__(self, follow_on_margin: int = 200) -> None:
        self.follow_on_margin = follow_on_margin

    @staticmethod
    def _aggregate(innings: list[Innings], team_id: str) -> int:
        return sum(i.runs for i in innings if i.batting.team_id == team_id)

    def result(self, innings: list[Innings]) -> str:
        """Aggregates, not indexes. Three closed innings can already decide a Test."""
        if len(innings) < 3:
            return "in progress"
        first = innings[0].batting
        other = next(i.batting for i in innings if i.batting.team_id != first.team_id)
        totals = {
            first.team_id: self._aggregate(innings, first.team_id),
            other.team_id: self._aggregate(innings, other.team_id),
        }
        if len(innings) == 3:
            twice = innings[2].batting  # the side that has just batted a second time
            once = first if twice.team_id != first.team_id else other
            margin = totals[once.team_id] - totals[twice.team_id]
            if margin > 0:
                return f"{once.name} won by an innings and {margin} runs"
            return "in progress"
        chasing = innings[3].batting
        defending = first if chasing.team_id != first.team_id else other
        diff = totals[chasing.team_id] - totals[defending.team_id]
        if diff > 0:
            return f"{chasing.name} won by {10 - innings[3].wickets} wickets"
        if diff < 0:
            return f"{defending.name} won by {-diff} runs"
        return "match tied"


# ---------------------------------------------------------------------------
# Closure — the state `Innings` cannot express
# ---------------------------------------------------------------------------


class Closure(Enum):
    ALL_OUT = "ALL_OUT"
    DECLARED = "DECLARED"
    OVERS_EXHAUSTED = "OVERS_EXHAUSTED"


@dataclass(frozen=True, slots=True)
class ClosedInnings:
    innings: Innings
    closure: Closure

    def render(self) -> str:
        mark = "d" if self.closure is Closure.DECLARED else ""
        return f"{self.innings.batting.name} {self.innings.runs}/{self.innings.wickets}{mark}"


class TestMatchDirector:
    """Composition over `Match`: it decides *which* innings happens next and *when* one ends.
    `Match` keeps the ball stream and the state machine; nothing here reaches inside it."""

    def __init__(self, match: Match, fmt: TestFormat) -> None:
        self._match = match
        self._fmt = fmt
        self.closed: list[ClosedInnings] = []
        self.follow_on_enforced = False

    # -- reads --------------------------------------------------------------

    @property
    def innings_played(self) -> int:
        return len(self._match.innings)

    def aggregate(self, team_id: str) -> int:
        return TestFormat._aggregate(self._match.innings, team_id)

    def lead(self, team_id: str) -> int:
        opponent = self._opponent_of(team_id)
        return self.aggregate(team_id) - self.aggregate(opponent.team_id)

    def target(self) -> int | None:
        """Runs the fourth-innings side needs. Only defined once three innings are closed."""
        if len(self.closed) != 3:
            return None
        chasing = self._next_batting_team(enforce_follow_on=False)
        return -self.lead(chasing.team_id) + 1

    def follow_on_available(self) -> bool:
        """Only after exactly two closed innings, and only to the side that leads by the margin."""
        if len(self.closed) != 2:
            return False
        leader = self._match.innings[0].batting
        return self.lead(leader.team_id) >= self._fmt.follow_on_margin

    @property
    def is_decided(self) -> bool:
        if len(self._match.innings) == 4:
            chasing = self._match.innings[3].batting
            return self.lead(chasing.team_id) > 0
        return len(self.closed) == 3 and "won by an innings" in self.result()

    def result(self) -> str:
        return self._fmt.result(self._match.innings)

    # -- writes -------------------------------------------------------------

    def open_innings(self, *, enforce_follow_on: bool = False) -> Innings:
        if len(self._match.innings) >= self._fmt.innings_count:
            raise InningsOrderError("a Test has four innings")
        if self.is_decided:
            raise InningsOrderError(f"already decided: {self.result()}")
        if enforce_follow_on:
            if not self.follow_on_available():
                raise FollowOnUnavailableError(
                    f"lead is {self.lead(self._match.innings[0].batting.team_id)}, "
                    f"margin is {self._fmt.follow_on_margin}"
                )
            self.follow_on_enforced = True
        batting = self._next_batting_team(enforce_follow_on)
        return self._match.start_innings(batting, self._opponent_of(batting.team_id))

    def close_innings(self, closure: Closure | None = None) -> ClosedInnings:
        """Ends the current innings. `closure` may be omitted: an innings that ended itself is
        classified from its own state, and only a live innings may be *declared*."""
        innings = self._match.current_innings
        inferred = (
            Closure.ALL_OUT
            if innings.wickets >= 10
            else Closure.OVERS_EXHAUSTED
            if innings.legal_balls >= innings.max_overs * 6
            else Closure.DECLARED
        )
        if closure is Closure.DECLARED and inferred is not Closure.DECLARED:
            raise DeclarationError(f"innings {innings.innings_no} was already {inferred.value}")
        record = ClosedInnings(innings, closure or inferred)
        self.closed.append(record)
        if len(self._match.innings) < self._fmt.innings_count and not self.is_decided:
            self._match.end_innings()
        return record

    def complete(self) -> str:
        if self._match.state is MatchState.INNINGS_BREAK:
            # A Test decided in three innings still has to leave the break to end.
            self._match.transition_to(MatchState.LIVE)
        return self._match.complete()

    # -- helpers ------------------------------------------------------------

    def _opponent_of(self, team_id: str) -> Team:
        return self._match.away if self._match.home.team_id == team_id else self._match.home

    def _next_batting_team(self, enforce_follow_on: bool) -> Team:
        if not self._match.innings:
            return self._match.home
        last = self._match.innings[-1].batting
        if enforce_follow_on or (self.follow_on_enforced and len(self._match.innings) == 3):
            # Follow-on: the same side bats innings 2 and 3, so innings 4 goes back to the other.
            return last if enforce_follow_on else self._opponent_of(last.team_id)
        return self._opponent_of(last.team_id)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _squad(team_id: str, name: str, prefix: str) -> Team:
    roles = [Role.BATTER, Role.BATTER, Role.ALL_ROUNDER, Role.BOWLER]
    return Team(
        team_id,
        name,
        tuple(Player(f"{team_id}{i}", f"{prefix}{i}", roles[i % 4]) for i in range(11)),
    )


def _pile(match: Match, side: str, bowler: str, balls: int, runs: int) -> None:
    for _ in range(balls):
        match.record_ball(f"{side}0", f"{side}1", bowler, runs_off_bat=runs)


def _all_out(match: Match, side: str, bowler: str) -> None:
    for i in range(10):
        match.record_ball(f"{side}{i}", f"{side}10", bowler, dismissal=Dismissal.BOWLED)


def _new_match(match_id: str, fmt: TestFormat) -> tuple[Match, TestMatchDirector, Team, Team]:
    ticks = itertools.count(1.0)
    india, aus = _squad("i", "India", "IND"), _squad("a", "Australia", "AUS")
    match = Match(match_id, india, aus, fmt, clock=lambda: next(ticks))
    return match, TestMatchDirector(match, fmt), india, aus


def main() -> None:
    fmt = TestFormat()
    match, director, india, aus = _new_match("t1", fmt)

    # --- 1st innings: India declare on 240/0 ------------------------------------
    first = director.open_innings()
    _pile(match, "i", "a3", balls=40, runs=6)
    closed = director.close_innings(Closure.DECLARED)
    print(f"1st innings: {closed.render()} after {first.overs_bowled} ov")
    assert first.runs == 240 and first.wickets == 0
    assert not first.is_complete, "a declaration is not completeness — that is the whole point"
    assert closed.closure is Closure.DECLARED

    # a closed innings takes no more balls, even though `Innings` would still accept them
    try:
        match.record_ball("i0", "i1", "a3", runs_off_bat=1)
    except MatchNotLiveError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("no balls into a closed innings")

    # --- 2nd innings: Australia all out for 30 ----------------------------------
    second = director.open_innings()
    _pile(match, "a", "i3", balls=5, runs=6)
    _all_out(match, "a", "i3")
    record = director.close_innings()
    print(f"2nd innings: {record.render()} (closure inferred: {record.closure.value})")
    assert second.runs == 30 and second.wickets == 10
    assert record.closure is Closure.ALL_OUT, "inferred from state, not asserted by the caller"

    try:
        director.close_innings(Closure.DECLARED)
    except DeclarationError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("you cannot declare an innings that is already all out")
    assert len(director.closed) == 2, "the rejected declaration recorded nothing"

    # --- the follow-on ----------------------------------------------------------
    print(f"India lead by {director.lead('i')}, margin {fmt.follow_on_margin}")
    assert director.lead("i") == 210 and director.follow_on_available()

    third = director.open_innings(enforce_follow_on=True)
    assert third.batting is aus, "the follow-on breaks alternation: Australia bat twice running"
    assert third.bowling is india and director.follow_on_enforced
    _pile(match, "a", "i3", balls=43, runs=6)
    match.record_ball("a0", "a1", "i3", runs_off_bat=2)
    _all_out(match, "a", "i3")
    director.close_innings()
    print(f"3rd innings: {third.runs}/{third.wickets}; result now: {director.result()}")
    assert third.runs == 260 and director.aggregate("a") == 290
    assert director.result() == "in progress", "290 v 240 — no innings defeat here"
    assert not director.is_decided

    # --- 4th innings: India chase, and the target is a derived read --------------
    target = director.target()
    print(f"India need {target}")
    assert target == 51, "290 - 240 = 50 behind, so 51 to win"

    fourth = director.open_innings()
    assert fourth.batting is india, "after a follow-on, innings four returns to the other side"
    _pile(match, "i", "a3", balls=8, runs=6)
    assert not director.is_decided and director.lead("i") == -2, "48 of the 51 needed"
    match.record_ball("i0", "i1", "a3", runs_off_bat=4)
    assert director.is_decided, "the chase is over the line"

    outcome = director.complete()
    print(f"result: {outcome}")
    assert outcome == "India won by 10 wickets"
    assert match.state is MatchState.COMPLETED
    assert director.aggregate("i") == 292 and len(match.innings) == 4

    # --- the other terminal shape: an innings victory in three innings -----------
    match2, dir2, india2, aus2 = _new_match("t2", TestFormat())
    dir2.open_innings()
    _pile(match2, "i", "a3", balls=40, runs=6)
    dir2.close_innings(Closure.DECLARED)
    dir2.open_innings()
    _pile(match2, "a", "i3", balls=3, runs=6)
    _all_out(match2, "a", "i3")
    dir2.close_innings()
    assert dir2.follow_on_available(), f"lead {dir2.lead('i')} clears the margin"
    dir2.open_innings(enforce_follow_on=True)
    _pile(match2, "a", "i3", balls=5, runs=6)
    _all_out(match2, "a", "i3")
    dir2.close_innings()
    print(f"three-innings Test: {dir2.result()}")
    assert dir2.is_decided and len(match2.innings) == 3
    assert dir2.result() == "India won by an innings and 192 runs"
    assert dir2.complete() == "India won by an innings and 192 runs"

    # --- and a fifth innings is refused -----------------------------------------
    try:
        dir2.open_innings()
    except InningsOrderError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("three innings ended it; there is no fourth here")

    # --- the format seam did not disturb the old one -----------------------------
    from solution import T20Format

    assert T20Format().overs_per_innings == 20 and T20Format().innings_count == 2
    assert fmt.innings_count == 4 and fmt.overs_per_innings == 450

    # --- the ten-wicket rule still belongs to Innings, not to the director --------
    match3, dir3, _, _ = _new_match("t3", TestFormat())
    inn = dir3.open_innings()
    _all_out(match3, "i", "a3")
    try:
        match3.record_ball("i0", "i1", "a3", runs_off_bat=1)
    except InningsCompleteError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("eleven wickets is not a thing")
    assert inn.wickets == 10

    print("extension 2 ok")


if __name__ == "__main__":
    main()
