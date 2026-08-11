# Course Registration

> Design registration week: capped sections, prerequisite rules that are boolean expressions rather
> than lists, and a waitlist that moves on its own when someone drops.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/course-registration)

## Problem

At the start of a term, several thousand students hit the registration system in the same hour to
claim seats in sections that hold twenty or thirty people each. A registration is only valid if the
student meets the course's prerequisites, is not already taking or has not already passed that
course, has no timetable clash with their other sections, and stays under the credit cap. When a
section is full, students join a waitlist and get promoted automatically as seats free up.

The part that carries the design is prerequisites. A naive model stores a list of course codes and
requires all of them, and it survives contact with the catalogue for about ten minutes: real
requirements read "CS201 with a C or better, and either MATH200 or STAT200, and junior standing".
That is a boolean expression tree over a transcript, with leaves that are not all the same kind of
thing. Modelling it as a composite gets you evaluation and — just as important — explanation: the
system should tell a student the three things they are missing, not display "not eligible".

The rest is a familiar seat-holding problem with a university flavour. Registration is a shopping
cart: students hold seats while they build a schedule and submit at the end, so an unsubmitted cart
has to expire or the popular sections are locked up by browsers. Dropping a course has to walk the
waitlist and promote someone — and that promotion has to re-check the rules, because the student
who joined the waitlist in September may have a timetable clash by the time a seat opens.

## Requirements

### Functional

1. Define courses with credits and a prerequisite expression combining course grades, alternatives
   and class standing.
2. Answer "can this student take this section, and if not, exactly what is missing".
3. Hold a seat with a TTL, confirm it, and expire it back into the section if never submitted.
4. Enforce prerequisites, duplicate enrolment, timetable conflicts and a credit cap on every
   registration.
5. Waitlist students when a section is full, still enforcing the same rules.
6. On a drop, promote from the waitlist through a pluggable policy, re-validating the candidate.
7. Skip a waitlisted student who has become ineligible rather than blocking the queue.
8. Report a student's current schedule and a section's waitlist.

### Non-functional

Locking is per section, since a seat is contended only with other students wanting that section.
Rule evaluation is pure and side-effect free, so it can run in the catalogue UI as a preview and in
the registrar's batch jobs without duplicating logic. Prerequisite evaluation is O(size of the
expression) with no I/O once a transcript is loaded. Cart expiry is driven by a stored deadline from
an injected clock.

### Out of scope

Tuition and billing, grading and transcript posting, degree-audit and graduation planning, instructor
permissions and override codes (mentioned as a follow-up), room and instructor scheduling for
sections, add/drop deadline policy and refund schedules, and multi-term planning.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Grade` | Ordered closed set of grades, comparable so `>= Grade.C` means something |
| `MeetingPattern` | Weekdays plus a daily time range; the conflict test |
| `Course` | Code, title, credits and its prerequisite expression |
| `Transcript` | Completed courses with grades, and derived standing |
| `Requirement` | Composite node: evaluate against a transcript and explain what is unmet |
| `NoPrerequisite`, `Passed`, `ClassStanding` | Leaves: always true, a course at a minimum grade, credits earned |
| `AllOf`, `AnyOf` | Composite nodes for conjunction and disjunction |
| `Section` | One offering: capacity, roster, waitlist, meeting pattern, its lock |
| `Enrollment` | Unit of work: student, section, state, hold expiry, waitlist position |
| `EnrollmentState` | held / enrolled / waitlisted / dropped / expired |
| `RegistrationContext` | The immutable snapshot every rule is evaluated against |
| `RegistrationRule` | One reason a registration can be refused |
| `PrerequisiteRule`, `DuplicateRule`, `TimeConflictRule`, `CreditLimitRule` | The four shipped rules |
| `WaitlistPolicy` | Strategy choosing who gets a freed seat |
| `FifoWaitlist`, `SeniorityWaitlist` | Queue order, or most credits earned first |
| `RegistrationService` | Facade: offer, admit, eligible, hold, confirm, waitlist, drop, sweep |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `RegistrationError` on a miss — `UnknownEnrollmentError`, `UnknownSectionError`. A caller never sees a bare `KeyError`.

### `offer(section) -> Section` / `admit(transcript) -> Transcript`
Registrar setup: publish a section, load a student's completed courses and grades.

### `eligible(student_id, section_id) -> tuple[bool, list[str]]`
The catalogue UI's preview: can this student take this course, and if not, exactly what is missing.
- **Guarantees** the explanation lists every unmet requirement — three missing items come back as
  three strings, and a disjunction comes back whole ("one of MATH200, STAT200") so the student does
  not fix the wrong branch.
- **Guarantees nothing about whether `hold` will succeed.** This answers the *prerequisite* question
  only. Duplicate enrolment, timetable clashes, the credit cap and seat availability are checked in
  `hold` and can all reject a student this call returned `True` for. Do not use it as a gate.
- Pure and side-effect free: safe to call from a UI, a batch job, or in a loop over a catalogue.

### `hold(student_id, section_id) -> Enrollment`
Put a seat in the cart.
- **Guarantees** every rule runs *before* any seat is touched, so a rejected registration leaves
  the section's roster untouched.
- **Guarantees** a held seat is a *taken* seat. The section reports it as unavailable to everyone
  else for the TTL — deliberately, so the section cannot look open while twenty carts hold it.
- **Raises** `PrerequisiteError`, `DuplicateEnrollmentError`, `ScheduleConflictError`,
  `CreditLimitError`, `SectionFullError`. Five distinct types because the student's next action
  differs for each; collapsing them into one is what produces "not eligible" support tickets.
- **Not atomic across sections.** The credit cap and the timetable check are evaluated against a
  snapshot of the student's other sections; two holds submitted concurrently for the same student
  can both pass. Only the seat count is protected exactly.

### `confirm(enrollment_id) -> Enrollment`
Submit the cart.
- **Raises** `HoldExpiredError` — the seat is already back in the section and may be gone;
  `InvalidTransitionError` for anything not currently held.

### `join_waitlist(student_id, section_id) -> Enrollment`
- **Guarantees** the same rule chain runs here as for `hold`, so a student who could never take the
  course is refused rather than told to wait. Only the capacity check is skipped.
- The returned enrolment carries the student's position. A waitlisted enrolment does **not** occupy
  a seat.

### `drop(enrollment_id) -> Enrollment | None`
- Returns the enrolment that was **promoted** off the waitlist into the freed seat, or `None` if
  nobody was waiting or nobody waiting was still eligible.
- **Guarantees** promotion re-runs the full rule chain against current state, and skips a candidate
  who has become ineligible rather than stalling the queue behind them. A skipped student is passed
  over silently — notifying them is a production concern this boundary does not cover.
- **Raises** `InvalidTransitionError` on an already-dropped or expired enrolment.

### Read-only views
`schedule_of(student_id)` and `waitlist_of(section_id)` are snapshots and go stale immediately
during registration week.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a roster set and a list of prerequisite codes

`Section` holds a `roster` and a capacity; `Course` holds `prereqs: list[str]`. Enrolling checks
`set(prereqs) <= transcript.completed`, then adds the student.

**What breaks.** CS301 needs *CS201 at a C or better, and either MATH200 or STAT200, and nine credits
of standing*. A flat code list cannot express "or", cannot express a minimum grade — cy passed CS101
with a D and sails through — and cannot express a condition that is not a course. Its refusal is
"not eligible", so the student cannot tell which of the three to go fix.

### V2 — `Requirement` as a composite expression

Prerequisites become a tree: `AllOf(Passed("CS201", Grade.C), AnyOf(Passed("MATH200"),
Passed("STAT200")), ClassStanding(9))`, built with `&` and `|`. Every node answers `satisfied_by`
*and* `explain`, so bo's rejection is three concrete unmet leaves instead of a shrug.

**What breaks.** Prerequisites are one refusal reason out of many. Already registered. Already
passed it. MWF 09:30 clashes with the MWF 09:00 you are holding. Eighteen credits is the cap. Next
year brings unpaid-fee holds and honours-only sections, and `enrol` is reopened every catalogue
year.

### V3 — a chain of `RegistrationRule` objects

Each reason is a class taking a `RegistrationContext` and raising its own error; the service walks
the list it was constructed with. `join_waitlist` runs the same chain — telling a student to queue
for a course they cannot take is worse than refusing them outright.

**What breaks.** The seat. Every rule passes for two students at 08:00:00 on registration day and
both are added to the last CS201-A place. And a full section is a dead end: forty students sit
refreshing the page waiting for a drop.

### V4 — a per-section lock, a cart, and a waitlist that re-checks

The capacity test and the roster write happen inside `section.lock`, and holds expire so a seat
parked in an unsubmitted cart comes back. `WaitlistPolicy` decides who gets a freed seat, and
`_promote` re-runs the whole rule chain on the candidate, because their schedule changed while they
waited; anyone no longer eligible is skipped rather than left blocking the queue.

**What it costs.** The rules run *outside* the section lock, deliberately: they read a student's
other sections without holding those locks, so two concurrent holds can slip past the credit cap.
Closing that needs a per-student lock taken before the section lock. Name that path; do not build it
unprompted.

## Design patterns

**Composite** is the centrepiece, at `Requirement`. `AllOf` and `AnyOf` hold children of the same
abstract type, so a requirement nests to any depth and the evaluator is two lines per node. The
`explain` method is what makes it worth the abstraction: each node reports its own unmet leaves, and
`AnyOf` wraps its children's reasons in "one of [...]", so a rejection message reconstructs itself
from the tree. `ClassStanding` exists to make the point that a leaf need not be a course at all.

**Chain of validation rules** — a flattened Chain of Responsibility — appears at `RegistrationRule`.
The registrar adds a reason to refuse registration every few years (unpaid fees, major restrictions,
honours-only sections); each is a class appended to a tuple, and `hold`, `join_waitlist` and
`_promote` all walk the same list, which is why waitlisting cannot accidentally skip a check that
enrolment performs.

**Strategy** appears at `WaitlistPolicy`. FIFO is the default because it is explainable to a
student; seniority is what registrars actually want for graduation-critical courses. The demo runs
the same waitlist through both and gets different students.

**State machine** appears at `EnrollmentState`, guarded so that a dropped enrolment cannot be
dropped again and an expired cart cannot be confirmed. `occupies_seat` is the single predicate that
decides whether a state consumes capacity — held and enrolled do, waitlisted does not.

## Key decisions and trade-offs

I chose a composite expression over a list of prerequisite course codes. The list model cannot say
"or", cannot say "with a C", and cannot say "junior standing", and every one of those shows up in a
real catalogue within a term. The tree costs a handful of small classes and buys both evaluation and
explanation. I would not flip; the only reason to is if requirements had to be authored by
non-programmers, in which case I would parse a small DSL into the same tree.

I chose to have `explain` return the unmet leaves rather than a boolean plus a generic message. It
turns the most common support interaction — "why can't I register?" — into a self-service answer,
and it costs nothing because the tree is already walked. The subtlety is `AnyOf`, which must report
its whole disjunction rather than an arbitrary branch, or the student fixes the wrong thing.

I chose to re-run the full rule chain during waitlist promotion, and to skip an ineligible candidate
rather than stalling the queue. A waitlist entry is a claim on a future seat and months can pass;
promoting blindly enrols students into timetable clashes and over their credit cap. Skipping is
slightly unfair to the skipped student, who probably wants to know, and the honest production
version notifies them rather than silently passing them over.

I chose a per-section lock and deliberately did *not* lock a student's other sections while checking
their credit cap and timetable. Those cross-section invariants are therefore checked against a
snapshot and can be violated by a student registering for two sections in two tabs simultaneously.
That is a considered trade: seat capacity — the thing that is genuinely contended by thousands of
people — is protected exactly, while a self-inflicted, easily-corrected inconsistency is left to a
nightly audit. Locking per student as well would fix it, and the cost is an extra lock on every
registration in the busiest hour of the year.

I chose to make a held cart occupy a seat. Deferring the decrement to submission means the section
looks available to everyone while twenty students have it in their carts, and the last click wins,
which produces exactly the "it said there were seats" complaint the TTL exists to prevent.

## Concurrency and failure modes

The contended resource is the last seat in a popular section. `hold` runs every rule first, then
takes the section lock for the capacity check and the roster write in one critical section, so the
loser gets `SectionFullError` rather than a twenty-first student in a twenty-seat room.

Promotion runs under the same section lock, called from `drop` and from the expiry sweep. That means
a freed seat cannot be simultaneously grabbed by a walk-up registration and given to a waitlisted
student — the walk-up either sees the seat already taken by promotion or takes it before promotion
runs. Which of those happens is a race, and it is a real fairness question: a strict system would
reserve freed seats for the waitlist for some interval, which is a policy this design has the hook
for and does not implement.

The known weakness is cross-section invariants, described above: two concurrent registrations for
the same student can both pass the credit-cap check. Since rules are pure and re-runnable, the fix
without new locks is an audit that re-evaluates each student's schedule and drops the newest
offending enrolment.

A crash between hold and confirm leaves seats parked until the sweep, which reads a stored
`expires_at` from the injected clock, so a restart does not extend anyone's cart. A crash inside
`drop` after the state write but before the roster update leaks a seat — the enrolment says dropped
while the roster still counts it — which is why the roster is the derived structure and could be
rebuilt from enrolments on boot.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** "CS201 with a C or better, and either MATH200 or STAT200, and junior standing"
> — a boolean expression over a transcript, not a list of course codes, and it has to *explain*
> itself. The second is the waitlist: a seat opens in January for a student who queued in September,
> and by now they have a timetable clash. Promote them blindly and you enrol a conflict; stall on
> them and one person freezes a queue of forty.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Courses, sections, transcripts and enrolments are objects; enrolment state is a closed enum and grades are ordered so `>= C` means something.
- A section has a capacity, registration checks it, and a full section is refused.

### Senior — expected
- Prerequisites are a composite expression tree with `AllOf`/`AnyOf` and leaves that need not be courses at all — class standing is a leaf, and that is the point.
- The eligibility check returns the unmet requirements, not a boolean; `AnyOf` reports its whole disjunction rather than an arbitrary branch.
- Refusal reasons are a chain of independent rules walked identically by hold, waitlist and promotion, so waitlisting cannot skip a check enrolment performs.
- A held cart occupies a seat and expires on a stored deadline: deferring the decrement to submission means the section looks open while twenty carts hold it, and the last click wins.

### Staff — differentiators
- States plainly that cross-section invariants — credit cap, timetable — are checked against a snapshot and can be violated by a student registering in two tabs, then argues the trade: seats are contended by thousands, a self-inflicted double-register is a nightly audit's problem.
- Says promotion competing with a walk-up registration for a freed seat is a **fairness** question, not just a race, and names reserving freed seats for the waitlist as the policy hook.
- Recognises an instructor override is not another rule — it *bypasses* rules — so it belongs in the evaluation context with each rule deciding whether it is waivable.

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

Modelling prerequisites as a list of course codes. It is the single fastest way to fail this
problem, because the first follow-up is always "what about one of MATH200 or STAT200".

Returning a boolean from the eligibility check. The interesting output is the explanation.

Waitlisting without validating. A student who cannot take the course should not be told to wait for
it, and a waitlist full of ineligible students makes promotion a lottery.

Promoting without re-validating. The seat opens months after the queue was joined.

Letting a cart hold a seat forever, or letting a cart *not* hold a seat at all. Both fail; the TTL
is the middle path.

Checking capacity and then adding to the roster in two separate critical sections.

Treating the waitlist as a strict list that stalls on the first ineligible student, so one person
with a timetable clash freezes a queue of forty.

## Follow-up questions

1. **How would you support instructor override codes?** A new `RegistrationRule` is the wrong shape
   — an override *bypasses* rules. Add an override token to `RegistrationContext` and let each rule
   decide whether it is waivable, which keeps the decision with the rule that owns it.
2. **How do you handle co-requisites — courses that must be taken together?** That is a constraint
   across two registrations, so it needs a transactional multi-section hold: take both section locks
   in sorted order, validate both, write both, exactly as the airline problem does for legs.
3. **How would you cap waitlist length or estimate a student's chances?** Bound the deque and expose
   position plus historical drop rate for that section. Both are reads over data already held.
4. **How do you make registration fair when ten thousand students start at 08:00?** Add a
   registration window per class year, or a virtual waiting room like the concert problem's, which
   caps the number of students touching sections concurrently.
5. **What if a section's capacity is increased mid-registration?** Set the new capacity under the
   section lock and call `_promote` — it already loops while seats are free, so the waitlist drains
   into the new seats automatically.
6. **How would you support "swap" — drop A only if B is available?** Take both section locks in
   sorted order, hold B, then drop A, and roll back the hold if B fails. Doing it as two independent
   calls is how students lose their seat in A and fail to get B.
7. **How would you make prerequisites editable by the registrar?** Serialise the tree to JSON and
   build it with a factory keyed on node type. The composite is already the right runtime shape; only
   authoring changes.

## Complexity

`Requirement.satisfied_by` and `explain` are O(nodes) with O(1) transcript lookups. `hold` is
O(R + S) for R rules and S current sections (the timetable check dominates), plus O(1) under the
section lock. `_promote` is O(W * (R + S)) in the worst case where W waitlisted students are all
ineligible; FIFO's `next_up` is O(1) while seniority's is O(W). `_sweep_expired` is O(E) over
enrolments and would use an expiry heap at university scale. Space is O(courses + sections +
enrolments), with prerequisites stored once per course as a small tree.

## Run it

```bash
python3 problems/course-registration/solution.py
```

The demo builds a catalogue whose top course requires "CS201 with a C, one of MATH200 or STAT200,
and nine credits of standing", then shows the eligibility check returning all three missing items
for a student who has none of them. It fills a two-seat section, rejects a student whose D does not
meet the grade floor, waitlists two more, and shows a drop promoting the first of them. It then
exercises the rest of the rule chain — duplicate, timetable clash, credit cap — swaps the waitlist
policy to seniority and gets a different promotion from the same queue, and finally lets an
unsubmitted cart expire and release its seat.
