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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
