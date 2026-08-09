# Parking Lot

> Fit a vehicle to a bay, hand back a ticket, price the stay, and never sell the same spot twice.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/parking-lot)

## Problem

You are designing the software behind a multi-storey car park. Cars, motorcycles and vans arrive
at an entry gate; the gate has to decide within a second whether there is a bay that physically
fits the vehicle, reserve exactly one, print a ticket, and lift the barrier. On the way out the
driver pays at a machine and a second barrier reads the ticket, checks it is settled, and releases
the bay back into circulation. Several gates run at once, so two cars arriving on different ramps
in the same millisecond must not be sent to the same bay.

The problem looks like CRUD and is not. Three things make it interesting. Fitting is asymmetric —
a motorcycle fits anywhere, a van fits only in a large bay, and if you hand every motorcycle a van
bay you will turn vans away while a quarter of the lot sits empty. Allocation has to be cheap: the
obvious implementation scans every spot on every arrival, which is fine for a demo and embarrassing
at eight hundred bays on a Saturday. And pricing is the part of the system that changes weekly —
hourly on weekdays, flat for the concert on Friday, tiered at the mall — so it cannot be an
if-chain buried inside the exit gate.

The interview is really about where you put those three axes. Fitting belongs to the spot class,
not the vehicle. Allocation wants an index — a heap of free bays per class, per level — so that
"nearest bay that fits" is a pop rather than a scan. Pricing wants to be a strategy that takes a
duration and a vehicle and returns money, with no clock inside it, so it can be tested exactly and
swapped at runtime. Everything else is bookkeeping, and the bookkeeping needs exactly one lock.

## Requirements

### Functional

1. Admit a vehicle if a bay that physically fits it is free, returning a ticket that identifies
   the bay, the level and the entry time.
2. Fit each vehicle into the smallest bay class that accepts it, upgrading to a larger class only
   when nothing smaller is free.
3. Honour a charging request: an electric vehicle that asks for a charger gets one, and a vehicle
   that did not ask does not occupy a charging bay while plain bays remain.
4. Allocate across multiple levels under a pluggable policy, with the free-spot lookup better than
   a linear scan of every bay.
5. Reject a full lot with a distinct error, and reject a plate that is already inside.
6. Price a completed stay through a swappable fee strategy — hourly with a grace period and a daily
   cap, flat, or tiered — and support changing that strategy at runtime.
7. Settle and exit in two phases: checkout computes and records the fee, the barrier refuses to
   open on an unsettled ticket, and paying twice charges once.
8. Reclaim bays whose ticket has been open beyond a threshold, so the lot cannot bleed capacity to
   abandoned cars.
9. Report availability per level and per spot class for the display board at the entrance.

### Non-functional

Entry must be O(log n) in the number of bays on a level, not O(n) — this is the one place where
the data structure choice is visible to the customer queueing on the ramp. Allocation must be
correct under concurrency: several gates issue tickets in parallel and the sequence "find a free
bay, take it, issue a ticket" must be atomic. Money must never be a float. The fee computation
must be a pure function of vehicle and duration so it can be unit tested without waiting three
hours, which is why the clock is injected rather than read. Memory is proportional to the number
of bays, which is fixed at construction; nothing in the design grows without bound except the
ticket history, which a real deployment would archive.

### Out of scope

Payment processing — checkout returns an amount and marks the ticket settled; whether the card
succeeded is somebody else's service. Reservations made in advance from an app, which turn this
into a booking problem with holds and expiry. Licence plate recognition, barrier hardware and the
sensor layer that would let you reconcile the model against reality. Persistence and restart
recovery; the ticket registry is in memory. Dynamic pricing driven by occupancy, and multi-lot
routing across a city.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `VehicleType` | Closed set of vehicles, each with the size rank that drives fitting. |
| `SpotSize` | Bay classes ordered by rank; `accepts` answers whether a vehicle physically fits. |
| `Vehicle` | Immutable plate, type, and whether this arrival wants a charger. |
| `Money` | Integer cents with addition and formatting, so pricing never touches a float. |
| `ParkingSpot` | One bay: id, level, class, walking distance, charger flag, current occupant. |
| `Level` | One floor plus its free-spot index — a distance heap per (class, charger) bucket. |
| `AllocationStrategy` | Interface for choosing the level; the level chooses the bay. |
| `NearestFirstAllocation` | Fill the ground floor first, which is what drivers want. |
| `LeastOccupiedLevelAllocation` | Spread arrivals across floors to keep ramps flowing at peak. |
| `FeeStrategy` | Interface pricing `(vehicle, seconds) -> Money`, with no clock inside. |
| `HourlyRate` | Per-type hourly rate with a free grace period and a daily cap. |
| `FlatRate` | One price per entry, for events and valet. |
| `TieredRate` | Bands of (hours, rate), the last band repeating, with a cap. |
| `Ticket` | The holding: vehicle, bay, entry time, status, amount paid. |
| `Receipt` | Immutable result of checkout: duration, amount, and which strategy priced it. |
| `LotStats` | Admissions, rejections, revenue and reclaimed bays for observability. |
| `ParkingLot` | Facade: park, checkout, exit, reclaim, availability — and the one lock. |
| `build_lot` | Constructs levels from a per-level `{size: count}` layout. |
| `FakeClock` | Controllable time, the reason every fee assertion in the demo is exact. |

## Client contract

Everything a caller may rely on, and nothing else. This is the boundary: it stays fixed while you
build whatever internals your target level calls for. An SDE-1 answer might satisfy it with a list
scan and a single lock; a staff answer with per-level indexes, a pluggable allocation policy and
lock-free reads. **Both are correct against this contract** — that is the point of having one.

`ParkingLot` is the only type you construct. `Ticket`, `Receipt`, `Money` and `Vehicle` cross the
boundary as values. How bays, levels, pricing and allocation are represented internally is not
specified here and must not be relied on.

### `park(vehicle: Vehicle) -> Ticket`
Admit a vehicle and take a bay.

- **Caller must** supply a vehicle not currently parked.
- **Guarantees** the returned ticket references a bay that fits the vehicle and is now held
  exclusively by it. The check-for-space and the take are a single critical section, so two
  concurrent `park` calls can never be handed the same bay.
- **Raises** `DuplicateVehicleError` if the vehicle is already inside; `LotFullError` if no bay
  of a compatible size is free. On either, nothing is consumed and no bay is held.

### `checkout(ticket_id: str) -> Receipt`
Price the stay and mark the ticket paid.

- **Caller must** pass a ticket issued by this lot.
- **Guarantees** the receipt reflects the fee strategy in force *at checkout time*. **Idempotent** —
  calling it twice charges once and returns the same receipt.
- **Does not** free the bay. Payment and departure are deliberately separate; see `exit_gate`.

### `exit_gate(ticket_id: str) -> ParkingSpot`
Open the barrier and return the bay to the pool.

- **Caller must** have completed `checkout` for this ticket first.
- **Guarantees** the bay is free and immediately allocatable to a subsequent `park`.
- **Raises** `UnpaidTicketError` if payment has not happened. The bay stays held.

### `reclaim_abandoned(older_than_seconds: float) -> list[str]`
Free bays whose ticket has been open too long. Returns the reclaimed ticket ids.

- **Guarantees** nothing about vehicles that paid but never drove out — that hole is real and
  documented in *Concurrency and failure modes*. Reconciliation against a physical sweep is the
  intended production answer; this is the in-memory stand-in.

### `set_fee_strategy(strategy: FeeStrategy) -> None`
Swap pricing at runtime.

- **Guarantees** tickets already issued are priced by whatever strategy is in force when their
  `checkout` runs, not the one in force when they were issued. If you need the opposite, that is a
  different requirement and you should say so.

### `quote(ticket_id: str, seconds: float) -> Money`
What the stay would cost at that duration. Pure projection — charges nothing, mutates nothing.

### Read-only views
`spot(spot_id)`, `availability()`, `free_spots`, `capacity`, `display_board()` — all snapshots.
A value read here may be stale the instant it returns; never branch on `availability()` and then
act, since that is the check-then-act race `park` exists to prevent.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one flat list, linear scan

A lot is a row of spots. `park` walks the list for the first empty one; the ticket is its index.

**What breaks.** Every arrival is an O(n) scan, and at 800 bays on a Saturday that is visible to
the driver on the ramp. Worse, every spot is identical, so a motorcycle takes the last van bay and
you turn a van away with a quarter of the lot empty. Fitting is not a filter you bolt on afterwards
— it changes what "free" means.

### V2 — typed buckets, per level

Spots carry a class. Each level keeps a bucket per `(class, charger)` so "nearest bay that fits"
is a pop rather than a scan, and the same buckets give the display board its counts for free.

**What breaks.** Two gates on different ramps call `park` in the same millisecond, both read the
same bay as free, and both issue a ticket for it. The data layout is right and the design is still
wrong, because finding and claiming are two steps with a gap between them.

### V3 — one lock around find-and-take

Wrap the whole find-and-take in a single lock. `assign` still raises if the bay is occupied, as a
backstop for the day someone removes the lock.

**What breaks.** Nothing, correctness-wise — and that is the point. This is the version worth
shipping. It serialises every arrival across all levels, which becomes the bottleneck only at tens
of thousands of bays with many gates. The scale path is per-level locks, where the strategy picks a
level, takes that level's lock, and re-checks the bay is still free, because pick-and-lock is no
longer one step. Name that path; do not build it unprompted.

### V4 — the parts that change on their own schedule

Pricing changes weekly, allocation changes per site, and neither should reopen `ParkingLot`. Both
move behind interfaces injected at construction: `FeeStrategy` takes `(vehicle, seconds)` and holds
no clock, so a three-hour stay is a unit test rather than a three-hour wait; `AllocationStrategy`
picks the level and the level picks the bay.

**What this buys.** A new tariff or a new site policy is a new class and zero edits. What it costs
is two more indirections — worth it here precisely because both axes are known to move, and not
worth it for something that has changed once ever.

## Design patterns

**Strategy** appears twice, on the two axes that actually vary. `FeeStrategy` is the obvious one:
`compute(vehicle, seconds) -> Money` is implemented by an hourly rate, a flat rate and a tiered
rate, and `ParkingLot.set_fee_strategy` swaps it at runtime because the operator changes pricing on
Friday afternoon, not at the next deploy. `AllocationStrategy` is the less obvious one and is worth
more in the interview: `NearestFirstAllocation` fills the ground floor while
`LeastOccupiedLevelAllocation` spreads load across ramps, and swapping between them by time of day
is a constructor argument rather than a branch. Note the division of labour — the strategy picks
the *level*, the level picks the *bay*, because best-fit-then-nearest is an invariant of the
physical lot rather than a policy.

**Facade** is `ParkingLot`. Gates, pay stations and the display board all talk to it and nothing
else; they never see a `Level`, a heap or a `ParkingSpot` they could mutate. That is what allows
the locking to be stated once, in one class, and be provably complete: every mutation of the free
index goes through a method that holds `self._lock`.

**Value objects** carry the data that must not drift. `Vehicle`, `Money`, and `Receipt` are frozen
dataclasses with slots. Making `Money` a type rather than an int is not ceremony — it is what stops
someone adding a fee to a duration, and it puts the cents-not-floats decision in one place.

**Dependency injection of the clock** is what makes the demo run in milliseconds and assert exact
amounts. `ParkingLot` takes `clock: Callable[[], float]`, defaulting to `time.monotonic`, and the
demo passes a `FakeClock` it advances by two hours and five minutes to prove that part hours round
up. No fee strategy ever calls the clock; duration arrives as an argument.

**Indexed free list**, which is not a Gang of Four pattern but is the actual engineering content of
this problem. Each `Level` holds one min-heap per `(SpotSize, has_charger)` bucket, ordered by
walking distance. Reserving pops; releasing pushes. A spot is pushed exactly once per release, so
there are no stale entries and no filtering on pop.

## Key decisions and trade-offs

I chose to model spot fitting as a rank comparison on two enums rather than a `Car`/`Truck`/`Bike`
class hierarchy. The subclasses would override nothing — they differ in a single number — and the
moment you have `VehicleType` as data you can express "smallest class that accepts this" as a sort
rather than a chain of `isinstance` checks. I would flip if vehicles started behaving differently
rather than merely measuring differently: an electric vehicle that needs a charging session with
its own lifecycle, or a valet-parked car that can be double-stacked, is real behaviour and would
earn a type.

I chose a heap per `(size, charger)` bucket over one sorted list per level or a plain free set. A
free set gives you O(1) allocation but no control over *which* bay you hand out, and walking
distance is the thing customers complain about. A heap gives nearest-fitting in O(log n) with the
bucket structure doing the fitting for free. The cost is that "nearest overall" is not quite what
you get — best fit wins over distance, so a car may walk past a free large bay to reach a compact
one. That is deliberate, because holding large bays for vans is worth more than twenty metres, and
it is the first thing I would make configurable if the lot had unusual geometry.

I chose to split exit into `checkout` and `exit_gate` rather than a single `unpark` that returns a
fee. It costs an extra state in the ticket and it buys the two behaviours the real machine has: the
barrier can refuse an unsettled ticket, and a driver who taps the pay station twice is not charged
twice. The price of the split is a genuine hole — a car that pays and never drives out holds its
bay forever — which is why `reclaim_abandoned` exists and why a production system reconciles
against a camera sweep rather than a timeout. A single `unpark` would have no hole and no barrier
enforcement, and that is the wrong trade for a system whose whole job is collecting money.

I chose one `RLock` on `ParkingLot` over per-level locks. The critical section is a heap pop and
two dictionary writes — hundreds of nanoseconds — and the arrival rate at a car park is a few per
second. Per-level locking would add a lock-ordering problem the moment an allocation strategy wants
to compare levels before choosing one, which `LeastOccupiedLevelAllocation` does. I would flip if
this stopped being a car park and became something with the same shape and a million operations per
second — a connection pool, a slot allocator — where I would shard the free index and accept
approximate cross-shard balancing.

I chose integer cents over `float` or `Decimal`. Floats are wrong and everyone knows it; `Decimal`
is correct but drags rounding-mode configuration into a domain where every amount is already an
integer number of cents. The tiered strategy's arithmetic stays exact and readable, and the
formatting concern lives in one `__str__`.

## Concurrency and failure modes

The shared mutable state is the per-level free heaps, the ticket registry and the plate index. The
race that matters is the classic check-then-act: two gate threads both see bay `L0-C00` free and
both issue a ticket for it, so one car finds the bay occupied and the operator finds out from a
complaint. `ParkingLot.park` therefore holds the lock across the entire duplicate check, strategy
call, reservation and ticket issue — the strategy runs *inside* the critical section, which is why
its docstring says so. The demo proves it rather than asserting it in prose: eight threads race for
twelve bays and the result is twelve tickets on twelve distinct spots, every run.

`release` is defended against double-free, because pushing a bay onto the heap twice would let the
lot allocate it to two cars — a corrupted index is much worse than an exception. `checkout` is
idempotent for the same reason at the money layer; a retried payment must not double-bill, so the
second call returns the recorded amount and does not touch revenue.

What still breaks. A crash between `checkout` and `exit_gate` leaves a paid ticket holding a bay,
and nothing here recovers state on restart because there is no persistence — a real deployment
writes the ticket to durable storage at entry and treats the in-memory index as a cache rebuilt
from it. `reclaim_abandoned` frees a bay based on ticket age alone, so a genuinely long-stay
customer can have their bay reclaimed underneath them; the sensor reading, not the clock, should be
the trigger. `time.monotonic` is per-process, so two gate processes cannot share this object at all
— the design assumes a single allocator, and scaling past that means moving the free index into a
store with atomic pop semantics. And the plate index makes "one plate, one entry" a hard rule,
which is right for enforcement and wrong for a trade plate on a dealership car.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two gates on different ramps call `park` in the same millisecond with a
> handful of bays left. Any interleaving that issues two tickets naming the same bay is a car
> parked on top of another car. Note that it is not enough to lock the *take* — the allocation
> strategy has to run inside the same critical section, because a policy choosing a level from a
> stale free count sends both cars to the same floor.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A vehicle is admitted, gets a ticket naming a real bay, and the bay returns to the pool on exit.
- Vehicle types and bay classes are enums or classes with a fit rule, not string comparisons and a
  size integer passed around loose.

### Senior — expected
- Fitting is best-fit-first: the smallest class that accepts the vehicle, upgrading only when
  nothing smaller is free — otherwise motorcycles occupy large bays and vans get turned away with
  a quarter of the lot empty.
- The whole find-check-reserve-issue sequence is one critical section, and the free-spot lookup is
  an index rather than a scan over every bay.
- Pricing is a strategy taking `(vehicle, duration)` with **no clock inside it**, so a three-hour
  stay is asserted exactly instead of slept through.
- Money is integer cents. `checkout` is idempotent, because a retried payment that double-bills is
  the failure the customer notices.

### Staff — differentiators
- Separates settling from departure and says why: payment and the barrier are different systems
  that fail independently, and a crash between them leaves a paid ticket holding a bay.
- Names the reclaim policy as a heuristic that can strip a bay from a genuine long-stay customer,
  and says the trigger should be a sensor reading rather than ticket age.
- Points out that a per-process monotonic clock and an in-memory free index confine the design to
  a single allocator, and that a second gate process needs the index moved somewhere with atomic
  pop semantics.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Handing out the first free bay regardless of size. It works until the lot is two-thirds full, at
which point every van is turned away because motorcycles are sitting in the large bays. Best-fit
first is the whole reason spot classes exist.

Scanning all spots on every arrival. It is the natural first implementation and it is the one thing
in this problem where the data structure is visible to the customer. An index per class, per level,
turns the arrival path into a pop.

Putting the price calculation inside the exit gate or the ticket. Pricing is the requirement that
changes most often, and burying it means every pricing change edits the class that opens barriers.

Reading the wall clock inside the fee calculation. Now the fee cannot be tested without either
mocking time globally or sleeping, and the three-hour boundary case is untestable.

Locking the ticket dictionary but not the allocation. The registry is not where the race is. The
race is between finding a free bay and marking it taken, and the lock has to span both.

Modelling vehicles as a class hierarchy that overrides nothing. Three subclasses whose only
difference is a size constant is the canonical example of inheritance used as a data table.

Treating money as a float, or as an int of unspecified unit. Both produce bugs that are discovered
by an accountant rather than a test.

Forgetting that a lot can be full for one vehicle class and empty for another. `LotFullError`
should say what did not fit; "lot full" while the display board reads forty free is the support
ticket you do not want.

## Follow-up questions

1. **How would you support reservations made in advance from an app?** The bay becomes a resource
   with a hold: reserve marks it unavailable with an expiry, entry converts the hold into a ticket,
   and a sweeper releases expired holds. That turns the free index into a two-state structure and
   introduces exactly the hold-then-confirm race that booking problems live on.
2. **How do you keep the free index correct across a process restart?** Persist the ticket at
   entry, rebuild the index at startup by replaying open tickets, and treat the in-memory heaps as
   derived state. The invariant to check on boot is that every bay is either free or referenced by
   exactly one open ticket.
3. **How would you scale this to several gate processes?** Move the free index into a store with an
   atomic pop — a Redis sorted set per bucket, or a row-locking database — and keep the strategies
   where they are. The interesting failure becomes a process crashing between the pop and the ticket
   write, which needs a lease with a timeout rather than a plain take.
4. **The operator wants the first hour free for customers with a loyalty card.** That is a decorator
   over `FeeStrategy` — compute the base amount, then discount — rather than a fourth strategy. It
   composes with all three existing ones, which is the argument for keeping the interface at
   `(vehicle, seconds) -> Money`.
5. **How do you handle a lost ticket?** Charge the maximum stay for the day, look the vehicle up by
   plate through the plate index, and close the ticket that way. The plate index is already there
   because it prevents double entry, which is a good example of one structure earning two uses.
6. **Motorcycles should be able to share one bay, two per spot.** The spot grows a capacity and an
   occupant list, and the free index needs a partially-occupied bucket so the second motorcycle
   finds the shared bay before an empty one. That is a real change to `Level` and a good test of
   whether the index abstraction was drawn in the right place.
7. **How would you price by demand — surge when the lot is 90 percent full?** The fee strategy would
   need occupancy, which it deliberately does not have. I would pass a small immutable context
   object rather than the lot itself, so the strategy stays a pure function of its inputs and stays
   testable.
8. **What metrics would you export?** Occupancy by class and level, rejections by class (the number
   that tells you the layout is wrong), median time from entry to bay, revenue per bay per day, and
   the count of reclaimed bays, which is a proxy for how much the two-phase exit is costing you.

## Complexity

Let `n` be the number of bays on a level, `L` the number of levels, and `k` the number of
`(size, charger)` buckets, which is a small constant.

`Level.reserve` and `Level.release` are O(log n) — one heap pop or push, after scanning at most `k`
buckets. `NearestFirstAllocation.allocate` is O(L log n) worst case and O(log n) in the common case
where the first level has room. `LeastOccupiedLevelAllocation.allocate` is O(L + log n), since
`free_count` is a sum over the constant number of buckets.

`ParkingLot.park` adds constant-time dictionary work and one lock acquisition, so it is O(L log n).
`checkout` and `exit_gate` are O(log n), dominated by the heap push on release. `availability` and
`display_board` are O(L k). `reclaim_abandoned` is O(T) over all tickets ever issued, which is why
it belongs on a timer and not on the hot path — bounding it means keeping a separate index of open
tickets sorted by entry time.

Every fee strategy is O(1) except `TieredRate`, which is O(b) in the number of bands.

Space is O(total bays) for the spots and their heap entries, plus O(T) for the ticket history,
which is the only structure that grows over time.

## Run it

```bash
python3 problems/parking-lot/solution.py
```

The demo opens an eleven-bay lot on two levels and walks a day through it: best-fit placement for a
motorcycle, a car and a van; an EV taking the charging bay while a plain car deliberately does not;
a car upgrading into a large bay when the compacts run out; a van walking up a level; the lot
filling and rejecting the next van; a duplicate plate refused; a two-hour-five-minute stay rounding
up to three hours; a second tap at the pay station that does not double-bill; the barrier refusing
an unsettled ticket; a free drop-off inside the grace period; the same stay priced three ways by
three strategies; the alternate allocation policy alternating floors; abandoned bays reclaimed; and
finally eight threads racing for twelve bays, which produces exactly twelve tickets on twelve
distinct spots.
