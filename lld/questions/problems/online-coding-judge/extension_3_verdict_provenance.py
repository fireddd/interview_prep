"""Extension 3 (Staff): what a verdict certifies, and what a rejudge is allowed to change.

The tension
-----------
`solution.py` treats a verdict as a fact about a submission: `Submission.verdict` is a single
`Verdict`, `Scoreboard` keeps the best score, and `_judge_one` re-queues on `SandboxError` as
though a retry were free and idempotent. Two of those assumptions are false for the one limit that
is not a property of the program at all.

TIME_LIMIT_EXCEEDED is a measurement, and a measurement of a machine as much as of the code. A
submission at 98ms against a 100ms wall is ACCEPTED on an idle worker and TLE on a worker sharing
a core with a compile job. Run it again and the verdict flips. `CachingSandbox` makes this worse
in a way that looks like a feature: it keys on `(artifact, stdin, time_ms)`, so the *first*
measurement is frozen and every later run returns it — a rejudge on a fixed worker returns the
broken worker's answer, and the cache has quietly turned a flaky measurement into a permanent one.

So the contract question is not "how do we make timing exact" — we cannot — but: **what does a
verdict certify, and which verdicts is a rejudge permitted to overwrite?**

The resolution
--------------
Three moves, in order of how much they cost the client.

1. **A verdict certifies a measurement, not a truth.** Every `TestResult` gains provenance:
   which worker measured it, on which sandbox generation, and how close the measurement came to
   the wall. `Attribution` splits every non-accepted outcome into CONTESTANT (the program is
   wrong: WA, RE, CE), RESOURCE (the program exceeded a limit by a clear margin), MARGINAL (the
   program is inside a declared uncertainty band around the limit) and INFRASTRUCTURE (the
   sandbox failed). Only CONTESTANT and RESOURCE are safe to publish as final.

2. **Marginal measurements are re-measured, not re-judged.** `ConfirmingSandbox` re-runs a test
   whose measured time falls in `[limit*(1-band), limit*(1+band)]` and takes the *best* of N
   samples. Best-of, not median: the judge is trying to establish whether the program *can* run
   inside the limit on a quiet machine, and a slow sample is evidence about the machine. This is
   the only place the extension spends real compute, and it spends it only on the band.

3. **A rejudge may overwrite a verdict only in the direction the evidence allows.** `RejudgePolicy`
   is the contract delta: a rejudge may promote a MARGINAL or INFRASTRUCTURE verdict (up or down,
   the earlier one was never a claim), may promote a RESOURCE verdict when the sandbox generation
   changed (new hardware, new limits — an honest re-measurement), and may **never** silently
   demote a published CONTESTANT verdict, because "your code was wrong" does not become true or
   false when the judge's hardware changes. A rejudge that would demote a published ACCEPTED
   raises `ScoreRegressionError` unless the caller passes `allow_regression=True` and supplies a
   reason, which is recorded.

Client-contract delta
---------------------
* CHANGED: `TestResult` is no longer the whole story. `JudgedRun` wraps a `Submission` with
  `provenance: dict[test_id, Measurement]` and `attribution`. Existing readers of `Submission`
  see the same fields with the same meanings; readers who care about finality must consult
  `JudgedRun.is_final`.
* CHANGED: `Verdict` is no longer a total answer for a marginal submission. `JudgedRun.attribution`
  is MARGINAL and `is_final` is False; a UI must render that as "provisional", not as a result.
* NEW: `ConfirmingSandbox(inner, limits_of, band, samples, clock)` — a `Sandbox` decorator, so it
  composes with `CachingSandbox`. Order matters and the extension asserts it: confirmation must
  sit *below* caching or the cache freezes an unconfirmed measurement.
* NEW: `RejudgeLedger.rejudge(...) -> RejudgeOutcome`, and `ScoreRegressionError`.
* UNCHANGED: `Judge`, `ScoringPolicy`, `Problem`, `SubmissionQueue`, the status machine. Nothing
  above the sandbox seam learned about time.

What this deliberately does not do
----------------------------------
It does not try to make the time limit exact — there is no such thing — and it does not adopt
instruction counting, which is exact but changes what the problem *is* (it stops measuring cache
behaviour, which for many problems is the point). It buys a bounded amount of certainty and is
explicit about the boundary: `band` is a published number, and a submission inside it is told so.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Callable

from solution import (
    CPP,
    CachingSandbox,
    ExecutionResult,
    Judge,
    JudgeError,
    JudgeService,
    Language,
    Limits,
    Priority,
    Problem,
    ProgramSpec,
    Sandbox,
    SandboxError,
    SimulatedSandbox,
    Submission,
    SubtaskScoring,
    TestCase,
    TestGroup,
    Verdict,
)

# ---------------------------------------------------------------------------
# What a verdict is actually a claim about
# ---------------------------------------------------------------------------


class Attribution(Enum):
    """Whose fault the outcome is, which is the only question that decides finality."""

    CONTESTANT = "contestant"        # WA / RE / CE — a property of the program
    RESOURCE = "resource"            # TLE / MLE outside the uncertainty band
    MARGINAL = "marginal"            # inside the band; the measurement is not a claim
    INFRASTRUCTURE = "infrastructure"  # the sandbox failed
    NONE = "none"                    # accepted, comfortably

    @property
    def is_final(self) -> bool:
        return self in (Attribution.CONTESTANT, Attribution.RESOURCE, Attribution.NONE)


_CONTESTANT_VERDICTS = frozenset({
    Verdict.WRONG_ANSWER, Verdict.RUNTIME_ERROR, Verdict.COMPILE_ERROR,
})
_RESOURCE_VERDICTS = frozenset({
    Verdict.TIME_LIMIT_EXCEEDED, Verdict.MEMORY_LIMIT_EXCEEDED,
})


class ScoreRegressionError(JudgeError):
    """A rejudge would take away points a contestant has already been shown."""

    def __init__(self, submission_id: str, was: int, now: int) -> None:
        super().__init__(f"{submission_id}: rejudge would drop {was} -> {now}; "
                         f"pass allow_regression=True with a reason to publish it anyway")
        self.was = was
        self.now = now


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Measurement:
    """How a single test's runtime was established.

    `samples` holds every observed runtime, not just the winner. Keeping them is what lets a
    contest jury answer "was this worker sick?" three hours later, and it costs one tuple.

    Note what `samples` contains for a killed run: the *limit*, not the true runtime. A judge
    never observes how long a program it killed would have taken — `SimulatedSandbox` models this
    faithfully and it is why `probe_ms` exists (see `ConfirmingSandbox`).
    """

    test_id: str
    limit_ms: int
    samples: tuple[int, ...]
    generation: str
    killed: bool = False
    probe_ms: int | None = None
    marginal: bool = False
    worker: str = ""

    @property
    def best_ms(self) -> int:
        return min(self.samples) if self.samples else 0

    @property
    def spread_ms(self) -> int:
        return max(self.samples) - min(self.samples) if self.samples else 0

    def ratio(self) -> float:
        return self.best_ms / self.limit_ms if self.limit_ms else 0.0


# ---------------------------------------------------------------------------
# The confirming sandbox — the only place the extension spends compute
# ---------------------------------------------------------------------------


class ConfirmingSandbox(Sandbox):
    """Decorator: re-run a test whose measured time lands near the wall, keep the best sample.

    Sits *below* `CachingSandbox` in the stack. Above it, the cache would store the unconfirmed
    first measurement and confirmation would never happen twice — which is precisely the bug this
    class exists to prevent, so the composition order is asserted in `main`.

    Two distinct extra runs, and they answer different questions:

    * **Re-samples** (`samples - 1` of them, at the real limit) ask "was that reading the machine?"
      The verdict is decided by the best sample, so a re-sample can only help a contestant, and it
      is a real run under the real limits.
    * **A probe** (one, at `limit * (1 + band)`) asks "by how much did it lose?" — and it is the
      only way to ask, because a killed run reports the limit, not its runtime. A judge cannot
      tell 101ms from 900ms from the kill alone. The probe is *diagnostic only*: it never touches
      the verdict, only the attribution. A program that finishes under the relaxed limit is
      MARGINAL; one that does not is a clear RESOURCE loss.

    `samples` is a hard cap: a program genuinely sitting at 100.0% of the limit would otherwise
    justify unbounded re-measurement, and at some point the judge must publish a number.
    `band == 0.0` disables both — that is the naive judge, and the demo uses it as the baseline.
    """

    def __init__(self, inner: Sandbox, band: float = 0.10, samples: int = 3,
                 generation: str = "gen-1") -> None:
        if not 0.0 <= band < 1.0:
            raise ValueError("band must be in [0, 1)")
        if samples < 1:
            raise ValueError("samples must be at least 1")
        self._inner = inner
        self.band = band
        self.samples = samples
        self.generation = generation
        self.confirmations = 0
        self.extra_runs = 0
        self.probe_runs = 0
        self.last: dict[tuple[str, str], Measurement] = {}
        self._lock = threading.Lock()

    def compile(self, source: str, language: Language):
        return self._inner.compile(source, language)

    def run(self, artifact: str, language: Language, stdin: str,
            limits: Limits) -> ExecutionResult:
        result = self._inner.run(artifact, language, stdin, limits)
        observed = [result.time_ms]
        best = result
        probe_ms: int | None = None
        marginal = False

        if self.band > 0.0 and limits.time_ms and self._worth_confirming(result, limits):
            with self._lock:
                self.confirmations += 1
            for _ in range(self.samples - 1):
                with self._lock:
                    self.extra_runs += 1
                again = self._inner.run(artifact, language, stdin, limits)
                observed.append(again.time_ms)
                # "Best" means completed-and-fastest: a run that finished beats a run killed at
                # the wall even though both report the same number of milliseconds.
                if (again.timed_out, again.time_ms) < (best.timed_out, best.time_ms):
                    best = again

            if best.timed_out:
                relaxed = Limits(int(limits.time_ms * (1.0 + self.band)), limits.memory_kb)
                with self._lock:
                    self.probe_runs += 1
                probe = self._inner.run(artifact, language, stdin, relaxed)
                probe_ms = probe.time_ms
                marginal = not probe.timed_out
            else:
                marginal = abs(best.time_ms / limits.time_ms - 1.0) <= self.band

        with self._lock:
            self.last[(artifact, stdin)] = Measurement(
                test_id=stdin, limit_ms=limits.time_ms, samples=tuple(observed),
                generation=self.generation, killed=best.timed_out, probe_ms=probe_ms,
                marginal=marginal)
        return best

    def _worth_confirming(self, result: ExecutionResult, limits: Limits) -> bool:
        """A kill always warrants a look, because the kill destroyed the evidence. A completed run
        warrants one when it came within `band` of the wall and might not have on a busier box."""
        if result.timed_out:
            return True
        return abs(result.time_ms / limits.time_ms - 1.0) <= self.band

    def measurement(self, artifact: str, stdin: str) -> Measurement | None:
        with self._lock:
            return self.last.get((artifact, stdin))


# ---------------------------------------------------------------------------
# A judged run: submission + provenance + finality
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JudgedRun:
    submission_id: str
    verdict: Verdict
    score: int
    max_score: int
    attribution: Attribution
    generation: str
    measurements: tuple[Measurement, ...] = ()
    note: str = ""

    @property
    def is_final(self) -> bool:
        return self.attribution.is_final

    def summary(self) -> str:
        flag = "final" if self.is_final else "PROVISIONAL"
        return (f"{self.submission_id} {self.verdict.value:<3} {self.score:>3}/{self.max_score} "
                f"[{self.attribution.value}, {flag}, {self.generation}]")


def attribute(submission: Submission, measurements: dict[str, Measurement]) -> Attribution:
    """Decide finality from the *worst* thing that happened, with contestant fault winning.

    Order is the argument: if a submission both got a wrong answer and had a marginal timing, the
    wrong answer is dispositive — no amount of re-measurement makes wrong output right. Marginal
    only decides when nothing else did.
    """
    if submission.verdict is Verdict.INTERNAL_ERROR:
        return Attribution.INFRASTRUCTURE
    failed = submission.failed_tests()
    if any(t.verdict in _CONTESTANT_VERDICTS for t in failed):
        return Attribution.CONTESTANT
    if submission.verdict is Verdict.COMPILE_ERROR:
        return Attribution.CONTESTANT

    resource_tests = [t for t in failed if t.verdict in _RESOURCE_VERDICTS]
    marginal = [m for m in measurements.values() if m.marginal]
    if resource_tests:
        # A limit was exceeded. Was it exceeded *clearly*? Only the probe can say.
        blamed = {t.test_id for t in resource_tests}
        if any(m.marginal for tid, m in measurements.items() if tid in blamed):
            return Attribution.MARGINAL
        return Attribution.RESOURCE
    # Everything passed. If anything passed only just, the ACCEPTED is provisional too — the
    # asymmetry of only doubting failures is how a judge accidentally ratchets scores upward.
    if marginal:
        return Attribution.MARGINAL
    return Attribution.NONE


# ---------------------------------------------------------------------------
# Rejudge policy — the contract delta
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RejudgeOutcome:
    submission_id: str
    published: bool
    before: JudgedRun
    after: JudgedRun
    reason: str

    @property
    def score_delta(self) -> int:
        return self.after.score - self.before.score


@dataclass
class RejudgeLedger:
    """Holds the published run per submission and adjudicates replacements.

    This is where the tension is resolved concretely. `rejudge` takes a freshly measured
    `JudgedRun` and decides whether it may replace the published one:

      * the published run was not final (MARGINAL / INFRASTRUCTURE)  -> replace, either direction
      * the generation changed and the published run was RESOURCE    -> replace, either direction
      * otherwise, replacing may not lower the score                 -> ScoreRegressionError

    The last rule is the one with teeth. A judge that freely re-runs everything after a hardware
    change will silently take points off contestants who are no longer around to appeal, and the
    only defensible way to do that is loudly, with a recorded reason.
    """

    published: dict[str, JudgedRun] = field(default_factory=dict)
    history: list[RejudgeOutcome] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def publish(self, run: JudgedRun) -> JudgedRun:
        with self._lock:
            self.published[run.submission_id] = run
            return run

    def get(self, submission_id: str) -> JudgedRun:
        with self._lock:
            return self.published[submission_id]

    def rejudge(self, fresh: JudgedRun, *, allow_regression: bool = False,
                reason: str = "") -> RejudgeOutcome:
        with self._lock:
            before = self.published[fresh.submission_id]

        if not before.is_final:
            why = f"previous run was {before.attribution.value}, never a claim"
            return self._commit(before, fresh, True, why)

        if (fresh.generation != before.generation
                and before.attribution is Attribution.RESOURCE):
            why = (f"resource verdict re-measured on {fresh.generation} "
                   f"(was {before.generation})")
            return self._commit(before, fresh, True, why)

        if fresh.score < before.score:
            if not allow_regression:
                raise ScoreRegressionError(fresh.submission_id, before.score, fresh.score)
            if not reason.strip():
                raise ValueError("a published regression requires a recorded reason")
            return self._commit(before, fresh, True, f"OVERRIDE: {reason}")

        if fresh.score == before.score and fresh.verdict is before.verdict:
            return self._commit(before, fresh, False, "identical to the published run")

        return self._commit(before, fresh, True, "improvement over a final run")

    def _commit(self, before: JudgedRun, fresh: JudgedRun, published: bool,
                reason: str) -> RejudgeOutcome:
        outcome = RejudgeOutcome(fresh.submission_id, published, before, fresh, reason)
        with self._lock:
            if published:
                self.published[fresh.submission_id] = fresh
            self.history.append(outcome)
        return outcome


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------


def judge_once(problem: Problem, source: str, sandbox: ConfirmingSandbox,
               user: str = "ana") -> tuple[Submission, JudgedRun]:
    """Run one submission through an unmodified `JudgeService` and attach provenance."""
    service = JudgeService(Judge(CachingSandbox(sandbox)), SubtaskScoring())
    submission = service.submit(problem, user, CPP, source, Priority.CONTEST)
    service.start(1)
    service.drain()
    service.wait_for(submission.id)
    service.shutdown()

    measurements: dict[str, Measurement] = {}
    for group in problem.groups:
        for test in group.tests:
            found = sandbox.measurement(source, test.stdin)
            if found is not None:
                measurements[test.id] = replace(found, test_id=test.id,
                                                worker=submission.judged_by)
    run = JudgedRun(
        submission_id=submission.id,
        verdict=submission.verdict or Verdict.INTERNAL_ERROR,
        score=submission.score,
        max_score=submission.max_points,
        attribution=attribute(submission, measurements),
        generation=sandbox.generation,
        measurements=tuple(measurements.values()),
    )
    return submission, run


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _sum_of(stdin: str) -> str:
    return str(sum(int(token) for token in stdin.split()))


def _problem(time_ms: int = 100) -> Problem:
    return Problem(
        "SUM", "Array Sum",
        groups=(
            TestGroup("small", 40, (TestCase("small-0", "1 2", "3", is_sample=True),)),
            TestGroup("large", 60, (TestCase("large-0", "10 20 30", "60"),)),
        ),
        limits=Limits(time_ms=time_ms, memory_kb=65536),
    )


def flaky(answer: Callable[[str], str], readings: list[int]) -> ProgramSpec:
    """A program whose *measured* runtime varies run to run — the machine, not the code.

    The readings are a scripted queue, so the demo is deterministic while modelling a
    non-deterministic measurement. This is the honest way to test a judge against flakiness: the
    variation is data owned by this file, never a real sleep and never a real race.
    """
    queue = list(readings)
    lock = threading.Lock()

    def timing(stdin: str) -> int:
        with lock:
            return queue.pop(0) if len(queue) > 1 else queue[0]

    return ProgramSpec(behaviour=answer, runtime_ms=timing)


def main() -> None:
    problem = _problem(time_ms=100)

    # --- 1. the same code, two verdicts, no code change --------------------
    # 104ms then 96ms against a 100ms wall. One sample decides it; that is the whole problem.
    lucky = SimulatedSandbox({"edge.cpp": flaky(_sum_of, [96, 96])})
    unlucky = SimulatedSandbox({"edge.cpp": flaky(_sum_of, [104, 104])})
    _, hot = judge_once(problem, "edge.cpp", ConfirmingSandbox(lucky, band=0.0, samples=1))
    _, cold = judge_once(problem, "edge.cpp", ConfirmingSandbox(unlucky, band=0.0, samples=1))
    assert hot.verdict is Verdict.ACCEPTED and hot.score == 100, hot
    assert cold.verdict is Verdict.TIME_LIMIT_EXCEEDED and cold.score == 0, cold
    print(f"identical source, identical input, 100ms wall: 96ms -> {hot.verdict.value} "
          f"({hot.score}), 104ms -> {cold.verdict.value} ({cold.score}). "
          f"A single sample is a coin flip, and the judge published both as facts.")

    # --- 2. attribution: which of those is safe to publish? ----------------
    # With a 10% band, both of those measurements land inside it and neither is final.
    banded_hot = ConfirmingSandbox(SimulatedSandbox({"edge.cpp": flaky(_sum_of, [96, 96])}),
                                   band=0.10, samples=1)
    banded_cold = ConfirmingSandbox(SimulatedSandbox({"edge.cpp": flaky(_sum_of, [104, 104])}),
                                    band=0.10, samples=1)
    _, hot2 = judge_once(problem, "edge.cpp", banded_hot)
    _, cold2 = judge_once(problem, "edge.cpp", banded_cold)
    assert hot2.attribution is Attribution.MARGINAL, hot2.attribution
    assert cold2.attribution is Attribution.MARGINAL, cold2.attribution
    assert hot2.is_final is False and cold2.is_final is False
    print(f"  with a published +/-10% band: {hot2.summary()}")
    print(f"                                {cold2.summary()}")
    print("  note the ACCEPTED is provisional too — doubting only the failures is how a judge "
          "ratchets scores upward one rejudge at a time")

    # --- 3. a clear failure is final; a clear pass is final ----------------
    clear_slow = ConfirmingSandbox(
        SimulatedSandbox({"slow.cpp": ProgramSpec(behaviour=_sum_of, runtime_ms=lambda s: 900)}),
        band=0.10, samples=3)
    _, slow_run = judge_once(problem, "slow.cpp", clear_slow)
    assert slow_run.verdict is Verdict.TIME_LIMIT_EXCEEDED, slow_run.verdict
    assert slow_run.attribution is Attribution.RESOURCE, slow_run.attribution
    assert slow_run.is_final is True
    slow_m = slow_run.measurements[0]
    # The judge saw 100ms — the limit — for every sample. Only the 110ms probe distinguishes this
    # from a program that lost by one millisecond.
    assert slow_m.samples == (100, 100, 100), slow_m.samples
    assert slow_m.killed is True and slow_m.probe_ms == 110, (slow_m.killed, slow_m.probe_ms)
    assert slow_m.marginal is False
    assert clear_slow.probe_runs == 2, clear_slow.probe_runs  # one probe per test

    clear_fast = ConfirmingSandbox(
        SimulatedSandbox({"fast.cpp": ProgramSpec(behaviour=_sum_of, runtime_ms=lambda s: 5)}),
        band=0.10, samples=3)
    _, fast_run = judge_once(problem, "fast.cpp", clear_fast)
    assert fast_run.attribution is Attribution.NONE and fast_run.is_final is True
    assert clear_fast.extra_runs == 0 and clear_fast.probe_runs == 0, clear_fast.extra_runs
    print(f"  {slow_run.summary()} and {fast_run.summary()}")
    print(f"  the killed run's samples are {slow_m.samples} — the judge never saw 900ms — so the "
          f"only thing separating 'clearly too slow' from 'lost by 1ms' is the {slow_m.probe_ms}ms "
          f"probe, which also timed out. The 5ms run needed {clear_fast.extra_runs} extra runs.")

    # --- 4. wrong output beats a marginal clock ----------------------------
    wrong_and_marginal = ConfirmingSandbox(
        SimulatedSandbox({"wrong.cpp": ProgramSpec(
            behaviour=lambda s: str(sum(map(int, s.split())) + 1),
            runtime_ms=lambda s: 98)}),
        band=0.10, samples=2)
    _, wrong_run = judge_once(problem, "wrong.cpp", wrong_and_marginal)
    assert wrong_run.verdict is Verdict.WRONG_ANSWER, wrong_run.verdict
    assert wrong_run.attribution is Attribution.CONTESTANT, wrong_run.attribution
    assert wrong_run.is_final is True
    print(f"  {wrong_run.summary()} — the clock was marginal (98/100ms) but no re-measurement "
          f"makes wrong output right, so contestant fault wins the attribution")

    # --- 5. confirmation converts a coin flip into a defensible number -----
    # Readings 104, 96, 97: the first run would have been TLE. Best-of-3 says the program fits.
    confirmed = ConfirmingSandbox(
        SimulatedSandbox({"edge.cpp": flaky(_sum_of, [104, 96, 97, 96])}),
        band=0.10, samples=3)
    _, confirmed_run = judge_once(problem, "edge.cpp", confirmed)
    assert confirmed.confirmations >= 1, confirmed.confirmations
    assert confirmed_run.verdict is Verdict.ACCEPTED, confirmed_run.verdict
    assert confirmed_run.score == 100, confirmed_run.score
    first = confirmed_run.measurements[0]
    assert first.samples == (100, 96, 97), first.samples
    assert first.best_ms == 96 and first.killed is False, (first.best_ms, first.killed)
    assert first.spread_ms == 4, first.spread_ms
    assert first.probe_ms is None, first.probe_ms  # a good re-sample makes the probe unnecessary
    print(f"  best-of-{confirmed.samples}: samples {first.samples} (spread {first.spread_ms}ms) "
          f"-> {confirmed_run.verdict.value}. The first run was killed and recorded as the 100ms "
          f"limit; the two re-samples finished, and a run that finished beats a run that was "
          f"killed at the same number.")
    assert confirmed_run.attribution is Attribution.MARGINAL
    print(f"  still {confirmed_run.attribution.value}: best-of-3 narrows the doubt, it does not "
          f"remove it, and the run says so rather than pretending")

    # --- 6. composition order is load-bearing ------------------------------
    # Caching ABOVE confirming: the cache stores the confirmed best. Correct.
    inner = SimulatedSandbox({"edge.cpp": flaky(_sum_of, [104, 96, 96, 96])})
    conf = ConfirmingSandbox(inner, band=0.10, samples=3)
    cache = CachingSandbox(conf)
    limits = problem.limits.for_language(CPP)
    one = cache.run("edge.cpp", CPP, "1 2", limits)
    two = cache.run("edge.cpp", CPP, "1 2", limits)
    assert one.time_ms == 96 and two.time_ms == 96, (one.time_ms, two.time_ms)
    assert cache.hits == 1 and cache.misses == 1, (cache.hits, cache.misses)
    assert conf.confirmations == 1, conf.confirmations

    # Confirming ABOVE caching: the cache hands back the same frozen 104ms for every "sample", so
    # confirmation samples one measurement three times and learns nothing. This is the bug.
    inner2 = SimulatedSandbox({"edge.cpp": flaky(_sum_of, [104, 96, 96, 96])})
    inverted = ConfirmingSandbox(CachingSandbox(inner2), band=0.10, samples=3)
    bad = inverted.run("edge.cpp", CPP, "1 2", limits)
    frozen = inverted.measurement("edge.cpp", "1 2")
    assert frozen is not None
    assert frozen.samples == (100, 100, 100), frozen.samples  # one cached reading, read 3x
    assert frozen.spread_ms == 0, frozen.spread_ms
    assert bad.timed_out is True
    assert one.timed_out is False
    print(f"  composition: cache-over-confirm returns {one.time_ms}ms (not timed out); "
          f"confirm-over-cache returns a kill with samples {frozen.samples} and spread "
          f"{frozen.spread_ms} — the cache froze the unlucky run and the three 'samples' are one "
          f"measurement read three times. Order is not a style choice.")

    # --- 7. the rejudge contract -------------------------------------------
    ledger = RejudgeLedger()
    # Each probe above ran in its own JudgeService, so they all minted the id "s1". Relabel, so
    # the ledger holds five distinct submissions rather than one overwritten five times.
    cold2 = replace(cold2, submission_id="a-cold")
    hot2 = replace(hot2, submission_id="b-hot")
    wrong_run = replace(wrong_run, submission_id="c-wrong")
    slow_run = replace(slow_run, submission_id="d-slow")
    fast_run = replace(fast_run, submission_id="e-fast")

    # (a) a provisional run may move in either direction.
    ledger.publish(cold2)
    promoted = replace(cold2, verdict=Verdict.ACCEPTED, score=100,
                       attribution=Attribution.NONE)
    outcome = ledger.rejudge(promoted)
    assert outcome.published is True and outcome.score_delta == 100, outcome
    assert "never a claim" in outcome.reason, outcome.reason
    print(f"rejudge (a) provisional -> final: published, {outcome.score_delta:+d} points "
          f"({outcome.reason})")

    # (b) a provisional run may also move DOWN, and that is the point of calling it provisional.
    ledger.publish(hot2)
    demoted = replace(hot2, verdict=Verdict.TIME_LIMIT_EXCEEDED, score=0,
                      attribution=Attribution.RESOURCE)
    outcome_b = ledger.rejudge(demoted)
    assert outcome_b.published is True and outcome_b.score_delta == -100, outcome_b
    print(f"rejudge (b) provisional ACCEPTED -> final TLE: published, "
          f"{outcome_b.score_delta:+d} points, no override needed — the 100 was never promised")

    # (c) a FINAL contestant-fault verdict may not be quietly reversed downward.
    ledger.publish(replace(wrong_run, score=100, verdict=Verdict.ACCEPTED,
                           attribution=Attribution.CONTESTANT))
    regress = replace(wrong_run, score=40, verdict=Verdict.PARTIAL,
                      attribution=Attribution.CONTESTANT)
    try:
        ledger.rejudge(regress)
        raise AssertionError("a final run must not silently regress")
    except ScoreRegressionError as exc:
        assert exc.was == 100 and exc.now == 40, (exc.was, exc.now)
        print(f"rejudge (c) {exc}")

    forced = ledger.rejudge(regress, allow_regression=True,
                            reason="test data was wrong; jury decision 2026-08-08")
    assert forced.published is True and forced.reason.startswith("OVERRIDE:"), forced.reason
    assert ledger.get(regress.submission_id).score == 40
    print(f"rejudge (c') the same regression with a reason: {forced.reason}")

    try:
        ledger.publish(replace(wrong_run, score=100, attribution=Attribution.CONTESTANT))
        ledger.rejudge(regress, allow_regression=True, reason="   ")
        raise AssertionError("a blank reason is not a reason")
    except ValueError as exc:
        print(f"rejudge (c'') {exc}")

    # (d) a RESOURCE verdict may be re-measured on new hardware, in either direction.
    ledger.publish(slow_run)
    on_new_metal = replace(slow_run, generation="gen-2", verdict=Verdict.ACCEPTED, score=100,
                           attribution=Attribution.NONE)
    outcome_d = ledger.rejudge(on_new_metal)
    assert outcome_d.published is True and outcome_d.score_delta == 100
    assert "gen-2" in outcome_d.reason, outcome_d.reason
    print(f"rejudge (d) {outcome_d.reason}: {outcome_d.score_delta:+d} points — a TLE is a claim "
          f"about a machine, so replacing the machine reopens it")

    # (e) same generation, same verdict, nothing to publish.
    ledger.publish(fast_run)
    outcome_e = ledger.rejudge(fast_run)
    assert outcome_e.published is False, outcome_e
    assert outcome_e.score_delta == 0
    print(f"rejudge (e) identical re-run: not published ({outcome_e.reason}) — a rejudge that "
          f"changes nothing should not appear in a contestant's history")

    # --- 8. every decision is on the record --------------------------------
    assert len(ledger.history) == 5, len(ledger.history)
    published = sum(1 for o in ledger.history if o.published)
    assert published == 4, published
    print(f"ledger: {len(ledger.history)} rejudge decisions, {published} published, every one "
          f"carrying its reason and both runs — the appeal is answerable from the record alone")

    # --- 9. infrastructure failure is never contestant fault ---------------
    broken = ConfirmingSandbox(SimulatedSandbox({}), band=0.10, samples=3)
    service = JudgeService(Judge(broken), SubtaskScoring())
    sub = service.submit(problem, "zed", CPP, "missing.cpp", Priority.CONTEST)
    service.start(1)
    service.drain(timeout=3.0)
    service.wait_for(sub.id, timeout=3.0)
    service.shutdown()
    assert sub.verdict is Verdict.INTERNAL_ERROR, sub.verdict
    assert sub.attempts == 3, sub.attempts
    ie_run = JudgedRun("f-broken", sub.verdict, sub.score, sub.max_points,
                       attribute(sub, {}), broken.generation)
    assert ie_run.attribution is Attribution.INFRASTRUCTURE
    assert ie_run.is_final is False
    ledger.publish(ie_run)
    recovered = replace(ie_run, verdict=Verdict.ACCEPTED, score=100,
                        attribution=Attribution.NONE)
    outcome_f = ledger.rejudge(recovered)
    assert outcome_f.published is True and outcome_f.score_delta == 100
    print(f"{ie_run.summary()} after {sub.attempts} bounded retries; a sandbox fault is never "
          f"final, so the recovered run replaces it freely ({outcome_f.score_delta:+d})")

    try:
        raise SandboxError("probe")
    except SandboxError as exc:
        assert isinstance(exc, JudgeError)
    print("extension 3 ok")


if __name__ == "__main__":
    main()
