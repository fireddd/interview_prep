# Airbnb

> Design the booking core of a short-stay marketplace: hosts publish listings, guests search a
> date range, and exactly one of them gets the week.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/airbnb)

## Problem

You are building the reservation engine behind a home-sharing marketplace. Hosts publish listings
with a location, a sleeping capacity, a nightly rate and a set of amenities. Guests search for a
city and a date range, see only the properties that are genuinely free for the whole stay, put one
on hold while they enter payment details, and confirm. Hosts want a calendar view of what is
booked across all of their properties; guests want an itinerary and the ability to cancel.

What makes this non-trivial is that availability is a *range* problem, not a counter problem. A
parking lot has N slots and you decrement; a listing has one bed and an unbounded timeline, so
"available" means "no existing reservation overlaps this interval." Every read is an overlap query
and every write must be atomic against concurrent overlap queries. The half-open convention matters
more than it looks: a guest checking out on the 16th and a guest checking in on the 16th share a
date but not a night, and a design that stores inclusive ranges will reject that booking and lose
the revenue.

The second wrinkle is that a hold is a real reservation with a time limit. The dates must disappear
from search the moment a guest starts checkout, or two people pay for the same week; they must come
back if that guest wanders off. That gives you a small state machine — held, confirmed, cancelled,
expired — and a TTL you have to reclaim without a thread per hold.

## Requirements

### Functional

1. Publish a listing with city, capacity, nightly rate, amenity set and a minimum-stay rule.
2. Search listings by composable criteria (city, capacity, amenities) that are free for a given
   half-open date range and satisfy the listing's minimum stay.
3. Quote a stay through a pluggable pricing policy (weekend surge, length-of-stay discount).
4. Hold a date range for a guest; the range is immediately unavailable to every other guest.
5. Confirm a hold into a booking, or let it expire after a TTL and return the dates to inventory.
6. Cancel a held or confirmed booking and free the calendar.
7. Reject a guest booking two overlapping stays, even on different listings.
8. Report a host calendar (blocked ranges per listing) and a guest itinerary.

### Non-functional

Search is the hot path and must not be serialised behind unrelated properties, so locking is
per-listing. Overlap probes are O(log n) in the number of reservations on that listing. Holds are
reclaimed lazily rather than by a timer per hold, which keeps the memory flat under a bot storm.
The engine is in-memory and thread-safe for a single process; a real deployment moves the calendar
into a database with a range-exclusion constraint and keeps the same object model in front of it.

### Out of scope

Payments (assumed to be an external service returning success or failure), messaging, reviews and
ratings, search ranking and relevance, geospatial radius search, cancellation-refund policy maths,
multi-currency, and taxes. Availability is per whole listing; there are no per-room sub-inventories.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `DateRange` | Half-open stay window; nights count, overlap test, per-night iteration |
| `AvailabilityCalendar` | Sorted non-overlapping occupancy for one listing; bisect-based `is_free`/`reserve`/`release` |
| `Listing` | Host-owned property: capacity, rate, amenities, min stay, its calendar and its lock |
| `Booking` | Unit of work moving through `BookingState`, with quote and hold expiry |
| `BookingState` | Closed set of lifecycle states: held, confirmed, cancelled, expired |
| `PricingPolicy` | Strategy interface turning a listing plus a range into cents |
| `WeekendSurgePricing` | Per-night rate with a Friday/Saturday multiplier |
| `LengthOfStayDiscountPricing` | Wraps another policy and applies weekly/monthly discount tiers |
| `ListingCriterion` | Composable search predicate; `&` builds an AND node |
| `SleepsAtLeast`, `InCity`, `HasAmenities` | Concrete criteria over listing fields |
| `BookingService` | Facade: search, quote, hold, confirm, cancel, sweep, calendar views |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

Every id lookup raises a `MarketplaceError` on a miss — `UnknownListingError` for a listing, `UnknownBookingError` for a booking. A caller never sees a bare `KeyError` carrying an internal dict key.

### `publish(listing) -> Listing`
Register a listing. **Guarantees** it is immediately visible to `search`.

### `search(window, criterion) -> list[Listing]`
Listings matching the criterion that are free for the whole window.
- **Guarantees** every returned listing was free for the *entire* window at the moment of the call.
- **Snapshot only.** A listing here may be held by someone else before you call `hold`. Never treat
  a search result as a reservation — that check-then-act gap is what `hold` exists to close.

### `quote(listing_id, window) -> int`
Price in minor units. Pure projection: charges nothing, holds nothing, mutates nothing.

### `hold(listing_id, guest_id, window) -> Booking`
Take a provisional hold.
- **Caller must** supply a window meeting the listing's minimum stay.
- **Guarantees** the dates are exclusively yours until the hold expires. The availability check and
  the reserve are one critical section, so two concurrent holds on overlapping dates cannot both
  succeed.
- **Raises** `MinimumStayError`. On failure nothing is reserved.

### `confirm(booking_id) -> Booking`
Convert a hold into a confirmed booking.
- **Caller must** confirm before the hold expires.
- **Raises** `HoldExpiredError` if it lapsed — the dates are already back in the pool and are not
  re-taken for you; `InvalidTransitionError` if the booking is not in a holdable state.

### `cancel(booking_id) -> Booking`
Release a hold or a confirmed booking; the dates return to the pool.
- **Raises** `InvalidTransitionError` if the booking is already cancelled or completed.

### Read-only views
`host_calendar(host_id)`, `guest_itinerary(guest_id)` — snapshots, safe to display, never to
branch on before mutating.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a list of booked ranges per listing

Each `Listing` keeps a list of `(check_in, check_out)` tuples. Search walks them comparing dates;
booking appends one.

**What breaks.** The overlap comparison gets written at four call sites and three get the boundary
wrong: a guest checking out on 06-16 blocks the guest checking in on 06-16, so every turnover
silently burns a night of inventory.

### V2 — `DateRange` over a sorted calendar

The half-open rule lives once, in `DateRange`. `AvailabilityCalendar` keeps ranges sorted by start,
so `is_free` is two bisect lookups instead of a scan.

**What breaks.** Two guests search the same Lisbon weekend, both see L1 free, both book it. The
index is right and the design is wrong: check and reserve are two steps with a gap, and payment
widens that gap from microseconds to minutes.

### V3 — hold, then confirm, under a per-listing lock

`hold` runs `is_free` and `reserve` inside one `listing.lock`, so the loser gets
`DatesUnavailableError`. The hold carries `expires_at`; `confirm` promotes it and `_sweep_expired`
returns lapsed dates. The clock is injected, so a 15-minute TTL is a unit test.

**What it costs.** The sweep is lazy — every entry point sweeps before reading, which keeps memory
flat under a bot storm but leaves dead holds on cold listings. And `_assert_guest_free` runs outside
the listing lock, so a guest firing two overlapping holds concurrently can slip past it. Both want a
periodic sweeper and a per-guest lock; name them, do not build them unprompted.

### V4 — the axes that move weekly

Pricing and search filters change on a different schedule from availability, so they leave
`BookingService`: `PricingPolicy` (surge wrapped by length-of-stay discount) and `ListingCriterion`
composed with `&`. "Instant book only" becomes a class, not an edit to `search`.

## Design patterns

**Strategy** appears at `PricingPolicy`. Pricing is the fastest-changing rule in a marketplace and
it has nothing to do with availability, so it lives behind an interface with two implementations.
`LengthOfStayDiscountPricing` takes another policy in its constructor, which makes it a decorator in
practice: you compose surge and discount instead of writing a four-branch pricing function.

**Specification** appears at `ListingCriterion`. Each filter is an object with a `matches` method
and `__and__` returns a composite node, so `InCity("Lisbon") & SleepsAtLeast(4) & HasAmenities(...)`
is a single predicate the search loop knows nothing about. Adding "instant book only" is a new
class, not an edit to `BookingService.search`.

**Value Object** appears at `DateRange`: frozen, ordered, self-validating in `__post_init__`, with
the half-open overlap rule encoded once. Every overlap bug in this problem is a bug you would
otherwise write three times.

**State machine** appears in `Booking.state` guarded by `BookingService.confirm`/`cancel`, which
raise `InvalidTransitionError` rather than silently accepting a second cancel.

## Key decisions and trade-offs

I chose a sorted list plus `bisect` over an interval tree because a single listing accumulates tens
of reservations, not millions: reads are two comparisons and writes are an O(n) `list.insert` on a
list that fits in cache. I would flip to an augmented interval tree the moment one calendar holds
thousands of ranges — a hotel-scale inventory, or a listing modelled as many identical units.

I chose to reserve the calendar *at hold time* rather than tracking holds in a side structure that
search has to consult. It costs one extra write on the expiry path, but it means there is exactly
one source of truth for "is this range free," so search cannot forget to check holds. I would flip
if holds needed to be soft — for example, letting a second guest queue behind a hold — because then
holds and confirmations stop being interchangeable at the calendar level.

I chose lazy TTL reclamation over a timer thread or a scheduled sweeper. Every entry point calls
`_sweep_expired` before it reads, so a caller can never observe a stale hold, and there is no
thread per outstanding hold. The cost is that a listing nobody searches keeps dead holds in memory
until someone touches it; in production I would pair this with one background sweeper on a minute
tick, which is additive and does not change the read path.

I chose per-listing locks over one global lock. Two guests booking different properties never
contend, which is the common case, and the only cross-listing invariant (a guest cannot be in two
places at once) is checked under the registry lock before any calendar lock is taken, so the lock
order is fixed and there is no cycle to deadlock on.

## Concurrency and failure modes

The real race is two guests calling `hold` on the same listing with overlapping ranges at the same
instant. `AvailabilityCalendar.is_free` and `reserve` are both executed under that listing's lock in
one critical section, so the loser sees the winner's range and gets `DatesUnavailableError`. Search
takes the same lock for its probe, which is why search can return a listing that is booked out
microseconds later — that is a benign staleness, and the hold call is the authority.

The guest-overlap check is a time-of-check-to-time-of-use gap: two threads holding for the same
guest could both pass `_assert_guest_free`. It is deliberately not fixed with a guest-level lock
because a guest double-booking themselves is a soft, recoverable violation, unlike double-selling a
week. If it had to be strict, I would take a per-guest lock before the listing lock and keep that
order everywhere.

A crash between hold and confirm leaves a held range that no one will confirm; the TTL is what
makes that safe, which is why the expiry is a stored timestamp rather than an in-memory timer.
Clock skew matters for the same reason: the service takes an injected `clock` (monotonic by
default) so a wall-clock jump backwards cannot extend every outstanding hold. Payment succeeding
while the hold expires is the ugly case — the confirm raises `HoldExpiredError` and the caller must
refund, which is why real systems capture rather than charge until confirm returns.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two guests hold overlapping dates on the same listing concurrently, and a hold expires in the instant between the availability check and the confirm.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Listings, bookings and date ranges are objects; a booking has a closed set of states.
- Overlap is computed on a half-open range, so a checkout and the next checkin on the same day do not collide.

### Senior — expected
- Hold → confirm → release is a real state machine; invalid transitions raise rather than silently no-op.
- The availability check and the reserve are atomic under one listing's lock. Checking then reserving without holding the lock is the defining bug of this archetype.
- Hold expiry is lazy and swept, not enforced by a background timer.
- Pricing is a strategy, so a weekend surge or a length-of-stay discount is a new class.

### Staff — differentiators
- States the expiry-versus-confirm race explicitly and resolves it under a single lock, rather than discovering it when asked.
- Notices that per-listing locking, not a global lock, is what makes this scale, and can argue the lock ordering is deadlock-free.
- Raises unprompted what happens to a confirmed booking when the host edits the listing.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Storing inclusive date ranges. It reads naturally and it silently blocks same-day turnover, which
is a material chunk of a host's revenue. Decide half-open on minute two and say it out loud.

Filtering search by "no confirmed booking overlaps" and forgetting holds, so two guests both reach
the payment screen for the same week. Holds are inventory.

Iterating every listing's every reservation for every search. The candidate filter should be cheap
field comparisons and the calendar probe should be a binary search, not a linear scan of history.

Modelling the calendar as a set of individual dates. It works and it is O(nights) per operation
with unbounded memory for long-horizon listings; interviewers read it as not having seen the
interval structure of the problem.

Letting cancel and expire take different code paths that release the calendar differently. One
`_free` helper, called from both, is why the double-cancel test passes.

## Follow-up questions

1. **How would you support a listing with five identical units instead of one?** Availability stops
   being a boolean over an interval and becomes a count. Replace `AvailabilityCalendar` with a
   per-night counter or a sweep over interval endpoints, and keep the same `is_free`/`reserve` API
   so `BookingService` does not change.
2. **How do you stop a bot from holding every weekend in a city?** Rate-limit holds per guest and
   per IP, shorten the TTL under contention, and require a payment instrument before the hold. The
   TTL sweep is already the enforcement mechanism; the limiter is a new criterion at the entry point.
3. **How would you make search fast across ten million listings?** The criteria are already a
   Specification, so push them into an inverted index over city/capacity/amenities and keep only the
   calendar probe in-process, or precompute a per-listing availability bitmap by night and AND it
   against the query range.
4. **What breaks when the pricing policy needs per-date rates set by the host?** Nothing structural:
   `PricingPolicy` gets a `CalendarRatePricing` implementation backed by a date-to-rate map, and the
   existing discount decorator still composes over it.
5. **How do you handle cancellation refunds?** Add a `CancellationPolicy` strategy consulted by
   `cancel`, taking the booking and the current clock and returning a refund amount. It is a second
   seam, not a change to the state machine.
6. **Two guests in different time zones book "the same night" — whose calendar wins?** Store stay
   dates as local calendar dates for the listing's time zone and never convert them; convert only
   for display and for TTL arithmetic, which uses a monotonic clock and no time zone at all.
7. **How would you survive a process restart with holds outstanding?** Persist the booking rows with
   their `expires_at` and rebuild the calendars on boot; because expiry is data and not a timer, the
   sweep after restart reclaims everything that died in the gap.

## Complexity

Overlap probe `is_free` is O(log n) in the reservations on that listing. `reserve`/`release` are
O(n) from the list insert or the linear owner scan; both are cheap for realistic n and both can drop
to O(log n) with a tree if that changes. `search` is O(L log n) for L listings after the cheap
criteria filter, which is the term to attack with an index. `_sweep_expired` is O(B) in outstanding
bookings; a heap keyed by `expires_at` makes it O(k log B) for k actually-expired holds. Space is
O(L + B) — one calendar entry per live reservation, plus the guest itinerary index.

## Run it

```bash
python3 problems/airbnb/solution.py
```

The demo publishes three Lisbon listings, runs a composed search, prices a weekend stay, holds and
confirms a booking, then shows the four things the design exists for: an overlapping hold rejected,
a same-day back-to-back check-in accepted, a guest blocked from booking two overlapping stays, and
a TTL sweep that expires stale holds while leaving the confirmed booking untouched.
