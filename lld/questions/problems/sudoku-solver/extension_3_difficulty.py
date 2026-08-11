"""Extension 3 (Staff): generating to a *difficulty*, and being honest about what that means.

The ask
-------
"Generate a puzzle a human would call MEDIUM." `PuzzleGenerator` cannot do this. Its
`Difficulty` enum is a clue count, and its own docstring concedes the point: givens are "a
crude proxy". A 30-clue puzzle can fall to naked singles alone; a 45-clue puzzle can need
techniques a newspaper would call fiendish. Clue count is a property of the grid; difficulty
is a claim about a person.

The tension (see extensions.md)
-------------------------------
Two contract terms pull against each other and against the budget.

  1. `generate(difficulty) -> Puzzle` promises a *unique* solution. Uniqueness is only
     provable by exhaustive search - `count_solutions(limit=2)`. The core runs that once per
     candidate hole, ~40 times per puzzle, and that is already the dominant cost.
  2. Rating a puzzle by technique requires running the human solver over it, which is a
     second full pass. Doing both per candidate hole multiplies the work.
  3. And the rating itself is not a fact. It is the verdict of one fixed technique set. Add
     an X-wing and puzzles get easier; a solver that only knows naked singles calls almost
     everything impossible.

Resolution
----------
Split the two claims and give them different epistemic status.

  * **Uniqueness stays a proof.** It is checked exhaustively, exactly as the core does, and
    never weakened. `RatedPuzzle.unique` is `True` because a search said so.
  * **Difficulty becomes a measured, attributed, falsifiable claim.** `RatedPuzzle.rating`
    carries the `rater` that produced it and the technique transcript that justifies it. A
    different rater is entitled to a different answer, and the type says so.
  * **The cost is paid once per puzzle, not per hole.** Digging still checks uniqueness per
    hole (unavoidable). Rating runs only on finished candidates, inside a
    `generate_rated(target, attempts)` loop that regenerates until a candidate rates at the
    target - a rejection sampler with a declared budget and a documented failure.
  * **Failure is explicit.** If the budget runs out, `generate_rated` raises
    `DifficultyNotReachedError` carrying every rating it actually saw, so the caller can see
    what the pipeline is capable of instead of getting a silently mislabelled puzzle.

Client-contract delta
---------------------
`RatedGenerator` composes `PuzzleGenerator` rather than subclassing it, because it cannot
honour `generate(difficulty) -> Puzzle`: that signature says "you will get a puzzle", and a
target-difficulty generator sometimes cannot deliver one. The new entry point is
`generate_rated(target: Rating, attempts: int) -> RatedPuzzle`, and `RatedPuzzle` is a
strictly richer value than `Puzzle` (it exposes `.puzzle` for anyone who wants the old one).
Preserved: uniqueness, given-preservation, and per-seed determinism. Weakened: nothing in
the old contract - the old one is still reachable and still means what it meant. Added: a
rating that is explicitly relative to a named rater, and a failure mode when a target cannot
be hit within budget.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum

from extension_2_hints import DEFAULT_TECHNIQUES, HumanSolver, Technique
from solution import (
    ConstraintPropagationSolver,
    Difficulty,
    DiggingStrategy,
    Grid,
    Puzzle,
    PuzzleGenerator,
    SudokuError,
    SymmetricDigging,
    Validator,
)


class Rating(Enum):
    """A claim about a solver, ordered by the hardest technique that solver had to reach for."""

    TRIVIAL = 1      # naked singles only
    GENTLE = 2       # hidden singles needed
    MODERATE = 3     # naked pairs needed
    TOUGH = 4        # pointing pairs needed
    BEYOND = 5       # the rater ran out of ideas; a search is required

    def __str__(self) -> str:
        return self.name.lower()


class DifficultyNotReachedError(SudokuError):
    """The rejection sampler exhausted its budget. Carries what it did see."""

    def __init__(self, target: Rating, seen: dict[Rating, int], attempts: int) -> None:
        histogram = ", ".join(f"{r}={n}" for r, n in sorted(seen.items(), key=lambda kv: kv[0].value))
        super().__init__(
            f"no {target} puzzle in {attempts} attempts; the pipeline produced {histogram}"
        )
        self.target = target
        self.seen = dict(seen)
        self.attempts = attempts


# ---------------------------------------------------------------------------
# The rating: measured, attributed, falsifiable
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RatingReport:
    """A difficulty claim that names who made it and shows its work."""

    rating: Rating
    rater: str
    steps: int
    histogram: tuple[tuple[str, int], ...]
    solved_by_rater: bool

    def __str__(self) -> str:
        used = ", ".join(f"{name} x{n}" for name, n in self.histogram) or "nothing"
        return f"{self.rating} (per {self.rater}: {self.steps} steps, {used})"


class TechniqueRater:
    """Rates a puzzle by the hardest technique a `HumanSolver` needed to finish it.

    The rater is a value, not a global: two raters with different technique sets are both
    correct, and a `RatingReport` records which one spoke.
    """

    _BY_DIFFICULTY = {1: Rating.TRIVIAL, 2: Rating.GENTLE, 3: Rating.MODERATE, 4: Rating.TOUGH}

    def __init__(self, name: str, techniques: tuple[Technique, ...] = DEFAULT_TECHNIQUES) -> None:
        self.name = name
        self._solver = HumanSolver(techniques)

    def rate(self, grid: Grid) -> RatingReport:
        transcript = self._solver.explain(grid)
        counts: dict[str, int] = {}
        for step in transcript.steps:
            counts[step.technique] = counts.get(step.technique, 0) + 1
        histogram = tuple(sorted(counts.items(), key=lambda kv: -kv[1]))
        if not transcript.solved:
            return RatingReport(Rating.BEYOND, self.name, len(transcript.steps), histogram, False)
        hardest = transcript.hardest
        level = self._BY_DIFFICULTY.get(hardest.difficulty, Rating.BEYOND) if hardest else Rating.TRIVIAL
        return RatingReport(level, self.name, len(transcript.steps), histogram, True)


@dataclass(frozen=True, slots=True)
class RatedPuzzle:
    """A `Puzzle` plus a proof (uniqueness) and a claim (difficulty). Note the asymmetry."""

    puzzle: Puzzle
    unique: bool
    report: RatingReport
    seed: int
    attempts: int

    @property
    def givens(self) -> Grid:
        return self.puzzle.givens

    @property
    def solution(self) -> Grid:
        return self.puzzle.solution

    @property
    def clue_count(self) -> int:
        return self.puzzle.clue_count

    @property
    def rating(self) -> Rating:
        return self.report.rating


# ---------------------------------------------------------------------------
# The generator: proof for uniqueness, rejection sampling for difficulty
# ---------------------------------------------------------------------------


class RatedGenerator:
    """Composes `PuzzleGenerator`; adds target-difficulty rejection sampling on top.

    Composition, not inheritance: `generate(difficulty) -> Puzzle` is a total function and
    `generate_rated(target)` is not, so widening the failure mode of an inherited method
    would break every existing caller. A new method with a new return type is the honest move.
    """

    def __init__(
        self,
        digging: DiggingStrategy | None = None,
        rater: TechniqueRater | None = None,
        clue_target: Difficulty = Difficulty.MEDIUM,
    ) -> None:
        self._digging = digging or SymmetricDigging()
        self._rater = rater or TechniqueRater("default (singles, pairs, pointing)")
        self._clue_target = clue_target

    def _one(self, seed: int) -> tuple[Puzzle, RatingReport]:
        generator = PuzzleGenerator(self._digging, random.Random(seed))
        puzzle = generator.generate(self._clue_target)
        return puzzle, self._rater.rate(puzzle.givens)

    def survey(self, seeds: range) -> dict[Rating, int]:
        """What this pipeline can actually produce. Run this before promising a target."""
        seen: dict[Rating, int] = {}
        for seed in seeds:
            _, report = self._one(seed)
            seen[report.rating] = seen.get(report.rating, 0) + 1
        return seen

    def generate_rated(self, target: Rating, seed: int = 0, attempts: int = 12) -> RatedPuzzle:
        """Regenerate until a candidate rates exactly `target`, or fail loudly.

        Uniqueness is proved on the accepted candidate by an exhaustive counted search - the
        expensive check that difficulty rating never replaces.
        """
        seen: dict[Rating, int] = {}
        for offset in range(attempts):
            used_seed = seed + offset
            puzzle, report = self._one(used_seed)
            seen[report.rating] = seen.get(report.rating, 0) + 1
            if report.rating is not target:
                continue
            unique = ConstraintPropagationSolver().count_solutions(puzzle.givens, limit=2) == 1
            if not unique:  # pragma: no cover - the core digger guarantees this
                raise SudokuError("the digger returned a non-unique puzzle")
            return RatedPuzzle(puzzle, unique, report, used_seed, offset + 1)
        raise DifficultyNotReachedError(target, seen, attempts)


def main() -> None:
    print("== extension 3: difficulty is a claim, uniqueness is a proof ==")

    print("\n-- clue count does not determine difficulty --")
    rater = TechniqueRater("default (singles, pairs, pointing)")
    rows = []
    for seed in range(6):
        puzzle = PuzzleGenerator(SymmetricDigging(), random.Random(seed)).generate(
            Difficulty.MEDIUM
        )
        report = rater.rate(puzzle.givens)
        rows.append((seed, puzzle.clue_count, report))
        print(f"  seed {seed}: {puzzle.clue_count} clues -> {report}")
    by_clues: dict[int, set[Rating]] = {}
    for _, clues, report in rows:
        by_clues.setdefault(clues, set()).add(report.rating)
    spread = [c for c, ratings in by_clues.items() if len(ratings) > 1]
    print(f"  clue counts that produced more than one rating: {sorted(spread)}")
    assert spread == [36], spread
    assert by_clues[36] == {Rating.TRIVIAL, Rating.GENTLE}, by_clues[36]

    print("\n-- clue count is a correlate, not a control --")
    surveys: dict[str, dict[Rating, int]] = {}
    for clue_target in (Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD):
        found = RatedGenerator(clue_target=clue_target).survey(range(8))
        surveys[clue_target.name] = found
        printable = {str(k): v for k, v in sorted(found.items(), key=lambda kv: kv[0].value)}
        print(f"  {clue_target.name:<6} ({clue_target.value} clues) x8 seeds -> {printable}")
    assert surveys["EASY"] == {Rating.TRIVIAL: 8}, surveys["EASY"]
    assert surveys["HARD"][Rating.TRIVIAL] == 2, (
        "even at 30 clues the digger sometimes hands you a puzzle solvable by naked singles"
    )
    assert len(surveys["HARD"]) == 4, "the harder clue target widens the rating spread"

    print("\n-- the proof half: uniqueness is exhaustively checked, always --")
    generator = RatedGenerator(clue_target=Difficulty.HARD)
    survey = surveys["HARD"]
    reachable = Rating.MODERATE
    assert survey[reachable] == 1, "MODERATE is rare here - exactly what rejection sampling is for"
    made = generator.generate_rated(reachable, seed=0, attempts=12)
    print(f"  asked for {reachable}: got {made.clue_count} clues on seed {made.seed} "
          f"after {made.attempts} attempt(s)")
    print(f"  report: {made.report}")
    assert made.unique is True
    checker = ConstraintPropagationSolver()
    assert checker.count_solutions(made.givens, limit=2) == 1
    assert Validator.is_solved(made.solution)
    assert checker.solve(made.givens) == made.solution
    assert made.rating is reachable
    for position in made.givens.positions():
        if made.givens[position]:
            assert made.solution[position] == made.givens[position], "givens must survive"

    print("\n-- the claim half: a different rater is entitled to a different answer --")
    weak = TechniqueRater("singles only", DEFAULT_TECHNIQUES[:1])
    strong = TechniqueRater("default (singles, pairs, pointing)")
    weak_report = weak.rate(made.givens)
    strong_report = strong.rate(made.givens)
    print(f"  {weak_report}")
    print(f"  {strong_report}")
    assert weak_report.rater == "singles only"
    assert strong_report.rater == "default (singles, pairs, pointing)"
    assert weak_report.rating.value >= strong_report.rating.value, (
        "fewer techniques can only make a puzzle look harder, never easier"
    )

    disagreements = 0
    for seed in range(8):
        candidate = PuzzleGenerator(SymmetricDigging(), random.Random(seed)).generate(
            Difficulty.HARD
        )
        if weak.rate(candidate.givens).rating is not strong.rate(candidate.givens).rating:
            disagreements += 1
    print(f"  the two raters disagree on {disagreements}/8 puzzles - "
          f"'difficulty' has no single value")
    assert disagreements == 5, disagreements

    print("\n-- rating is sound: the rater's own transcript never contradicts the solver --")
    truth = checker.solve(made.givens)
    transcript = HumanSolver().explain(made.givens)
    for step in transcript.steps:
        for position, digit in step.placements:
            assert truth[position] == digit, f"{step} placed a wrong digit"
        for position, digit in step.eliminations:
            assert truth[position] != digit, f"{step} eliminated a true digit"
    print(f"  {len(transcript.steps)} deductions checked, "
          f"solved_by_rater={made.report.solved_by_rater}")

    print("\n-- determinism: the same seed and target give byte-identical output --")
    again = RatedGenerator(clue_target=Difficulty.HARD).generate_rated(
        reachable, seed=0, attempts=12
    )
    print(f"  {made.givens.to_string()}")
    assert again.givens.to_string() == made.givens.to_string()
    assert again.seed == made.seed and again.rating is made.rating

    print("\n-- failure is loud and carries evidence --")
    impossible = Rating.TOUGH
    assert impossible not in survey, "TOUGH never appeared in the survey"
    try:
        RatedGenerator(clue_target=Difficulty.HARD).generate_rated(
            impossible, seed=0, attempts=6
        )
    except DifficultyNotReachedError as exc:
        print(f"  {type(exc).__name__}: {exc}")
        assert exc.target is impossible
        assert exc.attempts == 6
        assert sum(exc.seen.values()) == 6, exc.seen
        assert impossible not in exc.seen
    else:  # pragma: no cover - guard
        raise AssertionError(f"{impossible} should be unreachable for this pipeline")

    print("\n-- the old contract is untouched and still reachable --")
    plain: Puzzle = made.puzzle
    assert isinstance(plain, Puzzle)
    assert plain.clue_count == made.clue_count
    assert not issubclass(RatedGenerator, PuzzleGenerator), (
        "composition: generate_rated may fail where generate may not"
    )
    print(f"  RatedPuzzle.puzzle is a plain Puzzle with {plain.clue_count} clues; "
          f"PuzzleGenerator.generate is unchanged")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
