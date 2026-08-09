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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Location` | Immutable lat/lng with a cheap equirectangular distance. |
| `CellId` | Integer coordinates of one grid cell; the key of the supply index. |
| `GridIndex` | Converts locations to cells and enumerates neighbouring rings. |
| `Driver` | Mutable supply record: vehicle class, rating, location, status. |
| `Rider` | Immutable demand-side identity. |
| `Trip` | The unit of work; holds the state and enforces legal transitions. |
| `TripState` | Closed set of trip states. |
| `DriverStatus` | Closed set of driver availability states. |
| `VehicleClass` | Closed set of product tiers. |
| `DriverIndex` | Thread-safe spatial index; publishes, moves, reserves and releases drivers. |
| `MatchingStrategy` | Interface: choose one driver from a candidate set. |
| `NearestDriverStrategy` | Minimise pickup distance. |
| `HighestRatedNearbyStrategy` | Maximise rating within a radius, tie-break by distance. |
| `SurgeAwareStrategy` | Under surge, cap the pull distance and spread work by utilisation. |
| `FarePolicy` | Interface: price a completed trip. |
| `StandardFarePolicy` | Base plus per-km plus per-minute. |
| `SurgeFarePolicy` | Decorates a fare policy with a clamped demand multiplier. |
| `FareBreakdown` | Immutable itemised fare with a computed total. |
| `TripObserver` | Protocol for lifecycle subscribers. |
| `AuditLog` | Observer that records every event. |
| `RiderNotifier` | Observer that renders rider-facing messages. |
| `RideService` | Facade sequencing request, assign, start, complete, cancel. |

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

## Design evolution

### V1 — one list of drivers, scan for the nearest

On a request take `min(available, key=distance to pickup)`, flip the status to ON_TRIP, start the
ride. At a few hundred cars it is fast and obviously correct.

**What breaks.** Every request scores every online driver in the city, and all but a handful were
never going to win. With tens of thousands online, the request budget goes on computing distances
to cars on the far side of town.

### V2 — bucket drivers by grid cell

`GridIndex` maps a location to a fixed-size cell; `DriverIndex` keeps `cell -> {driver_id}` and
`candidates()` reads the ring around the pickup, widening if it comes back empty.

**What breaks.** Two riders on the same corner. Both call `candidates`, both see d2 at the top,
both set d2 to ON_TRIP — one rider is waiting for a car carrying someone else. Finding and
claiming are two steps with a gap.

### V3 — claiming is a compare-and-swap, losing the race is normal

`reserve` refuses anyone not still AVAILABLE and flips the status *and* unpublishes the cell in
one critical section. Scoring stays outside the lock, so `assign` treats `DriverBusyError` as
ordinary: drop that driver, pick again, widen the ring if the list empties.

**What breaks.** Nothing correctness-wise, which exposes the real problem. "Which driver" is the
only interesting decision left and it is buried in a loop — nearest, highest-rated-within-3km and
don't-drag-a-car-out-of-a-surging-zone are three answers shipping quarterly.

### V4 — the parts that change on their own schedule

`MatchingStrategy.choose(pickup, candidates)` takes a plain list and returns one driver, never
touching the index, so a new ranker can rank badly but cannot double-book. `FarePolicy` is the
same seam for money, and `_LEGAL_TRANSITIONS` makes the trip lifecycle a table.

**What it costs.** The optimistic retry burns a `reserve` per lost race — cheap until a stadium
empties, where the answer is an offer-and-accept round with a timeout, named and not built. And
one lock covers the whole index, so every location ping serialises against every match.

## Design patterns

**Strategy** appears twice, on the two axes that genuinely vary. `MatchingStrategy` is the
important one: `RideService.assign` calls `choose` and knows nothing about distance, rating or
surge, so adding a "driver heading home" matcher is a new class and a constructor argument.
`FarePolicy` is the second, and it buys the same thing for pricing rules that change weekly.

**Decorator** is how surge pricing composes. `SurgeFarePolicy` wraps any `FarePolicy` and
multiplies its result rather than subclassing `StandardFarePolicy`, so surge, promotions and
airport levies stack in any order without a combinatorial explosion of classes.

**State machine** is encoded as the `_LEGAL_TRANSITIONS` table plus `Trip.transition_to`. Making
the transitions data rather than scattered `if self.state == ...` checks means the rules can be
read in six lines and an illegal move raises `IllegalTripTransitionError` at the one place that
mutates state.

**Observer** decouples the dispatcher from everything that cares about a trip. `RideService._emit`
walks a list of `TripObserver`s; `AuditLog` and `RiderNotifier` are two implementations, and a
push-notification or analytics sink is additive.

**Facade** is `RideService` itself. It owns no geometry and no pricing maths; it sequences
`DriverIndex`, `MatchingStrategy` and `FarePolicy` and enforces ordering. That is the class the
API layer talks to, and it is deliberately thin.

## Key decisions and trade-offs

I chose a **uniform grid over a geohash string prefix** because the arithmetic is obvious on a
whiteboard and the ring enumeration is exact, whereas geohash neighbours require a lookup table
and behave badly at prefix boundaries. I would flip to H3 the moment we care about density
adaptation: a 2 km cell is empty in the suburbs and holds four hundred cars downtown, and H3's
hierarchical resolution lets you index dense zones finer without reindexing the sparse ones.

I chose **one lock over the whole `DriverIndex`** rather than per-cell locks because the critical
sections are microseconds long and a location update has to atomically remove a driver from one
cell and add them to another — with per-cell locks that becomes a two-lock acquisition with a
deadlock ordering problem. I would flip if profiling showed lock contention dominating, and the
right next step is sharding the index by cell region so each shard has its own lock and no
operation ever spans two shards.

I chose **reserve-then-transition with retry** over selecting and locking the whole candidate set.
`DriverIndex.reserve` is a compare-and-swap on driver status; if it loses the race, `assign` drops
that driver from the candidate list and asks the strategy again, then widens the ring. That keeps
the lock held for a single status flip instead of for the duration of a strategy evaluation. The
cost is that the matcher may run several times under heavy contention, which is the right trade:
CPU is cheap, holding a global lock across a policy call is not.

I chose to **model surge as a callable injected into the policy** rather than a field on
`Location` or a table inside `SurgeFarePolicy`. Surge is computed by a separate pricing service
from demand and supply counts, and the fare code has no business knowing that formula. It also
makes the demo deterministic: pass `lambda loc: 1.8` and the test has no dependency on a
simulated marketplace.

I chose **straight-line distance** and named it, rather than pretending to route. In the room this
is the right move: say "distance is a `RoutingService` call behind this method, I am stubbing it
with equirectangular distance so the matching logic stays the focus." A candidate who spends ten
minutes on Haversine has spent them on the wrong thing.

## Concurrency and failure modes

The real race is two riders requesting the last car in a cell at the same moment. Both calls to
`candidates` can return the same driver, because that read is a snapshot; correctness comes from
`reserve`, which re-checks `status is AVAILABLE` under the lock and raises `DriverBusyError` if
someone got there first. The loser does not fail — `assign` removes that driver and retries, then
expands to the next ring. The demo exercises exactly this path.

Location updates race with matching. A driver can be selected on a stale position and reserved a
millisecond after moving three blocks. That is acceptable: the ETA is slightly wrong, nothing is
corrupted. It is not acceptable for the driver to appear in two cells at once, which is why
`update_location` unpublishes and republishes inside one lock acquisition.

What still breaks: a crash between `reserve` and the ASSIGNED transition leaks a driver — marked
ON_TRIP with no trip pointing at them. In-memory there is no fix; in production you write the
assignment intent first and run a reaper that releases any driver reserved for longer than the
assignment timeout. A driver who force-quits the app is never marked offline, so they sit in the
index as a phantom until a heartbeat TTL evicts them; the index should carry a `last_ping` and
skip stale entries during candidate generation. A slow observer blocks the dispatch thread,
because `_emit` is synchronous — the fix is a bounded queue per subscriber with a drop policy,
and the seam is already in the right place.

## Expectations by level

Target level for this problem: **Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two riders matched to the same driver concurrently, or a driver going offline in the window between selection and assignment.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Riders, drivers, trips and locations are modelled; trip status is a closed set.
- Nearest-driver search exists and is not a full scan of every driver on the platform.

### Senior — expected
- Selection and assignment are atomic; a driver cannot be assigned twice.
- Matching policy is a strategy — nearest, highest-rated and surge-aware are classes, not branches.
- Cancellation at each trip state has defined semantics, including who is charged.
- Driver location updates do not block matching.

### Staff — differentiators
- Treats the offline-during-assignment case as a first-class failure and rolls back cleanly rather than leaking a half-assigned trip.
- Discusses starvation: a driver perpetually just-too-far never gets a ride.
- Knows a spatial index is the real answer at scale and can name what it buys.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Scanning every driver and sorting by distance. It works in the demo and it is the single thing
the interviewer is checking for, because it is the difference between a design that scales and
one that does not. Name the spatial index in the first three minutes.

Hard-coding "nearest" into the dispatcher. The whole value of this problem is spotting that
matching is the axis of variation. If your `assign` method contains a `min(..., key=distance)`
inline, the follow-up "now prioritise drivers with high acceptance rates" forces you to edit the
class instead of adding one.

Letting the driver's status live only on the `Driver` object and forgetting the index. Status and
index membership are one fact expressed twice; if they are updated in separate operations you get
a driver who is AVAILABLE but invisible, or ON_TRIP but still matchable. Keep both mutations
inside one lock, as `reserve` and `release` do.

Skipping the state machine. Candidates often model the trip as a bag of nullable timestamps and
infer state from which ones are set. It reads fine until you have to answer "what happens if
complete arrives twice" and there is nowhere to put the check.

Computing the fare at request time. The quote shown to the rider and the fare charged are
different numbers produced at different times; conflating them makes the time component
meaningless and hides the fact that trip duration is only known at completion.

## Follow-up questions

1. **How do you support pooled rides?** Matching stops being one-to-one and becomes an assignment
   problem with detour constraints. The `MatchingStrategy` interface has to widen to return a set
   of trips per driver, and `Trip` gains a shared-route identity — this is the one follow-up that
   genuinely breaks the current interface, which is worth saying out loud.
2. **How do you stop a driver from being offered every ride in a quiet zone?** That is
   `SurgeAwareStrategy`'s utilisation term generalised: track offers-per-hour per driver and add a
   fairness penalty. Fairness belongs in the strategy, not in the index.
3. **What happens when a driver declines?** Introduce an OFFERED state between REQUESTED and
   ASSIGNED with a timeout, release the reservation on decline or expiry, and exclude that driver
   from the retry. The retry loop in `assign` is already shaped for this.
4. **How do you scale beyond one city?** Shard `DriverIndex` by cell region and route requests by
   pickup cell; matches never span shards because candidates are always local, which is the
   property that makes this index worth having.
5. **How would you add real ETAs?** Put a `RoutingService` behind an interface with a
   `travel_time(a, b)` method, back it by a road graph or a third-party API, and have the
   strategies score on time instead of distance. Cache aggressively — the same cell pair is
   queried thousands of times a minute.
6. **How do you price a cancelled trip?** Add a `CancellationPolicy` alongside `FarePolicy`,
   keyed on how long the driver had already been en route. It is a new strategy, not a change to
   fare computation.
7. **How do you handle a rider with a scheduled ride an hour from now?** Do not hold supply.
   Store the request in a delay queue and inject it into normal matching at T-minus-ETA; holding a
   driver for an hour destroys marketplace liquidity.
8. **What breaks if the clock moves backwards?** Trip duration goes negative and the fare's time
   component turns into a credit. Clamp the duration at zero and use a monotonic clock — which is
   why `RideService` takes `time.monotonic` rather than `time.time`.

## Complexity

Candidate generation is O(k) where k is the number of available drivers in the (2r+1)^2 cells
scanned, independent of fleet size; choosing cell size sets k. Matching is O(k) for all three
strategies. Reservation, release and location update are O(1) amortised — a dict lookup plus two
set operations. Fare computation is O(1). Space is O(D + T) for drivers and trips, plus O(C) for
occupied cells, where C is bounded by the number of distinct cells containing available drivers.

## Run it

```bash
python3 problems/ride-sharing/solution.py
```

The demo brings a five-car fleet online, matches a rider with the nearest-driver strategy, swaps
in the highest-rated strategy and shows a different car winning on the same supply, simulates
losing a reservation race so the expanding-ring search has to widen, prices a trip with and
without surge, and then rejects an illegal COMPLETE-before-START transition and a request in an
empty part of the map.
