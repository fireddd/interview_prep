"""Extension 2 (Senior): an explaining solver that hints instead of answering.

What this adds
--------------
The core solver propagates naked and hidden singles silently: it mutates the model, appends
to an undo trail, and tells you nothing about *why* a digit went where it did. That is the
right design for search, and useless for a player who wants a nudge.

This extension adds a `HumanSolver` that carries a **candidate ledger** - an explicit
per-cell candidate set, maintained alongside `ConstraintModel`, that human techniques can
narrow without placing a digit. The ledger is new state, and it must stay coherent with the
model's three bitmasks, which is the whole difficulty:

  * `NakedSingle`  / `HiddenSingle`  - placements, mirroring the core's propagation.
  * `NakedPair`    / `PointingPair`  - *eliminations*: they place nothing but shrink the
                                        ledger, which the core model cannot represent at all.

Each technique returns a `Deduction` carrying the unit it fired in, the cells it touched and
a sentence a human can check. `HumanSolver.hint()` returns the single cheapest next
deduction; `HumanSolver.explain()` returns the full ordered transcript. The rating a puzzle
earns is the hardest technique its transcript needed.

Invariant interaction
---------------------
Two representations of "what can go here" now coexist. The ledger is a *subset* of
`ConstraintModel.candidates` - never a superset - because eliminations only ever remove.
`_check_coherent` asserts that containment after every step, and `HumanSolver` restores it
on every placement by clearing the placed cell and stripping the digit from its 20 peers.
When a technique's eliminations empty a cell, that is a contradiction and the solver stops
rather than guessing: unlike the search, a human solver has no backtracking to fall back on.

Client-contract delta
---------------------
Additive; nothing in `solution.py` changes. `HumanSolver` is deliberately NOT a
`SolverStrategy`: it cannot solve every puzzle, so it cannot honour `solve() -> Grid`.
Instead it offers `hint`, `explain` and `rate`, all of which may report "stuck". New
guarantee: every digit in a returned transcript is also the digit the real solver produces -
the explanation is sound, checked here against `ConstraintPropagationSolver`. New failure
mode: `Stuck`, returned as a value, not raised, because being stuck is the normal outcome on
a hard puzzle and callers must handle it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    BOX,
    SIZE,
    ConstraintModel,
    ConstraintPropagationSolver,
    Grid,
    Position,
    SudokuError,
    Validator,
    digits_in,
)

EASY = "53..7....6..195....98....6.8...6...34..8.3..17...2...6.6....28....419..5....8..79"
GENTLE = "..3.2.6..9..3.5..1..18.64....81.29..7.......8..67.82....26.95..8..2.3..9..5.1.3.."
HARD = "....7..2.8.......6.1.2.5...9.54....8.........3....85.1...3.2.8.4.......9.7..6...."


# ---------------------------------------------------------------------------
# What a deduction is
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Deduction:
    """One human-checkable step. `placements` may be empty; `eliminations` may be empty."""

    technique: str
    difficulty: int
    unit: str
    reason: str
    placements: tuple[tuple[Position, int], ...] = ()
    eliminations: tuple[tuple[Position, int], ...] = ()

    def __str__(self) -> str:
        if self.placements:
            what = ", ".join(f"{p} = {d}" for p, d in self.placements)
        else:
            what = "remove " + ", ".join(f"{d} from {p}" for p, d in self.eliminations)
        return f"[{self.technique}] {what}  ({self.reason})"


@dataclass(frozen=True, slots=True)
class Stuck:
    """Returned, not raised: a human solver running out of ideas is an ordinary outcome."""

    remaining: int

    def __str__(self) -> str:
        return f"stuck with {self.remaining} cells empty"


class LedgerContradiction(SudokuError):
    """Eliminations emptied a cell. The puzzle (or a technique) is wrong; do not guess."""


# ---------------------------------------------------------------------------
# The new state: a candidate ledger that shadows the bitmask model
# ---------------------------------------------------------------------------


class CandidateLedger:
    """Per-cell candidate masks that techniques may narrow without placing anything.

    `ConstraintModel` can only answer "what is not yet used in these three units". A human
    marks up pencil marks that are strictly tighter than that, and the whole point of naked
    pairs and pointing pairs is to produce exactly such a tightening. So the ledger is
    genuinely new state - it cannot be derived from the model once eliminations begin.
    """

    __slots__ = ("_masks",)

    def __init__(self, model: ConstraintModel) -> None:
        self._masks: dict[Position, int] = {}
        for position in model.grid.positions():
            if model.grid[position] == 0:
                self._masks[position] = model.candidates(position)

    def __contains__(self, position: object) -> bool:
        return position in self._masks

    def mask(self, position: Position) -> int:
        return self._masks.get(position, 0)

    def digits(self, position: Position) -> list[int]:
        return list(digits_in(self.mask(position)))

    def open_cells(self) -> list[Position]:
        return sorted(self._masks)

    def eliminate(self, position: Position, digit: int) -> bool:
        """Remove one candidate. Returns True if it was actually there."""
        bit = 1 << (digit - 1)
        current = self._masks.get(position, 0)
        if not current & bit:
            return False
        remaining = current ^ bit
        if remaining == 0:
            raise LedgerContradiction(f"{position} has no candidates left")
        self._masks[position] = remaining
        return True

    def close(self, position: Position) -> None:
        self._masks.pop(position, None)


def peers_of(position: Position) -> list[Position]:
    peers: set[Position] = set()
    for i in range(SIZE):
        peers.add(Position(position.row, i))
        peers.add(Position(i, position.col))
    top, left = (position.row // BOX) * BOX, (position.col // BOX) * BOX
    for dr in range(BOX):
        for dc in range(BOX):
            peers.add(Position(top + dr, left + dc))
    peers.discard(position)
    return sorted(peers)


# ---------------------------------------------------------------------------
# Techniques
# ---------------------------------------------------------------------------


class Technique:
    """A named rule that inspects the ledger and proposes one deduction."""

    name = "technique"
    difficulty = 0

    def find(self, ledger: CandidateLedger, grid: Grid) -> Deduction | None:
        raise NotImplementedError


class NakedSingle(Technique):
    name, difficulty = "naked single", 1

    def find(self, ledger: CandidateLedger, grid: Grid) -> Deduction | None:
        for position in ledger.open_cells():
            mask = ledger.mask(position)
            if mask.bit_count() == 1:
                digit = next(digits_in(mask))
                return Deduction(
                    self.name, self.difficulty, str(position),
                    f"{position} has only one candidate left",
                    placements=((position, digit),),
                )
        return None


class HiddenSingle(Technique):
    name, difficulty = "hidden single", 2

    def find(self, ledger: CandidateLedger, grid: Grid) -> Deduction | None:
        for unit_name, unit in Validator.units():
            open_cells = [p for p in unit if p in ledger]
            for digit in range(1, SIZE + 1):
                bit = 1 << (digit - 1)
                homes = [p for p in open_cells if ledger.mask(p) & bit]
                if len(homes) == 1 and ledger.mask(homes[0]).bit_count() > 1:
                    return Deduction(
                        self.name, self.difficulty, unit_name,
                        f"{digit} fits only at {homes[0]} in {unit_name}",
                        placements=((homes[0], digit),),
                    )
        return None


class NakedPair(Technique):
    """Two cells in a unit sharing the same two candidates own them; peers lose both."""

    name, difficulty = "naked pair", 3

    def find(self, ledger: CandidateLedger, grid: Grid) -> Deduction | None:
        for unit_name, unit in Validator.units():
            open_cells = [p for p in unit if p in ledger]
            for i, a in enumerate(open_cells):
                mask = ledger.mask(a)
                if mask.bit_count() != 2:
                    continue
                for b in open_cells[i + 1:]:
                    if ledger.mask(b) != mask:
                        continue
                    removals = tuple(
                        (p, d)
                        for p in open_cells if p not in (a, b)
                        for d in digits_in(mask)
                        if ledger.mask(p) & (1 << (d - 1))
                    )
                    if removals:
                        pair = ", ".join(str(d) for d in digits_in(mask))
                        return Deduction(
                            self.name, self.difficulty, unit_name,
                            f"{a} and {b} in {unit_name} take {pair} between them",
                            eliminations=removals,
                        )
        return None


class PointingPair(Technique):
    """A digit confined to one row/column inside a box is barred from the rest of that line."""

    name, difficulty = "pointing pair", 4

    def find(self, ledger: CandidateLedger, grid: Grid) -> Deduction | None:
        for box in range(SIZE):
            top, left = (box // BOX) * BOX, (box % BOX) * BOX
            cells = [Position(top + dr, left + dc) for dr in range(BOX) for dc in range(BOX)]
            open_cells = [p for p in cells if p in ledger]
            for digit in range(1, SIZE + 1):
                bit = 1 << (digit - 1)
                homes = [p for p in open_cells if ledger.mask(p) & bit]
                if len(homes) < 2:
                    continue
                for axis, line in (("row", homes[0].row), ("col", homes[0].col)):
                    same = all(getattr(p, axis) == line for p in homes)
                    if not same:
                        continue
                    if axis == "row":
                        others = [Position(line, c) for c in range(SIZE)]
                    else:
                        others = [Position(r, line) for r in range(SIZE)]
                    removals = tuple(
                        (p, digit) for p in others
                        if p in ledger and p not in homes and ledger.mask(p) & bit
                    )
                    if removals:
                        where = ", ".join(str(p) for p in homes)
                        return Deduction(
                            self.name, self.difficulty, f"box {box + 1}",
                            f"in box {box + 1}, {digit} only fits at {where}, "
                            f"all in {axis} {line + 1}",
                            eliminations=removals,
                        )
        return None


DEFAULT_TECHNIQUES: tuple[Technique, ...] = (
    NakedSingle(), HiddenSingle(), NakedPair(), PointingPair(),
)


# ---------------------------------------------------------------------------
# The explaining solver
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Transcript:
    steps: list[Deduction] = field(default_factory=list)
    outcome: Grid | Stuck | None = None

    @property
    def hardest(self) -> Deduction | None:
        return max(self.steps, key=lambda s: s.difficulty, default=None)

    @property
    def solved(self) -> bool:
        return isinstance(self.outcome, Grid)


class HumanSolver:
    """Applies techniques cheapest-first and records why each digit went where it did.

    Composition, not inheritance: it owns a `ConstraintModel` (for legality) and a
    `CandidateLedger` (for pencil marks) and keeps them in step. It is not a
    `SolverStrategy` - see the module docstring.
    """

    def __init__(self, techniques: tuple[Technique, ...] = DEFAULT_TECHNIQUES) -> None:
        self._techniques = tuple(sorted(techniques, key=lambda t: t.difficulty))

    # -- ledger/model coherence --------------------------------------------

    @staticmethod
    def _check_coherent(model: ConstraintModel, ledger: CandidateLedger) -> None:
        for position in ledger.open_cells():
            available = model.candidates(position)
            assert ledger.mask(position) & ~available == 0, (
                f"ledger for {position} claims a digit the model forbids"
            )

    @staticmethod
    def _apply(model: ConstraintModel, ledger: CandidateLedger, deduction: Deduction) -> None:
        for position, digit in deduction.placements:
            model.place(position, digit)
            ledger.close(position)
            for peer in peers_of(position):
                if peer in ledger:
                    ledger.eliminate(peer, digit)
        for position, digit in deduction.eliminations:
            ledger.eliminate(position, digit)

    # -- public API ---------------------------------------------------------

    def hint(self, grid: Grid) -> Deduction | Stuck:
        """The single cheapest next step, without changing the caller's grid."""
        working = grid.copy()
        model = ConstraintModel(working)
        ledger = CandidateLedger(model)
        for technique in self._techniques:
            found = technique.find(ledger, working)
            if found is not None:
                return found
        return Stuck(sum(1 for _ in working.empties()))

    def explain(self, grid: Grid, max_steps: int = 400) -> Transcript:
        """Solve as far as the techniques reach, recording every deduction on the way."""
        working = grid.copy()
        model = ConstraintModel(working)
        ledger = CandidateLedger(model)
        transcript = Transcript()
        for _ in range(max_steps):
            if working.is_complete:
                break
            deduction = None
            for technique in self._techniques:
                deduction = technique.find(ledger, working)
                if deduction is not None:
                    break
            if deduction is None:
                break
            self._apply(model, ledger, deduction)
            self._check_coherent(model, ledger)
            transcript.steps.append(deduction)
        transcript.outcome = (
            working if working.is_complete else Stuck(sum(1 for _ in working.empties()))
        )
        return transcript

    def rate(self, grid: Grid) -> str:
        """The hardest technique the transcript needed, or 'needs search' if it stalls."""
        transcript = self.explain(grid)
        if not transcript.solved:
            return "needs search"
        hardest = transcript.hardest
        return hardest.technique if hardest else "already solved"


def main() -> None:
    print("== extension 2: deductions with reasons, not just answers ==")
    solver = HumanSolver()

    print("\n-- a hint is one step, and it does not touch the caller's grid --")
    easy = Grid.parse(EASY)
    before = easy.to_string()
    first = solver.hint(easy)
    print(f"  {first}")
    assert isinstance(first, Deduction)
    assert first.technique == "naked single"
    assert first.placements == ((Position(4, 4), 5),), first.placements
    assert easy.to_string() == before, "hint must be side-effect free"

    print("\n-- the full transcript solves the easy puzzle and agrees with the real solver --")
    transcript = solver.explain(easy)
    truth = ConstraintPropagationSolver().solve(easy)
    assert transcript.solved, transcript.outcome
    assert transcript.outcome == truth, "an explanation that disagrees with the solver is a lie"
    assert Validator.is_solved(transcript.outcome)
    print(f"  {len(transcript.steps)} deductions, all placements checked against the solver")
    for step in transcript.steps:
        for position, digit in step.placements:
            assert truth[position] == digit, f"{step} contradicts the solution"
    assert len(transcript.steps) == 51, len(transcript.steps)
    for step in transcript.steps[:3]:
        print(f"    {step}")

    counts: dict[str, int] = {}
    for step in transcript.steps:
        counts[step.technique] = counts.get(step.technique, 0) + 1
    print(f"  technique histogram: {counts}")
    assert counts == {"naked single": 51}, counts
    assert solver.rate(easy) == "naked single", solver.rate(easy)

    print("\n-- cheapest-first means easy puzzles never reach the expensive techniques --")
    gentle = Grid.parse(GENTLE)
    gentle_run = solver.explain(gentle)
    eliminating = [s for s in gentle_run.steps if not s.placements]
    print(f"  {len(gentle_run.steps)} steps, {len(eliminating)} of them pure eliminations")
    assert gentle_run.solved
    assert gentle_run.outcome == ConstraintPropagationSolver().solve(gentle)
    assert len(gentle_run.steps) == 49, len(gentle_run.steps)
    assert eliminating == [], "naked singles alone finish this one; pairs never get a turn"

    print("\n-- naked pair fires on a hand-built unit --")
    #  Row 1 columns 1 and 2 can only hold 1 or 2, so no other cell in row 1 may.
    crafted = Grid.parse(
        "....34567"
        "1........"
        "2........"
        "........."
        "........."
        "........."
        "........."
        "........."
        "........."
    )
    model = ConstraintModel(crafted)
    ledger = CandidateLedger(model)
    print(f"  r1c1 candidates={ledger.digits(Position(0, 0))} "
          f"r1c2 candidates={ledger.digits(Position(0, 1))} "
          f"r1c4 candidates={ledger.digits(Position(0, 3))}")
    assert ledger.digits(Position(0, 0)) == [8, 9], ledger.digits(Position(0, 0))
    assert ledger.digits(Position(0, 1)) == [8, 9]
    pair = NakedPair().find(ledger, crafted)
    assert pair is not None and pair.technique == "naked pair"
    print(f"  {pair}")
    assert (Position(0, 2), 8) in pair.eliminations
    assert (Position(0, 2), 9) in pair.eliminations
    assert all(p not in (Position(0, 0), Position(0, 1)) for p, _ in pair.eliminations)

    print("\n-- pointing pair fires and the ledger stays a subset of the model --")
    pointing_found = None
    for text in (GENTLE, EASY, HARD):
        probe = Grid.parse(text)
        probe_model = ConstraintModel(probe)
        probe_ledger = CandidateLedger(probe_model)
        pointing_found = PointingPair().find(probe_ledger, probe)
        if pointing_found is not None:
            break
    assert pointing_found is not None, "pointing pairs exist in at least one sample puzzle"
    print(f"  {pointing_found}")
    assert pointing_found.eliminations, "an elimination technique must eliminate something"

    print("\n-- the ledger narrows below the model, which is the point --")
    narrow_model = ConstraintModel(Grid.parse(GENTLE))
    narrow_ledger = CandidateLedger(narrow_model)
    target, digit = pointing_found.eliminations[0]
    baseline = ConstraintModel(Grid.parse(GENTLE)).candidates(target)
    same = CandidateLedger(ConstraintModel(Grid.parse(GENTLE)))
    same.eliminate(target, digit)
    print(f"  {target}: model says {sorted(digits_in(baseline))}, "
          f"ledger after one elimination says {same.digits(target)}")
    assert same.mask(target) & ~baseline == 0, "ledger must stay a subset of the model"
    assert same.mask(target) != baseline, "and a strict subset once a technique fires"
    HumanSolver._check_coherent(narrow_model, narrow_ledger)

    print("\n-- emptying a cell is a contradiction, not a guess --")
    doomed = CandidateLedger(ConstraintModel(Grid.parse(GENTLE)))
    victim = Position(0, 0)
    remaining = doomed.digits(victim)
    print(f"  draining {victim}, candidates {remaining}")
    try:
        for d in remaining:
            doomed.eliminate(victim, d)
    except LedgerContradiction as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - guard
        raise AssertionError("draining a cell must raise")
    assert doomed.digits(victim) == [remaining[-1]], "the last candidate survives the refusal"

    print("\n-- honest limits: the hard puzzle defeats these four techniques --")
    hard = Grid.parse(HARD)
    hard_run = solver.explain(hard)
    hard_counts: dict[str, int] = {}
    for step in hard_run.steps:
        hard_counts[step.technique] = hard_counts.get(step.technique, 0) + 1
    for step in hard_run.steps:
        print(f"    {step}")
    print(f"  {len(hard_run.steps)} deductions {hard_counts}, then: {hard_run.outcome}")
    assert hard_counts == {"pointing pair": 4, "naked single": 1, "hidden single": 1}, hard_counts
    assert sum(1 for s in hard_run.steps if not s.placements) == 4, (
        "here the elimination techniques do the real work - they place nothing"
    )
    assert not hard_run.solved, "HARD is not human-solvable with singles and pairs alone"
    assert isinstance(hard_run.outcome, Stuck)
    assert hard_run.outcome.remaining == 57, hard_run.outcome.remaining
    assert solver.rate(hard) == "needs search"

    hard_truth = ConstraintPropagationSolver().solve(hard)
    for step in hard_run.steps:
        for position, d in step.placements:
            assert hard_truth[position] == d, f"{step} placed a wrong digit"
        for position, d in step.eliminations:
            assert hard_truth[position] != d, f"{step} eliminated the true digit"
    print("  every placement matches the solver and no elimination removed a true digit")

    hard_hint = solver.hint(hard)
    print(f"  a hint is still available: {hard_hint}")
    assert isinstance(hard_hint, Deduction)
    assert hard_hint.technique == "pointing pair"
    assert hard_hint.eliminations == (
        (Position(0, 0), 6), (Position(0, 1), 6), (Position(0, 2), 6),
    ), hard_hint.eliminations

    print("\n-- HumanSolver deliberately is not a SolverStrategy --")
    assert not hasattr(HumanSolver, "solve"), "no solve(): it cannot promise a grid"
    print("  no solve() method: 'stuck' is a value callers must handle, not an exception")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
