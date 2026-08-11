# Ride Sharing (Uber)

> Match a rider to a nearby driver in under a second, then run the resulting trip through a
> state machine to a priced, completed ride.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/ride-sharing)

## Problem


You are building the dispatch core of a ride-hailing service for a single city. Riders open the
app, drop a pin, pick a product tier, and expect a car assigned within a second or two. Drivers
run the app in the background, stream a location ping every few seconds, and toggle between
online and offline whenever they feel like it. The system sits in the middle: it has to know
which cars are where, decide which one gets each request, and then follow that ride from
assignment to payment without ever letting two riders be given the same car.

The non-trivial part is that supply is both scarce and moving. A linear scan over every driver in
the city is fine for a demo and useless at ten thousand drivers, so the supply set has to be
indexed by space — geohash prefix, S2 cell, H3 hex, or as here a plain fixed-size grid — and the
match has to be a scan of the nine cells around the pickup rather than the whole map. On top of
that, "the right driver" is not a fixed function. Off-peak you want the closest car. For a premium
tier you may want the highest-rated car within a tolerable radius. Under surge you want to keep
cars inside the hot zone rather than pulling them across town. Any design that hard-codes one of
those answers into an if-else will be dismantled by the first follow-up question.

The second half of the problem is the trip itself. A ride is a small, strict state machine, and
almost every production incident in this domain is an illegal or lost transition: a trip that
completes without ever starting, a cancellation that forgets to put the driver back in the pool,
a driver marked busy forever because the assignment succeeded and the notification did not. Model
the states explicitly and the bugs stop being possible.

## Requirements


### Functional

1. Drivers register, go online and offline, and stream location updates that reindex them.
2. A rider requests a trip with a pickup, a dropoff, and a vehicle class.
3. The system finds candidate drivers near the pickup by spatial cell, not by full scan.
4. A pluggable matching strategy picks one candidate; at minimum nearest, highest-rated, and a
   surge-aware variant must be supported without editing the dispatcher.
5. Assignment atomically reserves the driver so no second rider can be matched to the same car.
6. The trip moves REQUESTED to ASSIGNED to IN_PROGRESS to COMPLETED, with cancellation allowed
   only before the ride starts; every other transition is rejected.
7. Completion computes a fare from base, distance, and time, with an optional surge multiplier,
   and returns the driver to the available pool at the dropoff location.
8. Lifecycle events are published to subscribers (audit, rider notifications) without the
   dispatcher knowing who is listening.

### Non-functional

Matching must be sub-second at city scale, which in practice means the candidate set is bounded
by cell fan-out rather than by fleet size. The reserve step must be linearisable: correctness
here is worth more than throughput, so a single lock over the index is the right starting point.
Everything is in-memory and single-process; the clock is injected so fares and timings are
reproducible in tests. Expect a read-heavy load — location pings and candidate queries vastly
outnumber assignments.

### Out of scope

Payments, driver payouts, and refunds. Routing and real road-network ETAs (we use straight-line
distance, and a `RoutingService` would slot in behind the same call). Rider and driver
authentication. Multi-city sharding and cross-region failover. Pooled or shared rides, which
change the matching problem from one-to-one to bin-packing. Ratings submission and fraud
detection.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `RideError` on a miss — `UnknownDriverError` for a driver. A caller never sees a bare `KeyError`.

### `request_trip(rider, pickup, dropoff, vehicle) -> Trip`
Creates the trip in `REQUESTED` and returns it. **Guarantees** no driver is touched and no supply
is held — a request that is never assigned costs the fleet nothing. The returned `Trip` is the
handle every later call takes; there is no lookup-by-id in this contract.

### `assign(trip, max_rings=2) -> Driver`
The only method with real semantics, and the one worth reading twice.
- **Caller must** pass a trip in `REQUESTED`.
- **Guarantees** the returned driver is **exclusively held** for this trip. Two concurrent
  `assign` calls can never return the same driver, however close together they arrive and however
  many candidates they share. On return the trip is in `ASSIGNED` and `trip.driver` is set.
- **Guarantees** the search widens outward from the pickup up to `max_rings` and gives up; it
  never scans the fleet. `max_rings` is therefore a latency/coverage dial the caller owns, not a
  tuning constant hidden inside.
- **Guarantees** losing the race for a driver is **not** an error the caller sees. Contention is
  absorbed internally by re-choosing from the remaining candidates and then widening.
- **Raises** `NoDriverAvailableError` when the rings are exhausted. The trip stays in `REQUESTED`
  and is legal to retry — this is a "not yet", not a terminal failure.

### `start_trip(trip) -> None` / `complete_trip(trip) -> FareBreakdown`
- **Caller must** respect the order: `ASSIGNED` before start, `IN_PROGRESS` before complete.
- `complete_trip` **guarantees** the driver is returned to the pool **at the dropoff**, not at the
  pickup, and returns an itemised `FareBreakdown` priced by the policy in force at completion
  time — including any surge multiplier, which is sampled then and not at request time.
- **Raises** `IllegalTripTransitionError` on any out-of-order call. The trip is left untouched;
  a rejected transition never half-applies.

### `cancel_trip(trip) -> None`
Legal only before the ride starts.
- **Guarantees** an assigned driver is released back to the pool at their *current* location.
  Cancelling is the only path that returns supply without a fare, and it must not leak a car.
- **Raises** `IllegalTripTransitionError` once the trip is `IN_PROGRESS` or beyond.

### Driver-side surface
`register(driver)`, `go_online(driver_id)`, `go_offline(driver_id)`, `update_location(driver_id,
loc)`. **Guarantees** a location update is atomic: the driver is never simultaneously visible in
two places or absent from both. **No guarantee** that a driver mid-trip disappears from matching
by going offline — an `ON_TRIP` driver is already unavailable, and offline is not a cancellation.

### `subscribe(observer)` / `set_matcher(matcher)`
Lifecycle events are delivered **synchronously on the calling thread**, in order, before the
originating call returns. A slow subscriber slows dispatch. `set_matcher` takes effect on the next
`assign`; in-flight assignments are unaffected.

### Read-only views
`available_count()` on the supply side is a **snapshot**, immediately stale. Never check it and
then assume `assign` will succeed — that is the check-then-act this API is built to make
unnecessary. Ask `assign` and handle `NoDriverAvailableError`.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
