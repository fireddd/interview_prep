# Airline Management

> Design an airline reservation core: sell connecting itineraries atomically out of nested fare
> classes, on aircraft you have deliberately oversold.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/airline-management)

## Problem


An airline publishes a schedule of legs — one take-off and one landing each — and sells journeys
across them. A passenger asks for SFO to JFK; the answer is either a nonstop or a connection whose
airports line up and whose layover is long enough to change planes but short enough that nobody
sleeps in the terminal. Inventory lives on the leg, not on the journey, which means selling a
connection is a distributed decision over two independent counters that must succeed or fail
together. Selling the first leg and discovering the second is full is not a partial success; it is a
passenger stranded in Chicago.

The second thing that makes airlines different is what a "seat" means. Airlines do not sell seats,
they sell *booking classes* out of a shared cabin: Q, M and Y all consume economy, but Q closes
early and Y keeps selling to the last minute at three times the price. The standard model is serial
nesting — each class has a cumulative ceiling on total cabin sales rather than its own private
allotment — so the cheap buckets shut as the flight fills without stranding inventory in a bucket
nobody is buying.

And the third is that the ceiling is a lie on purpose. Revenue management authorises more seats
than the aircraft has, because a predictable fraction of passengers will not show up. Almost always
that is free money. Occasionally everybody shows up, and the design has to have an answer at the
gate: the physical cabin fills, boarding fails for someone, and the airline pays.

## Requirements


### Functional

1. Schedule legs with a per-cabin capacity and per-fare-class booking limits.
2. Compute an authorised count above physical capacity through a pluggable overbooking policy.
3. Search origin to destination up to a stop limit, rejecting illegal connections.
4. Price an itinerary through a pluggable fare rule that can discount connecting legs.
5. Sell an itinerary atomically: every leg must have the class open, or nothing is decremented.
6. Report which classes are still open on a leg, reflecting serial nesting.
7. Hold with a TTL, ticket, cancel with a refund that depends on the fare's refundability.
8. Check in and board; boarding is bounded by the physical cabin, not the authorised count.
9. Compute denied-boarding compensation for a passenger the aircraft could not take.

### Non-functional

Inventory is per leg with a per-leg lock, so unrelated flights never contend. Multi-leg sales
acquire locks in a fixed global order (flight number) and validate all legs before mutating any, so
there is no rollback path to get wrong. Availability and class-open queries are O(1) integer
comparisons. Hold expiry uses a stored deadline from an injected clock rather than timers.

### Out of scope

Seat maps and specific seat assignment (this design sells cabin inventory; the movie-ticket problem
in this archetype covers per-seat allocation), interline and codeshare agreements, irregular
operations and rebooking after a cancellation, loyalty and upgrade auctions, baggage, taxes and
fare filing, and the forecasting model that produces the no-show rates the overbooking policy
consumes.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

### `schedule(leg, capacity, limits=None) -> LegInventory`
Register a flight leg with per-cabin capacity and optional per-class sale limits.

### `fare(code) -> FareClass` / `open_classes(flight_no, cabin) -> list[str]` / `seats_sold(...) -> int`
Read-only inventory views.

### `search(origin, destination, depart_after, max_stops=1) -> list[Itinerary]`
Itineraries with legal connection times. **Snapshot** — availability may change before you `hold`.

### `hold(passenger, itinerary, fare_code) -> Pnr`
- **Guarantees** **all legs or none.** If any leg cannot sell the class, the entire sale aborts and
  no leg is decremented. This atomicity is the contract's most important clause.
- **Raises** `ClassClosedError`.

### `ticket(locator) -> Pnr`
- **Raises** `HoldExpiredError`; seats are already back in inventory.

### `cancel(locator) -> int`
Returns the refund in minor units.
- **Guarantees** inventory is returned on every leg regardless of refund amount. A non-refundable
  fare returns `0` money but still frees the seats — do not infer one from the other.
- **Raises** `InvalidTransitionError`.

### `check_in(locator)` / `board(locator, flight_no) -> Pnr`
- **Guarantees** boarding is first-come-first-served where the flight is oversold. A checked-in
  passenger is not guaranteed a seat; that is what overbooking means.

### `denied_boarding_compensation(locator) -> int`
Compensation owed when boarding was refused.
- **Raises** `InvalidTransitionError` if the passenger was not actually denied boarding.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
