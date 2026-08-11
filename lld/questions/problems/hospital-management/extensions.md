# Extensions — Hospital Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Every extension keeps the two properties the core exists to protect — one bed maps to exactly one
active admission, and nothing ever edits a line already written in a patient record — and each one
asserts both.

## Extension 1 — Hysteresis and the nearest exit *(SDE-1)*

**Ask.** Two new rules for who loses a bed. First: a patient placed five minutes ago is not
preemptible, however sick the new arrival is. Second: among the occupants the clinical rules
already allow you to move, prefer the one whose step-down was planned soonest.

**Requirements.**
1. The dwell rule stacks on *any* policy rather than being a copy of `TriagePreemptionPolicy` with
   an extra clause — the strict-inequality and preemptible-floor rules must stay in one place.
2. The step-down rule keeps both safety rules exactly as they are and changes only the tie-break.
3. Planned step-down times are not a field on `Admission`.
4. Neither change costs the core file anything.

**Contract delta.** None. Both are `BedAllocationPolicy` implementations, passed to
`Hospital(clock, policy)` where `TriagePreemptionPolicy` goes today. `admit` keeps every guarantee
it makes; all that changes is who the policy nominates, which the contract already declines to
promise.

**Why this tier.** The seam is already cut and the README's follow-up questions ask for exactly
these two rules. The only real decisions are shape ones: `MinimumDwellPolicy` is a *decorator* —
it filters the candidate list and delegates the judgement, so it composes with a future
consultant-sign-off policy and is correctly a no-op over `NoPreemptionPolicy` — and the planned
step-down times live in a side table owned by the extension, because a ward-round estimate that
changes twice a day does not belong in an append-only clinical record. The demo shows the same
critical arrival refused at 08:05 and preempting at 09:01, with the undecorated policy asserted to
say yes at both times, so the difference is provably the decorator and not the scenario.

Solution: [`extension_1_dwell_hysteresis.py`](extension_1_dwell_hysteresis.py)

## Extension 2 — Ward transfers and the bed that belongs to nobody *(Senior)*

**Ask.** Patients step down from the ICU to a general ward. Add transfers, make cleaning take
*time* rather than a button press, and give the displaced patient the thing the README says is
missing: a queue that retries them when a bed comes back.

**Requirements.**
1. A transfer is one operation over two beds, and the patient is never in zero of them.
2. A transfer that has nowhere to go changes nothing — the patient stays exactly where they were.
3. A discharged bed becomes free only after a turnaround interval on the injected clock, and it
   counts as neither occupied capacity nor available capacity while it waits.
4. A patient displaced by preemption with no bed to relocate into is picked up automatically and
   placed on the next sweep.
5. Concurrent transfers into a ward with fewer beds than takers allocate each bed once.

**Contract delta.** A new operation, `transfer(admission_id, ward_type, reason) -> Admission |
TransferRequest`, which **does not raise** `NoBedAvailableError` — a transfer that cannot happen
now is queued, because unlike an admission there is no "turn them away" branch: the patient is
already inside the hospital. A transfer **ends one admission and starts another**, so an
`admission_id` held across a transfer is a discharged one. `census()` gains a second reason for
being only a snapshot. `admit`, `discharge` and `mark_cleaned` are untouched, and every placement
still goes through them.

**Why this tier.** The ordering is the whole answer and it is only one line either way. Claim the
target bed first and the patient briefly holds two, which over-counts a bed for the width of a
critical section. Release the source first and they briefly hold none — and "briefly" is doing a
lot of work, because the second half can fail, and then a discharged patient is standing in the
corridor with no admission to their name. Over-counting is recoverable; losing a patient is not.
The demo asserts the resulting record reads `admitted, discharged, transfer`, in that order,
because that is genuinely the order the beds moved in.

Two further things make this Senior rather than SDE-1. The composite has to be atomic against the
allocation it is made of, so `TransferCoordinator` borrows `AdmissionService`'s reentrant lock
rather than taking a second one — the beds it protects are the same beds, and a second lock would
need a documented ordering and buy nothing. And picking up the displaced patient without touching
the core needs a way to learn that a preemption happened: `WatchfulPolicy` sits in the existing
policy seam and records whom the policy nominated, then the coordinator *reconciles* that list
against who actually ended up in a bed. Reconciliation rather than an event hook, because a victim
may have been relocated successfully and because `admit` can be called without going through the
coordinator at all — which is also why dirty beds are discovered by scanning rather than
registered on discharge. That is the honest design when you are not the only writer.

Solution: [`extension_2_ward_transfers.py`](extension_2_ward_transfers.py)

## Extension 3 — What the queue promises *(Staff)*

**Ask.** The ward is full and patients are waiting. Decide what the waiting list actually promises
them, and decide what happens when a clinician overrides it.

**Requirements.**
1. State the promise in a sentence you would be willing to have read back to you in a complaint.
2. Serving strictly by acuity must be demonstrated to starve somebody, on a ward round where every
   individual decision is defensible.
3. The alternative ordering must be shown to bound the damage rather than abolish it, on the
   identical arrival script.
4. Overrides are a first-class operation with a cost, not an unmodelled fact of life.
5. Breaches are attributed: the ward must not be able to blame capacity for a wait it chose.

**Contract delta.** `admit` promises to allocate or raise `NoBedAvailableError` with nothing
moved, and a caller may treat that as a final answer. `WaitingList.arrive` returns `Admission |
Ticket` and never raises it: "no" becomes "not yet", and the obligation moves from the caller to
the hospital. A `Ticket` is a claim that outlives the call. The queue publishes a **bounded wait
per acuity band, not an order** — under `DeadlineOrder` a patient who has waited out an elective
promise is served ahead of an urgent arrival whose promise has not yet expired, so a serve log is
not a triage ranking and must not be read as one. `breach_report()` splits breaches into
`capacity` and `override`.

**The tension.** A system that always serves the sickest never serves anyone else. The demo runs
one bed, one elective arrival and five urgent ones against `StrictAcuityOrder` and the elective
patient is still waiting ten hours later — and there is no decision in that log you could point at
and call wrong. First-come-first-served fixes the starvation and kills people. Neither is
available, so the promise has to be something other than an order.

The resolution is to make acuity set a *deadline* rather than a rank: critical now, urgent within
an hour, elective within eight. `DeadlineOrder` serves the earliest deadline first, which is
indistinguishable from strict acuity under any load the ward can survive and diverges only where
strict acuity would have abandoned somebody. It is not free, and the demo does not pretend
otherwise: on the identical script it serves the elective patient at hour eight and pushes an
urgent patient ninety minutes past *her* promise. The claim is not that nobody breaches, it is
that the worst overrun is bounded (1h30 against 2h and growing) and that the breach lands on
someone the system can name, at a moment it can point to.

The second half is the override, and modelling it at all is the decision. Clinicians override
queues, because the triage number was taken twenty minutes ago by someone who had not seen the
latest bloods. A system that refuses to represent the override does not prevent it — it moves it
to a phone call, and then the queue's log becomes fiction and nothing is auditable. So the
override is legal, and it costs three things: a per-clinician budget, which makes it scarce; an
entry in the record of *every patient it passed*, naming the clinician and the reason, so the cost
is visible to the people who paid it; and an attribution in `breach_report`, so the resulting late
admission is booked to the override and not to capacity. A refused override is recorded too — the
attempt is evidence even when it fails. And an override buys a place in the queue, never a bed:
the demo asserts that overriding into a full ward moves nobody.

Solution: [`extension_3_queue_promise.py`](extension_3_queue_promise.py)
