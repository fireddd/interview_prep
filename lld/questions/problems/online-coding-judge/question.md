# Online Coding Judge

> A submission goes in, a verdict comes out, and the only interesting question is what happens in
> between.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/online-coding-judge)

## Problem


You are building the back end of a competitive programming site. A contestant pastes source code
into a box and picks a language; some seconds later the site tells them `Accepted`, or
`Wrong answer on test 7`, or `Time limit exceeded`, or `47 / 100`. Between those two moments the
system has to queue the submission, compile it, run it against every test the problem setter
wrote, compare each output against the expected one, fold the per-test outcomes into a score and a
verdict, and update a scoreboard that thousands of people are refreshing.

Two things make this more than a for-loop. The first is that the code is hostile by assumption.
Not usually malicious — usually just an infinite loop or a 4 GB allocation — but the system must
survive the case where it is deliberately trying to read the test data off the disk, open a socket
to exfiltrate it, or fork until the machine dies. That means execution happens inside a sandbox,
and the sandbox is a different kind of engineering from everything else here: it is kernel
configuration, not application logic. The design consequence is that you put it behind an
interface, keep every other class ignorant of how it works, and test the whole judge against a
simulator.

The second is that a submission is a workflow with a lifecycle, not a function call. It sits
`QUEUED`, becomes `COMPILING`, becomes `RUNNING`, ends `JUDGED` — or gets cancelled, or gets
re-queued because a judging machine died mid-run. Status is not the same thing as verdict; a
submission can be `JUDGED` with a verdict of `WRONG_ANSWER`, and `QUEUED` with no verdict at all.
Collapsing the two is the classic modelling mistake on this problem. On top of that sit the
questions that decide the compute bill: do you stop at the first failing test, or run everything
so you can award partial credit for the subtasks that passed, and how do you stop one contestant
from occupying every worker by resubmitting to the same problem in a loop.

**This implementation never executes untrusted code.** `SimulatedSandbox` replays a `ProgramSpec`
— a plain Python callable owned by the module — so a submission's behaviour is test data, not
something the judge evaluates. There is no `exec`, no `eval` and no `subprocess` anywhere in the
file. What a real sandbox needs is written out in the `Sandbox` docstring and discussed below.

## Requirements


### Functional

1. Accept a submission of (problem, user, language, source) and return an id immediately, without
   judging it inline.
2. Move each submission through a `QUEUED -> COMPILING -> RUNNING -> JUDGED` lifecycle, rejecting
   illegal transitions rather than silently allowing them.
3. Compile before running, and report `CE` with the compiler message without executing any test.
4. Run each test under a time and memory limit and classify the result as `AC`, `WA`, `TLE`,
   `MLE`, `RE`, `CE` or `IE`.
5. Group tests into subtasks worth points, and support all-or-nothing, per-subtask and per-test
   scoring, including whether to stop at the first failed group or run everything for partial
   credit.
6. Compare output through a pluggable checker, so exact match, token match and float tolerance are
   configuration rather than code changes.
7. Dispatch submissions from a priority queue to a pool of worker threads, so contest traffic is
   not stuck behind a practice backlog.
8. Rate limit submissions per (user, problem): a cooldown between attempts and a cap on how many
   of that user's submissions to that problem may be un-judged at once.
9. Scale the time limit by language, and never leak expected output for a non-sample test.

### Non-functional

Submission must be O(1) and must not block on judging — a contestant gets a submission id in
milliseconds regardless of queue depth. Judging itself is throughput-bound and embarrassingly
parallel, so the design must let N workers run without holding any lock across a test run. The
scoreboard is a read-modify-write from several worker threads at once and must be correct under
that. Verdicts must be reproducible: the same source against the same tests gives the same
verdict, which rules out anything that depends on machine load in the correctness path (and is why
`TLE` reports the limit rather than the observed runtime). The judge must distinguish a
contestant's failure from its own: a sandbox that crashed is an infrastructure fault to re-queue,
not a runtime error to score.

### Out of scope

The sandbox implementation itself, which is a kernel-configuration problem rather than a
design-patterns problem — see the discussion below for what it involves. Distributed judging
across a fleet of machines with heterogeneous CPUs, and the calibration that makes time limits
comparable across them. Persistence: everything here is in memory, and a real judge writes
submissions to a database before acknowledging them. Interactive problems, where the judge is a
process the submission talks to over a pipe. Plagiarism detection, contest rules, ranking formulas
beyond a simple best-score-per-problem, and anything to do with the web tier.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`JudgeService` is what the web tier calls. `Problem`, `TestGroup` and `TestCase` are what the
problem setter builds. `Submission`, `GroupResult` and `TestResult` cross the boundary as values.
The queue, the workers, the sandbox and the limiters are behind the line.

### Defining a `Problem`
- **Guarantees** a malformed problem cannot be constructed: a problem with no groups, a group with
  no tests, or a group with negative points all fail here. **Raises** `ProblemConfigError`.
- Time limits are declared once and **scaled per language** at judging time, so an interpreted
  submission is measured against a different number than a compiled one without the problem setter
  restating it.

### `submit(problem, user, language, source, priority=PRACTICE) -> Submission`
Returns an id in milliseconds regardless of queue depth. **Never judges inline.**

- **Guarantees** the returned submission is `QUEUED` with **no verdict**. Status and verdict are
  different things and neither implies the other: `JUDGED` + `WRONG_ANSWER` is a normal outcome,
  and `QUEUED` has no verdict at all.
- **Guarantees** admission control runs **before the submission exists**. A throttled attempt gets
  no id, no queue slot and no scoreboard row — it never happened.
- **Guarantees** the check-and-record inside admission control is atomic, so two browser tabs
  clicking Submit at the same instant cannot both see "nothing pending".
- **Raises** `SubmissionThrottledError` carrying **how long to wait and which rule refused** —
  cooldown or pending quota. A bare boolean would force the caller to invent the message, which is
  how an unexplained 429 reaches a contestant mid-contest.
- **Guarantees** dispatch order is by priority, then FIFO within a priority. Contest traffic is
  never stuck behind a practice backlog, and two equal-priority submissions are served in
  submission order — not in id order, which is what a missing sequence tiebreak silently degrades
  into.

### `get(submission_id) -> Submission`
**Raises** `UnknownSubmissionError`. Returns the **live** submission, not a copy — its status and
verdict move under you while a worker is judging it.

### `start(workers=1)` / `shutdown()` / `drain(timeout=2.0) -> bool`
- `start` may be called more than once to add workers.
- `drain` returns `True` when the queue is quiescent, `False` on timeout. It is a test and
  operations affordance, not a correctness mechanism.
- `shutdown` asks workers to stop and joins them with a deadline. Work **already being judged runs
  to completion**; nothing interrupts a test run.

### `wait_for(submission_id, timeout=2.0) -> Submission`
Blocks until the submission reaches a terminal status, or the deadline passes. **Always returns a
submission** — check `status.is_terminal` rather than assuming the wait succeeded.

### Verdict semantics — what a result means
- **Guarantees** the per-test classification order is fixed: timeout beats out-of-memory beats
  crash beats wrong-answer. A program that both times out and prints garbage is `TLE`, because the
  contestant needs the first cause and not the last symptom.
- **Guarantees** `TLE` reports **the limit**, not the observed runtime. Reproducibility is the
  reason: a verdict that varies with machine load is not a verdict.
- **Guarantees** expected output is revealed only for tests marked as public samples. A hidden
  test's failure says "output differs" and nothing more — otherwise contestants extract the test
  data one wrong submission at a time.
- **Guarantees** the overall verdict is derived, not stored twice: full marks is `ACCEPTED`, some
  marks is `PARTIAL`, and zero reports the worst per-group verdict actually seen.
- Whether judging stops at the first failing group is the **scoring policy's** decision, not the
  judge's. Under an early-exit policy the remaining groups appear in the result scored zero, not
  absent — a skipped group and a failed group are distinguishable.

### Infrastructure failure vs contestant failure
This is the distinction the whole design turns on.

- **Guarantees** a sandbox that fails is treated as **the judge's fault**: the submission is
  re-queued at rejudge priority rather than scored `RUNTIME_ERROR`. Blaming a contestant for your
  broken machine is the failure users notice and never forgive.
- **Guarantees** those retries are **bounded**. Past the limit the submission is finalised as
  `INTERNAL_ERROR`, because a permanently broken sandbox and an unbounded retry is an infinite
  loop that consumes the whole worker pool.
- **Guarantees** a user's pending-quota slot is released only when the submission reaches a
  terminal state — **after** judging, never at dispatch. Releasing on dispatch lets one contestant
  keep every worker busy by resubmitting in a loop, which is exactly what the quota exists to
  prevent.

### What this does not promise
Cancellation is honoured only for work that has **not started**; a submission cancelled while a
worker is running it is still judged. A worker that dies mid-judge leaves its submission in
`RUNNING` forever and leaks a pending slot — there is no lease or heartbeat, and the fix is a
visibility timeout, which works only because judging is idempotent. Everything is in memory, so a
restart loses the queue.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
