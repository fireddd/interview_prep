"""Online Coding Judge — submission lifecycle, a sandbox seam, per-test verdicts, worker dispatch.

Central abstraction: `Sandbox.run(...) -> ExecutionResult`, the single seam behind which untrusted
code would execute. Everything above it — the submission state machine, the checker, the scoring
policy, the priority queue and the worker pool — is pure orchestration and is fully testable
against a scripted sandbox.

SAFETY NOTE: this file NEVER executes untrusted code — no exec, no eval, no subprocess.
`SimulatedSandbox` replays a `ProgramSpec` written by the test author, so a submission's behaviour
is data owned by this module, not code the judge evaluates. A production implementation of the
same interface needs namespaces, seccomp-bpf, cgroup memory caps, setrlimit and an empty network
namespace; the `Sandbox` docstring carries the full checklist, and it is the one part of this
problem you should not improvise.

Patterns: Strategy (Checker, ScoringPolicy, SubmissionLimiter), Decorator (CachingSandbox), State
machine (SubmissionStatus._LEGAL), Producer/Consumer (SubmissionQueue + JudgeWorker), Observer
(JudgeListener), Facade (JudgeService).
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class JudgeError(Exception):
    """Base class for judge-side failures — never for a contestant's program failing."""


class UnknownSubmissionError(JudgeError):
    """No submission with that id."""


class IllegalStatusError(JudgeError):
    """The submission lifecycle does not permit this move."""

    def __init__(self, submission_id: str, current: "SubmissionStatus",
                 target: "SubmissionStatus") -> None:
        super().__init__(f"{submission_id}: cannot move {current.name} -> {target.name}")
        self.current = current
        self.target = target


class ProblemConfigError(JudgeError):
    """A problem was defined with no tests, or with a group carrying no points."""


class SubmissionThrottledError(JudgeError):
    """The submitter is over their per-problem budget. Carries the wait so the UI can count down."""

    def __init__(self, user: str, problem_id: str, retry_after: float, reason: str) -> None:
        super().__init__(f"{user} throttled on {problem_id}: {reason}; "
                         f"retry in {retry_after:.1f}s")
        self.user = user
        self.problem_id = problem_id
        self.retry_after = retry_after


class SandboxError(JudgeError):
    """The sandbox itself failed — infrastructure, not the submission's fault. This distinction
    matters: an infrastructure failure must be re-queued, not scored as a runtime error."""


# ---------------------------------------------------------------------------
# Closed sets
# ---------------------------------------------------------------------------


class Verdict(Enum):
    """What a test, a group or a whole submission earned.

    The order of the members is the *severity* order used when folding per-test verdicts into a
    submission verdict: compile error beats everything, and accepted only survives if nothing else
    happened.
    """

    COMPILE_ERROR = "CE"
    INTERNAL_ERROR = "IE"
    RUNTIME_ERROR = "RE"
    MEMORY_LIMIT_EXCEEDED = "MLE"
    TIME_LIMIT_EXCEEDED = "TLE"
    WRONG_ANSWER = "WA"
    PARTIAL = "PA"
    ACCEPTED = "AC"

    @property
    def is_accepted(self) -> bool:
        return self is Verdict.ACCEPTED


_SEVERITY = {verdict: index for index, verdict in enumerate(Verdict)}


def worst(verdicts: Iterable[Verdict]) -> Verdict:
    """Fold per-test verdicts into one. Empty means nothing ran, which is an internal error."""
    collected = list(verdicts)
    if not collected:
        return Verdict.INTERNAL_ERROR
    return min(collected, key=lambda v: _SEVERITY[v])


class SubmissionStatus(Enum):
    QUEUED = "QUEUED"
    COMPILING = "COMPILING"
    RUNNING = "RUNNING"
    JUDGED = "JUDGED"
    CANCELLED = "CANCELLED"

    @property
    def is_terminal(self) -> bool:
        return self in (SubmissionStatus.JUDGED, SubmissionStatus.CANCELLED)


# One table, so the lifecycle is readable as a diagram. Note QUEUED -> QUEUED: a sandbox failure
# re-queues the submission, and that is a legal self-transition rather than a special case.
_LEGAL: dict[SubmissionStatus, frozenset[SubmissionStatus]] = {
    SubmissionStatus.QUEUED: frozenset({SubmissionStatus.COMPILING, SubmissionStatus.QUEUED,
                                        SubmissionStatus.CANCELLED}),
    SubmissionStatus.COMPILING: frozenset({SubmissionStatus.RUNNING, SubmissionStatus.JUDGED,
                                           SubmissionStatus.QUEUED}),
    SubmissionStatus.RUNNING: frozenset({SubmissionStatus.JUDGED, SubmissionStatus.QUEUED}),
    SubmissionStatus.JUDGED: frozenset(),
    SubmissionStatus.CANCELLED: frozenset(),
}


class Priority(IntEnum):
    """Lower sorts first in the heap. Contest submissions must not wait behind a practice backlog,
    which is the only reason the queue is a heap rather than a deque."""

    CONTEST = 0
    PRACTICE = 1
    REJUDGE = 2


# ---------------------------------------------------------------------------
# Problems and tests
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Language:
    """Per-language execution characteristics. The time multiplier is not a detail: giving Python
    and C the same wall-clock budget makes a problem unsolvable in one of them."""

    name: str
    needs_compile: bool = True
    time_multiplier: float = 1.0


PYTHON = Language("python3", needs_compile=False, time_multiplier=3.0)
CPP = Language("cpp17", needs_compile=True, time_multiplier=1.0)


@dataclass(frozen=True, slots=True)
class TestCase:
    id: str
    stdin: str
    expected: str
    is_sample: bool = False


@dataclass(frozen=True, slots=True)
class TestGroup:
    """A subtask: a bundle of tests worth points together.

    Groups are the unit that makes partial scoring meaningful. Scoring per individual test
    rewards a solution that happens to pass the small cases; scoring per group lets the problem
    setter say "these ten tests are the n <= 1000 subtask, worth 30 points, all or nothing."
    """

    name: str
    points: int
    tests: tuple[TestCase, ...]

    def __post_init__(self) -> None:
        if not self.tests:
            raise ProblemConfigError(f"group {self.name!r} has no tests")
        if self.points < 0:
            raise ProblemConfigError(f"group {self.name!r} has negative points")


@dataclass(frozen=True, slots=True)
class Limits:
    time_ms: int = 1000
    memory_kb: int = 262144

    def for_language(self, language: Language) -> "Limits":
        return Limits(int(self.time_ms * language.time_multiplier), self.memory_kb)


@dataclass(frozen=True, slots=True)
class Problem:
    id: str
    title: str
    groups: tuple[TestGroup, ...]
    limits: Limits = Limits()
    checker: "Checker | None" = None

    def __post_init__(self) -> None:
        if not self.groups:
            raise ProblemConfigError(f"problem {self.id!r} has no test groups")

    @property
    def total_points(self) -> int:
        return sum(g.points for g in self.groups)


# ---------------------------------------------------------------------------
# The sandbox seam — the one place untrusted code would run
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Everything the judge learns from one run. Note it carries no verdict: deciding what the
    output means is the checker's job, and keeping them apart is what lets one sandbox serve
    problems with completely different correctness criteria."""

    stdout: str
    stderr: str = ""
    exit_code: int = 0
    time_ms: int = 0
    memory_kb: int = 0
    timed_out: bool = False
    out_of_memory: bool = False

    @property
    def crashed(self) -> bool:
        return self.exit_code != 0 and not self.timed_out and not self.out_of_memory


@dataclass(frozen=True, slots=True)
class CompileResult:
    ok: bool
    message: str = ""
    artifact: str = ""


class Sandbox(ABC):
    """Compile and run a submission under limits.

    THIS FILE NEVER EXECUTES UNTRUSTED CODE. The only implementations below are a scripted
    simulator and a caching decorator around it. A real implementation of this interface is a
    security artefact, not application code, and it needs at minimum:

      * a separate process in fresh user/pid/mount/net namespaces, dropped to an unprivileged uid
      * a seccomp-bpf allowlist so the program cannot call ptrace, mount, socket, clone or execve
      * a cgroup v2 memory.max for the memory limit (the kernel kills; you do not poll)
      * setrlimit for RLIMIT_CPU, RLIMIT_FSIZE, RLIMIT_NOFILE and RLIMIT_NPROC, plus a wall-clock
        killer in the parent because CPU time and wall time diverge under sleeps
      * no network at all — an empty net namespace, not a firewall rule
      * a read-only rootfs with a small tmpfs scratch dir, unmounted after the run
      * bounded stdout capture, so a program printing forever cannot fill the judge's disk

    Keeping all of that behind one interface is not decoration: it is the boundary between the
    part of a judge that is ordinary software and the part that is a security problem, and it
    means every other class here can be unit tested without a container.
    """

    @abstractmethod
    def compile(self, source: str, language: Language) -> CompileResult: ...

    @abstractmethod
    def run(self, artifact: str, language: Language, stdin: str,
            limits: Limits) -> ExecutionResult: ...


@dataclass(frozen=True, slots=True)
class ProgramSpec:
    """A scripted stand-in for a contestant's binary.

    This is the honest part of the simulation: a submission's behaviour is *data written by the
    test author*, never code the judge evaluates. `behaviour` is a plain Python callable owned by
    this file, so nothing in the demo runs anything a hostile user supplied.
    """

    behaviour: Callable[[str], str] = lambda stdin: stdin
    compiles: bool = True
    compile_message: str = ""
    runtime_ms: Callable[[str], int] = lambda stdin: 5
    memory_kb: int = 8192
    crash_on: frozenset[str] = frozenset()
    exit_code: int = 1


class SimulatedSandbox(Sandbox):
    """Replays a `ProgramSpec` chosen by source key. Deterministic, instant, and safe.

    Every judge needs this anyway — it is how you test the judge itself, and how you run the
    orchestration layer in CI without privileged containers.
    """

    def __init__(self, programs: dict[str, ProgramSpec]) -> None:
        self._programs = dict(programs)
        self.runs = 0
        self._lock = threading.Lock()

    def register(self, key: str, spec: ProgramSpec) -> None:
        self._programs[key] = spec

    def _spec(self, key: str) -> ProgramSpec:
        try:
            return self._programs[key]
        except KeyError:
            raise SandboxError(f"no scripted program for source key {key!r}") from None

    def compile(self, source: str, language: Language) -> CompileResult:
        spec = self._spec(source)
        if language.needs_compile and not spec.compiles:
            return CompileResult(False, spec.compile_message or "compilation failed")
        return CompileResult(True, artifact=source)

    def run(self, artifact: str, language: Language, stdin: str,
            limits: Limits) -> ExecutionResult:
        spec = self._spec(artifact)
        with self._lock:
            self.runs += 1
        elapsed = spec.runtime_ms(stdin)
        if elapsed > limits.time_ms:
            # A real sandbox kills at the limit; reporting the limit rather than the true runtime
            # is what a judge does, because it never observes the true runtime.
            return ExecutionResult("", "killed: wall clock", 124, limits.time_ms,
                                   spec.memory_kb, timed_out=True)
        if spec.memory_kb > limits.memory_kb:
            return ExecutionResult("", "killed: memory", 137, elapsed, limits.memory_kb,
                                   out_of_memory=True)
        if stdin in spec.crash_on:
            return ExecutionResult("", "Traceback: IndexError", spec.exit_code, elapsed,
                                   spec.memory_kb)
        return ExecutionResult(spec.behaviour(stdin), "", 0, elapsed, spec.memory_kb)


class CachingSandbox(Sandbox):
    """Decorator: memoises identical (artifact, stdin) runs.

    A real judge does exactly this for rejudges and for the sample tests every contestant runs
    against the same input. It is a decorator rather than a flag on `SimulatedSandbox` because the
    caching is orthogonal to how execution happens, and a production sandbox should get it for free.
    """

    def __init__(self, inner: Sandbox) -> None:
        self._inner = inner
        self._cache: dict[tuple[str, str, int], ExecutionResult] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def compile(self, source: str, language: Language) -> CompileResult:
        return self._inner.compile(source, language)

    def run(self, artifact: str, language: Language, stdin: str,
            limits: Limits) -> ExecutionResult:
        key = (artifact, stdin, limits.time_ms)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self.hits += 1
                return cached
            self.misses += 1
        result = self._inner.run(artifact, language, stdin, limits)
        with self._lock:
            self._cache[key] = result
        return result


# ---------------------------------------------------------------------------
# Checkers — Strategy over "is this output correct?"
# ---------------------------------------------------------------------------


class Checker(ABC):
    """Compares produced output with expected output. Separate from the sandbox because a problem
    with several valid answers, or with floating-point output, needs a different comparison and
    exactly the same execution."""

    @abstractmethod
    def check(self, produced: str, expected: str, test: TestCase) -> bool: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class ExactMatchChecker(Checker):
    """Byte-for-byte after stripping the trailing newline. Strict, and correct for problems where
    formatting is part of the answer."""

    def check(self, produced: str, expected: str, test: TestCase) -> bool:
        return produced.rstrip("\n") == expected.rstrip("\n")


class TokenChecker(Checker):
    """Whitespace-insensitive. What most judges use by default, because trailing-space diffs are
    not what anyone is trying to test."""

    def check(self, produced: str, expected: str, test: TestCase) -> bool:
        return produced.split() == expected.split()


class FloatChecker(Checker):
    """Token-wise with an absolute-or-relative epsilon on anything numeric."""

    def __init__(self, epsilon: float = 1e-6) -> None:
        self.epsilon = epsilon

    def check(self, produced: str, expected: str, test: TestCase) -> bool:
        left, right = produced.split(), expected.split()
        if len(left) != len(right):
            return False
        for got, want in zip(left, right):
            try:
                a, b = float(got), float(want)
            except ValueError:
                if got != want:
                    return False
                continue
            if abs(a - b) > self.epsilon * max(1.0, abs(b)):
                return False
        return True


# ---------------------------------------------------------------------------
# Scoring — Strategy over "how many points is this worth?"
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TestResult:
    test_id: str
    verdict: Verdict
    time_ms: int
    memory_kb: int
    message: str = ""


@dataclass(frozen=True, slots=True)
class GroupResult:
    name: str
    verdict: Verdict
    points: int
    max_points: int
    tests: tuple[TestResult, ...]

    @property
    def passed(self) -> bool:
        return self.verdict is Verdict.ACCEPTED


class ScoringPolicy(ABC):
    """Turns per-group results into a score, and decides whether judging can stop early."""

    @abstractmethod
    def score_group(self, group: TestGroup, results: Sequence[TestResult]) -> int: ...

    def finalize(self, earned: int, maximum: int) -> int:
        """Last word on the total. Most policies keep what the groups earned; ICPC does not."""
        return earned

    def stop_after_group_failure(self) -> bool:
        """All-or-nothing scoring can stop at the first failed group; partial scoring cannot, and
        that difference is most of a judge's compute bill."""
        return False

    @property
    def name(self) -> str:
        return type(self).__name__


class AllOrNothingScoring(ScoringPolicy):
    """ICPC style: solve it completely or score nothing, and stop at the first failed group."""

    def score_group(self, group: TestGroup, results: Sequence[TestResult]) -> int:
        return group.points if all(r.verdict.is_accepted for r in results) else 0

    def finalize(self, earned: int, maximum: int) -> int:
        return maximum if earned == maximum else 0

    def stop_after_group_failure(self) -> bool:
        return True


class SubtaskScoring(ScoringPolicy):
    """IOI style: each group is all-or-nothing, but a failed group does not end the run."""

    def score_group(self, group: TestGroup, results: Sequence[TestResult]) -> int:
        return group.points if all(r.verdict.is_accepted for r in results) else 0


class PerTestScoring(ScoringPolicy):
    """Points pro rata within a group. Generous, and the reason contestants submit brute force."""

    def score_group(self, group: TestGroup, results: Sequence[TestResult]) -> int:
        if not results:
            return 0
        passed = sum(1 for r in results if r.verdict.is_accepted)
        return round(group.points * passed / len(group.tests))


# ---------------------------------------------------------------------------
# Submissions
# ---------------------------------------------------------------------------


@dataclass
class Submission:
    """The unit of work. Status is the lifecycle; verdict is the outcome; they are different
    things and collapsing them is the classic modelling error on this problem — a submission can
    be JUDGED with a verdict of WRONG_ANSWER, and QUEUED with no verdict at all."""

    id: str
    problem: Problem
    user: str
    language: Language
    source: str
    priority: Priority = Priority.PRACTICE
    status: SubmissionStatus = SubmissionStatus.QUEUED
    verdict: Verdict | None = None
    score: int = 0
    groups: tuple[GroupResult, ...] = ()
    message: str = ""
    attempts: int = 0
    judged_by: str = ""

    def transition(self, target: SubmissionStatus) -> SubmissionStatus:
        if target not in _LEGAL[self.status]:
            raise IllegalStatusError(self.id, self.status, target)
        previous, self.status = self.status, target
        return previous

    @property
    def max_points(self) -> int:
        return self.problem.total_points

    def failed_tests(self) -> list[TestResult]:
        return [t for g in self.groups for t in g.tests if not t.verdict.is_accepted]

    def summary(self) -> str:
        verdict = self.verdict.value if self.verdict else "--"
        return f"{self.id} {self.user:<6} {verdict:<3} {self.score:>3}/{self.max_points}"


# ---------------------------------------------------------------------------
# Observers
# ---------------------------------------------------------------------------


class JudgeListener(ABC):
    def on_queued(self, submission: Submission) -> None: ...

    def on_started(self, submission: Submission, worker: str) -> None: ...

    def on_judged(self, submission: Submission) -> None: ...


class Scoreboard(JudgeListener):
    """Best score per (user, problem). Locked because several workers finish at once, and 'best
    score' is a read-modify-write — the textbook lost update if left unguarded."""

    def __init__(self) -> None:
        self._best: dict[tuple[str, str], int] = {}
        self._solved: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    def on_judged(self, submission: Submission) -> None:
        key = (submission.user, submission.problem.id)
        with self._lock:
            if submission.score > self._best.get(key, -1):
                self._best[key] = submission.score
            if submission.verdict is Verdict.ACCEPTED:
                self._solved.add(key)

    def score(self, user: str, problem_id: str) -> int:
        with self._lock:
            return self._best.get((user, problem_id), 0)

    def standings(self) -> list[tuple[str, int, int]]:
        with self._lock:
            totals: dict[str, list[int]] = {}
            for (user, _), points in self._best.items():
                totals.setdefault(user, [0, 0])[0] += points
            for user, _ in self._solved:
                totals.setdefault(user, [0, 0])[1] += 1
            return sorted(((u, t[0], t[1]) for u, t in totals.items()),
                          key=lambda row: (-row[1], -row[2], row[0]))


class DispatchLog(JudgeListener):
    """Records the order submissions were picked up, which is how the demo proves the priority
    queue actually prioritises."""

    def __init__(self) -> None:
        self.order: list[str] = []
        self.workers: set[str] = set()
        self._lock = threading.Lock()

    def on_started(self, submission: Submission, worker: str) -> None:
        with self._lock:
            self.order.append(submission.id)
            self.workers.add(worker)


# ---------------------------------------------------------------------------
# The judging engine
# ---------------------------------------------------------------------------


class Judge:
    """Compile, run every test, check, score. Stateless apart from its collaborators, so any
    number of workers can share one instance."""

    def __init__(self, sandbox: Sandbox, default_checker: Checker | None = None) -> None:
        self._sandbox = sandbox
        self._default_checker = default_checker or TokenChecker()

    def evaluate(self, submission: Submission, policy: ScoringPolicy) -> Submission:
        problem = submission.problem
        checker = problem.checker or self._default_checker
        limits = problem.limits.for_language(submission.language)

        submission.transition(SubmissionStatus.COMPILING)
        compiled = self._sandbox.compile(submission.source, submission.language)
        if not compiled.ok:
            submission.verdict = Verdict.COMPILE_ERROR
            submission.score = 0
            submission.message = compiled.message
            submission.transition(SubmissionStatus.JUDGED)
            return submission

        submission.transition(SubmissionStatus.RUNNING)
        group_results: list[GroupResult] = []
        skipped_after_failure = False
        for group in problem.groups:
            if skipped_after_failure:
                group_results.append(GroupResult(group.name, Verdict.WRONG_ANSWER, 0,
                                                 group.points, ()))
                continue
            tests = self._run_group(compiled.artifact, submission, group, limits, checker)
            points = policy.score_group(group, tests)
            verdict = worst(t.verdict for t in tests)
            group_results.append(GroupResult(group.name, verdict, points, group.points,
                                             tuple(tests)))
            if verdict is not Verdict.ACCEPTED and policy.stop_after_group_failure():
                skipped_after_failure = True

        submission.groups = tuple(group_results)
        submission.score = policy.finalize(sum(g.points for g in group_results),
                                           problem.total_points)
        submission.verdict = self._fold(group_results, submission.score, problem.total_points)
        submission.transition(SubmissionStatus.JUDGED)
        return submission

    def _run_group(self, artifact: str, submission: Submission, group: TestGroup,
                   limits: Limits, checker: Checker) -> list[TestResult]:
        results: list[TestResult] = []
        for test in group.tests:
            outcome = self._sandbox.run(artifact, submission.language, test.stdin, limits)
            results.append(self._classify(test, outcome, checker))
        return results

    @staticmethod
    def _classify(test: TestCase, outcome: ExecutionResult, checker: Checker) -> TestResult:
        """Order matters: a program that both times out and prints garbage is TLE, not WA. The
        contestant needs the first cause, not the last symptom."""
        if outcome.timed_out:
            return TestResult(test.id, Verdict.TIME_LIMIT_EXCEEDED, outcome.time_ms,
                              outcome.memory_kb, "wall clock exceeded")
        if outcome.out_of_memory:
            return TestResult(test.id, Verdict.MEMORY_LIMIT_EXCEEDED, outcome.time_ms,
                              outcome.memory_kb, "memory limit exceeded")
        if outcome.crashed:
            return TestResult(test.id, Verdict.RUNTIME_ERROR, outcome.time_ms,
                              outcome.memory_kb, outcome.stderr.splitlines()[0] if outcome.stderr else "")
        if checker.check(outcome.stdout, test.expected, test):
            return TestResult(test.id, Verdict.ACCEPTED, outcome.time_ms, outcome.memory_kb)
        # Only a sample test may reveal the diff. Leaking expected output for hidden tests hands
        # contestants the test data one wrong submission at a time.
        detail = (f"expected {test.expected.strip()!r}, got {outcome.stdout.strip()!r}"
                  if test.is_sample else "output differs from expected")
        return TestResult(test.id, Verdict.WRONG_ANSWER, outcome.time_ms, outcome.memory_kb, detail)

    @staticmethod
    def _fold(groups: Sequence[GroupResult], score: int, total: int) -> Verdict:
        if score == total:
            return Verdict.ACCEPTED
        if score > 0:
            return Verdict.PARTIAL
        # Nothing scored: report the most specific reason, which is the worst verdict seen.
        return worst(g.verdict for g in groups if g.tests)


# ---------------------------------------------------------------------------
# Admission control — per (user, problem) rate limiting
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Admission:
    """Allowed, or how long to wait and which rule said no.

    A bare float would force the caller to invent the message, which is how "429" ends up on a
    contestant's screen with no explanation of which of the three limits they hit.
    """

    wait: float = 0.0
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.wait <= 0.0


ADMITTED = Admission()


class SubmissionLimiter(ABC):
    """Decides whether a user may submit to a *particular problem* right now.

    The limit is per (user, problem) rather than per user, and that is the whole point. Judging is
    the expensive resource, and the cheapest way to burn it is to brute-force one problem's hidden
    tests by resubmitting with a tweaked constant — one bit of the test data per submission. A
    global per-user limit either has to be so tight it blocks honest work on other problems, or so
    loose it does not stop the attack.

    `admit` records the submission and returns `ADMITTED`, or returns the wait plus the reason to
    show the contestant. `release` is called when a submission reaches a terminal state; limiters
    that count in-flight work need it, and the ones that do not simply ignore it.
    """

    @abstractmethod
    def admit(self, user: str, problem_id: str, now: float) -> Admission: ...

    def release(self, user: str, problem_id: str) -> None:
        """Default: nothing to give back. Only concurrency-style limiters override this."""

    @property
    def name(self) -> str:
        return type(self).__name__


class NoLimiter(SubmissionLimiter):
    """Everything is allowed. The null object, so `JudgeService` never branches on None."""

    def admit(self, user: str, problem_id: str, now: float) -> Admission:
        return ADMITTED


class CooldownLimiter(SubmissionLimiter):
    """A minimum interval between two submissions to the same problem by the same user.

    One float per key and no background sweeping. `now` is injected, so the demo can prove the
    cooldown expires without sleeping through it.
    """

    def __init__(self, min_interval_s: float) -> None:
        if min_interval_s <= 0:
            raise ProblemConfigError("cooldown must be positive")
        self._interval = min_interval_s
        self._last: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    def admit(self, user: str, problem_id: str, now: float) -> Admission:
        key = (user, problem_id)
        # Check and record under one lock: two browser tabs submitting simultaneously is exactly
        # the time-of-check-to-time-of-use race this exists to prevent.
        with self._lock:
            previous = self._last.get(key)
            if previous is not None and now - previous < self._interval:
                return Admission(self._interval - (now - previous),
                                 f"{self._interval:g}s cooldown between submissions to a problem")
            self._last[key] = now
            return ADMITTED

    def evict_idle(self, now: float) -> int:
        """The registry grows with distinct (user, problem) pairs; sweep entries past cooldown."""
        with self._lock:
            stale = [k for k, t in self._last.items() if now - t >= self._interval]
            for key in stale:
                del self._last[key]
            return len(stale)


class PendingQuotaLimiter(SubmissionLimiter):
    """At most N of a user's submissions to one problem may be un-judged at a time.

    This is the limit that actually protects the queue during a contest. A cooldown bounds the
    submission *rate*; this bounds the *depth*, so one user with a slow solution cannot occupy
    every worker while everyone else waits. It is a semaphore per key rather than a clock, which
    is why `release` exists at all.
    """

    def __init__(self, max_pending: int, penalty_s: float = 5.0) -> None:
        if max_pending <= 0:
            raise ProblemConfigError("max_pending must be positive")
        self._max = max_pending
        self._penalty = penalty_s
        self._pending: dict[tuple[str, str], int] = {}
        self._lock = threading.Lock()

    def admit(self, user: str, problem_id: str, now: float) -> Admission:
        key = (user, problem_id)
        with self._lock:
            if self._pending.get(key, 0) >= self._max:
                # There is no honest deadline here — it depends on the queue draining — so the
                # wait is a hint, not a guarantee. Saying so is better than pretending.
                return Admission(self._penalty,
                                 f"{self._max} submission(s) to this problem still un-judged")
            self._pending[key] = self._pending.get(key, 0) + 1
            return ADMITTED

    def release(self, user: str, problem_id: str) -> None:
        key = (user, problem_id)
        with self._lock:
            remaining = self._pending.get(key, 0) - 1
            if remaining > 0:
                self._pending[key] = remaining
            else:
                self._pending.pop(key, None)

    def pending(self, user: str, problem_id: str) -> int:
        with self._lock:
            return self._pending.get((user, problem_id), 0)


class AllLimiters(SubmissionLimiter):
    """Composite: a submission must clear every limiter, and the caller is told which one refused.

    A rejection at limiter two releases limiter one, which fully undoes a counting limiter and
    does nothing at all for a time-based one — a `CooldownLimiter` has already recorded the
    attempt. That asymmetry is real; the mitigation is to order cheap exact limiters first and
    the cooldown last, which is why the order is a constructor argument and not sorted.
    """

    def __init__(self, limiters: Sequence[SubmissionLimiter]) -> None:
        self._limiters = tuple(limiters)

    def admit(self, user: str, problem_id: str, now: float) -> Admission:
        admitted: list[SubmissionLimiter] = []
        for limiter in self._limiters:
            decision = limiter.admit(user, problem_id, now)
            if not decision.ok:
                for done in admitted:
                    done.release(user, problem_id)
                return decision  # the specific rule that bound, not a generic composite message
            admitted.append(limiter)
        return ADMITTED

    def release(self, user: str, problem_id: str) -> None:
        for limiter in self._limiters:
            limiter.release(user, problem_id)


# ---------------------------------------------------------------------------
# Queue and workers — producer/consumer
# ---------------------------------------------------------------------------


class SubmissionQueue:
    """A priority queue with FIFO within a priority.

    The `(priority, sequence)` key is the whole trick: without the monotonically increasing
    sequence number, two contest submissions would compare by whatever comes next in the tuple and
    the queue would stop being fair. It is also what keeps the heap from ever comparing
    `Submission` objects, which have no ordering.
    """

    def __init__(self) -> None:
        self._heap: list[tuple[int, int, str]] = []
        self._sequence = itertools.count()
        self._cv = threading.Condition()
        self._closed = False
        self._in_flight = 0

    def put(self, submission_id: str, priority: Priority) -> None:
        with self._cv:
            heapq.heappush(self._heap, (int(priority), next(self._sequence), submission_id))
            self._cv.notify()

    def take(self, timeout: float = 0.05) -> str | None:
        """Blocking pop. Returns None on timeout or shutdown so a worker can check its stop flag."""
        with self._cv:
            while not self._heap and not self._closed:
                if not self._cv.wait(timeout):
                    return None
            if not self._heap:
                return None
            _, _, submission_id = heapq.heappop(self._heap)
            self._in_flight += 1
            return submission_id

    def done(self) -> None:
        with self._cv:
            self._in_flight -= 1
            self._cv.notify_all()

    def join(self, timeout: float = 2.0) -> bool:
        """Wait until the queue is empty and nothing is being judged."""
        with self._cv:
            return self._cv.wait_for(lambda: not self._heap and self._in_flight == 0, timeout)

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()

    def __len__(self) -> int:
        with self._cv:
            return len(self._heap)


class JudgeWorker(threading.Thread):
    """One consumer. Owns nothing; borrows the judge, the queue and the service registry."""

    def __init__(self, name: str, service: "JudgeService") -> None:
        super().__init__(name=name, daemon=True)
        self._service = service
        # NOT `self._stop`: threading.Thread already owns that name internally, and shadowing it
        # breaks `join()` in a way that only shows up at shutdown.
        self._stopping = threading.Event()

    def run(self) -> None:
        while not self._stopping.is_set():
            submission_id = self._service.queue.take()
            if submission_id is None:
                continue
            try:
                self._service._judge_one(submission_id, self.name)  # noqa: SLF001 - same module
            finally:
                self._service.queue.done()

    def request_stop(self) -> None:
        self._stopping.set()


class JudgeService:
    """Facade: accept submissions, dispatch them to workers, expose results.

    The lock guards the submission registry only. Judging itself happens outside it — a worker
    holds no lock while running a submission's tests, because those are the slow operations and
    serialising them would make the worker pool pointless.
    """

    def __init__(
        self,
        judge: Judge,
        policy: ScoringPolicy | None = None,
        listeners: Iterable[JudgeListener] = (),
        limiter: SubmissionLimiter | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._judge = judge
        self._policy = policy or SubtaskScoring()
        self._listeners = list(listeners)
        self._limiter = limiter or NoLimiter()
        self._clock = clock
        self.queue = SubmissionQueue()
        self._submissions: dict[str, Submission] = {}
        self._workers: list[JudgeWorker] = []
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._finished = threading.Condition()

    # -- submitting --------------------------------------------------------
    def submit(self, problem: Problem, user: str, language: Language, source: str,
               priority: Priority = Priority.PRACTICE) -> Submission:
        """Admission control runs *before* the submission exists. A throttled attempt must not get
        an id, a queue slot or a row on the scoreboard — it never happened."""
        decision = self._limiter.admit(user, problem.id, self._clock())
        if not decision.ok:
            raise SubmissionThrottledError(user, problem.id, decision.wait, decision.reason)
        with self._lock:
            submission = Submission(f"s{next(self._ids)}", problem, user, language, source,
                                    priority)
            self._submissions[submission.id] = submission
            for listener in self._listeners:
                listener.on_queued(submission)
        self.queue.put(submission.id, priority)
        return submission

    def get(self, submission_id: str) -> Submission:
        with self._lock:
            try:
                return self._submissions[submission_id]
            except KeyError:
                raise UnknownSubmissionError(submission_id) from None

    # -- workers -----------------------------------------------------------
    def start(self, workers: int = 1) -> None:
        for index in range(workers):
            worker = JudgeWorker(f"judge-{len(self._workers) + index + 1}", self)
            self._workers.append(worker)
            worker.start()

    def shutdown(self) -> None:
        for worker in self._workers:
            worker.request_stop()
        self.queue.close()
        for worker in self._workers:
            worker.join(timeout=1.0)
        self._workers.clear()

    def drain(self, timeout: float = 2.0) -> bool:
        return self.queue.join(timeout)

    def _judge_one(self, submission_id: str, worker_name: str) -> None:
        submission = self.get(submission_id)
        if submission.status is SubmissionStatus.CANCELLED:
            self._limiter.release(submission.user, submission.problem.id)
            return
        submission.attempts += 1
        submission.judged_by = worker_name
        for listener in self._listeners:
            listener.on_started(submission, worker_name)
        try:
            self._judge.evaluate(submission, self._policy)
        except SandboxError as exc:
            # Infrastructure failure: re-queue rather than blaming the contestant. Bounded, or a
            # permanently broken sandbox becomes an infinite loop.
            submission.message = f"sandbox failure: {exc}"
            if submission.attempts < 3:
                submission.status = SubmissionStatus.QUEUED
                self.queue.put(submission.id, Priority.REJUDGE)
                return
            submission.verdict = Verdict.INTERNAL_ERROR
            submission.status = SubmissionStatus.JUDGED
        # Terminal, so the pending slot goes back. Note this is *after* judging, not after
        # dispatch: releasing on dispatch would let a user keep every worker busy.
        self._limiter.release(submission.user, submission.problem.id)
        for listener in self._listeners:
            listener.on_judged(submission)
        with self._finished:
            self._finished.notify_all()

    def wait_for(self, submission_id: str, timeout: float = 2.0) -> Submission:
        with self._finished:
            self._finished.wait_for(
                lambda: self.get(submission_id).status.is_terminal, timeout
            )
        return self.get(submission_id)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _build_problem() -> Problem:
    """Sum the numbers on stdin. Three subtasks worth 20 / 30 / 50."""
    def group(name: str, points: int, cases: list[tuple[str, str]],
              sample: bool = False) -> TestGroup:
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


def _sum_of(stdin: str) -> str:
    return str(sum(int(token) for token in stdin.split()))


def demo() -> None:
    problem = _build_problem()

    # Every "submission" below is a ProgramSpec: data describing how a binary would behave. The
    # judge never evaluates contestant-supplied code.
    programs = {
        "correct.cpp": ProgramSpec(behaviour=_sum_of),
        "off_by_one.cpp": ProgramSpec(behaviour=lambda s: str(sum(map(int, s.split())) + 1)),
        "syntax_error.cpp": ProgramSpec(compiles=False,
                                        compile_message="error: expected ';' before '}' token"),
        "slow.cpp": ProgramSpec(behaviour=_sum_of,
                                runtime_ms=lambda s: 5 if len(s.split()) <= 3 else 500),
        "crasher.cpp": ProgramSpec(behaviour=_sum_of, crash_on=frozenset({"1 1 1 1 1 1 1 1"})),
        "hungry.cpp": ProgramSpec(behaviour=_sum_of, memory_kb=1 << 20),
        "brute_force.py": ProgramSpec(behaviour=_sum_of,
                                      runtime_ms=lambda s: 120 if len(s.split()) <= 4 else 400),
    }
    sandbox = CachingSandbox(SimulatedSandbox(programs))
    board, dispatch = Scoreboard(), DispatchLog()
    service = JudgeService(Judge(sandbox), SubtaskScoring(), [board, dispatch])

    # --- 1. queue submissions BEFORE any worker exists ---------------------
    practice = service.submit(problem, "dana", CPP, "correct.cpp", Priority.PRACTICE)
    contest = service.submit(problem, "eli", CPP, "off_by_one.cpp", Priority.CONTEST)
    another = service.submit(problem, "fay", CPP, "slow.cpp", Priority.CONTEST)
    assert len(service.queue) == 3 and practice.status is SubmissionStatus.QUEUED
    print(f"queued {len(service.queue)} submissions with no workers running; "
          f"{practice.id} is {practice.status.name} with verdict {practice.verdict}")

    # --- 2. one worker drains them in priority order -----------------------
    service.start(1)
    assert service.drain(), "queue should drain"
    assert dispatch.order == [contest.id, another.id, practice.id], dispatch.order
    print(f"single worker dispatch order {dispatch.order}: both CONTEST submissions jumped the "
          f"PRACTICE one queued first")

    # --- 3. accepted --------------------------------------------------------
    assert practice.verdict is Verdict.ACCEPTED and practice.score == 100
    print(f"{practice.summary()}  judged by {practice.judged_by}, "
          f"{len(practice.groups)} groups all green")

    # --- 4. wrong answer, with the diff the contestant needs ---------------
    assert contest.verdict is Verdict.WRONG_ANSWER and contest.score == 0
    first_failure = contest.failed_tests()[0]
    hidden_failure = [t for t in contest.failed_tests() if t.test_id.startswith("large")][0]
    print(f"{contest.summary()}  sample {first_failure.test_id}: {first_failure.message}")
    print(f"  hidden {hidden_failure.test_id}: {hidden_failure.message!r} — the judge never "
          f"leaks expected output for non-sample tests")

    # --- 5. time limit, and only on the big tests --------------------------
    assert another.verdict is Verdict.PARTIAL, another.verdict
    assert another.score == 20, another.score
    tle = [t for t in another.failed_tests() if t.verdict is Verdict.TIME_LIMIT_EXCEEDED]
    assert len(tle) == 3, len(tle)
    print(f"{another.summary()}  partial: small subtask passed, {len(tle)} tests hit the "
          f"{problem.limits.time_ms}ms wall")

    # --- 6. compile error skips execution entirely -------------------------
    ce = service.submit(problem, "gus", CPP, "syntax_error.cpp")
    service.drain()
    service.wait_for(ce.id)
    assert ce.verdict is Verdict.COMPILE_ERROR and ce.groups == ()
    print(f"{ce.summary()}  {ce.message!r} — no test was run")

    # --- 7. runtime error on one test only ---------------------------------
    re_sub = service.submit(problem, "hana", CPP, "crasher.cpp")
    service.drain()
    service.wait_for(re_sub.id)
    assert re_sub.verdict is Verdict.PARTIAL and re_sub.score == 50, re_sub.score
    crashed = [t for t in re_sub.failed_tests() if t.verdict is Verdict.RUNTIME_ERROR]
    assert len(crashed) == 1
    print(f"{re_sub.summary()}  RE on {crashed[0].test_id} ({crashed[0].message}); the other "
          f"subtasks still scored")

    # --- 8. memory limit ----------------------------------------------------
    mle = service.submit(problem, "ivan", CPP, "hungry.cpp")
    service.drain()
    service.wait_for(mle.id)
    assert mle.verdict is Verdict.MEMORY_LIMIT_EXCEEDED, mle.verdict
    print(f"{mle.summary()}  every test killed at {problem.limits.memory_kb // 1024}MB")

    # --- 9. the language time multiplier is doing real work ----------------
    py = service.submit(problem, "jo", PYTHON, "brute_force.py")
    service.drain()
    service.wait_for(py.id)
    assert py.verdict is Verdict.PARTIAL and py.score == 50, py.score
    print(f"{py.summary()}  python3 gets {PYTHON.time_multiplier:g}x the budget "
          f"({problem.limits.for_language(PYTHON).time_ms}ms); its 120ms tests would have been "
          f"TLE under the raw {problem.limits.time_ms}ms limit")

    # --- 10. the same submission under three scoring policies --------------
    def judge_once(source: str, policy: ScoringPolicy) -> Submission:
        probe = JudgeService(Judge(SimulatedSandbox(programs)), policy)
        sub = probe.submit(problem, "kim", CPP, source)
        probe.start(1)
        probe.drain()
        probe.wait_for(sub.id)
        probe.shutdown()
        return sub

    print("crasher.cpp (passes small+medium, fails one of two large tests) under three policies:")
    scores = {}
    for policy in (AllOrNothingScoring(), SubtaskScoring(), PerTestScoring()):
        sub = judge_once("crasher.cpp", policy)
        scores[policy.name] = sub.score
        print(f"  {policy.name:<20} score {sub.score:>3}/{sub.max_points} "
              f"verdict {sub.verdict.value}")
    assert scores == {"AllOrNothingScoring": 0, "SubtaskScoring": 50, "PerTestScoring": 75}, scores

    early = judge_once("off_by_one.cpp", AllOrNothingScoring())
    late = judge_once("off_by_one.cpp", SubtaskScoring())
    assert len([g for g in early.groups if g.tests]) == 1
    assert len([g for g in late.groups if g.tests]) == 3
    print(f"  early exit: a submission failing the first subtask runs "
          f"{len([g for g in early.groups if g.tests])} group under AllOrNothing vs "
          f"{len([g for g in late.groups if g.tests])} under Subtask — that gap is the compute bill")

    # --- 11. checker strategies -------------------------------------------
    case = TestCase("t", "", "0.3333333")
    assert not ExactMatchChecker().check("0.33333330001\n", case.expected, case)
    assert FloatChecker(1e-6).check("0.33333330001\n", case.expected, case)
    assert TokenChecker().check("  3   \n", "3\n", TestCase("t", "", "3"))
    assert not ExactMatchChecker().check("  3   ", "3", TestCase("t", "", "3"))
    print("checkers: ExactMatch rejects '  3   ' vs '3'; TokenChecker accepts it; "
          "FloatChecker accepts 0.33333330001 vs 0.3333333")

    # --- 12. the lifecycle refuses illegal moves ---------------------------
    try:
        practice.transition(SubmissionStatus.RUNNING)
        raise AssertionError("a judged submission cannot start running")
    except IllegalStatusError as exc:
        print(f"lifecycle: {exc}")

    # --- 13. per-problem rate limiting -------------------------------------
    class FakeClock:
        """Injected so the cooldown can expire without the demo sleeping through it."""

        def __init__(self) -> None:
            self.now = 0.0

        def __call__(self) -> float:
            return self.now

    clock = FakeClock()
    other = Problem("REV", "Reverse", groups=problem.groups, limits=problem.limits)
    gate = AllLimiters([PendingQuotaLimiter(max_pending=1), CooldownLimiter(min_interval_s=30.0)])
    guarded = JudgeService(Judge(SimulatedSandbox(programs)), SubtaskScoring(),
                           limiter=gate, clock=clock)
    guarded.submit(problem, "mia", CPP, "correct.cpp")
    try:
        guarded.submit(problem, "mia", CPP, "correct.cpp")
        raise AssertionError("the second submission should have been throttled")
    except SubmissionThrottledError as exc:
        print(f"rate limit: {exc}")
    # Per *problem*, not per user: the same user may work on something else meanwhile.
    guarded.submit(other, "mia", CPP, "correct.cpp")
    assert len(guarded.queue) == 2, len(guarded.queue)
    print(f"  the same user submitted to {other.id} immediately — the budget is per (user, "
          f"problem), not global")

    guarded.start(1)
    assert guarded.drain(), "guarded queue should drain"
    clock.now = 10.0  # judged, so the pending slot is back, but the cooldown has not expired
    try:
        guarded.submit(problem, "mia", CPP, "correct.cpp")
        raise AssertionError("cooldown should still bind after the pending slot is freed")
    except SubmissionThrottledError as exc:
        assert abs(exc.retry_after - 20.0) < 1e-9, exc.retry_after
        print(f"  10s later the pending slot is free but the 30s cooldown still binds "
              f"({exc.retry_after:.0f}s left)")
    clock.now = 31.0
    third = guarded.submit(problem, "mia", CPP, "correct.cpp")
    assert guarded.drain() and guarded.wait_for(third.id).verdict is Verdict.ACCEPTED
    guarded.shutdown()
    print(f"  at t=31s the cooldown expired and {third.id} was accepted")

    # --- 14. a pool of workers, and the cache -------------------------------
    for index in range(8):
        service.submit(problem, f"user{index}", CPP, "correct.cpp")
    service.start(3)
    assert service.drain(timeout=3.0), "pool should drain"
    everyone = [service.get(f"s{i}") for i in range(1, 16)]
    assert all(s.status.is_terminal for s in everyone), [s.id for s in everyone
                                                         if not s.status.is_terminal]
    assert all(s.verdict is Verdict.ACCEPTED for s in everyone[7:])
    print(f"{len(everyone)} submissions judged across {len(dispatch.workers)} worker thread(s); "
          f"sandbox cache {sandbox.hits} hits / {sandbox.misses} misses "
          f"(the 8 identical 'correct.cpp' runs were free after the first)")

    # --- 15. the scoreboard survived the concurrency ------------------------
    standings = board.standings()
    assert board.score("dana", "SUM") == 100 and board.score("eli", "SUM") == 0
    print(f"scoreboard top 3: {standings[:3]}")
    total_users = len({s.user for s in everyone})
    assert len(standings) == total_users, (len(standings), total_users)

    service.shutdown()
    print("all judge invariants hold")


if __name__ == "__main__":
    demo()
