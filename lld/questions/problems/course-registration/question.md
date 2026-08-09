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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
