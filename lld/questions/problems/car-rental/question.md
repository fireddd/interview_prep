# Car Rental

> Design the reservation core of a multi-branch rental company, where a one-way booking does not
> just consume inventory — it moves a car from one city to another.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/car-rental)

## Problem


A rental company runs branches at airports and downtown locations. Each branch is stocked with a
fleet broken into classes — economy, sedan, SUV, van. A customer picks an origin branch, a
destination branch, a class and a window, gets a quote, holds the booking while payment clears,
picks the car up and drops it off. Most rentals are round trips back to the origin, but the
interesting ones are one-way: pick up at SFO, drop at LAX.

That single feature changes the shape of the whole design. In a round-trip world, availability is a
per-branch interval-overlap problem, exactly like a hotel room. In a one-way world, a booking is a
*transfer*: the origin loses a car from the pickup instant and never gets it back, and the
destination gains one after the car arrives and gets cleaned. So inventory at a branch is not a
count, it is a running balance over a timeline, and "can I rent a car on the 9th?" is not "is stock
positive on the 9th" — it is "does stock stay positive from the 9th onwards", because a car taken
today is a car that will not be there for the confirmed rental that leaves tomorrow.

The rest is the usual booking machinery with company-specific colour: quotes that mix a per-day
rate with a repositioning fee, an upgrade ladder when the requested class is sold out, a turnaround
buffer before a returned car can go out again, and returns that come in early or late and have to
re-credit the destination at the actual time rather than the promised one.

## Requirements


### Functional

1. Open branches with a starting fleet per vehicle class and a set of permitted one-way lanes.
2. Report how many cars of a class can be rented from a branch for a given window without
   stranding an already-confirmed future rental.
3. Quote a rental as a base charge plus a one-way repositioning fee, both from a pluggable rate card.
4. Hold a rental, upgrading to a larger class at the original price when the requested class is
   unavailable and policy allows it.
5. Confirm a hold, or expire it after a TTL and return the car to the origin's inventory.
6. Record pickup, and record a drop-off at the actual return time, re-crediting the destination.
7. Cancel a held or confirmed rental and undo both inventory legs.
8. Reject one-way returns on lanes the origin branch does not serve.

### Non-functional

Every reservation touches at most two inventory buckets, so locking is per `(branch, class)` and
one-way bookings acquire the two locks in a fixed global order. Availability queries are read-only
over a small event list and are safe to run concurrently with unrelated branches. The timeline is
kept as raw events rather than a materialised per-day table so that a rental of any length costs
two writes. Holds expire on a stored timestamp taken from an injected clock, so a restart or a
wall-clock jump cannot resurrect or extend them.

### Out of scope

Assigning a specific licence plate (this design sells classes, not cars; identity is bound at the
counter), maintenance and shop-down windows, damage claims, insurance products, loyalty tiers,
mileage-based billing, payment capture, and the operations-research problem of proactively
repositioning cars to correct fleet imbalance.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

### `open_branch(branch, fleet) -> Branch`
Register a branch and its starting fleet by class.

### `stock(branch_code, klass, when) -> int`
Cars physically at that branch at that instant. **Not** the same as what you can rent — see
`availability`.

### `availability(origin, klass, window) -> int`
Cars that can leave `origin` for the whole window **without stranding a later reservation**.
- **Guarantees** this accounts for one-way drops already promised elsewhere. It is the only number
  safe to advertise; `stock` is not.

### `quote(origin, destination, klass, window) -> Quote`
Price including any one-way component. Pure projection.

### `hold(customer_id, origin, destination, klass, window) -> Reservation`
- **Guarantees** a car of that class is committed for the window, and the destination's future
  supply is credited for the drop-off.
- **Raises** `NoVehicleAvailableError` when supply cannot cover the window; `RentalError` on
  invalid input. Nothing is reserved on failure.

### `confirm(reservation_id) -> Reservation`
- **Raises** `HoldExpiredError`; the car is already back in the pool.

### `pick_up(reservation_id)` / `drop_off(reservation_id, actual_return)`
- **Guarantees** an early `drop_off` re-credits the destination *at the actual return time*, which
  can make a later reservation satisfiable that was not before. A late return does the reverse.

### `cancel(reservation_id) -> Reservation`
- **Raises** `InvalidTransitionError`. Supply is returned to both ends of the trip.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
