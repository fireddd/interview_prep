# Extensions — Job Scheduler

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Business-day and month-end calendars *(SDE-1)*

**Ask.** Finance has two schedules cron cannot express. The end-of-day report must not run on a
bank holiday — the data does not exist on a closed day, so the slot should simply be dropped.
Payroll runs on the last Friday of the month at 17:00, and if that Friday is a holiday it must run
*earlier*, never later: paying staff a day early is fine, paying them a day late is not.

**Requirements.**
1. A `BusinessCalendar` holding the weekend definition and a holiday set — the only calendar
   knowledge anywhere in the extension.
2. `SkipHolidays(inner, calendar)`: a firing that lands on a closed day is dropped entirely; the
   job runs at the inner trigger's next open occurrence.
3. `RollBackToBusinessDay(inner, calendar)`: a firing on a closed day moves to the preceding
   business day at the same time of day.
4. `LastWeekdayOfMonthTrigger(weekday, hour, minute)`: "last Friday of the month at 17:00".
5. Both decorators wrap *any* `Trigger`, including each other, and a calendar that is never open
   must raise rather than loop forever.

**Contract delta.** None. These are `Trigger` implementations, so `add_job`, `run_pending`, the
heap key, the epoch and the idempotency log all behave exactly as documented.

**Why this tier.** `Trigger.next_fire_time(after)` takes its reference instant as an argument and
reads no clock, which is precisely the seam a calendar belongs in. If you found yourself adding a
holiday check inside `JobScheduler`, the Strategy axis was not being used.

**The trap.** Rolling *backwards* can produce an instant earlier than `after`. Return it and the
scheduler re-fires that slot on every pass, forever. The occurrence is spent — ask the inner
trigger for the following one.

Solution: [`extension_1_business_days.py`](extension_1_business_days.py)

## Extension 2 — Self-overlap policy *(Senior)*

**Ask.** The sync job is scheduled every 60 seconds but sometimes takes 150. Operations wants to
choose, per job, what happens when a firing comes due while the previous run is still going: drop
it, hold it until the current run finishes, or run it alongside. Today the scheduler cannot offer
any of the three, because a root job is re-armed in `_reschedule_after_run` — *after* its body
returns — so it can never overlap itself. What you get instead is a burst of back-to-back catch-up
runs the moment the slow run finishes.

**Requirements.**
1. Arm the next firing at **dispatch** rather than at completion, so a slow body no longer pushes
   its own schedule later and the job stays on the trigger's grid.
2. A per-job `OverlapPolicy`: `SKIP` (record the slot as `SKIPPED`, run nothing), `QUEUE` (hold the
   entry, release it in slot order when the in-flight run completes), `ALLOW` (run concurrently).
3. An in-flight table that is correct when a body raises — a job whose mark is never cleared wedges
   forever under `SKIP`.
4. Jobs with no policy set keep the core behaviour byte for byte.

**Contract delta.** For a job with a policy, "a root job is re-armed after it completes" becomes
"re-armed when it is dispatched". The caller must accept that `queue_depth` can include a firing of
a job that is currently running, and that a slot may be recorded as `SKIPPED` without ever
executing. `run_pending`'s at-most-once-per-`(job, slot)` guarantee is untouched: `QUEUE` re-pushes
the *same* slot, so the idempotency log still owns that question.

**Why this tier.** It adds state (in-flight counts, a deferral queue, an armed-slot set) that has
to stay consistent with the heap, the retry path and the `paused`/`DEDUPLICATED` branches of
`run_pending` — and it turns on one ordering decision.

**The ordering that matters.** Arm first, decide second. If the policy check ran before the
arming, a single skipped slot would break the chain and the job would never fire again. The
solution asserts exactly that.

Solution: [`extension_2_overlap_policy.py`](extension_2_overlap_policy.py)

## Extension 3 — At-least-once delivery and the idempotency contract *(Staff)*

**Ask.** Billing runs on this scheduler and the README promises at-most-once per `(job, slot)`
*within this process*. A retry and a restart both break it — a body that charged the card and then
threw never reached the success log, so the next attempt charges again. Decide what the scheduler
can honestly promise, write that promise down, and state what the job author must do in return.
Then demonstrate the duplicate the design tolerates rather than claiming it away.

**Requirements.**
1. Publish a stable idempotency key, `(job_id, scheduled_for)`, that is identical across attempts,
   retries and process restarts, and make it readable from inside a job body — without changing
   `Job.fn`'s signature.
2. Restate the guarantee as at-least-once, with in-process de-duplication demoted to an
   optimisation (a caught duplicate is still recorded as `DEDUPLICATED`; nothing may rely on it).
3. Show three job bodies against a store that survives a restart: one that ignores the contract,
   one that checks a dedup marker and then writes it as a second statement, and one that commits
   the effect and the marker in a single transaction.
4. Prove the outcome by counting invocations *and* effects: two invocations, two invoices for the
   first two; two invocations, one invoice for the third.

**Contract delta.** "At-most-once per `(job, slot)` within this process" is **withdrawn**. The new
promise is: every due slot is invoked one or more times; every invocation of a slot receives the
same key; duplicates are normal rather than incidents. In exchange the job author must derive the
effect's identity from that key (never from `now()` or a fresh UUID), commit the effect and its
dedup record atomically or use a natural-key upsert, and tolerate concurrent invocations of the
same key.

**Why this tier.** The code is small; the decision is not. The interesting work is choosing which
guarantee to give up, saying so in the contract, and pushing a named obligation onto the caller.

**The tension.** Exactly-once is not available. The in-memory log is written *after* the body, so a
crash between the effect and the log duplicates the charge. Writing the log first converts that
into a *silently skipped* charge — strictly worse — and still leaves a window between the log write
and the commit. No ordering of two writes to two systems is window-free. So the scheduler stops
promising exactly-once delivery and promises at-least-once plus a stable key, and exactly-once
*effects* become achievable only where they actually can be: inside the job's own transaction,
alongside its dedup record. `CheckThenMark` in the solution is the version that passes review and
still double-bills, which is why the demonstration matters more than the argument.

Solution: [`extension_3_at_least_once.py`](extension_3_at_least_once.py)
