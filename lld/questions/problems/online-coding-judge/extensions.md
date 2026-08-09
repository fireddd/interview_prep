# Extensions — Online Coding Judge

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **The sandbox is the only seam
that touches untrusted code** — everything above `Sandbox.run` is orchestration and is testable
against a scripted `ProgramSpec`. And **status is not verdict** — a submission's lifecycle position
and its outcome are different facts, and the third extension is what happens when you notice that
"outcome" is not one fact either.

## Extension 1 — Three more languages, and a checker that counts bytes *(SDE-1)*

**Ask.** Add Rust, Go and Java. Java needs twice the wall clock, because a 100ms C++ budget makes a
JVM problem unsolvable. Then stop a submission that prints the right answer five hundred times from
being reported as a wrong answer with a 1499-byte diff.

**Requirements.**
1. A new language costs zero core edits — it is a `Language` value, and its `time_multiplier` must
   demonstrably flip a real verdict, not just sit in a field.
2. The output cap is a `Checker` decorator, strictly stricter than what it wraps: anything it
   accepts, the inner checker accepted too.
3. The sample-vs-hidden leak rule survives the wrapper untouched.

**Contract delta.** None. `RUST`, `GO` and `JAVA` go anywhere a `Language` goes;
`OutputLimitChecker(inner, max_bytes=...)` goes anywhere a `Checker` goes. Every existing
`Problem`, policy and language behaves identically.

**Why this tier.** This is the seam working as advertised, and the point is what you decline to do
on the way. The obvious move is to add `OUTPUT_LIMIT_EXCEEDED` to `Verdict` — and `Verdict`'s
*member order is the severity order* that `worst()` folds with, so inserting a member silently
re-ranks every existing problem's per-test fold. A tier-1 change does not get to do that. So the
overflow surfaces as WRONG_ANSWER with a distinguishing message and a `CheckOutcome` record beside
the bool, because `Checker.check` returning `bool` is also part of the contract. Two closed sets,
two refusals to widen them, and the extension still lands.

The language half is the cheap half and still teaches something: the same 150ms program is TLE as
Rust and ACCEPTED as Java, from one problem definition, because `Limits.for_language` was already
the right place for the multiplier to live.

Solution: [`extension_1_languages_and_output_limit.py`](extension_1_languages_and_output_limit.py)

## Extension 2 — Dependent subtasks, and a ledger of attempts *(Senior)*

**Ask.** Subtask "large" is a strict superset of "small". A submission that fails "small" and
passes "large" scored 80 out of 100 in the base solution — for a solution that cannot possibly be
correct. Let the problem setter declare a dependency DAG over groups, skip what is unreachable, and
keep the full attempt history a contest UI needs.

**Requirements.**
1. The graph validates eagerly — unknown group, unknown prerequisite, self-edge, a prerequisite
   ordered after its dependant. A setter's typo surfaces at problem load, not at first submission.
2. A skipped group runs no sandbox tests, and the compute saved is measured, not asserted.
3. An independent branch still runs: the DAG is not a chain.
4. An empty graph must score byte-identically to `SubtaskScoring`.
5. `ContestLedger` records every attempt, best score, first-accepted index and penalty count —
   alongside `Scoreboard`, not replacing it.

**Contract delta.** New: `SubtaskGraph`, `DependentSubtaskScoring`, `DependencyAwareJudge`,
`ContestLedger`, `PolicyInUseError`. The policy carries per-submission state, so one instance per
judging thread — enforced by `claim()`/`release()` rather than documented. `SubtaskScoring`,
`AllOrNothingScoring`, `PerTestScoring`, `Problem` and `Judge` are unchanged.

**Why this tier.** The new state has to interact with two invariants that were already load-bearing,
and both push back.

The first is `worst(())`. `Judge.evaluate` folds a group's verdict from its tests, independent of
the policy, and `worst` on an empty sequence is INTERNAL_ERROR by design — nothing ran, so the
judge broke. But a dependency-skipped group also ran nothing, and it did not break; it was
deliberately not attempted. Returning an empty tuple would put IE on a contestant's row, which is a
lie about whose fault it was, and IE is exactly the verdict extension 3 reserves for infrastructure.
So a skipped group returns one synthetic WRONG_ANSWER `TestResult` per test, each naming *its own*
unmet prerequisite — "large" blames "medium", not the root cause "small", because that is what the
graph actually says.

The second is that `Judge.evaluate` never passes the policy down to `_run_group`, and this extension
may not edit it. The fix is to bind the policy to the judge for the duration of one `evaluate` call
— which is fine for a stateless judge and catastrophic under a worker pool, so the policy's
`claim()` refuses a second concurrent thread with `PolicyInUseError`. A stateful strategy in a
producer/consumer system is a real hazard; making it throw is cheaper than making it correct, and
more honest than a comment.

Solution: [`extension_2_dependent_subtasks.py`](extension_2_dependent_subtasks.py)

## Extension 3 — What does a verdict certify, and what may a rejudge change? *(Staff)*

**Ask.** Decide, executably, what `Submission.verdict` is a claim about — and derive from that
which verdicts a rejudge is allowed to overwrite, in which direction, and with whose signature.

**Requirements.**
1. Show the same source, the same input and the same limit producing two different verdicts.
2. Split every outcome by *fault*: contestant, resource, marginal, infrastructure. Only some of
   those are safe to publish as final.
3. Spend compute only on the uncertain band, and bound it.
4. Make a rejudge that takes points away from a contestant impossible to do quietly.

**The tension.** `solution.py` treats a verdict as a fact: one `Verdict` per submission, a
`Scoreboard` that keeps the best score, and a re-queue on `SandboxError` as though retrying were
free and idempotent. For every verdict except one, that holds — WRONG_ANSWER is a property of the
program. TIME_LIMIT_EXCEEDED is not. It is a measurement, and a measurement of the machine as much
as of the code: 98ms against a 100ms wall is ACCEPTED on an idle worker and TLE on a worker sharing
a core with a compile job. Run it again, get the other answer.

`CachingSandbox` makes this worse in a way that looks like a feature. It keys on
`(artifact, stdin, time_ms)`, so the first measurement is frozen and every later run returns it. A
rejudge on repaired hardware returns the broken hardware's answer. The cache did not introduce the
flakiness; it promoted a coin flip to a permanent record.

And there is a second, sharper problem, which the demo makes the centrepiece: **a killed run
destroys its own evidence.** `SimulatedSandbox` faithfully reports `limits.time_ms` for a timeout,
because that is all a real judge ever observes — the parent kills at the wall and never learns what
would have happened. So a program that lost by 1ms and a program that needed nine times the budget
produce byte-identical results. You cannot separate "marginal" from "hopeless" by looking harder at
the result.

Three answers exist. Make timing exact: there is no such thing, and the attempts that come closest
— instruction counting — change what the problem *is*, because they stop measuring cache behaviour,
which for many problems is the point. Ignore it: the status quo, where the scoreboard silently
encodes which worker was busy. Or **narrow the claim**: a verdict certifies a measurement, not a
truth, and the judge publishes the uncertainty rather than hiding it.

The third resolves into three moves. **Attribution** splits every outcome into CONTESTANT,
RESOURCE, MARGINAL, INFRASTRUCTURE and NONE, and only CONTESTANT, RESOURCE and NONE are final.
Contestant fault wins ties on purpose: a submission with wrong output *and* a marginal clock is
final, because no re-measurement makes wrong output right. **Confirmation** re-runs anything inside
a published `±band` and takes the best of N — best-of, not median, because the judge is asking
whether the program *can* fit on a quiet machine, and a slow sample is evidence about the machine.
And because a kill leaves no evidence, a timed-out best triggers one *diagnostic probe* at
`limit × (1 + band)`: the only measurement that distinguishes 101ms from 900ms. The probe never
touches the verdict, only the attribution — which is the whole reason it is allowed to exist.

The move that costs the client something is the third. `RejudgePolicy` says a rejudge may replace a
non-final run in either direction (it was never a claim), may replace a RESOURCE verdict when the
sandbox generation changed (new hardware honestly reopens a claim about hardware), and may
**never** silently lower a published final score. `ScoreRegressionError` forces
`allow_regression=True` plus a non-blank recorded reason, and every decision — including the ones
that publish nothing — lands in a ledger carrying both runs. A judge that freely re-runs everything
after a hardware change takes points off contestants who are no longer around to appeal; the only
defensible way to do that is loudly.

Two consequences are worth stating because they are the ones that feel wrong at first. A
provisional ACCEPTED can be demoted with no override, because the 100 was never promised — the UI
has to render MARGINAL as "provisional", not as a result. And a comfortable ACCEPTED is attributed
NONE while a 96ms-against-100ms ACCEPTED is attributed MARGINAL: doubting only the failures is
exactly how a judge ratchets scores upward one rejudge at a time.

The composition order is asserted, not assumed. `CachingSandbox(ConfirmingSandbox(inner))` caches
the confirmed best; invert it and the three "samples" are one cached reading returned three times,
spread zero, and the unlucky first run is now permanent. Same two classes, opposite meanings.

Solution: [`extension_3_verdict_provenance.py`](extension_3_verdict_provenance.py)
