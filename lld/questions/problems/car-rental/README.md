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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `VehicleClass` | Ordered closed set of classes; the ordering is what makes the upgrade ladder expressible |
| `RentalWindow` | Half-open pickup/dropoff value object with rounded-up billable days |
| `Branch` | A location, its city, and the one-way lanes it permits |
| `InventoryTimeline` | Signed delta log for one (branch, class); `balance_at` and `min_balance_from` |
| `Reservation` | Unit of work carrying requested vs assigned class, quote, state and return credit time |
| `ReservationState` | held, confirmed, picked_up, returned, cancelled, expired |
| `Quote` | Base charge plus one-way fee, split so the customer can see the repositioning cost |
| `RateCard` | Strategy for pricing a window and a one-way lane |
| `DailyRateCard` | Flat per-day rate, flat one-way fee |
| `WeeklyTaperRateCard` | Rate that tapers after six days, one-way fee scaled by class |
| `UpgradePolicy` | Strategy deciding which classes may satisfy a request |
| `ExactClassOnly`, `FreeUpgradeLadder` | Refuse, or walk up the class ladder at the original price |
| `RentalService` | Facade: availability, quote, hold, confirm, pick up, drop off, cancel, sweep |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — booked windows per branch, like a hotel

Each `(branch, class)` keeps a list of `[pickup, dropoff)` windows, one per car. Renting finds a car
with no overlapping window; the dropoff frees the slot.

**What breaks.** One-way rentals. An SUV leaves SFO on the 10th and is dropped at LAX on the 12th;
the SFO calendar shows it free again on the 12th and books it, but the car is 380 miles south. A
rental is not an interval a car sits inside — it is a car changing location.

### V2 — a signed timeline per (branch, class)

`InventoryTimeline` holds deltas: a permanent **-1** at the origin from pickup, a matching **+1** at
the destination after a turnaround buffer. Feasibility becomes `min_balance_from(pickup)`, because a
fleet of 3 with two cars leaving Tuesday cannot promise a car on Wednesday.

**What breaks.** `min_balance_from` reads, then `apply` writes, and two agents both take the last
van. Worse, a one-way touches two buckets: SFO→LAX and LAX→SFO booked in the same second grab each
other's locks in opposite order and hang.

### V3 — ordered two-phase locking around the move

`_try_move` sorts the two bucket keys and acquires in that order, so the pair cannot deadlock and
check-and-apply is one critical section. A `HELD → CONFIRMED → PICKED_UP → RETURNED` machine with a
TTL sweep releases abandoned holds, and `drop_off` re-applies the +1 at the actual return, so an
early return unblocks a rental just rejected.

**What it costs.** `min_balance_from` scans every future event rather than keeping a running suffix
minimum — fine at branch scale, not at fleet scale. The lock order is a convention `_locked_pair`
enforces in one place; anyone locking a timeline by hand breaks it.

### V4 — the two rules that change without touching inventory

A sold-out ECONOMY means turning customers away with six vans idle, so `UpgradePolicy` returns a
candidate ladder that `hold` walks, billing the class asked for. `RateCard` does the same for money.
Neither reopens `InventoryTimeline`.

## Design patterns

**Strategy** appears twice, on the two axes that actually vary. `RateCard` owns pricing, because
rates change every season and the fleet model does not. `UpgradePolicy` owns substitution, because
"do we upgrade for free" is a commercial decision that differs by market and by loyalty tier;
`RentalService.hold` iterates `policy.candidates(klass)` and knows nothing about ladders.

**Value Object** appears at `RentalWindow` and `Quote`. `RentalWindow` puts the rounding rule for
billable days in one place — a 25-hour rental is two days, and every rate card gets that right for
free. `Quote` keeps the repositioning fee separate from the base charge instead of returning one
opaque integer, because the customer and the finance team both need the split.

**State machine** appears at `ReservationState`, guarded by `_require_state`. Pickup is only legal
from confirmed, drop-off only from picked up, and cancel only from held or confirmed, so a
double-cancel or a drop-off of a car nobody collected raises `InvalidTransitionError`.

**Ordered two-phase locking** is not a GoF pattern but it is the load-bearing one here.
`_locked_pair` sorts the two bucket keys before acquiring, so a SFO to LAX booking and a LAX to SFO
booking running concurrently cannot deadlock.

## Key decisions and trade-offs

I chose a signed event timeline over a per-day inventory table because the interesting operation is
a transfer, not an occupancy. Two integers describe a one-way rental of any length, cancellation is
a symmetric revert, and there is no horizon to pre-materialise. The price is that
`min_balance_from` walks the event list, so I would flip to a Fenwick tree over discretised days —
or a per-day counter array with a segment tree for range minimum — the moment a branch carried
thousands of live reservations.

I chose "minimum balance over the suffix" as the availability rule over "balance at pickup time".
The naive rule lets a walk-up customer take the last car this morning and strand a customer who
booked and paid for tomorrow, which is the failure mode that generates the angry phone call. The
cost is that the rule is conservative: it will refuse a same-day rental that would in reality have
been fine because the car comes back before the confirmed one leaves. Modelling the return leg
explicitly — which this design does for one-way, and could do for round trips too — recovers most
of that, and I would do it if walk-up refusals became material.

I chose to sell classes rather than specific vehicles. Selling a plate number means every
availability query becomes a per-car interval search and every maintenance event cancels a customer
booking. Selling classes keeps availability as arithmetic and defers identity to the counter, which
is what real rental companies do. I would flip only for a specialty fleet — exotics, campers —
where the customer is buying a specific car.

I chose a turnaround buffer applied at credit time rather than a separate cleaning reservation. It
is one `timedelta` added to the return instant and it means the timeline never shows a car that is
physically on the lot but not rentable. If cleaning capacity itself became scarce, the buffer stops
being a constant and I would model the wash bay as its own resource.

## Concurrency and failure modes

The core race is two customers taking the last economy car out of the same branch. `_try_move`
holds the origin and destination bucket locks across the check and both writes, so one of them sees
the other's `-1` and gets `NoVehicleAvailableError`. `availability` takes the same lock for its read
and is therefore a point-in-time truth that can be stale by the time the customer clicks — the hold
is the authority, and the UI must be able to say "just went".

Deadlock is a real risk here in a way it is not in single-resource booking problems, because every
one-way rental locks two buckets. The fix is the fixed acquisition order in `_locked_pair`; the
alternative would be a single global inventory lock, which serialises every branch in the country.

A crash between hold and confirm leaves the origin down a car until the TTL sweep reclaims it, and
the sweep is driven by a stored `expires_at` from an injected monotonic clock rather than a timer,
so restarting the process does not lose the deadline. A crash between confirm and pickup is
harmless: the car is legitimately reserved.

The unhandled failure is a car that is never returned. The `+1` sits on the destination timeline
forever, so the branch believes it will get a car that is in a ditch, and later bookings are
accepted against phantom stock. Real systems fix this with a reconciliation job against physical
counts; the hook here is `drop_off`, which already knows how to move a credit and would need a
sibling that deletes it. Clock skew has a milder version of the same effect: a branch clock running
fast credits returns early and lets a rental leave before the car lands.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A walk-up customer takes the last economy car out of SFO this morning; a
> one-way rental confirmed weeks ago leaves SFO tomorrow and now has no car. Balance-at-pickup says
> yes, and it is wrong — availability has to be the *minimum* balance over the whole suffix.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Branches, vehicle classes, windows and reservations are objects; reservation state is a closed enum, not a pair of booleans.
- A round-trip rental decrements the branch on pickup and gives the car back on return, and the demo runs end to end.

### Senior — expected
- A one-way rental is **one** reservation with two inventory legs, not two bookings — cancel must conserve the fleet at both ends.
- Availability is the suffix minimum from the pickup instant, so a same-day rental cannot strand a confirmed future departure.
- The two bucket locks for a one-way booking are acquired in a fixed global order, so SFO→LAX and LAX→SFO cannot deadlock.
- Drop-off re-credits the destination at the *actual* return time, so an early return makes a previously-refused rental satisfiable.
- The upgrade ladder is a strategy consulted by `hold`; "paid upgrades in Europe, none for vans" costs one class.

### Staff — differentiators
- Argues for selling classes rather than plates, and names the case that flips it (exotics, campers) instead of treating it as universal.
- Names the car that is never returned: the destination's `+1` never lands, later bookings sell phantom stock, and only reconciliation against physical counts fixes it.
- Says the suffix-minimum rule is deliberately conservative — it refuses rentals that would in fact have been fine — and prices that against the alternative.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling a one-way rental as two independent bookings, one per branch. Inventory then does not
conserve — cancel one leg and a car appears or vanishes — and there is no single reservation to
move through the state machine.

Answering availability with the balance at pickup time. It looks right in the demo and it oversells
against future confirmed rentals, which is the single most important behaviour in this problem.

Locking the whole fleet with one mutex. It is correct and it means a booking in Boston blocks a
booking in Seattle; the interviewer will ask, and the answer is per-bucket locks with a fixed
ordering.

Crediting the return at the promised drop-off time and never correcting it. Cars come back early
and late; if the credit does not move, you either lose a day of rentals or oversell one.

Baking the upgrade rule into an if-chain inside the booking method. The first follow-up is "we want
paid upgrades in Europe and no upgrades for vans", and that chain is where the design falls over.

## Follow-up questions

1. **How would you support renting a specific vehicle rather than a class?** Keep the timeline for
   availability and add a `VehicleAssignment` step at pickup, exactly as a hotel assigns a room at
   check-in. Only specialty fleets need the plate bound at booking time, and that variant needs a
   per-car interval calendar instead.
2. **How do you handle maintenance taking a car off the road?** Apply a `-1` at the start of the
   shop window and a `+1` at the end on that branch's timeline. It is the same primitive as a
   rental, which is the payoff of the delta model.
3. **What if the customer wants to change the drop-off branch mid-rental?** Revert the pending `+1`
   at the old destination, apply it at the new one, and reprice the one-way fee. It is exactly
   `drop_off`'s edit, generalised to a different branch.
4. **How would you price surge on scarce branches?** A new `RateCard` implementation that consults
   `min_balance_from` for the window and multiplies. The rate card already receives everything it
   needs except the service reference, which is the only signature change.
5. **How do you prevent fleet drift, where every car ends up in Los Angeles?** That is a
   repositioning optimisation, not a booking one: price one-way lanes asymmetrically (already a
   per-lane hook on the rate card) and run a batch that generates internal transfer reservations,
   which are ordinary bookings with no customer.
6. **What breaks under distributed deployment?** The per-bucket lock becomes a per-bucket row lock
   or a conditional update in the database. The suffix-minimum check has to run inside that
   transaction, which argues for maintaining a materialised minimum per bucket rather than
   recomputing it on read.
7. **How would you support a grace period on late returns?** A `LateReturnPolicy` strategy consulted
   in `drop_off` that decides how many extra billable days to add, keeping the inventory correction
   (which must happen regardless) separate from the billing decision.

## Complexity

`balance_at` is O(log n) to locate the split point plus O(n) for the prefix sum, and
`min_balance_from` is O(n) in the events on that bucket; both drop to O(log n) with a Fenwick tree
over discretised time if a bucket ever gets hot. `apply` is O(n) from the list insert, `revert` is
O(n) from the linear scan. `hold` is O(k * n) for k classes on the upgrade ladder, and k is at most
four. Space is O(R) — two events per live reservation — plus O(B * C) buckets.

## Run it

```bash
python3 problems/car-rental/solution.py
```

The demo opens three branches, runs a one-way SFO to LAX rental, then books a car at LAX that only
exists because of that transfer. It then shows the suffix-minimum rule refusing a same-day rental
that would strand a confirmed future one, a free upgrade to an SUV at the economy price, an early
return moving the destination credit forward, a TTL sweep reclaiming an unpaid hold, and a
cancellation unwinding both inventory legs.
