# Extensions — Printer Spooler

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

All three are aimed at the same place — the README's hard case, where a job comes back to the queue
after it has already started printing. Tier 1 stops the retry landing on the device that just broke
it, tier 2 stops one broken device holding the room hostage, and tier 3 asks what the spooler is
entitled to promise about pages it has already put in a tray.

Time stays injected throughout — every extension runs a print room in microseconds, and none of
them sleeps.

## Extension 1 — Retry somewhere else *(SDE-1)*

**Ask.** Two new selection policies. One prefers the device with the most paper left after the job.
The other refuses to hand a job back to a printer that has already failed it.

**Requirements.**
1. `PaperHeadroomSelector` picks the roomiest tray among equally capable candidates, because
   `can_print` only checks the tray at the moment of the decision.
2. `RetryElsewhereSelector` remembers which devices each job has been tried on and prefers a fresh
   one. It must be a *preference*: when every candidate has already failed, it still returns a
   printer, because the selector contract has no "no thanks".
3. The two must compose — "roomiest device I have not already jammed on" is one wrapper around the
   other, not a third class.
4. The memory must not grow with history. Entries are dropped once their job is terminal.
5. Zero changes to the core file.

**Contract delta.** None. Both are `PrinterSelector` implementations passed to the constructor or
`set_selector`. Capability filtering, priority order and bounded retries are untouched; only *which*
eligible device a job lands on changes, which the core already documents as the selector's job.

**Why this tier.** The seam is already cut and labelled — `dispatch` filters by capability and
consumables, then asks the selector. The exercise is noticing that the core's own failure demo
(three attempts, all on the same jamming device, while two healthy printers sit idle) is a
*selection* problem and not a retry problem, and that the fix therefore costs nothing. The demo runs
the identical room under both selectors: `FastestPrinterSelector` burns all three attempts on `p0`
and the job ends FAILED; wrapping it makes attempt two go to `p1` and the job completes.

Solution: [`extension_1_retry_elsewhere.py`](extension_1_retry_elsewhere.py)

## Extension 2 — Quarantine, and the starvation it creates *(Senior)*

**Ask.** Count consecutive failures per device. After a threshold, take the device out of rotation
for a cooldown. Then deal with what that does to the queue.

**Requirements.**
1. Quarantine rides the existing printer state machine — a quarantined device is PAUSED, so every
   existing availability query keeps working — and expires on a clock, into probation.
2. Out of paper does not count. It already removes the device from rotation and needs a human;
   quarantine exists for the failure that leaves the device *available*.
3. `resume_printer` still means "an engineer fixed it" and outranks the cooldown.
4. A head-of-queue job whose only capable device is quarantined must not freeze the room, and must
   not be deferred indefinitely either. Overtaking is bounded and counted.
5. A parked job keeps its queue position and is always released again.

**Contract delta.** A job may be HELD without its owner asking, and a printer PAUSED without an
operator asking. `queued_ids()`/`queue_depth` omit parked jobs while they are parked;
`parked_ids()` reports them. Ordering becomes "priority order, except that a head with no eligible
device may be overtaken at most `max_parks` times". Bounded retries, capability filtering and
submit-time rejection are unchanged.

**Why this tier.** The quarantine itself is a counter and a timestamp. What makes it Senior is that
it breaks a rule the core file went out of its way to state: `dispatch` refuses to skip a blocked
head, *because skipping it is how you starve it*. That refusal is safe only while "no eligible
printer" is transient. Quarantine makes it durable — pull the one colour device for five minutes and
a colour job at the head holds two idle mono printers hostage for five minutes. Two individually
correct rules, jointly a stalled print room; the demo shows the stall before it shows the fix.

The resolution reuses machinery rather than adding it: the blocked head is *parked* with the
existing `hold`/`release` pair, which the core already guarantees preserves queue position because
the sequence number is never reassigned. And the park budget is finite — when it runs out the room
stalls on purpose, because the alternative to a stall is a job that is politely deferred forever,
which is the starvation we started from.

Solution: [`extension_2_quarantine.py`](extension_2_quarantine.py)

## Extension 3 — Half a document is already in the tray *(Staff)*

**Ask.** A device dies at page 37 of 80. Decide what the spooler promises about a job it cannot see
inside, and make it keep that promise.

**Requirements.**
1. Model the driver's honesty in grades: exact page, a bounded window, or nothing at all.
2. Let the owner declare which promise the document needs, defaulting to today's behaviour so no
   existing caller changes.
3. Refuse, at submit, a promise the room's hardware cannot support.
4. Produce an accounting for every job: pages emitted twice, pages never emitted, and for a job that
   is abandoned, which device holds which pages so a human can shred them.
5. The core file's current behaviour must survive as one of the options, measured rather than
   assumed.

**Contract delta.** `submit(..., recovery=...)` is new and defaults to `Recovery.REPRINT`, which is
the core behaviour exactly. A resuming job's `requirements.pages` is rewritten to the *remaining*
pages while it waits for its retry and restored on termination —
`original_requirements(job_id)` is authoritative throughout. An abandoned job can reach FAILED on
attempt 1, so `MAX_ATTEMPTS` becomes an upper bound rather than a target. `ledger(job_id)` joins the
contract: a completed job reports its duplicates, a failed one reports what is sitting in which
tray.

**The tension.** A print system is expected to promise two things:

* **Completeness** — every page of the document ends up in the tray.
* **No duplicates** — no page is ever emitted twice, because a second copy of page 12 of a
  dismissal letter is a confidentiality incident, not an inefficiency.

When a device dies mid-document and the driver cannot say where, these are not both satisfiable.
Restart at or below the true last-good page and you get completeness at the cost of duplicates;
restart above it and you get no duplicates at the cost of a silent gap. The size of the trade is
exactly the driver's uncertainty window: zero pages for an exact driver, twice the window for a
bounded one, the entire document for an opaque one.

`solution.py` resolves this silently, always the same way, and never mentions it: `_requeue` is a
heap push, so every failure is a full reprint. That is right for the memo and wrong for the letter,
and the caller cannot tell which one they got.

The resolution has three parts. First, the spooler stops promising an *outcome* and starts promising
an *accounting* — "we do not know" is an acceptable answer, "we did not record it" is not. Second,
the choice between the two promises moves to the caller, because only the caller knows whether the
document is a memo or a dismissal. Third, and least comfortable, the spooler refuses work it cannot
underwrite: asking for page-level resume in a room of opaque drivers raises at submit, the same
shape as the core's `NoCapablePrinterError` but extended from a capability of the happy path
(colour, duplex, paper) to a capability of the *failure* path.

Two details worth defending. Resume believes the driver's lower bound and never its upper bound,
because a duplicated page is visible in the tray and a missing page is silent. And abandonment is
conditional on something possibly having been emitted — an exact driver that proves nothing came
out makes the retry safe, while an opaque driver cannot prove it and so forfeits the retry. That
forfeit is the real price of the no-duplicate promise, and the demo prints it.

Solution: [`extension_3_partial_output.py`](extension_3_partial_output.py)
