"""Extension 2 (Senior) — League night: handicaps and three-game series.

Tuesday night the alley is a league. Teams bowl a three-game series, each bowler carries a
handicap derived from the average they *entered the night with*, and the series is certified
afterwards — which is when averages move.

Three things make this harder than it looks:

1. **The handicap must be frozen at series start.** It is computed from a running average
   that the series itself is about to change. Recompute it per game and the same pinfall
   scores differently depending on when you ask, and game 1 retroactively reprices game 2.
   `Series` snapshots the handicap in its constructor and never looks at the member again.

2. **Certification is a lifecycle with exactly one legal transition.** An incomplete series
   cannot be certified; a certified one cannot be certified twice. Averages are a running
   sum, so a double-certify is not a harmless retry — it permanently inflates the record.

3. **Lanes certify concurrently.** Ten lanes finish within seconds of each other and all
   write into one league book. The compare-and-set on `Series.certified` and the read-modify-
   write on the member record have to happen under the same lock, or two threads that both
   see `certified is False` both post the pins.

`GameSession` and `Game` are used unchanged — a series is a *container of sessions*, not a new
kind of game, and the handicap never touches `ScoringRule`. Handicap is not scoring; it is
bookkeeping applied to a finished scratch score, and keeping it out of the rule is what lets
`score_card()` keep meaning "what the pins say".

Client contract delta: additive. `Series.scratch()` is exactly what `Game.total` already
returned; `Series.handicapped()` is the new number. Both are exposed, and the demo prints both,
because a bowler who is told only the handicapped figure will assume the machine is broken.

    python3 problems/bowling-alley/extension_2_league_night.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Sequence

from solution import BowlingError, Game, GameSession


class LeagueError(BowlingError):
    """A league bookkeeping rule was violated."""


# ---------------------------------------------------------------------------
# Handicap
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HandicapRule:
    """`percent` of the gap between `basis` and the bowler's average, truncated.

    A bowler with no established average bowls scratch: a handicap invented from one night's
    pins is a licence to sandbag, so the league makes them establish first.
    """

    basis: int = 220
    percent: float = 0.80
    establish_after: int = 12

    def handicap(self, games: int, pins: int) -> int:
        if games < self.establish_after:
            return 0
        average = pins // games
        return max(0, int((self.basis - average) * self.percent))


@dataclass(slots=True)
class Member:
    """A bowler's league record. Mutated only by `League.certify`, under the league lock."""

    name: str
    games: int = 0
    pins: int = 0

    @property
    def average(self) -> int | None:
        return self.pins // self.games if self.games else None


class SeriesState(Enum):
    OPEN = "open"
    CERTIFIED = "certified"


# ---------------------------------------------------------------------------
# A series
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Series:
    """One team's three games, with handicaps fixed at the moment it was opened."""

    team: str
    players: tuple[str, ...]
    handicaps: dict[str, int]
    sessions: list[GameSession]
    state: SeriesState = SeriesState.OPEN
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # -- play ---------------------------------------------------------------

    @property
    def current_session(self) -> GameSession | None:
        return next((s for s in self.sessions if not s.is_complete), None)

    @property
    def is_complete(self) -> bool:
        return all(s.is_complete for s in self.sessions)

    @property
    def game_number(self) -> int:
        """1-based index of the game in progress; `len(sessions) + 1` once finished."""
        for index, session in enumerate(self.sessions, start=1):
            if not session.is_complete:
                return index
        return len(self.sessions) + 1

    def roll(self, pins: int) -> None:
        session = self.current_session
        if session is None:
            raise LeagueError(f"{self.team}'s series is over")
        session.roll(pins)

    def _game_of(self, session: GameSession, player: str) -> Game:
        for game in session.games:
            if game.player == player:
                return game
        raise LeagueError(f"{player} is not on {self.team}")

    # -- numbers ------------------------------------------------------------

    def scratch(self, player: str) -> list[int]:
        return [self._game_of(s, player).total for s in self.sessions]

    def handicapped(self, player: str) -> list[int]:
        bonus = self.handicaps[player]
        return [total + bonus for total in self.scratch(player)]

    def team_totals(self) -> list[int]:
        return [
            sum(self.handicapped(p)[game] for p in self.players)
            for game in range(len(self.sessions))
        ]

    @property
    def team_series(self) -> int:
        return sum(self.team_totals())


def match_points(home: Series, away: Series) -> dict[str, float]:
    """One point per game won plus one for total pinfall; ties split. The usual league card."""
    points = {home.team: 0.0, away.team: 0.0}
    pairs = list(zip(home.team_totals(), away.team_totals()))
    pairs.append((home.team_series, away.team_series))
    for h, a in pairs:
        if h > a:
            points[home.team] += 1
        elif a > h:
            points[away.team] += 1
        else:
            points[home.team] += 0.5
            points[away.team] += 0.5
    return points


# ---------------------------------------------------------------------------
# The league book
# ---------------------------------------------------------------------------


class League:
    def __init__(self, rule: HandicapRule | None = None, series_length: int = 3) -> None:
        self.rule = rule or HandicapRule()
        self.series_length = series_length
        self.members: dict[str, Member] = {}
        self.games_recorded = 0
        self._lock = threading.Lock()

    def enroll(self, name: str, games: int = 0, pins: int = 0) -> Member:
        with self._lock:
            if name in self.members:
                raise LeagueError(f"{name} is already enrolled")
            self.members[name] = Member(name, games, pins)
            return self.members[name]

    def handicap_for(self, name: str) -> int:
        member = self.members[name]
        return self.rule.handicap(member.games, member.pins)

    def open_series(self, team: str, players: Sequence[str]) -> Series:
        """Snapshot the handicaps. This is the only moment they are read."""
        with self._lock:
            missing = [p for p in players if p not in self.members]
            if missing:
                raise LeagueError(f"not enrolled: {', '.join(missing)}")
            handicaps = {
                p: self.rule.handicap(self.members[p].games, self.members[p].pins)
                for p in players
            }
        return Series(
            team=team,
            players=tuple(players),
            handicaps=handicaps,
            sessions=[GameSession(players) for _ in range(self.series_length)],
        )

    def certify(self, series: Series) -> dict[str, int]:
        """Post the series to the book. Exactly once, all-or-nothing.

        The state check and the writes share one critical section. Checking `state` outside the
        lock and posting inside it would let two lanes both pass the check.
        """
        if not series.is_complete:
            raise LeagueError(f"{series.team}'s series is unfinished (game {series.game_number})")
        with self._lock:
            if series.state is SeriesState.CERTIFIED:
                raise LeagueError(f"{series.team}'s series is already certified")
            series.state = SeriesState.CERTIFIED
            new_averages: dict[str, int] = {}
            for player in series.players:
                member = self.members[player]
                member.games += len(series.sessions)
                member.pins += sum(series.scratch(player))
                self.games_recorded += len(series.sessions)
                new_averages[player] = member.average or 0
            return new_averages

    def standings(self) -> list[tuple[str, int | None, int]]:
        with self._lock:
            return sorted(
                ((m.name, m.average, self.rule.handicap(m.games, m.pins))
                 for m in self.members.values()),
                key=lambda row: -(row[1] or 0),
            )


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def feed(series: Series, scripts: dict[str, list[int]]) -> None:
    """Drive a whole series from per-bowler roll queues; the session picks whose ball it is."""
    while not series.is_complete:
        session = series.current_session
        assert session is not None
        series.roll(scripts[session.current_game.player].pop(0))


def main() -> None:
    league = League(HandicapRule(basis=220, percent=0.80, establish_after=12))
    # Entering averages: pins // games.
    league.enroll("Ada", games=30, pins=4500)    # 150
    league.enroll("Boyd", games=30, pins=6000)   # 200
    league.enroll("Cyd", games=30, pins=3600)    # 120
    league.enroll("Dot", games=30, pins=5400)    # 180
    league.enroll("Newt")                        # no established average

    print("== 1. Handicap is 80% of the gap to 220, and rookies bowl scratch ==")
    for name in ("Ada", "Boyd", "Cyd", "Dot", "Newt"):
        m = league.members[name]
        print(f"  {name:<5} avg {str(m.average):>4}  handicap {league.handicap_for(name):>3}")
    assert league.handicap_for("Ada") == 56, league.handicap_for("Ada")
    assert league.handicap_for("Boyd") == 16
    assert league.handicap_for("Newt") == 0, "an unestablished bowler gets no handicap"

    print("\n== 2. The handicap is frozen when the series opens ==")
    home = league.open_series("Alley Cats", ["Ada", "Boyd"])
    away = league.open_series("Split Ends", ["Cyd", "Dot"])
    assert home.handicaps == {"Ada": 56, "Boyd": 16}, home.handicaps
    assert away.handicaps == {"Cyd": 80, "Dot": 32}, away.handicaps

    scripts = {
        "Ada": [9, 0] * 30,    # 90 a game
        "Boyd": [7, 1] * 30,   # 80 a game
        "Cyd": [6, 2] * 30,    # 80 a game
        "Dot": [5, 3] * 30,    # 80 a game
    }
    # Bowl game one only, then look at what a naive recompute would have done.
    while home.game_number == 1:
        home.roll(scripts[home.current_session.current_game.player].pop(0))
    assert home.scratch("Ada")[0] == 90 and home.game_number == 2
    would_be = HandicapRule().handicap(30 + 1, 4500 + 90)  # avg drops 150 -> 148
    print(f"  after game 1 Ada's running average is {(4500 + 90) // 31}, "
          f"which would price her at {would_be}")
    print(f"  the series still says {home.handicaps['Ada']}")
    assert would_be == 57 and home.handicaps["Ada"] == 56, "a live handicap would move mid-series"

    feed(home, scripts)
    feed(away, scripts)

    print("\n== 3. Scratch and handicapped are both reported ==")
    for series in (home, away):
        for player in series.players:
            print(f"  {series.team:<11} {player:<5} scratch {series.scratch(player)} "
                  f"+{series.handicaps[player]:<3} -> {series.handicapped(player)}")
    assert home.scratch("Ada") == [90, 90, 90]
    assert home.handicapped("Ada") == [146, 146, 146], home.handicapped("Ada")
    assert home.team_totals() == [242, 242, 242], home.team_totals()
    assert away.team_totals() == [272, 272, 272], away.team_totals()

    print("\n== 4. Points: one a game plus one for the series ==")
    points = match_points(home, away)
    print(f"  {points}")
    assert points == {"Alley Cats": 0.0, "Split Ends": 4.0}, points
    scratch_winner = sum(sum(home.scratch(p)) for p in home.players)
    scratch_loser = sum(sum(away.scratch(p)) for p in away.players)
    print(f"  on raw pins it was {scratch_winner} to {scratch_loser} the other way")
    assert scratch_winner > scratch_loser, "the handicap is doing real work here"

    print("\n== 5. Certification is the only thing that moves an average ==")
    assert league.members["Ada"].games == 30, "playing does not post"
    updated = league.certify(home)
    print(f"  posted: {updated}")
    assert league.members["Ada"].games == 33 and league.members["Ada"].pins == 4770
    assert updated["Ada"] == 144, updated
    assert league.handicap_for("Ada") == 60, league.handicap_for("Ada")
    print(f"  Ada's handicap for next week: {league.handicap_for('Ada')} (was 56)")

    print("\n== 6. Unfinished cannot post; certified cannot post twice ==")
    unfinished = league.open_series("Gutter Snipes", ["Newt"])
    unfinished.roll(7)
    for label, series in (("unfinished", unfinished), ("already certified", home)):
        try:
            league.certify(series)
        except LeagueError as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{label} must be refused")

    print("\n== 7. Ten lanes certify at once ==")
    busy = League(HandicapRule(basis=220, percent=0.80, establish_after=1))
    for i in range(10):
        busy.enroll(f"bowler{i}", games=20, pins=20 * 150)
    series_list = [busy.open_series(f"team{i}", [f"bowler{i}"]) for i in range(10)]
    for s in series_list:
        feed(s, {s.players[0]: [9, 0] * 30})

    barrier = threading.Barrier(20)
    posted: list[str] = []
    rejected: list[str] = []
    lock = threading.Lock()

    def lane(series: Series) -> None:
        # Two lanes race to certify the *same* series - the desk and the scorer's tablet.
        barrier.wait()
        try:
            busy.certify(series)
            with lock:
                posted.append(series.team)
        except LeagueError:
            with lock:
                rejected.append(series.team)

    threads = [threading.Thread(target=lane, args=(s,)) for s in series_list for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  certified {len(posted)}, refused as duplicate {len(rejected)}")
    assert sorted(posted) == sorted(s.team for s in series_list), posted
    assert len(rejected) == 10, rejected
    assert busy.games_recorded == 30, busy.games_recorded
    for i in range(10):
        member = busy.members[f"bowler{i}"]
        assert member.games == 23 and member.pins == 20 * 150 + 270, member
    print(f"  league book: {busy.games_recorded} games, every record posted exactly once")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
