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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
