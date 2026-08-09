# Movie Ticket Booking

> Design a cinema: fit showings onto screens without overlap, and seat a group of four together
> without splitting them across the aisle.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/movie-ticket-booking)

## Problem


A multiplex runs several auditoriums. Each screen has a fixed seat geometry — rows, seats per row,
one or two aisles — and a daily timetable of showings. Programming the timetable is the first
problem: a film occupies its screen for the trailers plus the runtime plus the clean-down before
the next audience walks in, and two showings may not overlap on the same screen. A 155-minute
feature starting at 18:00 owns that screen until 21:10, and the scheduler has to say so.

The second problem is the one candidates underestimate. People do not buy seats, they buy *blocks*
of adjacent seats. A family of four wants four seats together, and four singles scattered across
the auditorium is a refund, not a booking. So allocation is a search for a contiguous run in a row,
bounded by aisles, and the interesting failure is an auditorium with plenty of free seats and no
run long enough to sell. Every seat you allocate badly fragments the map for everyone behind you —
booking a pair in the middle of an empty six-seat stretch leaves two useless singles.

Around that sits the usual hold-confirm-release loop, but with a cinema's timing: holds are short
because the show starts soon, and the seat map for a single showing is small enough that the whole
occupancy state fits in a handful of integers.

## Requirements


### Functional

1. Define screens with rows, seats per row, aisle positions and per-row price tiers.
2. Schedule a showing on a screen, rejecting any that overlaps an existing block including
   trailers and clean-down.
3. Represent per-showing occupancy compactly and answer "which runs of n adjacent seats are free".
4. Allocate a run through a pluggable allocator that never crosses an aisle.
5. Let a customer take specific seats they clicked on the seat map.
6. Price a booking through a pluggable strategy aware of row tier and show time.
7. Hold with a TTL, confirm, cancel, and expire holds back onto the map.
8. Refuse a group booking when no contiguous block of that size exists, even if enough seats are free.

### Non-functional

Locking is per showing: two customers buying different films never contend, and a seat map is small
enough that the critical section is a few integer operations. Occupancy is one machine word per row
for typical auditoriums, so a snapshot is cheap enough to send to a client. Show scheduling uses a
sorted timeline with bisect, so adding a showing is O(log n) to check and O(n) to insert. All expiry
comes from an injected clock.

### Out of scope

Payment, refunds and loyalty; food and beverage; multi-cinema search and recommendations; dynamic
pricing by demand; accessibility seating rules and companion seats (mentioned as a follow-up);
distribution deals, and the print/DCP logistics that constrain which screen can show which film.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `CinemaError` on a miss — `UnknownBookingError`, `UnknownScreenError`, `UnknownShowError`. A caller never sees a bare `KeyError`.

### `add_screen(screen) -> Screen`
Registers an auditorium: geometry, aisle positions and per-row price tiers.

### `schedule(screen_id, movie, starts_at) -> Show`
- **Guarantees** the block reserved on the screen is trailers **plus** runtime **plus** clean-down,
  not the runtime. A showing that "ends" at 20:35 keeps the screen past that.
- **Raises** `ScheduleConflictError` naming the time the screen is actually free until. Nothing is
  inserted on failure.

### `hold(customer, show_id, party) -> Booking`
Best-available for a group.
- **Guarantees** the seats are **adjacent, in one row, and inside one aisle segment**. Four seats
  split by the walkway are never returned.
- **Raises** `NoContiguousBlockError` — and this is the honest part of the API: it fires when a run
  of that length does not exist even though the auditorium may have many free seats. The error
  reports the free count so the caller can offer split seating rather than showing "sold out".

### `hold_specific(customer, show_id, row, start_col, party) -> Booking`
The customer clicked seats on the map.
- **Caller must not** assume a seat map they fetched earlier is still true. This call re-checks under
  the show's lock and is the only place that decides.
- **Raises** `SeatUnavailableError` if any seat in the run went in the meantime. Nothing is taken.

### `confirm(booking_id) -> Booking`
- **Raises** `HoldExpiredError` when the TTL passed — the seats are already back on the map and may
  belong to someone else; `InvalidTransitionError` for a cancelled or already-confirmed booking.
  Deliberately distinct: one is a retry, the other is a client bug.

### `cancel(booking_id) -> Booking`
Legal from held **or** confirmed. **Guarantees** the run returns to the map before the call returns.
**Raises** `InvalidTransitionError` otherwise.

### Read-only views
`showings(screen_id)` and `free_seats(show_id)` are **snapshots**. `free_seats` in particular answers
"which seats are free", which is *not* the same question as "can a group of four sit together" — ask
that by calling `hold`.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
