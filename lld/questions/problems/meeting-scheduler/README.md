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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `TimeSlot` | Half-open interval value object: overlap, containment, clipping, truncation |
| `merge`, `subtract`, `intersect`, `intersect_all` | The interval algebra the whole design rests on |
| `RecurrenceRule` | Strategy expanding a base slot into occurrences within a window, minus exceptions |
| `OneOff`, `DailyRecurrence`, `WeeklyRecurrence` | Single event, weekday-restricted daily, every n weeks with a count |
| `WorkingHours` | When a person is bookable; produces the daily windows free time is carved from |
| `Entry` | A calendar item: base slot plus its recurrence rule |
| `Calendar` | One owner's entries plus busy/free/is-free queries, and its lock |
| `Room` | A bookable resource with capacity, equipment and its own calendar |
| `RoomPolicy` | Strategy ranking eligible rooms |
| `SmallestSufficientRoom`, `BestEquippedRoom` | Least wasted capacity, or most equipment first |
| `Meeting` | Unit of work: attendees, slot, rule, room, state, RSVPs, hold expiry |
| `MeetingState` | tentative / confirmed / cancelled / expired |
| `SchedulerService` | Facade: register, block, find_slots, hold, rsvp, schedule, cancel, sweep |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a busy list per person, and the organizer guesses

Every attendee owns a sorted list of booked slots. The organizer proposes Tuesday 10:00 and the
system checks each list for an overlap.

**What breaks.** With six attendees the organizer gives up and sends the invite blind. And the
honest answers are useless: 21:00 Tuesday is free on ana's list and she stops working at 17:00,
while dee does not start until 13:00. Free time is the complement of busy time **inside working
hours**, and the system can verify a time but not find one.

### V2 — interval algebra: merge, subtract, intersect

`merge` unions each person's entries, `subtract` removes them from `WorkingHours.windows`, and
`intersect_all` folds the free lists across attendees with a two-pointer merge that stops the moment
the common list empties. 09:45–10:45 is offered the instant the 09:30 standup ends, because
`TimeSlot` is half-open.

**What breaks.** Recurrence. A daily standup means materialising 250 entries per person per year,
and cancelling one Wednesday means hunting down the right copy. A weekly sprint planning booked
today silently collides with a sprint review six weeks out.

### V3 — `RecurrenceRule` as a strategy, expanded per query

An `Entry` stores a base slot plus a rule; `occurrences(window)` expands only what the query needs,
and `exceptions` skips the cancelled Wednesday without touching the series. `hold` therefore
validates a recurring booking against every occurrence inside a 90-day horizon, not just the first.

**What breaks.** Two organizers with overlapping invite lists both see Tuesday 12:00 and both write
— and locking calendars in invite-list order lets ana-then-bo deadlock against bo-then-ana. Besides,
a slot everyone is free for is not a meeting: nobody has said yes, and there is nowhere to sit.

### V4 — one ordered lock set, a tentative hold, a room

`_Locks` acquires every attendee calendar sorted by owner name, so the conflict check and the N
writes are one critical section. The booking lands `TENTATIVE` — the time is defended while people
reply — and turns `CONFIRMED` only when everyone accepts. `RoomPolicy` uses the same free/busy
machinery, because a room is a calendar.

**What it costs.** The meeting is written and removed N+1 times, and the 90-day horizon is a
deliberate truncation — a clash on occurrence 200 is missed. A single "no" also cancels nothing: the
meeting sits tentative until the TTL sweep.

## Design patterns

**Strategy** appears at `RecurrenceRule` and `RoomPolicy`. Recurrence is the right seam because
every calendar read funnels through `occurrences`, so adding monthly-by-weekday or
every-other-Tuesday is a class with one method and no edits anywhere else. `RoomPolicy` is a
smaller seam with a real payoff: the demo runs the same request through two policies and gets the
broom cupboard from one and the boardroom from the other.

**Template method** structures both strategies. `RecurrenceRule.occurrences` is fixed — it applies
the exception dates and the window filter — while subclasses only generate candidates, so no
implementation can forget to honour a cancelled occurrence. `RoomPolicy.choose` is fixed (capacity,
equipment and availability filtering) while subclasses only rank.

**Value Object** is `TimeSlot`, frozen, ordered and self-validating. Ordering is what lets `merge`
be a sort followed by a linear pass, and `clip` is what makes `intersect` four lines.

**State machine** appears at `MeetingState`: a tentative hold becomes confirmed only when every
attendee has accepted, and `rsvp` on an expired meeting raises rather than resurrecting it.

**Facade** describes `SchedulerService`; the algebra is free functions and the domain logic is in
`Calendar`, so the service only owns transactions and lock ordering.

## Key decisions and trade-offs

I chose sorted interval lists with merge/subtract/intersect over an interval tree. A tree is the
textbook answer and it is the wrong tool at this scale: a person's calendar has tens of entries in
a query window, the intersection is linear in the merged lists, and the free-slot computation
requires a full ordered traversal anyway, which is exactly what a tree is bad at. I would flip for
a resource with thousands of overlapping bookings in one window — a fleet, a shared lab — where
point queries dominate and the list scan stops being free.

I chose to expand recurrence lazily against a query window rather than materialising occurrences
into the calendar. Materialising makes reads trivial and makes "extend the series", "change the
time" and "cancel one occurrence" into bulk rewrites, and it forces an arbitrary end date on rules
that have none. Lazy expansion keeps the rule as the single source of truth; the cost is that every
read pays expansion, which is why `occurrences` takes the window and prunes before generating.

I chose to validate recurring bookings against a bounded ninety-day horizon rather than forever.
Checking to infinity is impossible and checking only the first occurrence is wrong — the demo shows
a clash detected a week out. A horizon is the honest compromise and it is what calendar products
actually do; the number belongs in configuration, not in the algorithm.

I chose to write the meeting into every attendee's calendar rather than keeping a central meeting
table that free/busy joins against. It makes `Calendar` self-contained and every read local, which
is the shape you want when calendars are sharded per user. The cost is fan-out on write and a
distributed-cancel problem, which is why `_unbook` exists and why the lock order is fixed.

I chose to treat working hours as a first-class part of the intersection rather than a filter
applied afterwards. Filtering afterwards discards slots that would have been valid if clipped, and
produces the classic bug where a nine-to-five and a one-to-nine person are told they can never
meet.

## Concurrency and failure modes

The real race is two organisers booking overlapping slots with overlapping invitee lists. `hold`
acquires every attendee's calendar lock — sorted by owner name, so two competing invitations cannot
deadlock — checks all occurrences, and writes all calendars in one critical section. The room is
locked inside that section, after the attendee locks, which is consistent everywhere and therefore
safe.

`find_slots` takes each calendar lock separately, so the proposal it returns is a set of snapshots
taken at slightly different instants and can be stale by the time the organiser picks one. That is
deliberate: holding every attendee's lock across a search would serialise the scheduler for the
duration of a user's decision. `hold` re-validates, which is the only place correctness matters.

A crash between hold and RSVP leaves a tentative meeting on everyone's calendar; the sweep reclaims
it from the stored `expires_at`, so restarting does not lose the deadline. The failure the design
does not handle is a partial `_unbook` — if the process dies mid-cancel, some attendees keep a
ghost entry, and reconciliation has to be driven by the meeting record, which is why cancellation
writes the meeting state before touching calendars.

Clock skew matters twice. Hold TTLs use an injected monotonic clock, so they are safe. Calendar
times are naive local datetimes, which is the deliberate simplification called out in the scope: in
production every slot needs a time zone, and the classic production bug is a recurring meeting that
shifts by an hour for half its attendees when daylight saving changes.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Booking a *recurring* meeting for four people whose working hours differ. The
> first occurrence is free for everyone and the third collides with a fortnightly sprint review, so
> a design that validates only the slot it was handed books a clash it will discover a week later.
> The intersection also has to include working hours as the base interval, or a nine-to-five and a
> one-to-nine colleague are told they can never meet.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Time slots, calendars, entries and meetings are objects; a slot is a half-open interval so back-to-back meetings do not collide.
- Two people's free time can be intersected and a meeting written to both calendars.

### Senior — expected
- Busy time is the **merged** union of occurrences and free time is its complement *within* working hours — subtracting an unmerged list produces negative gaps or silently drops free time.
- Recurrence is a rule expanded lazily against the query window, never materialised rows: editing or extending a series must not be a bulk rewrite.
- A recurring booking is validated against every occurrence inside a bounded horizon, and the horizon is a configuration number rather than something the algorithm assumes.
- Multi-calendar writes take every attendee's lock in a fixed owner order, and the room lock inside that, so two competing invitations cannot deadlock.

### Staff — differentiators
- Says the search deliberately does *not* hold everyone's lock across a user's decision, and that `hold` re-validating is what makes the stale proposal safe.
- Names time zones and DST as the excluded complication and states the specific bug — expanding recurrence in UTC shifts a series by an hour for half the attendees — rather than waving at "add timezones".
- Notices the write fan-out this design buys: calendars are self-contained and shardable per user, at the cost of a distributed cancel that can leave ghost entries and needs the meeting record to reconcile from.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Comparing intervals with `<=` on both ends, so a meeting ending at 10:00 blocks one starting at
10:00. Half-open, decided once, in the value object.

Computing busy time without merging overlapping entries first. Subtracting an unmerged list
produces negative-length gaps or drops free time entirely.

Expanding recurrence into stored rows at creation time. It works until someone edits the series.

Checking only the first occurrence when booking a recurring meeting.

Applying working hours as a post-filter on candidate slots rather than as the base interval the
busy list is subtracted from.

Booking the room before checking the people, or checking the people without a lock and then
writing. The demo's conflicting-invite case is exactly this race made deterministic.

Ignoring that the intersection can be empty for a boring reason — the requested duration is longer
than the largest common window — and reporting "no time found" without saying so.

## Follow-up questions

1. **How would you add time zone support?** Store each slot with the organiser's zone and each
   attendee's working hours in their own zone; expand recurrence in local time and convert to UTC
   only for comparison. The rule must be expanded in local time or DST shifts every occurrence.
2. **How do you handle an edit to a single occurrence of a series?** Add the date to the rule's
   exceptions and create a one-off entry for the moved instance — the standard iCalendar approach,
   and it needs no new structure here.
3. **What if some attendees are optional?** Intersect the required attendees' free lists, then rank
   candidate slots by how many optional attendees are also free. Ranking becomes a third strategy.
4. **How would you scale free/busy to ten thousand attendees?** Stop intersecting and start
   counting: bucket the window into fixed slots, sum busy counts per bucket, and offer the buckets
   with the fewest conflicts. Exact intersection is the wrong shape above a few dozen people.
5. **How do you make the room booking and the attendee booking atomic across services?** Today one
   lock ordering does it. Across services it becomes a saga: hold the room, hold the people,
   confirm both, and compensate on failure with a reconciliation sweep for the crash window.
6. **How would you support "find the next available slot" streaming rather than a fixed window?**
   Expand the window geometrically — a day, a week, a month — reusing `find_slots`, since
   recurrence expansion is already window-bounded and therefore cheap for small windows.
7. **How do you prevent meeting-request spam from filling someone's calendar?** Tentative holds
   already expire; add a per-organiser cap on outstanding tentative meetings per attendee, enforced
   in `hold` next to the conflict check.

## Complexity

`Calendar.busy` is O(e * o + n log n) for e entries producing o occurrences in the window.
`Calendar.free` adds a linear subtract. `find_slots` is O(k * n) for k attendees after their
individual computations, using a two-pointer intersection that short-circuits as soon as the common
set is empty. `hold` is O(k log k) to order locks plus O(k * o) to validate occurrences across the
horizon. `_sweep_expired` is O(M) in meetings. Space is O(entries) per calendar — recurrence is
stored as a rule, so a daily standup is one object regardless of how long it has been running.

## Run it

```bash
python3 problems/meeting-scheduler/solution.py
```

The demo builds four calendars — one with afternoon-only working hours — plus a daily standup with
a cancelled Wednesday, then proposes three sixty-minute slots for a group and shows the first one
starting the minute the standup ends. It books the smallest room with a whiteboard, rejects an
overlapping invite, proves that working hours are part of the intersection, confirms on RSVP,
detects a clash with a recurring booking a week later, swaps the room policy to get a different
room for the same request, and finally lets an unanswered tentative hold lapse.
