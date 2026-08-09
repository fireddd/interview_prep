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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Cabin` | Closed set of physical cabins |
| `FareClass` | A booking class: code, cabin, nesting tier, price multiplier, refundability |
| `Leg` | One flight segment with times and airports |
| `Itinerary` | Validated chain of legs; enforces airport continuity and legal connection times |
| `CabinInventory` | Authorised count, serially nested booking limits, sold and boarded counters |
| `LegInventory` | All cabins on one leg, plus the lock that makes multi-leg sales atomic |
| `OverbookingPolicy` | Strategy converting physical capacity into an authorised count |
| `NoOverbooking`, `NoShowRateOverbooking` | Sell exactly the seats, or capacity over expected show rate with a cap |
| `FareRule` | Strategy pricing an itinerary for a fare class |
| `PerLegFare`, `ThroughFareWithConnectionDiscount` | Sum of legs, or a journey fare that discounts connections |
| `Pnr` | The record locator: passenger, itinerary, fare, price, state, flown legs |
| `PnrState` | held / ticketed / checked_in / flown / cancelled / expired / denied_boarding |
| `AirlineService` | Facade: schedule, search, hold, ticket, cancel, check in, board, compensate |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a seat counter per fare class

Each flight holds a counter per booking class: of UA100's six economy seats, two are Q, two M, two
Y. Selling decrements that class's counter.

**What breaks.** Partitioning strands the aircraft. Y sells out at two, so the passenger paying the
1.8x fare is refused while two 0.6x Q seats fly empty. Class budgets are not disjoint pools — they
are *ceilings on the same pool*.

### V2 — `CabinInventory`: one counter, nested limits

One `_sold` count for the cabin plus a cumulative ceiling per class. Q sells only while total sales
are under Q's limit; Y's limit is the whole cabin. Cheap buckets close first, expensive ones keep
selling, and there is nothing to reconcile.

**What breaks.** Connections. Selling SFO→ORD→JFK on Q decrements UA200, then finds UA300's Q limit
reached, and now you are writing compensation code. Two agents holding overlapping leg pairs in
opposite order deadlock undoing each other.

### V3 — validate every leg before selling any leg

`_LegLocks` acquires every leg lock sorted by flight number, so the ordering is global. `hold`
collects the blocked legs with all locks held and raises before a single decrement — there is no
rollback path because no partial sale exists.

**What breaks.** The aeroplane still flies with holes in it. Twenty percent of ORD–JFK economy
no-shows, so a sold-out four-seat cabin departs with three paying passengers.

### V4 — authorise above capacity, and let the gate hold the line

`OverbookingPolicy` computes an `authorized` count above `capacity`, capped so a bad estimate cannot
oversell a widebody. Selling counts against `authorized`; `board` counts against `capacity` and
raises `DeniedBoardingError`, because the aircraft does not care what revenue management
authorised.

**What it costs.** Two counters per cabin meaning different things, and a failure mode that is now a
business expense rather than a bug. Boarding is first-come-first-served and compensation is a flat
200% constant; a volunteer auction and a jurisdiction-keyed payout rule are the next two strategy
objects. Name them; do not build them unprompted.

## Design patterns

**Strategy** appears at `OverbookingPolicy` and `FareRule`. Overbooking is the dial revenue
management turns weekly and it must be swappable per route without touching the sell path;
`NoShowRateOverbooking` reads a per-route no-show table and caps the result so a bad estimate
cannot oversell a widebody. `FareRule` exists because "price the journey" and "price the legs" are
genuinely different commercial models, and the demo shows a connection priced below two nonstops.

**Value Object** appears at `Itinerary`, which validates itself in `__post_init__`. Airport
continuity and the legal connection window are checked once, at construction, so no downstream code
has to ask whether a chain of legs is real — the search builds candidates by attempting
construction and discarding what raises.

**State machine** appears at `PnrState`, guarded by `_require`. Boarding is only legal from checked
in, cancellation only while the PNR is live, and compensation only after a denied boarding, so the
gate agent's code cannot accidentally refund a flown passenger.

**Ordered multi-lock acquisition** is implemented by the `AirlineService._LegLocks` context
manager. It is what makes an itinerary atomic: locks are taken sorted by flight number, all legs are
validated, then all legs are decremented. Because every lock is held across the check and the write,
there is no partial sale to compensate for.

## Key decisions and trade-offs

I chose to validate all legs before mutating any, rather than selling forward and rolling back on
failure. Rollback code is the code you never test: it runs on the unhappy path, it has to be
idempotent, and it is where the phantom seats come from. Holding every leg lock across the whole
decision costs a little concurrency on hot connecting banks and buys an invariant you can state in
one sentence. I would flip only if itineraries spanned partner airlines whose inventory lives behind
a network call — you cannot hold a lock across an HTTP request, and then the honest design is a saga
with explicit compensation and a reconciliation job.

I chose serially nested booking limits over per-class allotments. Independent allotments strand
inventory: Q sells out while M has four unsold seats that nobody wants at that price, and the flight
departs with empty rows. Nesting is one counter plus a dict of ceilings, it closes classes bottom-up
automatically, and `open_classes` falls out of it. The cost is that you cannot protect a bucket for
a specific channel; if that were required I would add a floor per class, which is the same structure
with two numbers instead of one.

I chose to let overbooking live entirely in the authorised count and to enforce physical capacity
only at boarding. That keeps the sell path a single comparison and puts the painful decision at the
one moment where the real world is knowable — who actually turned up. The consequence is visible in
the demo: five sold, four seats, one passenger denied and compensated at 200% of fare. The
alternative, tightening the authorised count as check-ins arrive, reduces denied boardings and
sacrifices exactly the revenue overbooking exists to capture.

I chose a depth-limited search over the leg graph with a one-stop default rather than a general
shortest-path. Real engines cap stops because the marginal itinerary nobody buys costs the same to
compute as the one they do, and the cap is what keeps the branching bounded. I would replace it with
a proper time-expanded graph search the moment two-stop itineraries or minimum-connect rules per
airport-pair mattered.

## Concurrency and failure modes

The classic race is two agents selling the last M seat on a leg. `can_sell` and `sell` both run
under that leg's lock inside one critical section, so the loser gets `ClassClosedError`. The
subtler one is two connecting itineraries sharing a leg in different orders — SFO/ORD/JFK and
JFK/ORD/SFO — which is precisely the deadlock the sorted acquisition in `_LegLocks` prevents. The
demo's atomicity assertion (`no partial sale`) is the test that would catch a regression here.

`open_classes` and `seats_sold` are point-in-time reads and are stale the instant they return; the
sell path re-checks under the lock, which is the only place correctness is required. Search does not
touch inventory at all, so a returned itinerary may be unsellable — that is a deliberate separation,
because filtering search by availability makes the search order-of-magnitude more expensive and the
result is stale anyway.

A crash between hold and ticket leaves seats blocked until the sweep reclaims them from the stored
`expires_at`, so a restart does not lose the deadline. A crash between ticket and boarding is
harmless. The unmodelled failure is a leg cancellation: today the PNRs referencing it keep their
state and the passengers have no itinerary, and a real system needs a re-accommodation flow that
rebooks or refunds them. Clock skew only affects hold TTLs, which use a monotonic injected clock;
the schedule itself is wall-clock and would need time zones in production, which is the most common
source of illegal-connection bugs.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** SFO→ORD→JFK: the Q class is open on the first leg and closed on the second.
> Sell forward and roll back, and a crash between the two leaves a phantom seat nobody can buy;
> sell forward and don't roll back, and the passenger is stranded in Chicago. The second hard case
> lives at the gate, where the authorised count is deliberately larger than the aircraft.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Legs, itineraries, fare classes and PNRs are objects; PNR state is a closed enum, not a bag of flags.
- Inventory lives on the leg and a nonstop sale decrements it; a connection checks that the airports line up.

### Senior — expected
- A multi-leg sale is all-or-nothing: **validate every leg, then mutate every leg**, with all locks held across both phases and no rollback path to get wrong.
- Locks are per leg and acquired in a fixed global order, so SFO/ORD/JFK and JFK/ORD/SFO cannot deadlock each other.
- Booking classes are serially nested against one cabin counter, not private per-class allotments that strand seats nobody will buy at that price.
- Minimum connection time is enforced at `Itinerary` construction, so no downstream code has to re-ask whether a chain of legs is real.

### Staff — differentiators
- Keeps overbooking entirely in the authorised count and enforces physical capacity only at boarding, then says out loud that the denied-boarding path is therefore live code with money attached — not decorative.
- Names the case that breaks the lock-based atomicity (a partner airline's inventory behind a network call) and reaches for a saga with reconciliation only there.
- Flags leg cancellation as unmodelled: the PNRs survive, the passengers have no journey, and re-accommodation is a missing flow rather than a bug.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling inventory on the itinerary instead of the leg. It makes a two-leg sale look easy and it
means the same physical seat can be sold twice through two different journeys.

Selling legs one at a time and hoping. Without all-or-nothing, a full second leg leaves a passenger
holding half a journey; with naive rollback, a crash between the two leaves a phantom seat.

Giving each fare class its own private seat allotment. It looks tidier and it strands inventory;
nesting is the industry answer and saying the word buys real credit.

Treating overbooking as a capacity number. Overbooking has two numbers — what you may sell and what
the aircraft holds — and the design only works when both exist and the second one is checked at the
gate.

Forgetting minimum connection time, or checking only that the second leg departs after the first
arrives. A ten-minute connection is not a connection.

Letting boarding be bounded by the authorised count. Then nobody is ever denied boarding, the
compensation path is dead code, and the overbooking model is decorative.

## Follow-up questions

1. **How would you assign specific seats?** Add a seat map per leg and a `SeatAssignment` step at
   check-in, keeping `CabinInventory` as the thing that decides whether a sale is allowed. Selling
   against a seat map directly re-creates the fragmentation problems nesting exists to avoid.
2. **How do you handle a passenger who misses a connection?** The PNR already tracks `flown_legs`,
   so the downstream legs are identifiable. Re-accommodation is a new operation that releases those
   legs and books an alternative itinerary, reusing `hold`'s atomic path.
3. **What if the two legs belong to different airlines?** You cannot hold a lock across a partner's
   API. The sale becomes a saga: hold on the partner, hold locally, confirm both, compensate on
   failure with an explicit reversal and a reconciliation sweep for the crash window.
4. **How would you support round trips priced as a unit?** An itinerary is already a tuple of legs;
   a round trip is one with a long "connection" at the destination. Relax `MAX_CONNECT` per
   itinerary type and let `FareRule` see the whole shape, which it already does.
5. **How do you decide who gets bumped?** Today it is whoever boards last. Make it a
   `BumpSelectionPolicy` consulted before boarding closes — volunteers first, then lowest fare, then
   latest check-in — which is a third strategy slotting into `board`.
6. **How would you close a class dynamically as departure approaches?** The booking limits are a
   dict on `CabinInventory`; a revenue-management job rewrites them on a schedule. Nothing in the
   sell path caches them, so the change is immediate.
7. **How does this survive a database?** `CabinInventory` becomes a row per (leg, cabin) with a
   conditional update; the multi-leg atomicity becomes one transaction touching both rows, with the
   same sorted access order to avoid deadlocking the database rather than the process.

## Complexity

`can_sell` and `sell` are O(1). `hold` is O(k) for k legs plus O(k log k) to order the locks.
`search` is O(L^(s+1)) in legs L and stop limit s, which the one-stop cap keeps at O(L^2) with a
cheap continuity filter per expansion; a real engine indexes legs by origin airport to cut the inner
loop. `open_classes` is O(F) in fare classes for that cabin. `_sweep_expired` is O(P) in PNRs and
would be a heap keyed by expiry at scale. Space is O(L * C) inventory plus O(P) records.

## Run it

```bash
python3 problems/airline-management/solution.py
```

The demo schedules four legs, finds a nonstop and a legal connection while rejecting a fifteen-minute
one, and prices the connection below two nonstops. It then sells a Q fare across both legs, shows Q
closing on one leg while M and Y stay open, and proves the all-or-nothing rule by refusing a
connection without decrementing the leg that did have inventory. Finally it oversells ORD-JFK to its
authorised count, boards everyone, denies boarding to the passenger the aircraft cannot take,
computes the compensation, and shows refundable and non-refundable cancellations plus a TTL sweep.
