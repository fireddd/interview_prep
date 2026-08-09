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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Verdict` | Closed set of outcomes, declared in severity order so folding is a `min`. |
| `SubmissionStatus` | Lifecycle states, with `is_terminal` and a module-level `_LEGAL` table. |
| `Priority` | Contest before practice before rejudge; the heap key. |
| `Language` | Name, whether it compiles, and the time multiplier applied to every limit. |
| `Limits` | Time and memory budget, with `for_language` producing the scaled copy. |
| `TestCase` | One input, its expected output, and whether it is a public sample. |
| `TestGroup` | A subtask: tests bundled with the points they are worth together. |
| `Problem` | Id, groups, limits and an optional problem-specific checker. |
| `ExecutionResult` | What one run produced: stdout, exit code, time, memory, timeout and OOM flags. |
| `CompileResult` | Whether compilation succeeded, the message, and the artifact key. |
| `Sandbox` | The interface behind which untrusted code would run; `compile` and `run`. |
| `ProgramSpec` | Scripted behaviour of a fake submission — data, never contestant code. |
| `SimulatedSandbox` | Replays a `ProgramSpec` and enforces the limits arithmetically. |
| `CachingSandbox` | Decorator memoising identical `(artifact, stdin, limit)` runs. |
| `Checker` | Strategy for "is this output correct?"; `ExactMatchChecker`, `TokenChecker`, `FloatChecker`. |
| `TestResult` | Per-test verdict with time, memory and a message the contestant may see. |
| `GroupResult` | Per-subtask verdict, points earned and the tests that produced them. |
| `ScoringPolicy` | Strategy for points and for early exit; `AllOrNothingScoring`, `SubtaskScoring`, `PerTestScoring`. |
| `Submission` | The unit of work: status, verdict, score, group results, attempt count. |
| `JudgeListener` | Observer interface; `Scoreboard` and `DispatchLog` implement it. |
| `Judge` | Compile, run every group, classify, score, fold. Stateless, so workers share one. |
| `Admission` | Allowed, or the wait plus the rule that refused. |
| `SubmissionLimiter` | Per-(user, problem) admission control; `NoLimiter`, `CooldownLimiter`, `PendingQuotaLimiter`, `AllLimiters`. |
| `SubmissionQueue` | Priority queue with FIFO inside a priority, plus `join` for quiescence. |
| `JudgeWorker` | One consumer thread pulling ids off the queue. |
| `JudgeService` | Facade: submit, dispatch, query, drain, shut down. |
| `JudgeError` | Base exception; `IllegalStatusError`, `SubmissionThrottledError`, `SandboxError`, `ProblemConfigError`, `UnknownSubmissionError` specialise it. |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — judge inline inside `submit`

`submit` compiles the source, runs every test, compares stdout against expected and returns the
verdict. One function, no moving parts, and for a single contestant it is exactly right.

**What breaks.** The first submission with a `while True` holds its HTTP request open for the full
time limit, and in the last minute of a contest four hundred of them arrive at once. There is no
box you can size for this, because the work per request is bounded only by the contestant.

### V2 — a priority queue and a worker pool

`submit` records a `QUEUED` submission and returns an id in milliseconds; `JudgeWorker` threads
pull ids off a `SubmissionQueue` ordered by priority then FIFO, so a practice backlog never stalls
contest traffic. Status and verdict become separate fields.

**What breaks.** The sandbox fails to start a container and the run comes back exit code 1, empty
stdout — byte for byte what a segfaulting submission produces. The contestant gets `RUNTIME_ERROR`
for your broken machine, and nothing in the result can tell the two apart afterwards. Blame has to
be carried out of the sandbox, not inferred from what it returned.

### V3 — infrastructure failure as its own channel

`Sandbox` raises `SandboxError` for its own failures instead of returning a result. The worker
catches it and re-queues the submission at `REJUDGE` priority rather than scoring it.

**What breaks.** The image is broken, not flaky. Every re-queue comes straight back, one submission
cycles through the pool forever, and because the pending-quota slot is released only at a terminal
state, that contestant can never submit again either.

### V4 — bounded retries and derived verdicts

Shipped: `_judge_one` re-queues while `attempts < 3`, then finalises as `INTERNAL_ERROR`; the quota
slot is released at a terminal state, never at dispatch; `Checker` and `ScoringPolicy` decide
correctness and points; the overall verdict is folded from group results by severity.

**What it costs.** Retrying is safe only because judging is idempotent, which is now a load-bearing
property of every checker. A worker that dies mid-judge leaves its submission `RUNNING` forever and
leaks a pending slot; there is no lease or heartbeat. The fix is a visibility timeout — name it, do
not build it unprompted.

## Design patterns

**Strategy** appears three times, and each occurrence is answering a different "how would you
add X". `Checker` decides whether output is correct, so a problem with floating-point answers is a
constructor argument rather than a branch in the judging loop. `ScoringPolicy` decides what a
group is worth *and* whether judging may stop early, which keeps ICPC and IOI rules out of
`Judge.evaluate` entirely. `SubmissionLimiter` decides who may submit, so a contest can run a
tighter policy than practice without the service knowing what a cooldown is.

**State machine.** `SubmissionStatus` plus the `_LEGAL` adjacency table is the workflow, written
as one dict so it reads like a diagram. `Submission.transition` is the only mutator and it raises
`IllegalStatusError` on an illegal move. The interesting entry is `COMPILING -> QUEUED` and
`RUNNING -> QUEUED`: a sandbox failure re-queues the submission, and modelling that as a legal
transition rather than a special case is what keeps retry logic honest.

**Producer/consumer.** `SubmissionQueue` is a heap guarded by a `Condition`; `JudgeWorker` threads
block on `take` and `JudgeService.submit` is the producer. The queue holds submission *ids*, not
objects, so the registry stays the single source of truth and the heap never has to compare
`Submission` instances. `join` lets the demo wait for quiescence without polling.

**Decorator.** `CachingSandbox` wraps any `Sandbox` and memoises identical runs. Rejudges and the
sample tests that every contestant runs against the same input make this worth real money, and it
is a wrapper rather than a flag because caching is orthogonal to how execution happens — a
production sandbox gets it for free.

**Observer.** `JudgeListener` has `on_queued`, `on_started` and `on_judged`. `Scoreboard`
maintains best-score-per-(user, problem); `DispatchLog` records pickup order, which is how the
demo proves the priority queue actually prioritises. Neither is known to `Judge`.

**Composite** is `AllLimiters`, which is a `SubmissionLimiter` made of `SubmissionLimiter`s and
returns the specific `Admission` that refused rather than a generic composite message.

**Null object** is `NoLimiter`, so `JudgeService` never writes `if self._limiter is not None`.

**Facade.** `JudgeService` is the only class a caller touches: submit, get, start, drain, shutdown.
Everything about heaps, threads, conditions and limiters is behind it.

## Key decisions and trade-offs

I chose to make the sandbox an interface with a simulated implementation, and to say loudly that
this file does not execute anything. In an interview the sandbox is a five-minute conversation
about namespaces and seccomp, and then you get on with the design; in a repository, actually
running untrusted code would be irresponsible and would make every other class untestable. The
cost is that the demo proves the orchestration and not the isolation. I would flip only in a real
system, where the `Sandbox` implementation becomes the thing that gets a security review and
everything above it stays exactly as written.

I chose to separate status from verdict, and to give `Verdict` a severity ordering so that folding
per-test results is `min` over a declared enum order. A single "state" field that goes
`QUEUED, RUNNING, ACCEPTED, WRONG_ANSWER` seems simpler right up to the first query that wants
"everything still running" or "everything judged today", at which point half the enum is a
lifecycle and half is an outcome and no index helps. Severity ordering earns its keep in
`_classify`: a program that times out *and* prints garbage is `TLE`, because the contestant needs
the first cause, not the last symptom.

I chose to put the early-exit decision on `ScoringPolicy` rather than on `Problem` or on a flag.
Whether you may stop at the first failed group is a *consequence* of how you score: all-or-nothing
scoring cannot be affected by later groups, so continuing is pure waste, and partial scoring
cannot stop, because the points are exactly the information you would be throwing away. The demo
shows the same submission running one group under `AllOrNothingScoring` and three under
`SubtaskScoring` — for a real judge that ratio is most of the compute bill. The trade-off is that
early exit costs contestants diagnostic information, which is why practice mode should run
everything even when the contest does not.

I chose per-(user, problem) rate limiting over a global per-user limit. The abuse this prevents is
binary-searching the hidden tests by resubmitting the same solution with one constant changed —
one bit of test data per submission — and a global limit either has to be tight enough to block
honest work on other problems or loose enough to permit the attack. I also implemented two limiter
kinds rather than one, because they bound different things: `CooldownLimiter` bounds the rate,
`PendingQuotaLimiter` bounds the depth, and only the second stops one user with a very slow
solution from filling every worker slot. I would add a token bucket as a third for the "twenty
submissions an hour, but bursts are fine" policy that most sites actually want.

I chose to have the queue hold ids and the service hold the registry, rather than putting
`Submission` objects on the heap. Ids keep the heap orderable without giving `Submission` a
comparison operator it has no business having, they make cancellation trivial (the worker checks
status at dequeue), and they are what the design would look like anyway once the queue is Redis
and the registry is Postgres. The cost is a dictionary lookup per dequeue and the possibility of a
dangling id, which `get` turns into `UnknownSubmissionError`.

I chose to re-queue on `SandboxError` with a bounded attempt count rather than scoring it as a
runtime error. Blaming the contestant for the judge's own failure is the single worst bug this
system can have — it is invisible, it is unfair, and it happens exactly when a machine is sick. The
bound matters as much as the retry: without `attempts < 3` a permanently broken sandbox turns the
queue into an infinite loop.

## Concurrency and failure modes

The shared mutable state is the submission registry, the heap, the scoreboard, the sandbox cache
and each limiter's counters. Every one of them has a lock, and the load-bearing decision is what
those locks do *not* cover: `JudgeService._judge_one` holds no lock while `Judge.evaluate` runs.
Judging is the slow operation — compiling and running dozens of tests — so serialising it would
make the worker pool decorative. The registry lock is held for a dictionary lookup, the queue's
`Condition` for a heap push or pop, and the scoreboard's lock for a compare-and-store.

The scoreboard race is the textbook lost update: two workers finish two of the same user's
submissions at the same instant, both read the current best of 40, both write their own score, and
the higher one is lost if it lands first. `Scoreboard.on_judged` therefore does the read and the
write in one critical section. The limiter race is the same shape and more visible to users: two
browser tabs clicking Submit simultaneously both see "no submission pending", so `admit` checks
and records under one lock rather than two.

The queue's `(priority, sequence, id)` key is a correctness detail, not a style choice. Without the
monotonically increasing sequence number, two submissions with equal priority would fall through to
comparing ids — so FIFO fairness inside a priority would silently become alphabetical, and the heap
would be one type change away from trying to compare `Submission` objects.

What still breaks. A worker that dies mid-judge leaves a submission stuck in `RUNNING` forever;
there is no lease or heartbeat here, and the fix is a visibility timeout that returns un-acked
submissions to the queue after N seconds — which in turn requires judging to be idempotent, which
it is, because the only mutation is on the submission itself. `PendingQuotaLimiter.release` is
called after judging, so a crash between dequeue and completion leaks a pending slot and the user
is throttled until someone restarts the process; a lease would fix that too. `CooldownLimiter`
grows one entry per (user, problem) pair ever seen and only shrinks when `evict_idle` is called,
which nothing calls automatically. Cancellation is racy by construction: `_judge_one` checks the
status at dequeue, so a submission cancelled while it is already running will still be judged, and
the cancel is only honoured for work that has not started. And the whole system is in-process
memory, so a restart loses the queue — a real judge writes the submission to durable storage before
returning the id, and the queue holds ids precisely so that is a small change.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The sandbox dies halfway through a submission. That is your failure, not the
> contestant's, so scoring it `RUNTIME_ERROR` is wrong — but retrying it without a bound turns one
> broken machine into an infinite loop that eats the whole worker pool. And whichever you choose,
> the contestant's pending-quota slot must not come back until the submission is genuinely
> terminal, or a user resubmitting in a loop occupies every worker while staying under quota.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A submission is queued and judged out of band; the caller gets an id immediately rather than
  blocking on the tests.
- Verdicts are a closed enum and tests are objects, not tuples with an index the reader has to
  remember.

### Senior — expected
- Status and verdict are **separate** — a submission is `JUDGED` *with* `WRONG_ANSWER`, and
  `QUEUED` with no verdict — and illegal lifecycle transitions raise instead of being tolerated.
- Untrusted code runs behind an interface the rest of the system knows nothing about, and the
  whole judge is testable against a simulator with no `exec` anywhere.
- Per-test classification has a defined precedence, and reproducibility is protected: `TLE` reports
  the limit, not the observed runtime, so a verdict does not depend on machine load.
- Hidden tests never leak expected output. Only samples show a diff.
- The scoreboard's read-modify-write and the limiter's check-and-record each happen under one lock,
  and no lock is held while a submission is being judged.

### Staff — differentiators
- Separates infrastructure faults from contestant faults, bounds the re-queue, and says why an
  unbounded retry is worse than an `INTERNAL_ERROR` verdict.
- Releases the quota slot on completion rather than on dispatch, and can explain the abuse that the
  other choice enables.
- Names what a lease and a visibility timeout would fix — the worker that dies mid-judge, the
  leaked pending slot — and observes that this is only safe because judging mutates nothing but the
  submission itself.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Actually running the submitted code, in-process, with `exec`. Even in an interview answer this is
the thing that ends the conversation. The submission is hostile input; it goes in a sandbox in
another process, and the interesting part of the answer is the list of what that sandbox turns off.

Collapsing status and verdict into one enum. It reads fine for about ten minutes, and then every
query about work in flight has to enumerate outcome values, and every retry has to reason about
whether `WRONG_ANSWER` is a state you can leave.

Judging inline in the submit call. It makes the endpoint's latency the judging latency, ties
throughput to the web tier, and means a slow submission blocks a request thread. Submit enqueues
and returns; everything else is a worker.

Comparing output with `==` on the raw strings. Trailing newlines and trailing spaces then decide
who wins the contest. Token comparison is the sane default and float problems need a tolerance,
which is why the checker is a strategy.

Reporting the observed runtime for a `TLE`. The judge kills the process at the limit and therefore
never observes the true runtime; reporting anything else is a fiction, and reporting a number that
varies with machine load makes verdicts irreproducible.

Giving every language the same time limit. A Python solution to the same problem is routinely three
to ten times slower than C++, so a uniform limit silently makes the problem unsolvable in half the
languages you claim to support.

Leaking the expected output on hidden tests. One wrong submission per test and the contestant has
your entire test file. Only samples show a diff.

Scoring per test when the problem setter wrote subtasks. Per-test scoring rewards a brute force
that happens to pass many small cases; subtasks exist so the setter can say "these tests are the
n <= 1000 case, worth 30 points, all or nothing."

Treating a sandbox crash as a runtime error. It blames the contestant for your outage, and it is
undetectable after the fact.

Forgetting the queue is a priority queue. During a contest, practice submissions and rejudges will
otherwise starve the thing that people are actually waiting on.

## Follow-up questions

1. **What exactly is in the sandbox?** A forked process in fresh user/pid/mount/net namespaces,
   dropped to an unprivileged uid, with a seccomp-bpf allowlist that denies `socket`, `ptrace`,
   `mount`, `clone` and `execve`; a cgroup v2 `memory.max` so the kernel kills on OOM rather than
   the judge polling; `setrlimit` for CPU, file size, open files and process count; a wall-clock
   killer in the parent, because CPU time and wall time diverge under sleeps; a read-only rootfs
   with a tmpfs scratch directory; and bounded stdout capture so an infinite `printf` cannot fill
   the disk. gVisor or Firecracker if you want a second layer.
2. **How do you scale to a fleet of judge machines?** The queue becomes Redis or SQS, workers
   become processes on many hosts, and the submission registry becomes a database. `JudgeWorker`
   and `SubmissionQueue` are the only classes that change shape. The new problems are exactly-once
   delivery (solved by making judging idempotent and keying on submission id) and CPU calibration,
   because a time limit that is fair on one machine is not on another.
3. **How do you make verdicts reproducible across machines?** Pin the compiler version and flags,
   pin CPU frequency scaling off, isolate a core per worker, and prefer instruction counts over
   wall clock for the limit if you can afford `perf`. Failing all that, run a calibration binary on
   each host and scale limits by the measured ratio, and be honest that TLE near the boundary is
   probabilistic.
4. **A submission is stuck in RUNNING because a worker died. What now?** Add a lease: the worker
   claims the submission with a deadline and renews it while judging. A sweeper returns expired
   claims to the queue. This is the same visibility-timeout pattern SQS uses, and it works only
   because re-judging is idempotent.
5. **How do you support interactive problems?** The judge stops being "run once, compare stdout"
   and becomes two processes wired together with pipes under a turn limit. `Sandbox` grows a
   `run_interactive(artifact, judge_program, limits)` and `Checker` disappears for those problems,
   because the interactor decides correctness as it goes.
6. **How would you add a new verdict such as "output limit exceeded"?** Add the member to `Verdict`
   in the right severity position, set a flag on `ExecutionResult`, and add one branch to
   `Judge._classify`. Nothing else changes, which is the point of folding through a declared
   ordering rather than a pile of comparisons.
7. **How do you rejudge a whole problem after fixing the test data?** Enqueue every submission at
   `Priority.REJUDGE` so live traffic keeps priority, run against the new tests, and keep both
   results — contestants will ask why their score changed. `CachingSandbox` must key on the test
   input, which it does, so unchanged tests are still free.
8. **Should partial scores update the scoreboard immediately?** During a contest with a frozen
   scoreboard, no — you compute standings from stored results at unfreeze. The `Scoreboard`
   listener already receives every judged submission, so freezing is a display concern rather than
   a data concern, which is the argument for the observer being outside `Judge`.
9. **How do you stop one user from monopolising the queue during a contest?** The two limiters
   here, plus fair-share dispatch: instead of a global heap, keep a queue per user and round-robin
   between them, which bounds the damage even when the limits are set too loosely.

## Complexity

Let `G` be the number of groups in a problem, `T` the total number of tests, `S` the number of
submissions and `W` the number of workers.

`JudgeService.submit` is O(log S) for the heap push plus O(1) for the registry insert and O(1) for
the limiter, and it never touches the sandbox — that is what makes it a millisecond operation. The
limiter is O(1) in time and O(distinct (user, problem) pairs) in space.

`Judge.evaluate` is O(T) sandbox runs in the worst case, each O(1) from the judge's point of view
because the cost is the contestant's program. With `AllOrNothingScoring` the expected cost is the
tests up to and including the first failing group, which for a wrong submission is usually the
first group — this is the difference between a judge that survives a contest and one that does not.
Checking is O(length of output) for all three checkers. Folding verdicts is O(T), scoring O(G).

`SubmissionQueue.take` is O(log S) and blocks otherwise. Throughput is O(W) judgements in parallel
because no lock is held during evaluation; the practical ceiling is CPU cores, since each judged
test is a real process on a real core.

Space is O(S) submissions with O(T) test results each, plus O(distinct runs) in the sandbox cache —
which is unbounded as written and wants an LRU in production.

## Run it

```bash
python3 problems/online-coding-judge/solution.py
```

The demo queues submissions before any worker exists to show the lifecycle standing still, then
starts one worker and proves contest submissions overtake a practice one queued first. It walks a
correct solution, a wrong one (showing the diff on the sample and hiding it on the hidden test), a
slow one that gets partial credit for the subtask it passed, a compile error that runs no tests, a
crasher, a memory hog, and a Python solution that survives only because of the language time
multiplier. It then judges the same source under all three scoring policies to show 0 / 50 / 75 out
of 100 for identical behaviour, and counts the groups actually executed under early exit versus
full run. Finally it exercises the checkers, rejects an illegal lifecycle transition, drives the
per-problem rate limiter through pending-quota and cooldown rejections on a fake clock, and runs a
pool of workers against a shared scoreboard.
