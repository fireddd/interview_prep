# Extensions — Course Registration

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Major-restricted sections *(SDE-1)*

**Ask.** The registrar wants some sections closed to students outside a set of declared majors: the
honours seminar is CS-only, the nursing clinical is for nursing students. Non-majors should be
refused with a reason that says which majors the section is for, and they should not be able to
queue for a seat they could never take. Restrictions get lifted mid-registration when a section
under-fills.

**Requirements.**
1. A section may be restricted to a set of majors; unrestricted sections behave exactly as today.
2. A student outside those majors is refused with a distinct, catchable reason.
3. The refusal applies wherever registration is decided — cart holds, waitlisting, and promotion —
   without repeating the check in three places.
4. Majors and restrictions are live: the registrar can re-declare a student's major or open a
   section up during registration week, and the next decision respects it.
5. A refused registration must leave the section's roster untouched.

**Contract delta.** One new error type, `MajorRestrictionError`. It subclasses `RegistrationError`,
so callers catching the base class are unaffected; callers enumerating the five documented types add
one. Seat semantics, atomicity and every other guarantee are unchanged — that is the point.

**Why this tier.** `RegistrationRule` is the seam and the service takes the chain as a constructor
argument, so this is one class appended to a tuple with zero edits to `RegistrationService`. If you
find yourself widening `RegistrationContext` or adding an `if` to `hold`, the seam is not being
used. Note what arrives free because the service walks the *same* list everywhere: waitlisting
refuses non-majors, and promotion skips a waitlisted student who changed major while waiting.

Solution: [`extension_1_major_restriction.py`](extension_1_major_restriction.py)

## Extension 2 — Waitlist claim windows *(Senior)*

**Ask.** Today a drop enrols the top waitlisted student instantly, whether or not they still want
the course, and a freed seat is otherwise a race between the waitlist and whoever is clicking
refresh. Registrars want the middle path: when a seat frees, *offer* it to the waitlist for a fixed
window. The student has that window to accept. Until then the seat is withheld from walk-ins; if the
window lapses the offer cascades to the next eligible student, and only when the queue is exhausted
does the seat go back on sale.

**Requirements.**
1. A drop produces a time-boxed claim, not an enrolment. The claimant accepts or the claim lapses.
2. For the whole window the seat is unavailable to walk-ins — a `hold` must be refused, not queued
   behind the claim.
3. A lapsed claim cascades to the next eligible waitlisted student automatically, re-running the
   full rule chain as promotion already does.
4. A student may decline immediately rather than burning the window.
5. When the waitlist is exhausted, the seat is released to walk-ins.
6. Nothing may weaken `hold`'s existing atomicity, and confirmed enrolments must be untouched by
   the sweep that reclaims lapsed claims.

**Contract delta.** Three, all on `drop`. It now returns a **claim** — state `HELD` with
`expires_at` — rather than an enrolled student, so callers reading `promoted.state is ENROLLED`
break. A claimant is briefly in neither place: off the waitlist and not yet enrolled, so
`waitlist_of` no longer shows them. And a lapsed claim does **not** return the student to the queue
— re-queueing at the tail invites endless churn, at the head it stalls the queue behind one absent
student, so declining or ignoring an offer forfeits the place.

**Why this tier.** It adds a lifecycle with an expiry that must interact correctly with capacity: the
seat has to be withheld without a second capacity mechanism, and the reclaim path has to cascade
rather than strand the seat. It also starves someone — a walk-in can be locked out for
`claim_ttl x (eligible waitlisted students)`, which the solution names rather than hides. The
insight worth finding is that a claim is a seat *taken but unconfirmed, on a stored deadline*, which
is already `HELD`: no new state, no new field, and `confirm`, `drop` and `_sweep_expired` become
accept, decline and lapse for free.

Solution: [`extension_2_claim_window.py`](extension_2_claim_window.py)

## Extension 3 — An honest registration preview *(Staff)*

**Ask.** The catalogue team wants the green tick to mean something. Today `eligible()` answers the
prerequisite question only and the README says so plainly — it guarantees nothing about whether
`hold` will succeed, because duplicates, timetable clashes, the credit cap and seat availability are
all checked later. Students see "eligible", click, and get an error. Product asks you to make the
preview say whether registration will actually work.

**Requirements.**
1. The preview must report *every* blocker, not the first — a student fixing one thing at a time is
   the support ticket you are trying to eliminate.
2. It must state, per blocker, whether the student can do anything about it.
3. Whatever you promise must survive registration week's concurrency, and you must say what the
   promise does *not* cover.
4. It must use the same rule chain `hold` walks; a preview that checks a different set of rules is
   worse than none.
5. It must be side-effect free, and a third-party rule the preview has never seen must not be able
   to produce a wrong answer.

**Contract delta.** `eligible()` is unchanged, deliberately — still prerequisites only, still not a
gate. A new `preview(student_id, section_id) -> Preview` is added, side-effect free, and unlike
`hold` it does not run the expiry sweep, so it is conservative about seats: it may report a section
full that a sweep would open. `hold` is untouched and remains the only call that can grant a seat.

**The tension.** The request cannot be granted as asked, and deciding what to promise instead is the
work. Widening `eligible()` breaks a load-bearing contract: it is documented as pure,
prerequisite-only and safe in a loop over the catalogue, and a full-chain version reads mutable
shared state, stops being O(expression), and — worse — looks like a gate that callers will trust.
And no preview can be exact anyway: seat counts are stale on read, and the credit cap and timetable
are evaluated against a snapshot with no per-student lock, so two concurrent holds can both pass.
A "yes" cannot be a reservation, and in the cross-section case neither can `hold` itself.

The resolution is a **one-sided guarantee**. `preview` classifies each blocker as STICKY or
VOLATILE and promises only in the direction that survives concurrency: a STICKY blocker is binding —
`hold` will refuse, for as long as the transcript and the requirement tree are unchanged, so the UI
may grey the button out. VOLATILE blockers and a clear preview promise nothing; they are advice
("drop the 09:00 lab and this clears"). Anything unrecognised is classified VOLATILE, because a
one-sided guarantee must fail towards the side that promises nothing. Classification belongs on the
rule — a rule may declare its own `volatility`, exactly as the README argues an override's
waivability belongs with the rule that owns it — with a fallback table for the four shipped rules.
The judgement call is `DuplicateRule`, which is two refusals under one exception type: *sticky* when
you already passed the course, *volatile* when you are merely registered for another section of it.
The demo proves the guarantee over a grid of student/section pairs, then deliberately shows both
things it refuses to promise: a clear preview losing the last seat, and two concurrent holds
breaching the credit cap.

Solution: [`extension_3_registration_preview.py`](extension_3_registration_preview.py)
