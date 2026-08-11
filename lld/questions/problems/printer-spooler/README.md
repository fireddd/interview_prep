# Printer Spooler

> One priority queue, a pool of printers that are not interchangeable, and jobs that fail halfway
> through.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/printer-spooler)

## Problem

An office has three printers and forty people. One printer is fast but mono, one is slow and mono,
one does colour and A3 and is glacial. Somebody sends a forty-page duplex handbook, somebody else
sends a one-page colour poster, and the person who sent a two-page contract needs it before their
meeting starts. You are writing the spooler: the thing that holds the queue, decides which device
each job goes to, and copes when a device runs out of paper halfway through a job.

Two details make this more than a queue. The first is that the printers are not interchangeable. A
job has requirements — colour, duplex, paper size — and a printer has capabilities, and dispatch is
only allowed to consider devices that actually satisfy the requirements. This is a filter, and it
has to happen before any notion of "which printer is best", because a fast printer that cannot do
A3 is not a candidate at any price. It also means a job can be *unsatisfiable*, and the right place
to find that out is at submission, not after it has sat in the queue for an hour.

The second is that jobs fail after they start. Paper runs out, a tray jams, an operator takes the
device away. At that moment the job is no longer in the queue — it was popped, assigned, and half
printed — so "requeue it" is a real operation with real questions attached: does it keep its
priority (yes), does it keep its place among equals (yes, if you sequence at submission), how many
times do you retry before giving up (bounded, or a jamming printer will chew the same job forever),
and does the user get told. A spooler that only models the happy path is a list.

## Requirements

### Functional

1. Spool a job with an owner, a document, requirements (pages, copies, colour, duplex, paper) and
   a priority.
2. Reject at submission any job that no printer in the pool could ever satisfy.
3. Order the queue by priority, FIFO within a priority, with a total and reproducible order.
4. Dispatch only to printers whose capabilities satisfy the job and which have enough paper.
5. Choose among the eligible printers via a swappable selection policy.
6. Hold and release a queued job without it losing its place in the queue.
7. Cancel a job whether it is queued, held or printing; a printing job stops the device.
8. Pause, resume and take offline a printer; a paused device leaves the rotation and work already
   running on it finishes.
9. Requeue a job that fails mid-print, up to a bounded number of attempts, then mark it failed with
   the reason.
10. Report queue order, per-printer state and counters for submitted, completed, cancelled, failed
    and requeued.

### Non-functional

Dispatch is O(printers) per job after an O(log n) pop, because it runs on the submission path and
whenever a device frees up. The queue order must be deterministic — two jobs spooled in the same
millisecond must have a defined order, which is why the tiebreak is a sequence number rather than a
timestamp. Client threads submit while the dispatch loop assigns, so the queue and the printer
states are guarded. Nothing may be lost: a job that has been popped from the queue and started is
still the spooler's responsibility until it is completed, cancelled or failed. Time is injected, so
a print room that takes forty minutes of simulated wall-clock runs in microseconds.

### Out of scope

The actual rendering pipeline — PostScript, PCL, drivers, spool files on disk. Network discovery
and printer protocols. Accounting and quotas per user or department, which would be a policy on top
of `submit`. Secure or pull printing, where the job waits at the device for a badge tap. Persistence
across a restart of the spooler process. Multi-page-per-sheet layout and finishing options like
stapling — new capability flags, and deliberately not modelled so the capability matching stays
readable.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `PaperSize` | The paper sizes the room knows about. |
| `ColourMode` | Mono or colour, as a requirement and as a capability. |
| `Priority` | Bulk to urgent; named so callers cannot invent an arbitrary number. |
| `JobRequirements` | What the document needs, including derived sheet count for duplex. |
| `PrinterCapabilities` | What a device can do, and `satisfies(requirements)`. |
| `JobStatus` | Queued, held, printing, completed, cancelled, failed. |
| `PrintJob` | The unit of work: requirements, priority, attempts, timestamps, sort key. |
| `PrinterState` | Idle, busy, paused, out-of-paper, offline. |
| `PrinterStats` | Completed, failed, pages printed and busy seconds per device. |
| `Printer` | One device: capabilities, paper, injected fault, and the print interval. |
| `PrinterSelector` | Interface choosing among the printers that can already do the job. |
| `FastestPrinterSelector` | Shortest predicted print time; optimises the job in hand. |
| `LeastLoadedSelector` | Fewest pages so far; crude wear levelling across the pool. |
| `NearestPrinterSelector` | Same floor as the owner if possible, then fastest. |
| `SpoolerStats` | Submitted, completed, cancelled, failed, requeued, rejected. |
| `PrintSpooler` | The queue, the dispatch loop, job and printer control, the event log. |
| `MutableClock` | Injected time, so the whole print room is deterministic. |
| `build_room` | Constructs the three-printer office used throughout the demo. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`PrintSpooler` is the facade. `PrintJob`, `Printer`, `JobRequirements` and the status enums cross
the boundary as values you read. The queue structure and the order it is kept in are not part of
this contract; the *observable* order is.

### `submit(owner, document, requirements, priority=NORMAL) -> PrintJob`
Spool a document.

- **Guarantees** the returned job is queued, has a stable id, and holds a sequence number assigned
  **once, here**. That number is the tiebreak within a priority class, which is what makes queue
  order total and reproducible — two jobs spooled in the same millisecond still have a defined
  order, and no later operation reassigns it.
- **Raises** `NoCapablePrinterError` if **no printer in the room could ever** satisfy the
  requirements. Nothing is queued and nothing is charged. Note the deliberate weakness of the
  check: it tests capabilities only, never current state, so a device that is offline or out of
  paper still counts as capable and a job for it is accepted rather than refused.
- **Does not** dispatch. Submission and assignment are separate; call `dispatch`.

### `dispatch() -> int`
Assign as many queued jobs to free printers as capabilities allow. Returns the count.

- **Guarantees** a job is only ever handed to a printer whose capabilities satisfy it and which has
  paper. Selection policy runs *after* that filter and can never override it.
- **Guarantees** the whole filter-select-mark-start sequence is one critical section, so two
  concurrent submissions cannot be handed the same idle device and no job is popped and lost.
- **Guarantees strict head-of-line order.** If the job at the head cannot run right now, dispatch
  **stops** — it does not skip ahead to a job that could. That is a fairness decision with a real
  cost: an A3 poster at the head blocks mono work while the colour device is busy. It is the
  version that cannot starve anybody, and swapping it for skip-ahead means accepting that an
  urgent A3 job can wait forever behind a stream of mono jobs.
- Idempotent in the useful sense: calling it when nothing can be assigned returns `0` and changes
  nothing.

### `hold(job_id)` / `release(job_id)`
- **Guarantees** a held job **keeps its place**. Its sequence number is never reassigned, so
  releasing it puts it back exactly where it was among its equals rather than at the back.
- **Raises** `InvalidJobStateError` — you may only hold a queued job, and only release a held one.
  A printing job cannot be held; use `cancel`.

### `cancel(job_id) -> None`
Works on queued, held **and printing** work.

- **Guarantees** a printing job stops the device immediately and the device returns to rotation.
- **Guarantees nothing about pages already emitted.** They are on the tray. The job is marked
  cancelled and the spooler moves on, which is what a real spooler does and what users find
  surprising.
- **Raises** `InvalidJobStateError` on an already-terminal job. Cancelling twice is an error, not a
  no-op, because the second caller is usually acting on stale information.

### `take_offline(printer_id)` / `pause_printer(printer_id)` / `resume_printer(printer_id)`
Two deliberately different severities.

- `pause_printer` takes a device out of rotation **and lets its current job finish**. It is a
  soft-drain, and it is a no-op on a busy device's current work.
- `take_offline` is hard failure: whatever is printing goes **back to the queue** with its attempt
  count incremented. Honest consequence — three offline events can fail a job that never jammed,
  because device faults and job faults share one counter.

### `load_paper(printer_id, sheets)` / `set_selector(selector)`
`load_paper` returns an out-of-paper device to idle. `set_selector` swaps the choice policy at
runtime and applies from the next `dispatch`; jobs already assigned keep their printer.

### Failure and retry semantics
Consumables are checked when a job **finishes**, not when it starts, so the interesting case is a
job that was viable at dispatch and is not viable ten pages in.

- **Guarantees** a job that fails after starting is returned to the queue with its **original
  priority and original sequence number**, so it lands at the front of its priority class, not the
  back. Right for latency; wrong if that job is what is poisoning the device.
- **Guarantees** retries are **bounded**. After the attempt limit the job becomes `FAILED` with the
  reason attached and stops consuming the pool. Without that bound the highest-priority job cycles
  against a jamming device forever and blocks everything behind it.

### `advance_to(moment, clock) -> None` / `next_event_at() -> float | None`
The simulation driver. **Guarantees** jobs complete at their exact finish times and that dispatch
runs after each completion, so a device never sits idle with runnable work in front of it. Time is
injected — forty minutes of print room costs microseconds.

### Read-only views
`printer(id)`, `job(id)`, `queued_ids`, `stats`, `log`. `queued_ids` shows the queue in dispatch
order **without consuming it** — what the printer-queue dialog renders. All snapshots; never read
`queued_ids` and then act on position, because a completion between the two changes it.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — one FIFO queue, first idle printer

Spooled documents go on a `deque`; when a device frees up, pop the head and hand it over. Right for
a room with one printer.

**What breaks.** The head is a 200-page A3 colour duplex report and the free device is the mono A4
in the corner. Meanwhile a two-page boarding pass sits behind a 400-page manual. Capability is not
a check you bolt on after popping — it changes what "next" means.

### V2 — priority heap plus a capability filter

Jobs sort on `(-priority.value, sequence)`: higher priority first, FIFO inside a class. The
tiebreak is the sequence and not `submitted_at`, because a burst spools four jobs in one clock tick
and a timestamp tie hands the order to heap comparison. Dispatch considers only printers where
`available and can_print(job)`.

**What breaks.** Three printers pass the filter and the code takes whichever the dict yields — a
choice made by accident, when the office wants the fastest device for an urgent job and the one on
your own floor for a payslip. And an A3 job in an all-A4 room queues forever, silently.

### V3 — a selection strategy, and a fairness decision

`PrinterSelector` becomes an interface with three implementations, and `submit` rejects up front
what no device could ever satisfy. The pointed choice is in `dispatch`: when the head cannot run it
**returns** rather than scanning past it, because skipping ahead starves that job behind an endless
stream of A4 work.

**What breaks.** The device lies. A printer jams at page 180 of 200, or goes offline mid-job — and
the job was popped from the queue, so it exists only inside the `Printer`. It is lost, and its
owner is told nothing.

### V4 — the job owns a state machine

Shipped. `PrintJob.status` runs queued → held → printing → completed/cancelled/failed, so a popped
job is still the spooler's property. `take_offline` hands back whatever was running and `_requeue`
returns it with `attempts` incremented; after `MAX_ATTEMPTS` it becomes `FAILED` with a reason,
because unbounded retry means the top-priority job cycles against a jamming device forever. `hold`
never reassigns the sequence, so releasing restores a job's place.

**What it costs.** Held jobs stay in the heap, popped and re-pushed on every dispatch. A requeued
job keeps its original sequence, re-entering ahead of newer work — right for latency, wrong when
that job is what jams the device. And one undispatchable head blocks the whole pool: fairness
bought with throughput, on purpose.

## Design patterns

**Strategy** is `PrinterSelector`, and the interesting part is what it is *not* responsible for.
Capability and consumable filtering happens in the spooler before the selector is called, so a
selection policy never has to know what A3 means — it receives a list of printers that can already
do the job and answers one question: which one. That is why `NearestPrinterSelector` can be written
with a directory lookup and nothing else, and why adding "cheapest per page" is a class rather than
an edit to dispatch.

**Command** is `PrintJob`: an object carrying everything needed to execute later, plus the state
that accumulates as it is attempted. Making the job an object rather than a tuple in a queue is
what lets it be held, cancelled, requeued with its attempt count intact, and reported on.

**State machine** appears twice, deliberately separated. The job moves queued → printing →
completed, with held, cancelled and failed as the branches; the printer moves idle → busy → idle,
with paused, out-of-paper and offline as the ways it leaves rotation. Keeping them separate is what
makes "cancel a printing job" expressible — the job goes to cancelled, the printer goes back to
idle, and neither has to know the other's vocabulary.

**Facade** is `PrintSpooler`. It is the only thing the client, the admin console and the simulation
loop talk to; the heap and the printer objects stay behind it, which is where the lock is and
therefore the only place concurrency has to be reasoned about.

**Value objects** are `JobRequirements` and `PrinterCapabilities`, both frozen. `satisfies` living
on the capabilities — rather than as a free function or a chain of ifs in dispatch — means adding a
capability axis touches one method, and the derived `sheets` property keeps the duplex arithmetic
(round up, then multiply by copies) in exactly one place.

## Key decisions and trade-offs

I chose to make capabilities data on a single `Printer` class rather than a subclass per device
type. Colour, duplex and paper size are independent axes; a class hierarchy would need
`ColourDuplexA3Printer` and the combinatorics get silly by the third axis. Everything that varies
is a field, and `satisfies` is a three-line predicate. I would flip only if devices started
*behaving* differently — a device that needs a warm-up cycle, or one whose job submission is
asynchronous over the network — because that is behaviour, not data.

I chose to reject unsatisfiable jobs at submission rather than queue them. Queueing them is the
softer option and it produces the classic support ticket: a job that sat in the queue all afternoon
because nothing in the building does Letter paper. The trade is that a job which *would* be
satisfiable once a device comes back online is now refused; that is why the check is against
capabilities only, not against consumables or current state — a printer that is offline or out of
paper still counts as capable.

I chose to leave held jobs in the heap and mark them, rather than removing and reinserting them.
Removal from a binary heap is O(n) and reinsertion would need the original sequence number
preserved anyway. Marking means `_next_job` has to pop, set aside and push back the held entries,
which is O(held) per dispatch — fine when holds are rare, which they are. If holds were common I
would keep a separate held table and a heap of only dispatchable jobs.

I chose to stop dispatch at the head of the queue when the head cannot run, rather than skipping
ahead to a job that can. This is the fairness decision in the file and it is a real trade: strict
head-of-line means the A3 poster blocks the mono queue while the colour device is busy, and
skipping ahead means an urgent A3 job can be starved indefinitely by a stream of mono work. I chose
the version that cannot starve. In an office I would probably flip it to "skip ahead but age the
skipped job's priority", which gets throughput without unbounded starvation.

I chose to check consumables at `finish` rather than only at `start`. Checking only at start makes
the demo pass and models nothing: paper is shared, and the interesting case is precisely the job
that was viable when it was dispatched and is not viable ten pages in. Modelling the failure at the
end is what forces `_requeue` to exist, which is where the real design content of this problem
lives.

I chose bounded retries with a constant limit rather than infinite requeue. A device with a
mechanical fault will fail every job it is handed; without a bound, the highest-priority job cycles
between the queue and the jamming printer forever, and because it is highest priority it blocks
everything behind it. Three attempts and a `FAILED` status with the reason attached is the version
an operator can act on. A refinement worth mentioning is to blacklist the failing *device* after N
consecutive failures rather than failing the job, which is a circuit breaker at the right layer.

## Concurrency and failure modes

The shared mutable state is the heap, the job table and every printer's state. Submissions come
from client threads, dispatch and completion come from the spooler loop, and administrative
operations (hold, cancel, pause) come from an admin thread. One `RLock` on the spooler guards all
of it; it is re-entrant because `cancel` and `take_offline` call into methods that take the lock
again. The critical sections are a heap push or pop plus a few field writes, and an office produces
a handful of operations per second, so a single lock is the right granularity — per-printer locking
would add a lock-ordering problem to dispatch, which must compare printers before choosing one.

The race that matters is submit-versus-dispatch: two clients spool jobs while the loop is assigning
work, and without a lock two jobs can be handed to the same idle printer, or a job can be popped
and lost while a printer transitions. Holding the lock across the whole of `dispatch` — filter,
select, mark printing, start — closes it. The demo proves the submission side: eight threads spool
forty documents, and the pool prints exactly eighty pages, meaning nothing was printed twice and
nothing was lost.

What still breaks. A job cancelled while it is printing stops the device, but the pages already
emitted are already on the tray — the model marks the job cancelled and moves on, which is exactly
what a real spooler does and exactly what confuses users. A printer taken offline mid-job requeues
that job with its attempt count incremented, so three offline events can fail a job that never
actually jammed; distinguishing device faults from job faults would need two counters.
`_requeue` re-enqueues with the original sequence number, so a retried job goes to the front of its
priority class, which is right for latency and wrong if the job is the one poisoning the device.
And the spooler holds job records forever: there is no retention policy, so the job table is the
one structure that grows without bound.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** One printer has a mechanical fault, and the job it keeps failing on is the
> urgent one at the head of the queue. Every requeue puts it straight back at the front of its
> priority class, it is dispatched to the same faulty device again, and because dispatch refuses
> to skip past the head, the entire office queues behind one jam. A retry loop without a bound is
> not a retry loop, it is a starvation machine.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Jobs queue by priority and are handed to a printer; the queue is not a plain list scanned every
  time.
- Requirements and capabilities are objects with a `satisfies` relation, not booleans compared by
  hand at the dispatch site.

### Senior — expected
- Capability filtering happens before selection, so a selection policy never has to know what A3
  means and an unsatisfiable job is refused at submission rather than aging in the queue.
- A job that fails **after** it started is still the spooler's responsibility: it is requeued with
  its priority and its place intact, and retries are bounded so a faulty device cannot chew the
  same job forever.
- Job state and printer state are two separate machines, which is what makes "cancel a printing
  job" expressible without either side learning the other's vocabulary.
- Queue order is total and reproducible — the tiebreak is a submission sequence number, never a
  float timestamp, and a hold never reassigns it.

### Staff — differentiators
- Names head-of-line blocking versus skip-ahead as the fairness trade it is, picks one, and says
  what the other buys — and that the real answer is skip-ahead plus priority ageing.
- Points out that requeueing on a device fault and requeueing on a job fault share one attempt
  counter, so three offline events fail a job that never jammed, and that these want two counters.
- Observes that the right circuit breaker is on the *device* — blacklist a printer after N
  consecutive failures — rather than on the job, and that the job table grows without bound because
  nothing here has a retention policy.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Treating printers as interchangeable and discovering the capability problem when the colour poster
comes out of the mono printer as a grey rectangle. Capability filtering is the first step of
dispatch, not a validation afterthought.

Modelling device types with a class hierarchy. Three independent boolean axes produce eight
subclasses and no behaviour differences.

Queueing work nobody can print. It is invisible until somebody asks why their job never came out.

Sorting the queue by timestamp alone. Two jobs submitted in the same millisecond then have an
undefined order, which makes the queue non-reproducible and the tests flaky.

Rebuilding or re-sorting the whole queue on every submission. A heap is the data structure for
this; sorting a list per submit is O(n log n) on the hot path.

Losing a job that fails mid-print. It has already been popped, so if the failure path does not
explicitly requeue it, it is simply gone — and the user's only signal is that nothing came out.

Retrying forever. A jammed device plus an unbounded retry equals one job cycling for eternity at
the head of the queue, blocking everything behind it.

Cancelling a printing job by removing it from the queue. It is not in the queue any more; cancel
has to reach the device.

Letting priority starve everything else. Urgent jobs must be rare by policy, or the queue needs
ageing — otherwise "urgent" is just the priority everybody selects.

## Follow-up questions

1. **How would you stop one user monopolising the pool?** Per-user fair queueing: one sub-queue per
   user and round-robin between them, or a quota that demotes a user's priority once they exceed a
   page budget in a window. The heap key becomes `(priority, user's turn, sequence)`.
2. **How do you handle a printer that fails every job?** A circuit breaker per device: after N
   consecutive failures take it out of rotation and alert, rather than failing the jobs. That moves
   the bound from the job to the device, which is where the fault actually is.
3. **What if a job must not be reprinted after a partial print — payslips, cheques?** The job needs
   an at-most-once flag: on failure it goes to a manual-intervention state instead of being
   requeued. That is the same at-least-once versus at-most-once choice as any retry system.
4. **How would you support pull printing, where the job waits until the user taps a badge?** A new
   job state (`WAITING_AT_DEVICE`) and a release call keyed by user and device. Dispatch then
   selects a device at release time rather than at submit time, which changes when the capability
   filter runs but not what it does.
5. **How do you make the queue survive a spooler restart?** Persist the job records and their state
   transitions; on boot, jobs in `PRINTING` are ambiguous — the pages may or may not have come out —
   so they need either an operator decision or a device query. That ambiguity is inherent, not a
   design flaw.
6. **How would you add scheduled printing — this batch at 2am?** A ready-at time on the job and a
   dispatch filter that ignores jobs whose time has not come. At that point the queue is a
   scheduler, and the natural key is `(ready_at, priority, sequence)`.
7. **The selection policy should change during the day — nearest printer at 9am, least-loaded
   overnight.** `set_selector` already exists; the decision of when to call it belongs outside the
   spooler. The important property is that jobs already queued are unaffected, because selection
   happens at dispatch time, not at submit time.
8. **How would you report progress on a long job?** The device reports pages emitted; the job gains
   a `pages_printed` counter updated during the interval rather than at the end. That turns the
   print interval from a single event into a stream, and the requeue logic then knows how many
   pages to reprint.

## Complexity

Let `n` be the queue depth, `p` the number of printers and `h` the number of held jobs.

`submit` is O(p) for the capability check plus O(log n) for the heap push. `_next_job` is
O((h + dead) log n) because held and cancelled entries are popped and, for held ones, pushed back —
amortised O(log n) when holds are rare. `dispatch` is O(p) per assignment for the filter and the
selector, plus the pop, so O(k(p + log n)) for `k` assignments in one pass.

`hold`, `release` and `cancel` are O(1): they flip a status field, and the queue notices on the next
pop. That is the payoff for lazy deletion — the alternative, removing from the heap, is O(n).

`Printer.start` and `finish` are O(1). `advance_to` processes one completion event at a time, so it
is O(events × (p + log n)), where events is bounded by jobs plus retries.

Space is O(n) queued entries, O(p) printers, and O(total jobs) for the job table and the event log,
which are the two structures that need a retention policy in production.

## Run it

```bash
python3 problems/printer-spooler/solution.py
```

The demo sets up a three-printer office and sends a mono document, an A3 colour poster and a duplex
handbook through it, showing each landing on the only device that can do it and the duplex job
waiting rather than being mis-assigned; rejects a Letter-paper job at submission; builds a queue and
shows an urgent job jumping it while FIFO holds within a priority; holds and releases a job to prove
it keeps its place; cancels one queued job and one that is mid-print; pauses and resumes a device;
runs a printer out of paper ten pages into a job and watches the job requeue and finish elsewhere;
jams every device in the room to show retries bounded at three attempts and a failed job with a
reason; contrasts two selection policies on identical work — one device doing everything versus
even wear across three; routes by floor with a third policy; and finishes with eight threads
spooling forty documents, which come out as exactly eighty pages.
