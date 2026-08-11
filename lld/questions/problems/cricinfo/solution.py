"""CricInfo — live match state driven by an append-only stream of ball events.

Central abstraction: `BallEvent`, an immutable fact. Everything else — the scorecard, batting and
bowling figures, the over/innings structure, the commentary feed — is a projection built by
`Observer`s subscribing to that stream, so adding a new derived view never touches the scoring
code. Patterns: Observer, Strategy (`CommentaryGenerator`, `MatchFormat`), State machine.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Protocol

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CricketError(Exception):
    """Base class for failures raised by this module."""


class MatchNotLiveError(CricketError):
    """A ball was bowled while the match was not in progress."""


class InningsCompleteError(CricketError):
    """A ball was bowled into an innings that has already ended."""


class UnknownPlayerError(CricketError):
    """Referenced a player who is not in either squad."""


class IllegalMatchTransitionError(CricketError):
    """A match state transition the state machine forbids."""


# ---------------------------------------------------------------------------
# Squads
# ---------------------------------------------------------------------------


class Role(Enum):
    BATTER = "BATTER"
    BOWLER = "BOWLER"
    ALL_ROUNDER = "ALL_ROUNDER"
    WICKET_KEEPER = "WICKET_KEEPER"


@dataclass(frozen=True, slots=True)
class Player:
    player_id: str
    name: str
    role: Role


@dataclass(frozen=True, slots=True)
class Team:
    team_id: str
    name: str
    players: tuple[Player, ...]


# ---------------------------------------------------------------------------
# The event: one ball
# ---------------------------------------------------------------------------


class Extra(Enum):
    """Extras differ in two ways that matter: whether the ball counts, and how many penalty runs
    it concedes. Keeping both in the enum stops that logic leaking into the scorer."""

    NONE = ("NONE", True, 0)
    WIDE = ("WIDE", False, 1)
    NO_BALL = ("NO_BALL", False, 1)
    BYE = ("BYE", True, 0)
    LEG_BYE = ("LEG_BYE", True, 0)

    def __init__(self, label: str, counts_as_ball: bool, penalty: int) -> None:
        self.label = label
        self.counts_as_ball = counts_as_ball
        self.penalty = penalty

    @property
    def credited_to_batter(self) -> bool:
        return self in {Extra.NONE, Extra.NO_BALL}


class Dismissal(Enum):
    BOWLED = "BOWLED"
    CAUGHT = "CAUGHT"
    LBW = "LBW"
    RUN_OUT = "RUN_OUT"
    STUMPED = "STUMPED"

    @property
    def credited_to_bowler(self) -> bool:
        return self is not Dismissal.RUN_OUT


@dataclass(frozen=True, slots=True)
class BallEvent:
    """One immutable fact. Everything downstream is a fold over a sequence of these, which is what
    makes replay, correction-by-reversal and new derived views cheap."""

    sequence: int
    innings_no: int
    over_no: int
    ball_in_over: int
    striker_id: str
    non_striker_id: str
    bowler_id: str
    runs_off_bat: int = 0
    extra: Extra = Extra.NONE
    extra_runs: int = 0
    dismissal: Dismissal | None = None
    dismissed_id: str | None = None
    at: float = 0.0

    @property
    def total_runs(self) -> int:
        return self.runs_off_bat + self.extra.penalty + self.extra_runs

    @property
    def is_legal_delivery(self) -> bool:
        return self.extra.counts_as_ball

    @property
    def is_boundary(self) -> bool:
        return self.extra.credited_to_batter and self.runs_off_bat in (4, 6)


# ---------------------------------------------------------------------------
# Projections: player figures
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class BattingCard:
    player_id: str
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    out: Dismissal | None = None

    @property
    def strike_rate(self) -> float:
        return round(self.runs / self.balls * 100, 2) if self.balls else 0.0

    def apply(self, ball: BallEvent) -> None:
        if ball.extra.credited_to_batter:
            self.runs += ball.runs_off_bat
            if ball.runs_off_bat == 4:
                self.fours += 1
            elif ball.runs_off_bat == 6:
                self.sixes += 1
        if ball.is_legal_delivery:
            self.balls += 1


@dataclass(slots=True)
class BowlingCard:
    player_id: str
    balls: int = 0
    runs_conceded: int = 0
    wickets: int = 0
    maidens: int = 0

    @property
    def overs(self) -> str:
        return f"{self.balls // 6}.{self.balls % 6}"

    @property
    def economy(self) -> float:
        return round(self.runs_conceded / (self.balls / 6), 2) if self.balls else 0.0

    def apply(self, ball: BallEvent) -> None:
        if ball.is_legal_delivery:
            self.balls += 1
        # Byes and leg byes are the batting side's runs, not the bowler's fault.
        if ball.extra in {Extra.BYE, Extra.LEG_BYE}:
            self.runs_conceded += ball.extra.penalty
        else:
            self.runs_conceded += ball.total_runs
        if ball.dismissal is not None and ball.dismissal.credited_to_bowler:
            self.wickets += 1


# ---------------------------------------------------------------------------
# Innings: the fold over ball events
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Over:
    over_no: int
    bowler_id: str
    balls: list[BallEvent] = field(default_factory=list)

    @property
    def runs(self) -> int:
        return sum(b.total_runs for b in self.balls)

    @property
    def legal_balls(self) -> int:
        return sum(1 for b in self.balls if b.is_legal_delivery)

    @property
    def is_complete(self) -> bool:
        return self.legal_balls >= 6

    @property
    def is_maiden(self) -> bool:
        return self.is_complete and self.runs == 0


class Innings:
    """Accumulates the state that a scorecard reads. Deliberately does not know how balls arrive
    or who wants to be told about them — that is `Match`'s job."""

    def __init__(self, innings_no: int, batting: Team, bowling: Team, max_overs: int) -> None:
        self.innings_no = innings_no
        self.batting = batting
        self.bowling = bowling
        self.max_overs = max_overs
        self.runs = 0
        self.wickets = 0
        self.legal_balls = 0
        self.extras = 0
        self.overs: list[Over] = []
        self.batting_cards: dict[str, BattingCard] = {}
        self.bowling_cards: dict[str, BowlingCard] = {}

    @property
    def overs_bowled(self) -> str:
        return f"{self.legal_balls // 6}.{self.legal_balls % 6}"

    @property
    def run_rate(self) -> float:
        return round(self.runs / (self.legal_balls / 6), 2) if self.legal_balls else 0.0

    @property
    def is_complete(self) -> bool:
        return self.wickets >= 10 or self.legal_balls >= self.max_overs * 6

    def current_over(self, over_no: int, bowler_id: str) -> Over:
        if not self.overs or self.overs[-1].over_no != over_no:
            self.overs.append(Over(over_no, bowler_id))
        return self.overs[-1]

    def apply(self, ball: BallEvent) -> None:
        if self.is_complete:
            raise InningsCompleteError(f"innings {self.innings_no} is already over")
        over = self.current_over(ball.over_no, ball.bowler_id)
        over.balls.append(ball)
        self.runs += ball.total_runs
        self.extras += ball.extra.penalty + ball.extra_runs
        if ball.is_legal_delivery:
            self.legal_balls += 1
        if ball.dismissal is not None:
            self.wickets += 1
        self.batting_cards.setdefault(
            ball.striker_id, BattingCard(ball.striker_id)
        ).apply(ball)
        self.bowling_cards.setdefault(
            ball.bowler_id, BowlingCard(ball.bowler_id)
        ).apply(ball)
        if ball.dismissed_id is not None:
            self.batting_cards.setdefault(
                ball.dismissed_id, BattingCard(ball.dismissed_id)
            ).out = ball.dismissal
        if over.is_maiden:  # fires once: no ball is added to a completed over
            self.bowling_cards[over.bowler_id].maidens += 1

    def summary(self) -> str:
        return f"{self.batting.name} {self.runs}/{self.wickets} ({self.overs_bowled} ov)"


# ---------------------------------------------------------------------------
# Strategy seam 1: match format
# ---------------------------------------------------------------------------


class MatchFormat(ABC):
    """Formats differ in over limits and in how a result is decided, and nothing else at this
    level — which is exactly the shape of a strategy."""

    name: str
    overs_per_innings: int
    innings_count: int = 2

    @abstractmethod
    def result(self, innings: list[Innings]) -> str: ...


class T20Format(MatchFormat):
    name = "T20"
    overs_per_innings = 20

    def result(self, innings: list[Innings]) -> str:
        if len(innings) < 2:
            return "in progress"
        first, second = innings[0], innings[1]
        if second.runs > first.runs:
            return f"{second.batting.name} won by {10 - second.wickets} wickets"
        if second.runs < first.runs:
            return f"{first.batting.name} won by {first.runs - second.runs} runs"
        return "match tied"


class OneDayFormat(T20Format):
    """Same result rules, different length. Subclassing here is honest: the behaviour that varies
    is genuinely shared, and only the constant differs."""

    name = "ODI"
    overs_per_innings = 50


# ---------------------------------------------------------------------------
# Strategy seam 2: commentary
# ---------------------------------------------------------------------------


class CommentaryGenerator(ABC):
    """Turns a ball into a line of text. Swapped per language, per verbosity, per broadcaster."""

    @abstractmethod
    def line(self, ball: BallEvent, innings: Innings) -> str: ...


class TerseCommentary(CommentaryGenerator):
    """Scorecard shorthand: what a data feed emits."""

    def line(self, ball: BallEvent, innings: Innings) -> str:
        prefix = f"{ball.over_no}.{ball.ball_in_over}"
        if ball.dismissal is not None:
            return f"{prefix} W ({ball.dismissal.value})"
        if ball.extra is not Extra.NONE:
            return f"{prefix} {ball.total_runs}{ball.extra.label[0].lower()}"
        return f"{prefix} {ball.runs_off_bat}"


class ColourCommentary(CommentaryGenerator):
    """Broadcast voice, with the match situation folded in. Takes a name resolver so it never
    needs a reference to the match itself."""

    def __init__(self, name_of: Callable[[str], str]) -> None:
        self._name_of = name_of

    def line(self, ball: BallEvent, innings: Innings) -> str:
        bowler, striker = self._name_of(ball.bowler_id), self._name_of(ball.striker_id)
        head = f"{ball.over_no}.{ball.ball_in_over} {bowler} to {striker},"
        if ball.dismissal is not None:
            body = f"OUT! {ball.dismissal.value.lower()} for {innings.batting_cards[ball.striker_id].runs}"
        elif ball.is_boundary:
            body = "FOUR!" if ball.runs_off_bat == 4 else "SIX!"
        elif ball.extra is not Extra.NONE:
            body = f"{ball.extra.label.lower().replace('_', ' ')}, {ball.total_runs} run(s)"
        elif ball.runs_off_bat == 0:
            body = "no run"
        else:
            body = f"{ball.runs_off_bat} run(s)"
        return f"{head} {body} — {innings.runs}/{innings.wickets}"


# ---------------------------------------------------------------------------
# Observer seam: everything downstream of the ball
# ---------------------------------------------------------------------------


class ScoreObserver(Protocol):
    def on_ball(self, ball: BallEvent, innings: Innings) -> None: ...


class CommentaryFeed:
    """Observer that renders each ball through a pluggable generator."""

    def __init__(self, generator: CommentaryGenerator) -> None:
        self._generator = generator
        self.lines: list[str] = []

    def on_ball(self, ball: BallEvent, innings: Innings) -> None:
        self.lines.append(self._generator.line(ball, innings))


class MilestoneWatcher:
    """Second observer: fires on fifties, hundreds and five-wicket hauls. A pure projection —
    it holds no state the scorecard does not already have, only the memory of what it announced."""

    def __init__(self, name_of: Callable[[str], str], milestones: Iterable[int] = (50, 100)) -> None:
        self._name_of = name_of
        self._milestones = sorted(milestones)
        self._announced: set[tuple[str, int]] = set()
        self.alerts: list[str] = []

    def on_ball(self, ball: BallEvent, innings: Innings) -> None:
        card = innings.batting_cards.get(ball.striker_id)
        if card is not None:
            for target in self._milestones:
                if card.runs >= target and (ball.striker_id, target) not in self._announced:
                    self._announced.add((ball.striker_id, target))
                    self.alerts.append(
                        f"{self._name_of(ball.striker_id)} reaches {target} off {card.balls} balls"
                    )
        bowler = innings.bowling_cards.get(ball.bowler_id)
        if bowler is not None and bowler.wickets == 5 and (ball.bowler_id, -5) not in self._announced:
            self._announced.add((ball.bowler_id, -5))
            self.alerts.append(f"{self._name_of(ball.bowler_id)} takes a five-wicket haul")


class ScoreboardCache:
    """Third observer: the thing a million clients poll. Recomputed on write so reads are O(1),
    which is the whole point of a read-heavy live-score system."""

    def __init__(self) -> None:
        self.snapshot: str = "no play"
        self.updates = 0

    def on_ball(self, ball: BallEvent, innings: Innings) -> None:
        self.snapshot = f"{innings.summary()} RR {innings.run_rate}"
        self.updates += 1


# ---------------------------------------------------------------------------
# The match
# ---------------------------------------------------------------------------


class MatchState(Enum):
    SCHEDULED = "SCHEDULED"
    LIVE = "LIVE"
    INNINGS_BREAK = "INNINGS_BREAK"
    COMPLETED = "COMPLETED"
    ABANDONED = "ABANDONED"


_LEGAL: dict[MatchState, frozenset[MatchState]] = {
    MatchState.SCHEDULED: frozenset({MatchState.LIVE, MatchState.ABANDONED}),
    MatchState.LIVE: frozenset(
        {MatchState.INNINGS_BREAK, MatchState.COMPLETED, MatchState.ABANDONED}
    ),
    MatchState.INNINGS_BREAK: frozenset({MatchState.LIVE, MatchState.ABANDONED}),
    MatchState.COMPLETED: frozenset(),
    MatchState.ABANDONED: frozenset(),
}


class Match:
    """Owns the event log and the innings, and publishes each ball to subscribers.

    The lock protects the append-plus-fold: a reader must never see a ball counted in the innings
    totals but missing from the log, because the log is what every projection is rebuilt from.
    """

    def __init__(
        self,
        match_id: str,
        home: Team,
        away: Team,
        fmt: MatchFormat,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.match_id = match_id
        self.home = home
        self.away = away
        self.format = fmt
        self.state = MatchState.SCHEDULED
        self.innings: list[Innings] = []
        self.log: list[BallEvent] = []
        self._clock = clock
        self._sequence = itertools.count(1)
        self._observers: list[ScoreObserver] = []
        self._lock = threading.RLock()
        self._players: dict[str, Player] = {
            p.player_id: p for team in (home, away) for p in team.players
        }

    # -- wiring -------------------------------------------------------------

    def subscribe(self, observer: ScoreObserver) -> None:
        self._observers.append(observer)

    def name_of(self, player_id: str) -> str:
        try:
            return self._players[player_id].name
        except KeyError:
            raise UnknownPlayerError(player_id) from None

    def transition_to(self, target: MatchState) -> None:
        if target not in _LEGAL[self.state]:
            raise IllegalMatchTransitionError(
                f"match {self.match_id}: {self.state.value} -> {target.value}"
            )
        self.state = target

    # -- play ---------------------------------------------------------------

    def start_innings(self, batting: Team, bowling: Team) -> Innings:
        if self.state is MatchState.SCHEDULED:
            self.transition_to(MatchState.LIVE)
        elif self.state is MatchState.INNINGS_BREAK:
            self.transition_to(MatchState.LIVE)
        else:
            raise IllegalMatchTransitionError(f"cannot start an innings from {self.state.value}")
        with self._lock:
            innings = Innings(
                len(self.innings) + 1, batting, bowling, self.format.overs_per_innings
            )
            self.innings.append(innings)
            return innings

    @property
    def current_innings(self) -> Innings:
        return self.innings[-1]

    def record_ball(
        self,
        striker_id: str,
        non_striker_id: str,
        bowler_id: str,
        runs_off_bat: int = 0,
        extra: Extra = Extra.NONE,
        extra_runs: int = 0,
        dismissal: Dismissal | None = None,
        dismissed_id: str | None = None,
    ) -> BallEvent:
        """The single write path. Numbering the ball, folding it into the innings and publishing
        it all happen under one lock, so no observer can see a partially applied ball."""
        if self.state is not MatchState.LIVE:
            raise MatchNotLiveError(f"match is {self.state.value}")
        for pid in (striker_id, non_striker_id, bowler_id):
            self.name_of(pid)  # raises UnknownPlayerError
        with self._lock:
            innings = self.current_innings
            over_no, ball_in_over = self._next_position(innings)
            ball = BallEvent(
                sequence=next(self._sequence),
                innings_no=innings.innings_no,
                over_no=over_no,
                ball_in_over=ball_in_over,
                striker_id=striker_id,
                non_striker_id=non_striker_id,
                bowler_id=bowler_id,
                runs_off_bat=runs_off_bat,
                extra=extra,
                extra_runs=extra_runs,
                dismissal=dismissal,
                dismissed_id=dismissed_id or (striker_id if dismissal else None),
                at=self._clock(),
            )
            innings.apply(ball)  # raises InningsCompleteError past 10 wickets or the over limit
            self.log.append(ball)
            for observer in self._observers:
                observer.on_ball(ball, innings)
            return ball

    def _next_position(self, innings: Innings) -> tuple[int, int]:
        over_no = innings.legal_balls // 6
        ball_in_over = innings.legal_balls % 6 + 1
        return over_no, ball_in_over

    def end_innings(self) -> None:
        self.transition_to(MatchState.INNINGS_BREAK)

    def complete(self) -> str:
        self.transition_to(MatchState.COMPLETED)
        return self.format.result(self.innings)

    def scorecard(self) -> list[str]:
        """Rendered on demand from the projections, never stored."""
        lines: list[str] = []
        for innings in self.innings:
            lines.append(innings.summary())
            for pid, card in innings.batting_cards.items():
                status = card.out.value.lower() if card.out else "not out"
                lines.append(
                    f"  {self.name_of(pid):<10} {card.runs:>3} ({card.balls}b, "
                    f"{card.fours}x4, {card.sixes}x6) SR {card.strike_rate} — {status}"
                )
            for pid, bowl in innings.bowling_cards.items():
                lines.append(
                    f"  {self.name_of(pid):<10} {bowl.overs} ov, {bowl.runs_conceded} runs, "
                    f"{bowl.wickets} wkt, econ {bowl.economy}"
                )
        return lines


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _team(team_id: str, name: str, names: list[str]) -> Team:
    roles = [Role.BATTER, Role.BATTER, Role.ALL_ROUNDER, Role.BOWLER]
    return Team(
        team_id,
        name,
        tuple(
            Player(f"{team_id}{i}", n, roles[i % len(roles)]) for i, n in enumerate(names)
        ),
    )


def demo() -> None:
    ticks = iter([float(i) for i in range(1, 400)])
    india = _team("i", "India", ["Rohit", "Gill", "Kohli", "Bumrah"])
    aus = _team("a", "Australia", ["Head", "Smith", "Maxwell", "Starc"])

    match = Match("m1", india, aus, T20Format(), clock=lambda: next(ticks))
    commentary = CommentaryFeed(ColourCommentary(match.name_of))
    terse = CommentaryFeed(TerseCommentary())
    milestones = MilestoneWatcher(match.name_of)
    board = ScoreboardCache()
    for observer in (commentary, terse, milestones, board):
        match.subscribe(observer)

    innings = match.start_innings(india, aus)
    print(f"{match.format.name}: {india.name} batting, {match.format.overs_per_innings} overs")
    assert match.state is MatchState.LIVE

    # --- a first over with a wide and two boundaries ---------------------------
    strike, non_strike, bowler = "i0", "i1", "a3"
    match.record_ball(strike, non_strike, bowler, runs_off_bat=4)
    match.record_ball(strike, non_strike, bowler, extra=Extra.WIDE)
    match.record_ball(strike, non_strike, bowler, runs_off_bat=6)
    match.record_ball(strike, non_strike, bowler, runs_off_bat=1)
    match.record_ball(strike, non_strike, bowler, extra=Extra.LEG_BYE, extra_runs=2)
    match.record_ball(strike, non_strike, bowler, runs_off_bat=0)
    match.record_ball(strike, non_strike, bowler, runs_off_bat=2)
    print(f"after the over: {innings.summary()}, extras {innings.extras}")
    assert innings.runs == 16 and innings.legal_balls == 6, "the wide did not count as a ball"
    assert innings.extras == 3, "1 for the wide, 2 leg byes"

    starc = innings.bowling_cards["a3"]
    print(f"Starc {starc.overs} ov, {starc.runs_conceded} runs, econ {starc.economy}")
    assert starc.runs_conceded == 14, "leg byes are charged to the team, not the bowler"

    rohit = innings.batting_cards["i0"]
    print(f"Rohit {rohit.runs} ({rohit.balls}b, {rohit.fours}x4, {rohit.sixes}x6) "
          f"SR {rohit.strike_rate}")
    assert (rohit.runs, rohit.balls, rohit.fours, rohit.sixes) == (13, 6, 1, 1)

    print("commentary:")
    for line in commentary.lines[:3]:
        print(f"  {line}")
    print(f"terse feed: {' | '.join(terse.lines[:4])}")
    assert terse.lines[1] == "0.2 1w", "the wide is rendered by the other generator"

    # --- a milestone fires exactly once ---------------------------------------
    for _ in range(6):
        match.record_ball(strike, non_strike, "a2", runs_off_bat=6)  # Maxwell's over
    assert not milestones.alerts, "49 is not a fifty"
    match.record_ball(strike, non_strike, "a3", runs_off_bat=6)
    match.record_ball(strike, non_strike, "a3", runs_off_bat=0)
    print(f"milestones: {milestones.alerts}")
    assert len(milestones.alerts) == 1 and "50" in milestones.alerts[0]
    assert innings.batting_cards["i0"].runs == 55

    # --- a wicket, credited to the bowler; a run-out, not ----------------------
    match.record_ball(strike, non_strike, "a3", dismissal=Dismissal.BOWLED)
    match.record_ball("i1", "i2", "a3", runs_off_bat=1, dismissal=Dismissal.RUN_OUT,
                      dismissed_id="i2")
    print(f"{innings.summary()} after two wickets")
    assert innings.wickets == 2
    assert innings.bowling_cards["a3"].wickets == 1, "run-outs are not the bowler's"
    assert innings.batting_cards["i0"].out is Dismissal.BOWLED

    # --- the scoreboard cache is what a million clients poll -------------------
    print(f"cached scoreboard: {board.snapshot} ({board.updates} updates)")
    assert board.updates == len(match.log), "one recompute per ball, reads are free"

    # --- second innings and the result ----------------------------------------
    match.end_innings()
    second = match.start_innings(aus, india)
    for _ in range(6):
        match.record_ball("a0", "a1", "i3", runs_off_bat=6)   # Bumrah's over
    for _ in range(3):
        match.record_ball("a0", "a1", "i2", runs_off_bat=4)   # Kohli's over
    print(f"chase: {second.summary()}, needed {innings.runs + 1}")
    assert second.runs == 48 and second.runs < innings.runs

    result = match.complete()
    print(f"result: {result}")
    assert result == f"{india.name} won by {innings.runs - second.runs} runs"

    # --- the state machine refuses play after the match is over ----------------
    try:
        match.record_ball("a0", "a1", "i2", runs_off_bat=1)
    except MatchNotLiveError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("no balls after COMPLETED")

    try:
        match.transition_to(MatchState.LIVE)
    except IllegalMatchTransitionError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("COMPLETED is terminal")

    # --- an unknown player never enters the log --------------------------------
    fresh = Match("m2", india, aus, OneDayFormat(), clock=lambda: next(ticks))
    fresh.start_innings(india, aus)
    try:
        fresh.record_ball("i0", "i1", "zz9", runs_off_bat=1)
    except UnknownPlayerError as exc:
        print(f"rejected: unknown player {exc}")
    else:  # pragma: no cover
        raise AssertionError("unknown bowler must be refused")
    assert fresh.log == [], "validation happens before the append"
    assert fresh.format.overs_per_innings == 50, "format is a strategy, not a constant"

    print(f"scorecard has {len(match.scorecard())} lines over {len(match.innings)} innings")
    print("all cricinfo invariants hold")


if __name__ == "__main__":
    demo()
