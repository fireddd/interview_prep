"""Extension 2 (Senior): dependent subtasks with a best-of-attempts contest score.

What this adds
--------------
`solution.py` scores each group in isolation and offers exactly one global early-exit switch
(`ScoringPolicy.stop_after_group_failure`). Real IOI-style problems need something finer: subtask
"large" is a strict superset of "small", so if "small" failed there is no point spending a worker
on "large" — but subtask "special_case" is independent and must still run.

Three pieces of new state, all composed in front of existing seams:

* `SubtaskGraph` — a declared dependency DAG over group names, validated eagerly (unknown name,
  self-edge, cycle). It is a *separate object keyed by name*, not a field on `TestGroup`, because
  `TestGroup` is a frozen dataclass in `solution.py` and the same group tuple may be reused by a
  practice mirror of a contest problem with a different graph.

* `DependentSubtaskScoring` — a `ScoringPolicy` that consults the graph. It threads the
  dependency decision through the only channel the policy interface has: `score_group` is called
  once per group, in problem order, and a group whose prerequisite failed scores 0. It keeps
  per-evaluation state, so it is *not* shareable across concurrent submissions — the extension
  enforces that with an explicit ownership check rather than a comment.

* `ContestLedger` — a `JudgeListener` recording every attempt per (user, problem) and reporting
  best-score-so-far, first-accepted attempt index, and a penalty count. `Scoreboard` already
  keeps a best score; the ledger keeps the *history*, which is what a rejudge in extension 3
  needs and what a contest UI shows.

Client-contract delta
---------------------
* NEW: `SubtaskGraph(edges)` and `DependentSubtaskScoring(graph)`. A `JudgeService` built with the
  latter must not be shared with another `JudgeService`, and must run with `workers=1` per policy
  instance — `claim()`/`release()` make the violation an exception rather than a wrong score.
* NEW: `ContestLedger` is a `JudgeListener`; attach it like `Scoreboard`.
* UNCHANGED: `SubtaskScoring`, `AllOrNothingScoring`, `PerTestScoring`, `Judge`, `Problem`,
  `Scoreboard`. A problem with an empty graph scores exactly as `SubtaskScoring`.

Invariant interaction worth naming
----------------------------------
`Judge.evaluate` computes a group's verdict with `worst(...)` over its *tests*, independent of the
policy. A skipped-by-dependency group has run no tests, so `worst(())` would make its verdict
INTERNAL_ERROR — and an IE on a contestant's row means "the judge broke", which would be a lie.
So `DependencyAwareJudge` overrides the single `_run_group` hook and returns one synthetic
WRONG_ANSWER `TestResult` per skipped test, each naming the prerequisite that blocked it. The
group's verdict folds to WRONG_ANSWER, the submission's fold stays honest, and no sandbox run
happens.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from solution import (
    CPP,
    Checker,
    Judge,
    JudgeListener,
    JudgeService,
    Limits,
    Priority,
    Problem,
    ProblemConfigError,
    ProgramSpec,
    Scoreboard,
    SimulatedSandbox,
    Submission,
    SubtaskScoring,
    TestCase,
    TestGroup,
    TestResult,
    Verdict,
    worst,
)

# ---------------------------------------------------------------------------
# The dependency graph
# ---------------------------------------------------------------------------


class SubtaskGraph:
    """`{group_name: prerequisite_names}` over one problem's groups.

    Validated at construction, not at judging time: a problem setter who typos a group name should
    find out when the problem is loaded, not when the first contestant submits.
    """

    def __init__(self, problem: Problem, edges: dict[str, tuple[str, ...]] | None = None) -> None:
        names = [g.name for g in problem.groups]
        self._order = {name: index for index, name in enumerate(names)}
        if len(self._order) != len(names):
            raise ProblemConfigError(f"problem {problem.id!r} has duplicate group names")
        self._edges: dict[str, tuple[str, ...]] = {}
        for child, parents in (edges or {}).items():
            if child not in self._order:
                raise ProblemConfigError(f"unknown group {child!r} in dependency graph")
            for parent in parents:
                if parent not in self._order:
                    raise ProblemConfigError(f"unknown prerequisite {parent!r} for {child!r}")
                if parent == child:
                    raise ProblemConfigError(f"group {child!r} depends on itself")
                # A prerequisite declared *after* its dependant would need a second pass over the
                # groups; forbidding it keeps `Judge`'s single forward loop correct.
                if self._order[parent] >= self._order[child]:
                    raise ProblemConfigError(
                        f"prerequisite {parent!r} must be ordered before {child!r}")
            self._edges[child] = tuple(parents)
        self._check_acyclic()

    def _check_acyclic(self) -> None:
        # The ordering rule above already forbids cycles; assert it so a future loosening of that
        # rule cannot silently introduce one.
        for child, parents in self._edges.items():
            for parent in parents:
                if self._order[parent] >= self._order[child]:
                    raise ProblemConfigError(f"cycle through {child!r}")

    def prerequisites(self, group_name: str) -> tuple[str, ...]:
        return self._edges.get(group_name, ())

    def __len__(self) -> int:
        return len(self._edges)


SKIPPED_MESSAGE = "skipped: prerequisite subtask failed"


# ---------------------------------------------------------------------------
# The policy — per-evaluation state, with explicit ownership
# ---------------------------------------------------------------------------


class PolicyInUseError(RuntimeError):
    """A stateful policy was entered twice concurrently. Loud beats silently wrong."""


class DependentSubtaskScoring(SubtaskScoring):
    """All-or-nothing per group, plus: a group scores 0 if any prerequisite did not score full.

    Subclassing `SubtaskScoring` rather than `ScoringPolicy` is deliberate — the *scoring rule*
    inside a satisfied group is unchanged, and only the gate in front of it is new.
    """

    def __init__(self, graph: SubtaskGraph) -> None:
        self._graph = graph
        self._passed: set[str] = set()
        self._owner: int | None = None
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return "DependentSubtaskScoring"

    # -- ownership ---------------------------------------------------------
    def claim(self) -> None:
        with self._lock:
            me = threading.get_ident()
            if self._owner is not None and self._owner != me:
                raise PolicyInUseError(
                    "DependentSubtaskScoring carries per-submission state; give each concurrent "
                    "judging thread its own instance")
            self._owner = me
            self._passed = set()

    def release(self) -> None:
        with self._lock:
            self._owner = None

    # -- the gate ----------------------------------------------------------
    def blocked_by(self, group_name: str) -> tuple[str, ...]:
        return tuple(p for p in self._graph.prerequisites(group_name) if p not in self._passed)

    def score_group(self, group: TestGroup, results):
        if self.blocked_by(group.name):
            return 0
        points = super().score_group(group, results)
        if points == group.points:
            self._passed.add(group.name)
        return points


# ---------------------------------------------------------------------------
# The judge — one overridden hook
# ---------------------------------------------------------------------------


class DependencyAwareJudge(Judge):
    """Skips a group whose prerequisite failed, and says so in the results.

    A skipped group yields one synthetic `TestResult` carrying WRONG_ANSWER and an explanatory
    message rather than an empty tuple, because `worst(())` is INTERNAL_ERROR and an IE on the
    scoreboard means "the judge broke", which would be a lie.
    """

    def __init__(self, sandbox, default_checker: Checker | None = None) -> None:
        super().__init__(sandbox, default_checker)
        self.skipped_tests = 0
        self.executed_tests = 0
        self._active_policy = None

    def evaluate(self, submission: Submission, policy) -> Submission:
        # `Judge.evaluate` does not thread the policy down to `_run_group`, and this extension may
        # not edit it. Binding it for the duration of the call is the smallest honest fix; the
        # claim/release pair is what makes that binding safe under a worker pool.
        owned = isinstance(policy, DependentSubtaskScoring)
        if owned:
            policy.claim()
        self._active_policy = policy
        try:
            return super().evaluate(submission, policy)
        finally:
            self._active_policy = None
            if owned:
                policy.release()

    def _run_group(self, artifact, submission, group, limits, checker):
        policy = self._active_policy
        if isinstance(policy, DependentSubtaskScoring):
            blockers = policy.blocked_by(group.name)
            if blockers:
                self.skipped_tests += len(group.tests)
                return [TestResult(t.id, Verdict.WRONG_ANSWER, 0, 0,
                                   f"{SKIPPED_MESSAGE} ({', '.join(blockers)})")
                        for t in group.tests]
        results = super()._run_group(artifact, submission, group, limits, checker)
        self.executed_tests += len(results)
        return results


# ---------------------------------------------------------------------------
# The ledger — attempt history alongside Scoreboard's best-score
# ---------------------------------------------------------------------------


@dataclass
class Attempt:
    submission_id: str
    verdict: Verdict
    score: int
    executed_groups: int


@dataclass
class UserProblemRecord:
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def best(self) -> int:
        return max((a.score for a in self.attempts), default=0)

    @property
    def first_accepted_index(self) -> int | None:
        for index, attempt in enumerate(self.attempts, start=1):
            if attempt.verdict is Verdict.ACCEPTED:
                return index
        return None

    @property
    def penalty_attempts(self) -> int:
        """Failed attempts *before* the first accepted one. Attempts after solving are free —
        contestants resubmit for style and speed, and penalising that is just noise."""
        cut = self.first_accepted_index
        window = self.attempts[: cut - 1] if cut else self.attempts
        return sum(1 for a in window if a.verdict is not Verdict.ACCEPTED)


class ContestLedger(JudgeListener):
    """Full attempt history per (user, problem). Locked for the same reason `Scoreboard` is."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], UserProblemRecord] = {}
        self._lock = threading.Lock()

    def on_judged(self, submission: Submission) -> None:
        key = (submission.user, submission.problem.id)
        executed = sum(
            1 for g in submission.groups
            if g.tests and not all(t.message.startswith("skipped:") for t in g.tests)
        )
        with self._lock:
            record = self._records.setdefault(key, UserProblemRecord())
            record.attempts.append(Attempt(submission.id, submission.verdict or Verdict.INTERNAL_ERROR,
                                           submission.score, executed))

    def record(self, user: str, problem_id: str) -> UserProblemRecord:
        with self._lock:
            return self._records.get((user, problem_id), UserProblemRecord())


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _sum_of(stdin: str) -> str:
    return str(sum(int(token) for token in stdin.split()))


def _problem() -> Problem:
    def group(name: str, points: int, cases, sample: bool = False) -> TestGroup:
        return TestGroup(name, points, tuple(
            TestCase(f"{name}-{i}", stdin, expected, is_sample=sample)
            for i, (stdin, expected) in enumerate(cases)
        ))

    return Problem(
        "SUM", "Array Sum",
        groups=(
            group("small", 20, [("1 2", "3"), ("5 5", "10")], sample=True),
            group("medium", 30, [("10 20 30", "60"), ("7 8 9 10", "34")]),
            group("large", 50, [("100 200 300 400 500", "1500"), ("1 1 1 1 1 1 1 1", "8")]),
        ),
        limits=Limits(time_ms=100, memory_kb=65536),
    )


def _run(problem: Problem, policy, judge, source, programs, user="ana",
         listeners=()) -> Submission:
    service = JudgeService(judge, policy, listeners)
    submission = service.submit(problem, user, CPP, source, Priority.CONTEST)
    service.start(1)
    service.drain()
    result = service.wait_for(submission.id)
    service.shutdown()
    return result


def main() -> None:
    problem = _problem()
    programs = {
        "correct.cpp": ProgramSpec(behaviour=_sum_of),
        # Fails only the *first* subtask: gets small wrong, everything else right. Under an
        # independent-subtask policy it scores 80; under the dependency graph it scores 0.
        "small_bug.cpp": ProgramSpec(
            behaviour=lambda s: str(sum(map(int, s.split())) + (1 if len(s.split()) <= 2 else 0))),
        # Fails only "large": the classic "correct but too slow on the big inputs".
        "slow.cpp": ProgramSpec(behaviour=_sum_of,
                                runtime_ms=lambda s: 5 if len(s.split()) <= 4 else 500),
    }

    # --- 1. the graph validates eagerly ------------------------------------
    for bad, why in (
        ({"large": ("huge",)}, "unknown prerequisite"),
        ({"typo": ("small",)}, "unknown group"),
        ({"small": ("small",)}, "self-edge"),
        ({"small": ("large",)}, "prerequisite ordered after its dependant"),
    ):
        try:
            SubtaskGraph(problem, bad)
            raise AssertionError(f"graph {bad} should have been rejected ({why})")
        except ProblemConfigError as exc:
            print(f"graph rejects {why}: {exc}")

    graph = SubtaskGraph(problem, {"medium": ("small",), "large": ("medium",)})
    assert len(graph) == 2, len(graph)
    assert graph.prerequisites("large") == ("medium",), graph.prerequisites("large")
    assert graph.prerequisites("small") == ()

    # --- 2. the same submission, with and without the graph ----------------
    plain_judge = Judge(SimulatedSandbox(programs))
    plain = _run(problem, SubtaskScoring(), plain_judge, "small_bug.cpp", programs)
    assert plain.verdict is Verdict.PARTIAL and plain.score == 80, plain.score
    assert [g.points for g in plain.groups] == [0, 30, 50], [g.points for g in plain.groups]

    dep_judge = DependencyAwareJudge(SimulatedSandbox(programs))
    gated = _run(problem, DependentSubtaskScoring(graph), dep_judge, "small_bug.cpp", programs)
    assert gated.verdict is Verdict.WRONG_ANSWER, gated.verdict
    assert gated.score == 0, gated.score
    assert [g.points for g in gated.groups] == [0, 0, 0], [g.points for g in gated.groups]
    print(f"same submission: {plain.score}/100 under SubtaskScoring, {gated.score}/100 under the "
          f"dependency graph — 'large' is a superset of 'small', so passing it while failing "
          f"'small' is evidence of a lucky guess, not a solution")

    # --- 3. the skip is real compute saved, and it is labelled -------------
    assert dep_judge.executed_tests == 2, dep_judge.executed_tests
    assert dep_judge.skipped_tests == 4, dep_judge.skipped_tests
    skipped = [t for g in gated.groups for t in g.tests if t.message.startswith("skipped:")]
    assert len(skipped) == 4, len(skipped)
    assert skipped[0].message == f"{SKIPPED_MESSAGE} (small)", skipped[0].message
    assert skipped[-1].message == f"{SKIPPED_MESSAGE} (medium)", skipped[-1].message
    print(f"  {dep_judge.executed_tests} tests executed, {dep_judge.skipped_tests} skipped; "
          f"the last skip blames {skipped[-1].message.split('(')[1].rstrip(')')}, "
          f"not the root cause — each group reports its own unmet prerequisite")

    # --- 4. a skipped group is NOT an internal error -----------------------
    # `worst(())` is INTERNAL_ERROR by design in solution.py. Synthesising a WA-per-test keeps the
    # fold honest: the contestant sees a wrong answer, and the judge is not accused of breaking.
    assert worst(()) is Verdict.INTERNAL_ERROR
    assert all(g.verdict is Verdict.WRONG_ANSWER for g in gated.groups), \
        [g.verdict for g in gated.groups]
    assert gated.verdict is not Verdict.INTERNAL_ERROR
    print(f"  worst(()) is {worst(()).value}, but every skipped group reports "
          f"{gated.groups[-1].verdict.value} — a skip is not an outage")

    # --- 5. an independent branch still runs -------------------------------
    # Re-declare the graph so "large" hangs off "small" directly and "medium" is independent.
    forked = SubtaskGraph(problem, {"large": ("small",)})
    fork_judge = DependencyAwareJudge(SimulatedSandbox(programs))
    forked_run = _run(problem, DependentSubtaskScoring(forked), fork_judge, "small_bug.cpp",
                      programs)
    assert forked_run.score == 30, forked_run.score
    assert forked_run.verdict is Verdict.PARTIAL, forked_run.verdict
    assert fork_judge.executed_tests == 4, fork_judge.executed_tests
    assert fork_judge.skipped_tests == 2, fork_judge.skipped_tests
    print(f"  with 'medium' independent, the same submission scores {forked_run.score}: only the "
          f"'large' branch is cut ({fork_judge.skipped_tests} tests), the DAG is not a chain")

    # --- 6. failing a LATER group cuts nothing before it -------------------
    slow_judge = DependencyAwareJudge(SimulatedSandbox(programs))
    slow = _run(problem, DependentSubtaskScoring(graph), slow_judge, "slow.cpp", programs)
    assert slow.score == 50, slow.score
    assert slow.verdict is Verdict.PARTIAL, slow.verdict
    assert slow_judge.skipped_tests == 0, slow_judge.skipped_tests
    assert slow.groups[-1].verdict is Verdict.TIME_LIMIT_EXCEEDED, slow.groups[-1].verdict
    print(f"  slow.cpp scores {slow.score} with 0 skips: it satisfies every prerequisite and "
          f"simply loses the last subtask to {slow.groups[-1].verdict.value}")

    # --- 7. an empty graph is exactly SubtaskScoring -----------------------
    empty = SubtaskGraph(problem, {})
    neutral_judge = DependencyAwareJudge(SimulatedSandbox(programs))
    neutral = _run(problem, DependentSubtaskScoring(empty), neutral_judge, "small_bug.cpp",
                   programs)
    assert neutral.score == plain.score == 80, (neutral.score, plain.score)
    assert neutral_judge.skipped_tests == 0
    print(f"  an empty graph scores {neutral.score}, identical to SubtaskScoring — the extension "
          f"is opt-in per problem")

    # --- 8. the stateful policy refuses to be shared -----------------------
    shared = DependentSubtaskScoring(graph)
    shared.claim()
    error: Exception | None = None

    def other_thread() -> None:
        nonlocal error
        try:
            shared.claim()
        except PolicyInUseError as exc:
            error = exc

    thread = threading.Thread(target=other_thread)
    thread.start()
    thread.join()
    shared.release()
    assert isinstance(error, PolicyInUseError), error
    shared.claim()  # released, so a second thread may now take it
    shared.release()
    print(f"  concurrency: {type(error).__name__} — per-submission state means one policy "
          f"instance per judging thread, enforced not documented")

    # --- 9. the ledger records history, Scoreboard records only the best ---
    board, ledger = Scoreboard(), ContestLedger()
    service = JudgeService(DependencyAwareJudge(SimulatedSandbox(programs)),
                           DependentSubtaskScoring(graph), [board, ledger])
    service.start(1)
    for source in ("small_bug.cpp", "slow.cpp", "correct.cpp", "small_bug.cpp"):
        sub = service.submit(problem, "bo", CPP, source, Priority.CONTEST)
        service.drain()
        service.wait_for(sub.id)
    service.shutdown()

    record = ledger.record("bo", "SUM")
    assert [a.score for a in record.attempts] == [0, 50, 100, 0], [a.score for a in record.attempts]
    assert record.best == 100 == board.score("bo", "SUM"), (record.best, board.score("bo", "SUM"))
    assert record.first_accepted_index == 3, record.first_accepted_index
    assert record.penalty_attempts == 2, record.penalty_attempts
    print(f"ledger: 4 attempts {[a.score for a in record.attempts]}, best {record.best}, "
          f"solved on #{record.first_accepted_index}, {record.penalty_attempts} penalty attempts; "
          f"the resubmit after solving costs nothing")
    assert record.attempts[0].executed_groups == 1, record.attempts[0].executed_groups
    assert record.attempts[2].executed_groups == 3, record.attempts[2].executed_groups
    print(f"  the failing attempt executed {record.attempts[0].executed_groups} group, the "
          f"accepted one {record.attempts[2].executed_groups} — the ledger stores the compute, "
          f"which is what extension 3's rejudge has to reason about")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
