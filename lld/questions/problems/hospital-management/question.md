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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
