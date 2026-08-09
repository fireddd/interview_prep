"""Extension 3 — retrospective amendment of a published ball *(Staff)*.

The third umpire looks again: that six was a leg bye, that delivery was a no-ball, that catch was
not out. The ball happened minutes ago, its commentary line is on ten million phones, and the score
built on it is wrong. `solution.py` has no answer for this — `BallEvent` is frozen, `Innings.apply`
is a one-way fold with no inverse, `MilestoneWatcher` remembers what it announced so it can never
announce it twice, and `ScoreboardCache` holds one string with no notion of *which* score it is.

What this adds:

* `LiveFeed` — the scoring session. It owns an **append-only directive log** (start innings, ball,
  end innings, complete). Live play folds forward, exactly as today, one `record_ball` per ball.
* `Amendment` — appended, never an edit. The effective log is `directives + amendments` folded; the
  original instruction is still there and still readable. Applying one **rebuilds** the match by
  replaying the effective log into a fresh `Match`, which is what makes an inverse unnecessary:
  there is no undo, only a re-fold. Amendments are atomic — a bundle of changes commits or nothing
  does — and one that makes the rest of the match unplayable is refused with the log untouched.
* `PublicationLedger` — every score ever published, immutable, with the set of balls it rests on.

Client-contract delta, and it is not small:

1. **A ball's identity is its position in the directive log, not its over notation.** Calling a
   delivery a no-ball retroactively un-counts it, so every later ball in that over renumbers:
   what went out as "0.3" is now "0.2". Anything that stored `over_no.ball_in_over` as a key is
   broken; `ball_uid` is the stable name.
2. **A published score is a claim, not a fact.** `ScoreboardCache.snapshot` used to mean "the
   score". A `Bulletin` means: *at revision r, on the basis of balls B, our best knowledge was this*.
   Bulletins are never rewritten and never deleted. They are **superseded** — by a later bulletin
   that names them — and clients poll `since(revision)` to learn that what they cached is stale.
3. **Finality is a separate state from completion.** `MatchState.COMPLETED` no longer means the
   numbers are frozen; `settle()` does, and only after it are amendments refused.

The tension is named and resolved at the bottom of this docstring's companion in `extensions.md`;
in code, it shows up as `retractions`: the milestone watcher's memory cannot survive a rebuild, so
every announcement that is no longer true is republished as an explicit retraction rather than
quietly ceasing to exist.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any, Callable

from solution import (
    ColourCommentary,
    CommentaryFeed,
    CricketError,
    Dismissal,
    Extra,
    Match,
    MatchFormat,
    MilestoneWatcher,
    Player,
    Role,
    T20Format,
    Team,
)


class AmendmentError(CricketError):
    """Base class for corrections that cannot be made."""


class AmendmentTargetError(AmendmentError):
    """Named a ball that does not exist, or a field that may not be amended."""


class AmendmentWindowClosedError(AmendmentError):
    """The scorecard has been settled; the numbers are now history."""


class AmendmentRejectedError(AmendmentError):
    """Replaying the amended log fails, so the amendment is not applied at all."""


# Identity, bowler and the batters are amendable because late signals really do change them; the
# ball's *position* is not, because position is derived by the fold and must stay derived.
AMENDABLE = frozenset(
    {
        "striker_id",
        "non_striker_id",
        "bowler_id",
        "runs_off_bat",
        "extra",
        "extra_runs",
        "dismissal",
        "dismissed_id",
    }
)


# ---------------------------------------------------------------------------
# The append-only log
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Directive:
    """One scoring instruction. `ball_uid` is the stable identity of a delivery — 0 for the
    non-ball directives."""

    kind: str  # START | BALL | END | COMPLETE
    payload: tuple[tuple[str, Any], ...] = ()
    ball_uid: int = 0

    def as_kwargs(self) -> dict[str, Any]:
        return dict(self.payload)


@dataclass(frozen=True, slots=True)
class Change:
    ball_uid: int
    fields: tuple[tuple[str, Any], ...]

    def as_dict(self) -> dict[str, Any]:
        return dict(self.fields)


@dataclass(frozen=True, slots=True)
class Amendment:
    number: int
    changes: tuple[Change, ...]
    reason: str
    at: float

    @property
    def touched(self) -> frozenset[int]:
        return frozenset(c.ball_uid for c in self.changes)


# ---------------------------------------------------------------------------
# What "published" means
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bulletin:
    """An immutable claim. Never edited, never deleted — only superseded by a later one that says
    so, because you cannot unsay something already read by ten million people."""

    revision: int
    text: str
    basis: frozenset[int]
    at: float
    corrects: tuple[int, ...] = ()
    note: str = ""

    @property
    def is_correction(self) -> bool:
        return bool(self.corrects)


@dataclass(slots=True)
class PublicationLedger:
    bulletins: list[Bulletin] = field(default_factory=list)
    superseded: set[int] = field(default_factory=set)

    @property
    def current(self) -> Bulletin | None:
        return self.bulletins[-1] if self.bulletins else None

    @property
    def next_revision(self) -> int:
        return len(self.bulletins) + 1

    def publish(
        self,
        text: str,
        basis: frozenset[int],
        at: float,
        corrects: tuple[int, ...] = (),
        note: str = "",
    ) -> Bulletin:
        bulletin = Bulletin(self.next_revision, text, basis, at, corrects, note)
        self.bulletins.append(bulletin)
        return bulletin

    def supersede(self, touched: frozenset[int]) -> tuple[int, ...]:
        """Every bulletin that rests on an amended ball is now a claim we no longer stand behind.
        A bulletin whose basis excludes the amended ball was true then and stays true."""
        hit = tuple(
            b.revision
            for b in self.bulletins
            if b.revision not in self.superseded and b.basis & touched
        )
        self.superseded.update(hit)
        return hit

    def is_superseded(self, revision: int) -> bool:
        return revision in self.superseded

    def since(self, revision: int) -> list[Bulletin]:
        """What a client cached at `revision` has missed. This is the whole read API for a poller."""
        return [b for b in self.bulletins if b.revision > revision]


# ---------------------------------------------------------------------------
# The feed
# ---------------------------------------------------------------------------


class LiveFeed:
    """Composition over `Match`: the match stays the fold, the feed owns the log, the corrections
    and the publication history.

    Live play is the fast path — append one directive, one `record_ball`, one bulletin. Amendment is
    the slow path: rebuild a fresh `Match` by replaying the effective log, O(balls). That asymmetry
    is deliberate; corrections are rare and must never cost the hot path anything.
    """

    def __init__(self, match_id: str, home: Team, away: Team, fmt: MatchFormat) -> None:
        self._match_id, self._home, self._away, self._fmt = match_id, home, away, fmt
        self._directives: list[Directive] = []
        self._amendments: list[Amendment] = []
        self._next_uid = itertools.count(1)
        self._wall = itertools.count(1000.0)  # injected clock: no wall time, no sleeps
        self.ledger = PublicationLedger()
        self.retractions: list[str] = []
        self.settled = False
        self.match, self.commentary, self.milestones = self._build(self._directives)

    # -- reads --------------------------------------------------------------

    @property
    def basis(self) -> frozenset[int]:
        return frozenset(d.ball_uid for d in self._directives if d.kind == "BALL")

    @property
    def revisions(self) -> int:
        return len(self._amendments)

    def effective(self) -> list[Directive]:
        """The log as amended. The originals are still in `self._directives`; this is a view."""
        overrides: dict[int, dict[str, Any]] = {}
        for amendment in self._amendments:
            for change in amendment.changes:
                overrides.setdefault(change.ball_uid, {}).update(change.as_dict())
        out: list[Directive] = []
        for d in self._directives:
            patch = overrides.get(d.ball_uid) if d.kind == "BALL" else None
            if patch:
                out.append(Directive(d.kind, tuple({**d.as_kwargs(), **patch}.items()), d.ball_uid))
            else:
                out.append(d)
        return out

    def original(self, ball_uid: int) -> Directive:
        """What the scorer actually typed, still there after any number of corrections."""
        return next(d for d in self._directives if d.kind == "BALL" and d.ball_uid == ball_uid)

    def as_amended(self, ball_uid: int) -> Directive:
        return next(d for d in self.effective() if d.kind == "BALL" and d.ball_uid == ball_uid)

    def score_text(self) -> str:
        innings = self.match.innings[-1]
        return f"{innings.summary()} RR {innings.run_rate}"

    # -- live play ----------------------------------------------------------

    def start_innings(self, batting: Team, bowling: Team) -> None:
        self._directives.append(
            Directive("START", (("batting", batting.team_id), ("bowling", bowling.team_id)))
        )
        self.match.start_innings(batting, bowling)

    def ball(self, striker_id: str, non_striker_id: str, bowler_id: str, **kwargs: Any) -> Bulletin:
        uid = next(self._next_uid)
        payload: dict[str, Any] = {
            "striker_id": striker_id,
            "non_striker_id": non_striker_id,
            "bowler_id": bowler_id,
            **kwargs,
        }
        self.match.record_ball(**payload)  # raises before anything is appended
        self._directives.append(Directive("BALL", tuple(payload.items()), uid))
        return self.ledger.publish(self.score_text(), self.basis, next(self._wall))

    def end_innings(self) -> None:
        self._directives.append(Directive("END"))
        self.match.end_innings()

    def complete(self) -> str:
        self._directives.append(Directive("COMPLETE"))
        return self.match.complete()

    def settle(self) -> Bulletin:
        """Finality, as an act rather than a side effect of the match ending."""
        self.settled = True
        return self.ledger.publish(
            f"FINAL {self.score_text()}", self.basis, next(self._wall), note="settled"
        )

    # -- correction ---------------------------------------------------------

    def amend(self, changes: list[Change], reason: str) -> Bulletin:
        """Apply a bundle of corrections atomically and publish what they invalidate."""
        if self.settled:
            raise AmendmentWindowClosedError(f"{self._match_id} was settled; file a dispute instead")
        known = self.basis
        for change in changes:
            if change.ball_uid not in known:
                raise AmendmentTargetError(f"no ball {change.ball_uid}")
            bad = set(change.as_dict()) - AMENDABLE
            if bad:
                raise AmendmentTargetError(f"not amendable: {sorted(bad)}")

        candidate = Amendment(len(self._amendments) + 1, tuple(changes), reason, next(self._wall))
        trial = self._amendments + [candidate]
        try:
            rebuilt = self._build(self._effective_with(trial))
        except CricketError as exc:
            # Nothing is appended: an amendment that cannot be replayed never happened.
            raise AmendmentRejectedError(f"{reason!r} rejected: {exc}") from exc

        before = list(self.milestones.alerts)
        self._amendments.append(candidate)
        self.match, self.commentary, self.milestones = rebuilt

        lost = [line for line in before if line not in self.milestones.alerts]
        gained = [line for line in self.milestones.alerts if line not in before]
        for line in lost:
            self.retractions.append(f"RETRACTED r{candidate.number}: {line}")
        for line in gained:
            self.retractions.append(f"RESTATED r{candidate.number}: {line}")

        corrects = self.ledger.supersede(candidate.touched)
        note = f"{reason} (balls {sorted(candidate.touched)})"
        if lost or gained:
            note += f"; {len(lost)} retracted, {len(gained)} restated"
        return self.ledger.publish(
            self.score_text(), self.basis, next(self._wall), corrects=corrects, note=note
        )

    # -- rebuild ------------------------------------------------------------

    def _effective_with(self, amendments: list[Amendment]) -> list[Directive]:
        saved = self._amendments
        self._amendments = amendments
        try:
            return self.effective()
        finally:
            self._amendments = saved

    def _build(
        self, directives: list[Directive]
    ) -> tuple[Match, CommentaryFeed, MilestoneWatcher]:
        """A fresh fold from scratch. Positions, sequence numbers and every projection are derived
        again, which is why no projection needs an inverse."""
        ticks = itertools.count(1.0)
        match = Match(self._match_id, self._home, self._away, self._fmt, clock=lambda: next(ticks))
        commentary = CommentaryFeed(ColourCommentary(match.name_of))
        milestones = MilestoneWatcher(match.name_of)
        match.subscribe(commentary)
        match.subscribe(milestones)
        teams = {self._home.team_id: self._home, self._away.team_id: self._away}
        for d in directives:
            if d.kind == "START":
                kw = d.as_kwargs()
                match.start_innings(teams[kw["batting"]], teams[kw["bowling"]])
            elif d.kind == "BALL":
                match.record_ball(**d.as_kwargs())
            elif d.kind == "END":
                match.end_innings()
            elif d.kind == "COMPLETE":
                match.complete()
        return match, commentary, milestones


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _squad(team_id: str, name: str, names: list[str]) -> Team:
    roles = [Role.BATTER, Role.BATTER, Role.ALL_ROUNDER, Role.BOWLER]
    return Team(
        team_id,
        name,
        tuple(Player(f"{team_id}{i}", n, roles[i % 4]) for i, n in enumerate(names)),
    )


def _label(feed: LiveFeed, uid: int) -> str:
    ball = feed.match.log[uid - 1]
    return f"{ball.over_no}.{ball.ball_in_over}"


def main() -> None:
    india = _squad("i", "India", ["Rohit", "Gill", "Kohli", "Bumrah"])
    aus = _squad("a", "Australia", ["Head", "Smith", "Maxwell", "Starc"])
    feed = LiveFeed("m1", india, aus, T20Format())
    feed.start_innings(india, aus)

    # --- live play: fifteen balls, fifteen published bulletins -------------------
    for runs in (4, 6, 1, 0, 0, 2):
        feed.ball("i0", "i1", "a3", runs_off_bat=runs)
    for _ in range(6):
        feed.ball("i0", "i1", "a2", runs_off_bat=6)   # Maxwell disappears over the ropes
    feed.ball("i0", "i1", "a3", runs_off_bat=1)       # Rohit to fifty
    feed.ball("i0", "i1", "a3", runs_off_bat=0)
    feed.ball("i0", "i1", "a3", dismissal=Dismissal.CAUGHT)

    published = feed.ledger.current
    assert published is not None
    print(f"r{published.revision}: {published.text}")
    assert published.text == "India 50/1 (2.3 ov) RR 20.0"
    assert feed.milestones.alerts == ["Rohit reaches 50 off 13 balls"]
    assert len(feed.ledger.bulletins) == 15 and _label(feed, 3) == "0.3"

    # --- correction 1: the second ball was a no-ball, called two overs late -------
    correction = feed.amend(
        [Change(2, (("extra", Extra.NO_BALL),))], "front foot no-ball, ball 2"
    )
    print(f"r{correction.revision}: {correction.text} — {correction.note}")
    assert correction.text == "India 51/1 (2.2 ov) RR 21.86", "one penalty run, one fewer ball"
    assert correction.corrects == tuple(range(2, 16)), "bulletin 1 never rested on ball 2"
    assert not feed.ledger.is_superseded(1) and feed.ledger.is_superseded(2)

    # the delivery that went out as 0.3 is now 0.2: over notation is not identity
    print(f"ball 3 was published as 0.3, is now {_label(feed, 3)}")
    assert _label(feed, 3) == "0.2" and feed.match.log[1].is_legal_delivery is False
    assert feed.match.innings[0].legal_balls == 14
    assert feed.retractions == [
        "RETRACTED r1: Rohit reaches 50 off 13 balls",
        "RESTATED r1: Rohit reaches 50 off 12 balls",
    ], "the fifty stands; the sentence describing it does not"

    # --- correction 2: the seventh ball was leg byes, not a six -------------------
    # The team score does not move by a single run. A published claim is still false.
    before_text = feed.score_text()
    correction = feed.amend(
        [Change(7, (("runs_off_bat", 0), ("extra", Extra.LEG_BYE), ("extra_runs", 6)))],
        "signalled leg bye, ball 7",
    )
    print(f"r{correction.revision}: {correction.text} — {correction.note}")
    assert correction.text == before_text == "India 51/1 (2.2 ov) RR 21.86"
    assert feed.match.innings[0].batting_cards["i0"].runs == 44, "six runs leave Rohit's account"
    assert feed.match.innings[0].bowling_cards["a2"].runs_conceded == 30, "leg byes are not his"
    assert feed.milestones.alerts == [], "there was never a fifty"
    assert feed.retractions[-1] == "RETRACTED r2: Rohit reaches 50 off 12 balls"
    assert feed.ledger.current is not None and feed.ledger.current.corrects[-1] == 16, (
        "the previous correction rested on ball 7 too, so it is superseded in turn"
    )

    # --- correction 3: the review overturns the catch -----------------------------
    correction = feed.amend(
        [Change(15, (("dismissal", None), ("dismissed_id", None)))], "review: not out, ball 15"
    )
    print(f"r{correction.revision}: {correction.text} — {correction.note}")
    assert correction.text == "India 51/0 (2.2 ov) RR 21.86"
    assert feed.match.innings[0].wickets == 0
    assert feed.match.innings[0].batting_cards["i0"].out is None
    assert "OUT!" not in feed.commentary.lines[-1] and len(feed.commentary.lines) == 15

    # --- the original instructions are still on the log ---------------------------
    original = feed.original(2).as_kwargs()
    assert original["runs_off_bat"] == 6 and "extra" not in original, "amendments append, never edit"
    assert feed.as_amended(2).as_kwargs()["extra"] is Extra.NO_BALL
    assert feed.revisions == 3

    # --- an amendment that cannot be replayed is refused whole --------------------
    depth = len(feed.ledger.bulletins)
    try:
        feed.amend([Change(4, (("bowler_id", "zz9"),))], "typo in the bowler")
    except AmendmentRejectedError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an unreplayable amendment must not commit")
    assert feed.revisions == 3 and len(feed.ledger.bulletins) == depth
    assert feed.match.innings[0].runs == 51, "the live projection was never touched"

    try:
        feed.amend([Change(99, (("runs_off_bat", 1),))], "no such ball")
    except AmendmentTargetError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("unknown ball uid")

    try:
        feed.amend([Change(4, (("over_no", 3),))], "renumber it by hand")
    except AmendmentTargetError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("position is derived, never dictated")

    # --- what a client that cached revision 12 has to be told ---------------------
    missed = feed.ledger.since(12)
    corrections = [b for b in missed if b.is_correction]
    print(f"a client at r12 has missed {len(missed)} bulletins, {len(corrections)} of them "
          f"corrections; its cached score is superseded: {feed.ledger.is_superseded(12)}")
    assert len(corrections) == 3 and feed.ledger.is_superseded(12)
    assert not feed.ledger.is_superseded(1), "r1 rested only on ball 1 and is still true"

    # --- completion is not finality; settlement is --------------------------------
    feed.end_innings()
    feed.start_innings(aus, india)
    feed.ball("a0", "a1", "i3", runs_off_bat=6)
    result = feed.complete()
    print(f"result: {result}")
    assert result == "India won by 45 runs"

    late = feed.amend([Change(16, (("runs_off_bat", 4),))], "it was four, ball 16")
    print(f"r{late.revision}: {late.text} — amendable after COMPLETED")
    assert feed.match.innings[1].runs == 4 and feed.match.state.value == "COMPLETED"

    final = feed.settle()
    print(f"r{final.revision}: {final.text}")
    assert final.text == "FINAL Australia 4/0 (0.1 ov) RR 24.0"
    try:
        feed.amend([Change(1, (("runs_off_bat", 6),))], "one more look")
    except AmendmentWindowClosedError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("settled means settled")
    assert feed.revisions == 4

    print("extension 3 ok")


if __name__ == "__main__":
    main()
