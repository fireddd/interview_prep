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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Movie` | Title, runtime, rating |
| `RowTier` | Closed set of row categories driving both allocation preference and price |
| `SeatRun` | Value object: a row plus a start column plus a length — the unit that gets booked |
| `SeatMap` | Per-showing occupancy as one bitmask per row; run search, aisle segments, take, free |
| `Screen` | Auditorium geometry plus a non-overlapping timeline of show blocks |
| `Show` | One screening: movie, screen, times, its seat map and its lock |
| `SeatAllocator` | Strategy ranking candidate runs; `choose` picks the best |
| `CentredAllocator` | Middle of the room, centred, penalising runs that strand an orphan seat |
| `CheapSeatsFirstAllocator` | Fills the front rows first, protecting the recliners |
| `PricingStrategy` | Strategy turning a run into money |
| `FlatPricing`, `TieredPrimeTimePricing` | One price, or row tier multiplied with an evening uplift |
| `Booking` | Unit of work: customer, show, run, price, state, hold expiry |
| `BookingState` | held / confirmed / cancelled / expired |
| `CinemaService` | Facade: add screens, schedule shows, hold, confirm, cancel, sweep |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a set of taken seats per show

The show owns `taken: set[str]`. Booking four tickets pops four seat ids that are not in it. It
never double-sells a seat.

**What breaks.** A family of four is handed A1, C5, D2 and E7. "Adjacent" cannot be bolted on as a
filter afterwards — it changes what a bookable unit *is*. The unit is a run of neighbouring seats,
not a seat.

### V2 — one bitmask per row, `SeatRun` as the unit

Each row is an integer; bit *c* set means seat *c* is taken. Four free adjacent seats is
`(mask >> start) & 0b1111 == 0` — a shift and a mask instead of a walk over objects.

**What breaks.** The mask does not know the room. Row C is 4 seats, walkway, 4 seats, and the scan
reports a run of five spanning seats 4 and 5 — a party seated across the aisle. And it takes the
first legal run it finds: booking C2–C4 strands C1, a seat no one will ever buy.

### V3 — aisle segments, and ranking the runs

`_compute_segments` splits each row at the aisles and `runs_of` searches inside one segment only, so
a party of five in a 4+4 row is refused rather than split. `SeatAllocator` then ranks every legal
run: `CentredAllocator` scores orphan risk first, then distance from the middle;
`CheapSeatsFirstAllocator` fills the front rows so the recliners stay sellable.

**What breaks.** The seat map is half the inventory. Two customers on the same show compute the same
best run and both take it. And the screen is a resource too: Paddington at 20:45 on S1 collides with
a Dune that holds the room until 21:10 once you count trailers and clean-down.

### V4 — a per-show lock, a screen timeline, expiring holds

`choose` and `take` happen inside one `show.lock`, per show, because two showings never contend.
`Screen.can_host` bisects a sorted block list where a block runs
`start → start + trailers + runtime + clean_down`. `_sweep_expired` returns whole runs at once.

**What it costs.** The bitmask buys speed by giving up per-seat attributes — a broken seat or a
wheelchair space has nowhere to live, which is why tiers are per row. And `hold_specific` skips the
allocator, so a customer clicking the map is free to strand the orphans the ranker exists to avoid.

## Design patterns

**Strategy** appears at `SeatAllocator` and `PricingStrategy`. The allocator is the important one:
candidate generation (`SeatMap.runs_of`) is mechanical and belongs to the seat map, while *which*
run a group should get is a business opinion that differs between a premium evening screening and a
discount matinee. The base class implements `choose` as a min over `rank`, so a new policy is one
method. Pricing is separated because tiers and surcharges change weekly and have nothing to do with
geometry.

**Template method** is how `SeatAllocator` is structured: `choose` is fixed, `rank` varies. That
keeps the "no run exists" error in one place, so every allocator raises the same
`NoContiguousBlockError` with the same diagnostic.

**Value Object** appears at `SeatRun` and `Movie`. `SeatRun` is what the allocator returns, what the
booking stores and what release takes back, so freeing seats cannot accidentally free a different
set from the one that was taken.

**State machine** appears at `BookingState`, with confirm and cancel guarded so a cancelled booking
cannot be confirmed and an expired hold fails loudly rather than selling a seat someone else has.

## Key decisions and trade-offs

I chose a bitmask per row over a dict of `Seat` objects. Contiguity is the core query, and on a
bitmask it is a shift and a mask; on objects it is a loop with branches. A 20-seat row is one
integer, so an entire auditorium's occupancy for a showing is a few dozen words — cheap to snapshot,
cheap to diff, cheap to send to a browser. The cost is that per-seat metadata (broken seat,
wheelchair space, someone's name) has to live outside the mask, which is fine because that data
belongs to the *screen*, not to the showing. I would flip to per-seat objects only if seats acquired
per-showing state beyond free/taken.

I chose to model aisles as segment boundaries rather than as a "seats are adjacent" predicate.
Segments are computed once per seat map and every run search is naturally confined to them, which
means the impossible request — five together in a room with four-seat segments — fails immediately
and with a comprehensible message, rather than after a search that silently allowed straddling.

I chose to penalise orphan seats inside the allocator's ranking rather than to forbid them. A hard
rule ("never leave a gap of one") makes late-evening bookings fail when the auditorium is genuinely
that fragmented; a penalty means the system prefers non-fragmenting placements while it can and
degrades gracefully when it cannot. This is the classic soft-constraint-versus-hard-constraint call
and I would state it out loud in the room.

I chose to keep the showings timeline on `Screen` and the seat map on `Show`. They have different
lifetimes and different contention: the timeline is written by programming staff a week in advance,
the seat map is written by thousands of customers in an hour. One lock per show follows directly, and
scheduling never contends with selling.

## Concurrency and failure modes

The race is two customers taking overlapping runs in the same showing. `hold` runs the allocator and
`SeatMap.take` inside the show's lock, so the loser's chosen run is re-evaluated against the winner's
bits — and because `take` re-checks the mask before setting it, even the "customer clicked specific
seats" path cannot double-sell. `hold_specific` exists precisely so that path goes through the same
check rather than trusting the client's view of the map.

Scheduling has its own smaller race: two programmers adding showings to the same screen. That is
serialised by the service's registry lock, which is coarse and correct — programming is a low-rate
operation and there is no reason to pay for finer granularity.

A crash between hold and confirm leaves seats blocked until the sweep, which is driven by a stored
`expires_at` from the injected clock rather than a timer, so restarting rebuilds the deadlines. The
failure the design does not handle is a showing being cancelled or moved: bookings keep pointing at a
show that no longer runs, and re-accommodation is a flow this model would need to grow. Clock skew
affects only hold TTLs; show times are wall-clock and would need a venue time zone in production.

The subtle staleness is `free_seats`, a snapshot that is out of date the instant it returns. That is
the right trade for a seat map users browse, and it is why the authority lives in `take`.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** An auditorium with forty free seats and no four of them together. "Seats
> available" and "bookable for a group of four" are different queries, and every booking you place
> badly — a pair in the middle of an empty six-seat stretch — destroys runs for everyone behind it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Screens, showings, seats and bookings are objects; booking state is a closed enum, and a seat cannot be sold twice in a single-threaded run.
- A showing occupies an interval on its screen and the interval is checked before another is added.

### Senior — expected
- The unit of allocation is a **run** of adjacent seats, not a seat; the booking stores the run so releasing frees exactly what was taken.
- Aisles are segment boundaries in the data structure, so a straddling run can never be generated — not an `if` inside the allocator.
- The screen block includes trailers and clean-down, so the timetable it produces can physically run.
- The clicked-seats path goes through the same locked availability check as best-available; the client's view of the map is never trusted.

### Staff — differentiators
- Puts the orphan-seat rule in the allocator's *ranking* as a penalty rather than a hard constraint, and says why: a hard rule makes late-evening bookings fail on a genuinely fragmented map.
- Separates the showings timeline (written weekly by programmers) from the seat map (written by thousands of customers in an hour) and derives the per-show lock from that difference in contention, not from taste.
- Notes what a bitmask cannot carry — per-showing seat metadata — and observes that broken seats and wheelchair spaces belong to the *screen*, so the choice costs nothing here.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Allocating seats one at a time and hoping they end up adjacent. The unit of allocation is a run;
model it as one and the whole problem simplifies.

Ignoring aisles. A "four together" that straddles the walkway is not four together, and the check
belongs in the data structure rather than as an if-statement in the allocator.

Scheduling shows by comparing start and end times only. The screen is occupied by trailers before and
cleaning after; forgetting the buffer produces timetables that cannot physically run.

Storing a per-seat status enum and scanning it for runs. It works, it is O(rows * cols) with a
constant factor ten times the bitmask version, and it misses the observation that makes this problem
fun.

Treating "seats available" and "seats bookable for a group of four" as the same query. The demo
deliberately ends with two free seats and a group of two that cannot be seated.

Letting the client's clicked seat list bypass the availability check because the map "just" said
they were free.

## Follow-up questions

1. **How would you support wheelchair spaces and companion seats?** Those are properties of the
   screen, not the showing, so keep a static per-screen map of special seats and add an allocator
   that filters candidate runs by it. The bitmask stays the occupancy layer.
2. **How do you handle a group of six in a room with four-seat segments?** Either refuse, or allow a
   split across two rows with a policy that keeps the parts adjacent front-to-back. That is a
   multi-run booking: `Booking` grows from one `SeatRun` to a tuple, and the allocator gets a new
   implementation.
3. **How would you stop the map fragmenting over an evening?** Stronger orphan penalties, or reserve
   a few contiguous blocks for large groups until an hour before the show — an inventory-protection
   idea borrowed from the airline problem.
4. **How would you schedule a whole day automatically?** The screen timeline already has the
   constraint; the optimisation on top is a bin-packing problem over films and start times, and it
   consumes `can_host` rather than replacing it.
5. **What changes for a chain with a hundred cinemas?** Nothing structural: one `CinemaService` per
   cinema with its own locks, plus a search layer above. The per-show lock is already the right
   shard boundary.
6. **How would you show a live seat map to browsing users?** Publish the per-row masks — they are
   tiny — and let clients diff them. Add a version counter per show so a client can detect a missed
   update and re-fetch.
7. **How do you price a booking that spans two tiers?** Today a run lives in one row and therefore
   one tier. If runs could span rows, pricing would move from the run to per-seat summation, which is
   why `PricingStrategy` takes the run rather than a single seat.

## Complexity

`runs_of(k)` is O(rows * cols) integer tests, and `choose` is the same with a constant-time ranking
per candidate; a 20x30 auditorium is 600 tests, microseconds. `take` and `free` are O(1). `can_host`
is O(log n) to locate plus O(1) to compare, and `add` is O(n) for the sorted insert into the
timeline. `_sweep_expired` is O(B) over bookings and would use an expiry heap at chain scale. Space
is O(rows) integers per showing plus O(B) bookings — the seat map is the smallest thing in the
system, which is the point of the bitmask.

## Run it

```bash
python3 problems/movie-ticket-booking/solution.py
```

The demo programmes a 155-minute feature, rejects a second showing that would overlap its
clean-down, then schedules one that fits. It seats a group of three in the centre, refuses a group of
five that would have to straddle the aisle, and fills the auditorium until two seats remain that are
not adjacent — at which point a pair is refused and a single is still sold. It finishes by swapping
in a cheap-seats-first allocator, comparing matinee and evening prices for the same recliner run, and
sweeping unpaid holds off the map while leaving confirmed bookings untouched.
