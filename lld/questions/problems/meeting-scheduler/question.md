# Meeting Scheduler

> Design the engine behind "find a time": intersect everyone's free slots, respect working hours
> and recurring commitments, book a room, and hold it while people reply.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/meeting-scheduler)

## Problem


An organiser wants sixty minutes with three colleagues some time on Tuesday, in a room with a
whiteboard. Each colleague has a calendar of existing commitments, some of which repeat — the daily
standup, the fortnightly sprint review — and each has working hours, which may not be the same
hours. The system has to propose the times that actually work for all of them, hold one while
invitees respond, and release it if they never do.

The heart of this is interval algebra rather than counting. A person's busy time is the union of
their entries' occurrences; their free time is the complement of that union within their working
hours; a group's availability is the intersection of those free lists. Each of those three
operations is a linear pass over sorted intervals, and getting them right — half-open so that
back-to-back meetings do not collide, merged so that overlapping blocks do not produce negative
gaps — is most of the correctness of the system.

Recurrence is what turns a tidy problem into a real one. A repeating entry is not a row in a busy
list; it is a rule that has to be expanded against whatever window you are querying, minus the
occurrences that were cancelled. And because a recurring *booking* must be checked against every
occurrence, "is this slot free" becomes "is every occurrence of this slot free for every attendee",
which is the check that catches the clash a week later.

## Requirements


### Functional

1. Register attendees with working hours (start, end, weekdays).
2. Add calendar entries, one-off or recurring, with per-date exceptions.
3. Compute a calendar's merged busy list and its free slots for a window and minimum duration.
4. Intersect free slots across attendees and propose the earliest n candidate times.
5. Hold a meeting tentatively across all attendees' calendars plus a room.
6. Choose a room through a pluggable policy honouring capacity and equipment needs.
7. Validate a recurring booking against every occurrence inside a bounded horizon.
8. Confirm on RSVP from every attendee; expire the tentative hold if they do not reply.
9. Cancel, freeing the room and every attendee's calendar.

### Non-functional

Free/busy computation is O(n log n) in the entries touching the window and the intersection across
k attendees is O(k * m) with a two-pointer merge — no interval tree is needed at personal-calendar
scale, and the code says why. Locking is per calendar, acquired in sorted owner order for the
multi-calendar write. Recurrence expansion is always bounded by a query window so an infinite rule
cannot produce an infinite list. Hold expiry comes from an injected clock.

### Out of scope

Time zones and daylight saving (the single largest real-world complication, deliberately excluded —
everything here is naive local time), invitation email and notification delivery, delegate access
and shared mailboxes, free/busy federation across organisations, meeting-length negotiation and
"find the best time" scoring beyond earliest-fits, and per-occurrence edits to a recurring series.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `SchedulingError` on a miss — `UnknownMeetingError`, `UnknownOwnerError`. A caller never sees a bare `KeyError`.

### `register(owner, hours=None) -> Calendar`
Creates an attendee. **Guarantees** the working hours registered here are the *base interval* free
time is carved out of, not a filter applied to results — a nine-to-five and a one-to-nine person can
still meet between one and five.

### `block(owner, title, slot, rule=None) -> Entry`
A personal commitment: focus time, a standup, a holiday. A recurring entry is stored as a **rule**,
not as expanded rows, so a daily standup is one object however long it has been running.

### `find_slots(attendees, duration, window, limit=3) -> list[TimeSlot]`
The proposals.
- **Guarantees** every returned slot is inside the window, is exactly `duration` long, and was free
  for every attendee within their own working hours at the moment their calendar was read.
- **Snapshot, and a weak one**: each attendee's calendar is read under its own lock at a slightly
  different instant, so the list is not a consistent cross-calendar view. Never present a slot as
  booked. `hold` is the only authority — check-then-act here is the defining bug.
- Returns `[]` rather than raising. An empty list can mean everyone is busy *or* that the requested
  duration exceeds the largest common window; the caller should not conflate those in its message.

### `hold(title, organizer, attendees, slot, rule=None, needs=()) -> Meeting`
Tentatively books everyone plus a room.
- **Guarantees** atomic across attendees: every calendar is validated and every calendar is written
  inside one critical section, so a failed hold leaves nobody with a ghost entry.
- **Guarantees** for a recurring meeting, **every occurrence inside a bounded horizon** is checked,
  not just the first — this is what catches the clash a week out. Occurrences beyond the horizon are
  not checked and can still clash.
- The organizer is added to the attendee list automatically and counts as having accepted.
- **Raises** `SlotConflictError` naming who is busy; `NoRoomError` when no room meets capacity and
  `needs`. Nothing is written on either.

### `schedule(title, organizer, attendees, duration, window, needs=()) -> Meeting`
The one-call path: earliest common slot, then hold it. **Raises** `NoCommonSlotError`. Because it is
find-then-hold, it can still raise `SlotConflictError` if someone books in between — that is the
snapshot above, surfacing.

### `rsvp(meeting_id, attendee, accept) -> Meeting`
- **Guarantees** the meeting becomes `CONFIRMED` only once **every** attendee has accepted.
- **Weak on purpose:** a decline is recorded but does *not* cancel the meeting or free anyone's
  calendar. The meeting stays tentative and lapses on the TTL like any unanswered one. If you want a
  decline to release the slot, that is `cancel`.
- **Raises** `HoldExpiredError` (lapsed before everyone replied — the slot is already released),
  `InvalidTransitionError` (already confirmed or cancelled).

### `cancel(meeting_id) -> Meeting`
**Guarantees** the room and every attendee's calendar are freed. The meeting's state is written
before any calendar is touched, so a crash mid-cancel leaves a record that reconciliation can drive.
**Raises** `InvalidTransitionError`.

### Read-only views
`calendar(owner)` hands back the live calendar object. Treat it as read-only: mutating it directly
bypasses the lock ordering that makes `hold` atomic.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
