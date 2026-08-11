# Extensions — Meeting Scheduler

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a question
first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Slots are half-open** —
`[start, end)`, so 09:45 is offered the instant the 09:30 standup ends, and back-to-back is never a
conflict. And **a recurring entry is a rule, not a list** — nothing is materialised, every calendar
read expands `RecurrenceRule.occurrences` over the window being asked about. That is why a booking
made today can be refused by an occurrence three weeks out, and it is the thread the third extension
pulls until the contract gives.

## Extension 1 — Turnaround buffers and a settling-in period *(SDE-1)*

**Ask.** Rooms need ten minutes between meetings — for the cleaners, for the AV cart, for the last
group to actually leave. And some people do not take meetings in the first half hour of their day.
Add both without touching the core.

**Requirements.**
1. `TravelBufferedRoom` wraps *any* existing `RoomPolicy` and adds the buffer; it must not
   reimplement ranking, so `TravelBufferedRoom(BestEquippedRoom())` still prefers the kit.
2. The buffer must respect recurring room bookings, not just one-offs.
3. `BufferedHours` shaves a lead-in off each working day and must compose with `find_slots` — the
   intersection across attendees has to see the trimmed window, not a post-filter.
4. Failing to find a room is `NoRoomError` with a message that says *why*, not a silent fallback.

**Contract delta.** None. Both classes drop into seams the constructor already exposes:
`SchedulerService(rooms, room_policy=...)` and `register(owner, hours=...)`. Every signature,
exception type and return type is unchanged, and a caller who passes neither gets byte-identical
behaviour. The only new observable is that `NoRoomError` can now fire for a slot that is technically
free but too tightly packed — which is the feature.

**Why this tier.** This is the seam working as advertised, and the interesting part is *where* the
buffer goes. The obvious move is a new `rank` that scores tight bookings badly; that is wrong,
because a buffer is a hard filter, not a preference — a room you cannot turn around in time is not a
worse room, it is not a candidate. So `TravelBufferedRoom` overrides `choose` to filter and delegates
`rank` to the wrapped policy, and the two concerns stay separable. The buffer check itself is one
line — widen the slot, call `Calendar.is_free` — and recurrence support falls out for free, because
the widened probe goes through the same expansion every other read does. `BufferedHours` is the same
lesson on the other seam: subclass `WorkingHours.windows` and the intersection in `find_slots` picks
it up with no changes, because working hours were already part of the interval algebra rather than a
filter bolted on afterwards.

Solution: [`extension_1_buffered_rooms.py`](extension_1_buffered_rooms.py)

## Extension 2 — Editing one occurrence of a series *(Senior)*

**Ask.** The sprint review is every Tuesday at 14:00 for six weeks. Skip the one on the 17th — it
clashes with an all-hands. Move the one on the 24th to Wednesday at 10:00. The other four are
untouched, and the series still makes sense afterwards.

**Requirements.**
1. Cancelling an occurrence frees that hour on every attendee's calendar **and the room's**, for
   that day only. The rest of the series keeps its room.
2. A moved occurrence is validated like any other booking, gets its own room, and if the target time
   is taken the series must be left exactly as it was — no half-applied edit.
3. `occurrences()` returns the *effective* schedule: expansion, minus skips, plus the moved slots,
   in time order.
4. Cancelling the series cancels the detached occurrences too. No orphans.
5. Asking to edit a day the series does not meet is an error, not a no-op.

**Contract delta.** Additive, with three obligations for callers who opt in. `SeriesManager(service,
rooms)` must be handed the same `Room` objects the service got, since it rewrites the room's copy of
the entry. A moved occurrence is a **new meeting id in `TENTATIVE` state with fresh RSVPs** — the
series' own state is untouched, so a CONFIRMED series stays CONFIRMED. And once a series is managed,
it must be cancelled through `SeriesManager.cancel_series` rather than `SchedulerService.cancel`, or
the detached overrides survive their parent. `solution.py` is untouched.

**Why this tier.** The edit is trivial; the state it introduces is not. A per-occurrence exception is
new state that has to interact with four invariants that already exist, and each one pushes back.

*Rules are shared, so they cannot be mutated.* The same `Entry` object was handed to every attendee's
calendar and a sibling was handed to the room. `SkippingRecurrence` is therefore a decorator over
whatever rule the series was booked with — immutable, `skipping(day)` returns a new instance — and
the edit is a rewrite of the entry in every calendar under the service's own sorted-lock discipline,
not an in-place poke at a frozenset someone else is reading.

*A move is two operations that must be one.* Detaching means skipping the old day and holding the new
slot, and the hold can fail — including against the series' own later occurrences, which is the case
worth writing a test for. So the skip is rolled back on any `SchedulingError` and the caller sees the
original schedule, unchanged.

*RSVPs do not transfer.* This is the judgement call. Everyone accepted "Tuesdays at 2"; nobody
accepted "this Wednesday at 10". Carrying the acceptances forward would silently commit people to a
time they never saw, so the detached occurrence starts tentative with only the organizer's yes and
runs the same hold-TTL as any other new booking. The consequence — a moved occurrence can *expire* —
is correct, not a bug.

*Cancellation has to reach further than it used to.* A detached occurrence lives in the service's
registry as an ordinary meeting; nothing in `SchedulerService.cancel` knows it is a child. That
knowledge lives in `SeriesManager`, which is exactly why the obligation to cancel through the facade
is stated in the contract rather than hoped for.

Solution: [`extension_2_series_edits.py`](extension_2_series_edits.py)

## Extension 3 — Time zones, DST, and the end of "the same time every week" *(Staff)*

**Ask.** Ana is in London, Bo is in New York. The standup is 09:00 every Tuesday — 09:00 *for Ana*.
Make that true, and say what it costs.

**Requirements.**
1. A weekly series holds a local wall clock fixed, not an elapsed interval. Consecutive occurrences
   may be 167, 168 or 169 hours apart.
2. Working hours are stated in the attendee's own zone and still participate in the intersection.
3. The two wall clocks that are not facts — the spring-forward hour that does not exist, the
   fall-back hour that happens twice — get a documented policy, not an exception and not a guess.
4. Two series that are back-to-back at booking time and collide N occurrences later must be
   *detected*, and the collision must be explainable to a human in both zones.

**The tension.** `TimeSlot` holds naive datetimes and everything downstream is naive wall-clock
arithmetic: `merge`, `subtract`, `intersect`, and `WorkingHours.windows` calling `datetime.combine`.
That is sound on exactly one condition — that all those datetimes lie on a single monotone timeline.
Local wall clocks are not monotone. They skip an hour and they repeat an hour, and two people's
clocks do it on different dates.

Concretely: Ana's standup is 09:00–10:00 London. Bo's early call is 05:00–06:00 New York, which in
winter is 10:00–11:00 UTC. They are back-to-back, and the half-open interval rule says that is fine.
On 2026-03-08 New York springs forward and Europe does not; from the following Tuesday, Bo's 05:00 is
09:00 UTC and the two meetings are *the same hour*. Nobody moved anything. The extension asserts that
collision, and asserts the readings that make it legible — `03-10 09:00` for Ana, `03-10 05:00` for
Bo, one instant.

Three answers exist. **Aware datetimes everywhere** is the instinct, and it breaks the core: the
moment two zones meet, `merge` and `subtract` are comparing values whose ordering is fine but whose
*arithmetic* is not — and `WorkingHours.windows` would keep producing naive results from
`datetime.combine` anyway, so the type would be a lie in the one place that matters. **Store a fixed
UTC offset per meeting** works until March, which is to say it does not work. Or **canonicalise the
core to UTC and push zones to the edges**: rule expansion, working hours, and rendering.

The third is the only one that survives, and the reason is worth saying out loud: the problem is not
that the core lacks zone information, it is that *"every Tuesday at 09:00" is not a period*. Storing
it as an instant plus 168 hours is wrong no matter how rich the datetime type is. `ZonedWeekly` steps
in the wall clock and re-derives the instant per occurrence, so the series' gaps come out
`[7d, 7d, 7d, 6d23h, 7d]` across the European transition — and the same series reads `04:00, 05:00,
05:00, 05:00, 04:00, 04:00` on Bo's clock. There is no single answer to "what time is the standup",
and the design stops pretending there is.

So the contract is renegotiated in three places, all of them stated in the module docstring because
the signatures cannot state them. **Every naive datetime crossing the service boundary is UTC** —
`hold`, `block`, `find_slots` and `TimeSlot` keep their exact signatures and change their meaning,
which is the most dangerous kind of delta and the reason it is written down. **`TimeSlot.__str__` is
no longer a display method**; it renders the UTC reading, and user-facing output goes through
`local_time` or `agenda`, which returns one string per attendee. **`Meeting.slot` is an anchor, not a
schedule** — you cannot recover the series by adding timedeltas to it, so any report or cache that
walked a series that way is now wrong.

Two smaller decisions carry weight. `to_utc` resolves ambiguous times to `fold=0` — a person who
wrote "01:30" before the clocks changed meant the first one — and pushes nonexistent times *forward*
by the size of the gap, so 02:30 on a US spring-forward Sunday becomes 03:30 rather than silently
becoming 01:30. Both are asserted, because a policy nobody can see is not a policy. And the DST clash
is caught by `hold` only because `_horizon` validates a recurring booking 90 days out; the existing
"checking to infinity is impossible, a quarter is what calendar products do" compromise is what makes
a March 10th collision visible to a March 3rd booking. Shorten that horizon and this class of bug
becomes undetectable at write time — which is a good argument for leaving it exactly where it is.

Solution: [`extension_3_timezones.py`](extension_3_timezones.py)
