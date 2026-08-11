# Hospital Management

> Two allocation problems wearing one uniform: slots that must be sold once, and beds that
> sometimes have to be taken back.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/hospital-management)

## Problem

You are designing the core of a hospital's operational system. Two things in it are genuinely
scarce. The first is a doctor's time, published as bookable slots: a patient takes one, may cancel
it, and the slot must come back to the pool when they do. The second is a bed, grouped into wards
by type, and beds behave differently from slots in one important way — an allocation already made
can be revoked.

That difference is the whole problem. Selling the same appointment slot twice is a familiar
booking race and the fix is a lock around check-and-claim. But when the intensive care unit is
full and a critical patient arrives, "sorry, no capacity" is not an acceptable answer if one of
the occupied beds is holding an elective admission that could safely be moved to a general ward.
So the allocator needs a policy: who may be displaced, by whom, and what happens to the person
displaced. Getting that wrong in the obvious direction — letting any higher-acuity arrival bump
anybody lower — produces a ward that thrashes, and letting nobody be bumped produces a hospital
that turns away critical patients while an elective admission occupies the last bed.

Around both of these sits the patient record. Every booking, cancellation, consultation,
admission, transfer and discharge appends to it, and nothing ever edits what is already there. It
is the only part of the design that is not about allocation, and it is the part clinicians
actually read.

## Requirements

### Functional

1. Doctors publish availability as discrete time slots; a slot is the bookable unit, not the
   doctor.
2. Book an appointment against a specific slot, refusing a slot already taken and refusing a
   patient who already has an overlapping appointment elsewhere.
3. Cancel an appointment and return the slot to the pool; mark completion or no-show, where a
   no-show does not return the slot.
4. Book by specialty rather than by doctor, with the choice of doctor made by a pluggable matcher.
5. Model wards of a given type with a fixed set of beds, and admit a patient to a free bed.
6. When the ward is full, apply an allocation policy: a critical arrival may preempt an elective
   admission for the last bed, and the displaced patient is relocated rather than abandoned.
7. Discharge a patient, leaving the bed in a cleaning state that is not immediately allocatable.
8. Append every one of these events to an immutable patient visit history.
9. Report a census — occupied over capacity per ward — and verify that every occupied bed maps to
   exactly one active admission.

### Non-functional

Booking and admission are both racy: two receptionists can claim one slot, and two clinicians can
claim one bed. Both check-and-claim sequences must be atomic, and the code must say which lock
covers what. Determinism matters because appointments are about time, so the clock is injected and
the demo owns it. The patient history must be append-only, since a record that can be rewritten is
not evidence. Allocation must be O(beds in ward) at worst — a hospital has hundreds of beds, not
millions, and clarity beats an index here.

### Out of scope

Billing, insurance and coding, which is a bigger system than this one. Clinical decision support,
drug interactions and prescribing. Staff rostering, which is the constraint problem that produces
the availability this system consumes. Operating theatre scheduling, where the resources are
multi-dimensional (surgeon, anaesthetist, theatre, kit) and the problem becomes a genuine
constraint solver. Persistence, replication and the audit requirements that would come with real
patient data.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `TimeSlot` | A half-open interval, and the only place overlap is defined. |
| `Availability` | One bookable slot on one doctor's calendar and the appointment holding it. |
| `Doctor` | Identity, specialty, and the slots they publish. |
| `Appointment` | The booking itself, with its status state machine. |
| `AppointmentService` | Books, cancels, completes and no-shows appointments; owns the slot lock. |
| `DoctorMatcher` | Strategy: given the eligible doctors, pick one and a slot. |
| `EarliestAvailableMatcher` | Soonest appointment wins — what the patient wants. |
| `LeastLoadedMatcher` | Fewest bookings wins — what the clinic manager wants. |
| `Triage` | Acuity as an `IntEnum`, so preemption reads as a comparison. |
| `Bed` | One bed and its state: free, occupied, cleaning. |
| `Ward` | A named pool of beds of one `WardType`. |
| `Admission` | A patient in a bed, with triage level, admission time and outcome. |
| `BedAllocationPolicy` | Strategy: when the ward is full, who may be displaced. |
| `NoPreemptionPolicy` | Nobody. First come, first served. |
| `TriagePreemptionPolicy` | Strictly higher acuity may displace an occupant at or below a floor. |
| `AdmissionService` | Allocates beds, applies the policy, relocates the displaced, discharges. |
| `PatientRecord` | Demographics plus an append-only list of `VisitEntry`. |
| `VisitEntry` | One immutable line of history. |
| `PatientRegistry` | The record repository. |
| `Hospital` | Facade wiring registry, appointments and admissions to one clock. |
| `ManualClock` | The injected clock the demo drives by hand. |
| `HospitalError` | Base exception; `SlotUnavailableError`, `DoubleBookingError`, `NoBedAvailableError`, `InvalidStateError` and `UnknownEntityError` specialise it. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`Hospital` wires the pieces together but does not hide them: `hospital.appointments.book(...)` and
`hospital.admissions.admit(...)` are the intended call style. `Appointment`, `Admission`, `Bed`,
`PatientRecord` and `VisitEntry` cross the boundary as values you read.

### `register_patient(name, born, allergies=()) -> PatientRecord`
Creates the record both services will append to. **Guarantees** the two services share one history
per patient — that is what the shared registry buys, and it is why they take it by injection.

### `appointments.book(patient_id, doctor_id, slot_id) -> Appointment`
Claim a specific published slot.

- **Guarantees** the read-slot, verify-free, verify-patient-free, write-booking sequence is one
  critical section. Two receptionists racing for the last slot produce exactly one appointment.
- **Raises** `SlotUnavailableError` if the slot is already taken; `DoubleBookingError` if this
  patient already holds an **overlapping** appointment anywhere else — a patient cannot be in two
  consulting rooms at once, and that check is a different failure from the slot being gone.
  Neither leaves a partial booking.

### `appointments.book_next(patient_id, specialty, matcher=None) -> Appointment`
Book by specialty and let a matcher choose the doctor.

- **Guarantees** the matcher only ever sees doctors of the requested specialty, and that the same
  atomicity applies as for `book`.
- **Does not** guarantee which doctor you get, or that a second identical call picks the same one.
  Earliest-available and least-loaded give genuinely different answers, because the busiest
  cardiologist is often the one with the earliest gap.
- **Raises** `SlotUnavailableError` when nothing is bookable.

### `appointments.cancel(id)` / `complete(id, notes)` / `mark_no_show(id)`
Three terminal transitions from `SCHEDULED`, and the difference between them is what happens to
the slot.

- `cancel` **returns the slot to the pool** — that is the entire point of cancelling.
- `mark_no_show` **does not.** The time is gone, the doctor sat there, and the record should say
  so. Collapsing no-show into cancel quietly manufactures capacity that never existed.
- **Raises** `InvalidStateError` on any second transition. Cancelling a cancelled appointment is
  an error, not a no-op, because that is the classic double-refund bug.

### `admissions.admit(patient_id, ward_type, triage) -> Admission`
The one operation where an allocation already made can be revoked.

- **Guarantees** find-free-bed, choose-victim, release-victim, relocate-victim and place-arrival
  all happen inside **one** critical section. Six clinicians racing for two beds get exactly two
  distinct allocations and four refusals — never one bed with two occupants.
- **Guarantees** a displaced patient is **relocated by this call**, not handed back to you as an
  obligation. If no general bed exists, they are recorded on the ward waiting list — with a history
  entry saying so — rather than being silently dropped.
- **Guarantees** the policy decides *who may be displaced*; the service keeps the invariant. A
  policy can never leave a patient in no bed and no list.
- **Raises** `NoBedAvailableError` when the ward is full and the policy nominates nobody. Nothing
  has moved: no bed changes state and nobody is displaced.
- **Not idempotent.** A client that times out and retries can displace a *second* elective patient.
  There is no request key here, and adding one is the right fix.

### `admissions.discharge(admission_id, outcome='discharged') -> Admission`
- **Guarantees** the bed goes to `CLEANING`, **not** `FREE`. It is not allocatable until
  `mark_cleaned`. Returning it straight to the pool would report capacity the hospital does not
  physically have, which is the failure that actually hurts.
- **Raises** `InvalidStateError` on an already-discharged admission.

### `admissions.mark_cleaned(bed_id) -> Bed` / `clean_all() -> int`
The explicit turnaround step. **Raises** `InvalidStateError` on a bed that is not cleaning.

### The patient record
- **Guarantees append-only.** Every booking, cancellation, consultation, admission, preemption,
  relocation and discharge adds a line, and **nothing ever edits a line already written**. A
  correction is a new entry. A record you can rewrite is not evidence.
- `history(patient_id)` and `entries_of(kind)` return the entries in the order they happened.

### Read-only views
`appointments.for_patient`, `appointments.schedule_of`, `admissions.active_admissions()`,
`admissions.census()`, `admissions.ward(name)`. `census()` is occupied-over-capacity per ward and
is a snapshot — never read it and then decide whether to admit, because `admit` exists precisely to
make that decision atomically.

### `admissions.check_invariants() -> None`
A self-check, not a normal operation: every occupied bed maps to exactly one active admission and
vice versa. **Raises** `InvalidStateError` if that has been broken. Worth calling in tests, because
it is the property a lost update destroys.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — book a doctor at a datetime

`book(patient, doctor, when)` appends to a list after scanning that doctor's existing bookings for
a clash. It reads exactly like the paper diary it replaces.

**What breaks.** "Free" is never established. Dr Chen works 09:00–12:00 and nothing in the model
says so, so a 03:00 booking is accepted; meanwhile every caller re-derives interval arithmetic to
ask whether 14:15 for thirty minutes collides with 14:00 for thirty. Availability has to be
published, not inferred.

### V2 — doctors publish discrete slots

`Doctor.publish` produces `Availability` objects and the slot becomes the bookable unit. Overlap is
defined once, on `TimeSlot`, and booking is "is this slot free?".

**What breaks.** Two receptionists read the same `Availability` as free and both write; the second
assignment overwrites the first and two patients turn up at 10:00 with a card each. And the check
is one-sided — the same patient is happily booked with cardiology and dermatology at 10:00, in two
rooms at once.

### V3 — one lock over the whole check-and-claim

`book` holds `_lock` across `is_free`, `_patient_busy` and the write, so finding and claiming are
one step and the patient's own calendar is part of the test. `DoctorMatcher` moves "which
cardiologist?" out of the service: soonest for the patient, least-loaded for the manager.

**What breaks.** Beds are the same shape and a harder question. A full ICU cannot simply refuse: a
critical arrival at 02:00 when the last bed holds an elective knee patient is a clinical decision,
not an error code — and whether you may bump differs by hospital. Nor is a discharged bed
immediately reusable.

### V4 — allocation as a policy that must rehouse the displaced

Shipped. `BedAllocationPolicy.choose_victim` returns `None` or an `Admission`.
`TriagePreemptionPolicy` needs **strictly** greater acuity, so equals never thrash, and only moves
occupants at or below `preemptible_at`, so an urgent patient is never bumped for a critical one.
Crucially `_preempt` then calls `_relocate`: the displaced patient goes to a general bed, and
failing that gets a `waitlist` entry. Discharge leaves the bed `CLEANING`, invisible to
`_free_bed`.

**What it costs.** One lock per service is coarse — right for a clinic booking a few a second, and
the scaling path is a lock per doctor and per ward, which this deliberately does not build.
Allocation scans every bed in every matching ward. Relocation is one hop only: the displaced
patient never preempts in turn, so a cascade is impossible and a full general ward makes the
waitlist a log line, not a queue.

## Design patterns

**Strategy**, twice, on the two axes that actually vary. `BedAllocationPolicy.choose_victim`
answers "the ward is full, whose bed may this arrival take" and has two implementations that
differ only in policy, not mechanism: the demo runs the identical critical arrival against both and
shows one preempting an elective admission while the other raises `NoBedAvailableError`. The
service does the relocating and the bookkeeping in both cases, which is what keeps the policy
class down to five lines and makes a third policy — say, one that prefers the patient closest to
discharge — a class rather than a refactor. `DoctorMatcher` is the second axis: the demo shows
`EarliestAvailableMatcher` and `LeastLoadedMatcher` giving different answers to the same request,
because the busiest cardiologist happens to have the earliest gap.

**Repository** is `PatientRegistry`. It is deliberately small — register, get, iterate — and it
exists so that neither service knows how records are stored. The two services take it by
constructor injection, which is also what guarantees they append to the same history.

**Facade** is `Hospital`. It earns its place because the collaborators have to agree on a clock
and a registry, and because the operations a caller actually performs cross service boundaries.
It does not hide the services; `hospital.admissions.admit(...)` is the intended call style, and
the facade only owns the wiring plus the one cross-cutting operation, registration.

**State machine**, twice more and both small. `AppointmentStatus` goes scheduled to completed,
cancelled or no-show, with `InvalidStateError` on any second transition — cancelling a cancelled
appointment is the classic double-refund bug. `BedState` goes free to occupied to cleaning to
free, and the cleaning state exists precisely so that a discharge does not silently make a bed
allocatable before anyone has turned it over.

**Injected clock.** Every timestamp in the record, every slot comparison and the length-of-stay
calculation read from a `Clock` callable. `ManualClock` lets the demo discharge a patient "after
30h" in microseconds and makes the printed history byte-identical on every run.

## Key decisions and trade-offs

I chose to make preemption a policy object rather than an `if triage is CRITICAL` inside the
allocator. The clinical rule is genuinely contested — some units never preempt, some allow it only
from elective, some allow it across the board with a consultant's sign-off — and it changes per
hospital and per ward. Putting it behind `choose_victim` means the service keeps the invariant
(one bed, one active admission, displaced patient relocated) and the policy keeps the judgement. I
would flip to a hard-coded rule only in a single-tenant system where the rule is regulatory and
fixed, and even then the seam costs five lines.

I chose to require strictly greater acuity for preemption, and a separate floor on who is
preemptible at all. Either rule alone is insufficient. Without strict inequality, two critical
patients displace each other in a loop as arrivals interleave. Without the floor, a critical
arrival can bump an urgent patient, which is clinically wrong — the urgent patient is in intensive
care for a reason. Encoding both makes `TriagePreemptionPolicy` boring to read, which is the goal
for code that decides who loses a bed.

I chose to relocate the displaced patient inside the allocation call rather than return them to
the caller. That makes `admit` do two allocations under one lock and is the reason the lock is
reentrant, which is a real cost in complexity. The alternative — hand the caller a "you must now
place this person" obligation — is worse: it makes the invariant that everyone is somewhere
depend on a caller remembering to honour it, and the first caller that forgets loses a patient.

I chose one hospital-wide lock for beds and one service-wide lock for slots, rather than a lock
per ward and per doctor. Bed allocation stops being a per-ward decision the moment preemption
exists, because a critical ICU arrival moves an elective patient into a general ward, so two
independently locked pools would need a lock ordering to avoid deadlock. Slots could reasonably be
locked per doctor and that is the obvious next step under load — a clinic books a few appointments
a second, and the coarse lock is the right default until it is not.

I chose to leave a discharged bed in `CLEANING` rather than returning it straight to `FREE`.
Turnaround time is a real constraint that bed managers plan around, and modelling it costs one
enum value and one explicit `mark_cleaned` call. Skipping it produces a system that reports
capacity the hospital does not have, which is the failure mode that actually hurts.

I chose an append-only record over mutable fields with an audit log alongside. The audit log is
the thing you would build second, after someone edits a diagnosis and nobody can prove what it
said before. Making the history the primary structure means corrections are new entries, which is
how clinical records work and how they have to be defended.

## Concurrency and failure modes

Two contended pools, two locks, both held across the entire check-and-claim. In
`AppointmentService.book` the sequence read-slot, verify-free, verify-patient-free, write-booking
happens under one lock; splitting it would let two threads both see a free slot and both write.
The demo proves it: six threads race for a single published slot and exactly one wins. In
`AdmissionService.admit` the sequence find-free-bed, choose-victim, release-victim, relocate,
place happens under a reentrant lock, and six threads racing for two ICU beds produce exactly two
distinct bed allocations and four `NoBedAvailableError`s. `check_invariants` then asserts that the
set of occupied beds and the set of active admissions are identical, which is the property a lost
update would break.

The reentrancy is deliberate and worth naming: `admit` calls `_preempt`, which calls `_relocate`,
which calls `_place` — all under the same lock. With a plain `Lock` that self-deadlocks. With an
`RLock` it is correct, at the cost that the critical section is long enough to include two bed
searches.

What still breaks. There is no reservation-then-confirm split, so a crash between the bed being
marked occupied and the record entry being appended leaves a bed allocated with no history line;
in a persistent system those two writes belong in one transaction. Preemption is not idempotent
under retry — a client that times out and retries an admission can displace a second elective
patient — which argues for an idempotency key on the admission request. The relocation search
looks only at general wards, so a displaced patient in a hospital with no general capacity lands
on a waiting list with no further mechanism to re-place them; a real system would have a transfer
queue that retries on every discharge. And the clock is injected but not validated, so a caller
that hands back a clock stepping backwards produces negative lengths of stay rather than an error.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The ICU is full and a critical patient arrives. The last bed holds an
> elective admission. Bumping them is one allocation *and* a second one — the displaced patient
> has to end up somewhere, inside the same critical section, or two clinicians racing can each
> displace the same person. And the comparison rule has to be strict: allow "at least as acute" and
> two critical arrivals displace each other in a loop; allow bumping anyone lower and a critical
> arrival evicts an urgent patient who is in intensive care for a reason.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Slots are booked and cancelled, beds are admitted and discharged, and the entities are classes
  with a status enum rather than dicts with a `"booked"` string.
- The bookable unit is a slot on a doctor's calendar, not the doctor.

### Senior — expected
- Both check-and-claim sequences — the slot and the bed — are atomic, and the preemption path is
  atomic *including the relocation*, which is why the lock has to be reentrant.
- Preemption is a policy object, not an `if triage is CRITICAL` in the allocator, because the rule
  differs per hospital and per ward and is genuinely contested.
- A no-show does not return the slot and a cancellation does; a discharge leaves the bed cleaning
  rather than free. Both are one enum value that stops the system reporting capacity it lacks.
- The patient record is append-only, so a correction is a new entry rather than an edit.

### Staff — differentiators
- Notices that `admit` is not idempotent under retry — a timed-out client re-admitting displaces a
  second elective patient — and proposes a request key rather than hoping.
- Says the bed write and the history append should be one transaction, because a crash between
  them leaves an allocated bed with no line explaining it.
- Names the relocation search as incomplete: a displaced patient with no general capacity lands on
  a list with nothing that retries them on the next discharge, and a real system needs a transfer
  queue.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling the doctor as the bookable resource instead of the slot. It looks simpler until you need
two clinics, a half day of leave, or a slot length that varies by appointment type, and by then
availability is encoded in three places.

Checking that a slot is free and then booking it in two separate lock scopes, or with no lock. The
same time-of-check-to-time-of-use bug as every allocation problem, and a clinic hits it every
Monday morning.

Only checking the doctor's calendar on booking. A patient can be double-booked across two doctors
just as easily, and the failure surfaces as a missed appointment rather than an error.

Not returning the slot on cancellation, or returning it on a no-show. Those are two different
events with opposite effects on capacity, and conflating them is what makes the clinic's
utilisation numbers wrong.

Treating triage as a string or a plain `Enum`. The whole allocation rule is a comparison; make the
type comparable and the policy becomes one line that reads like the clinical rule.

Letting any higher-acuity arrival preempt anyone lower. It sounds right and it produces a ward
where an urgent patient is moved out for a critical one who is then moved out for a second
critical one. Strict inequality plus a preemptible floor is the minimum.

Preempting and then forgetting the displaced patient. The bed is freed, the new admission is
recorded, and a human being has quietly disappeared from the system. Relocation is part of the
operation, not a follow-up task.

Marking a discharged bed as immediately free. It over-reports capacity, and the ward will notice
before the software does.

Making the patient record a mutable set of fields. The first time a diagnosis is corrected you
lose the ability to say what was known when, which is the one thing a medical record exists to
establish.

## Follow-up questions

1. **How would you handle recurring appointments, like weekly physiotherapy?** Generate the slots
   as a series and book them as a unit, with an all-or-nothing rule so a partially bookable series
   fails cleanly. The interesting part is cancellation semantics: this occurrence, or the series.
2. **How do you stop the ICU thrashing when arrivals are all critical?** Add hysteresis — a
   minimum dwell time before an admission becomes preemptible — and make the policy prefer the
   occupant closest to a planned step-down. Both are changes inside `choose_victim`.
3. **What if the displaced patient has nowhere to go?** Today they land on a waiting list and stop
   moving. The real design is a transfer queue drained on every discharge, plus an escalation when
   a patient has waited past a threshold; that queue is the missing collaborator in this file.
4. **How would you scale the booking path?** A lock per doctor, since slots on different calendars
   never contend. Beyond one process, the slot row is the natural optimistic-concurrency unit:
   claim with a compare-and-set on a version column and retry once on conflict.
5. **How do you support overbooking, where clinics deliberately sell more slots than they have?**
   Make the slot's capacity a number rather than a boolean and let the policy decide the
   overbooking factor by appointment type. The no-show rate is the input, which is why the record
   tracks no-shows as a distinct status.
6. **How would you add an emergency department with no appointments at all?** It is the admission
   path without the appointment path: patients arrive with a triage level and compete for beds
   directly. Nothing in `AdmissionService` assumes an appointment preceded it, which is the point
   of keeping the two services separate.
7. **How do you prevent a patient being admitted twice?** Index active admissions by patient id
   and check it under the same lock, exactly as `_patient_busy` does for appointments. It is the
   same invariant on a different resource, and its absence here is a deliberate simplification.
8. **What would you change to make this multi-site?** Wards gain a site, the matcher gains a
   distance or travel-time term, and the bed allocator becomes two-level: find the site, then the
   ward. The policy interface survives, which is the argument for it being a policy.

## Complexity

Let `D` be doctors in a specialty, `S` slots per doctor, `W` wards of a type and `B` beds per
ward.

`AppointmentService.book` is O(A) in the patient's own appointment count for the overlap check
plus O(1) for the slot claim; `A` is small by construction, and a real system would index by day
to make it O(1). `book_next` costs whatever the matcher costs: `EarliestAvailableMatcher` is
O(D·S) because `free_slots` sorts, and `LeastLoadedMatcher` is the same with a different key. Both
would become O(D log S) with a per-doctor sorted structure of free slots, which is the change to
make when a doctor publishes a year of availability rather than a day.

`AdmissionService.admit` is O(W·B) to find a free bed, and on the preemption path another O(W·B)
to gather occupants plus O(B) inside the policy, plus the relocation search. For a hospital that
is a few hundred operations under a lock held for microseconds. `discharge`, `mark_cleaned` and
`admission` are O(1) apart from the ward lookup. `census` is O(W·B) and `check_invariants` the
same.

Space is O(patients + appointments + admissions) with the history growing monotonically per
patient — the one structure with no bound, and the one that genuinely should not have one.

## Run it

```bash
python3 problems/hospital-management/solution.py
```

The demo runs a clinic and a ward on a manual clock. It publishes availability, books, and shows
both refusals the booking path owes you — the slot already sold and the patient already busy at
that time — then cancels and proves the slot came back by rebooking it. It runs the same request
through two matchers to show them disagreeing, records a consultation and a no-show in the
history, then fills a two-bed ICU and lands a critical patient on it: the elective admission is
preempted, relocated into a general ward, and the urgent patient beside it is untouched. The same
arrival against `NoPreemptionPolicy` is refused, which is the whole argument for the seam. It then
discharges, shows the bed sitting in cleaning rather than free, prints one patient's history as a
narrative, and finishes with two contention tests: six threads for two beds, and six threads for
one appointment slot.
