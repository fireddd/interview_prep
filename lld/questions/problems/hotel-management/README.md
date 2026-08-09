# Hotel Management

> Design a property management system that sells room types to the world and only decides which
> physical room you get when you walk up to the desk.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/hotel-management)

## Problem

A hotel has a few dozen rooms grouped into types — standard, deluxe, suite — and sells them by the
night. Guests reserve a type for a date range, arrive, get handed a key, and check out.
Housekeeping cleans rooms behind them, maintenance takes rooms out of service, and at three in the
morning the night audit closes the business day and deals with everyone who never showed up.

The design question that separates this from every other booking problem is *when a reservation
becomes a room*. The naive model assigns room 214 at booking time. It works until the guest in 214
extends by a night, or a pipe bursts in 214, or the guest wants a high floor: now you are shuffling
confirmed reservations between rooms, and every reshuffle is a chance to double-book. Real hotels
do the opposite. The booking engine sells a *count* per type per night and knows nothing about room
numbers; the front desk binds a physical room at check-in, from whatever is clean and vacant at
that moment. Two structures, two lifetimes, one crossing point.

That split is also what makes upgrades natural. If the hotel sold three standards and only two are
physically usable tonight because one is out of order, the third guest gets a deluxe at the
standard rate — a decision made at the desk, in seconds, without touching inventory. And it is what
makes housekeeping a first-class state machine: a room that a guest just vacated exists, is not
occupied, and still cannot be given to anybody.

## Requirements

### Functional

1. Sell a room type for a half-open stay, never exceeding that type's per-night capacity.
2. Hold a reservation with a TTL, confirm it, and expire it back into inventory if unpaid.
3. Take a room out of order, lowering the sellable ceiling for its type from that moment.
4. At check-in, assign a specific inspected, vacant room via a pluggable assignment policy.
5. Upgrade to a better type automatically when nothing of the booked type is ready.
6. Check out, marking the room dirty, and run it through cleaning and inspection before reuse.
7. Cancel with a fee computed by the reservation's rate plan.
8. Run a night audit that turns un-arrived bookings into no-shows and returns their nights to sale.

### Non-functional

Booking must not be serialised behind the front desk, so the allotment and the physical pool have
separate locks and booking takes only the first. All lock acquisition that needs both goes
inventory-then-pool. Availability for an n-night stay is O(n) integer lookups regardless of how
many reservations exist. Holds carry a stored expiry from an injected clock, so expiry survives a
restart and does not need a timer per reservation.

### Out of scope

Rate shopping across OTA channels, group and corporate blocks, folio and incidental billing,
payment capture, loyalty programmes, connecting rooms and multi-room reservations, the
housekeeping-staff assignment problem, and revenue-management overbooking (this design deliberately
does not oversell; the airline problem in this archetype does).

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `RoomType` | Ordered closed set of sellable types; the ordering defines the upgrade ladder |
| `HousekeepingState` | inspected / dirty / cleaning / out_of_order — the physical room's state machine |
| `ReservationState` | held / booked / in_house / checked_out / cancelled / no_show / expired |
| `Stay` | Half-open arrival/departure value object that enumerates its nights |
| `Room` | A physical room: number, floor, type, features, housekeeping state, current occupant |
| `NightlyAllotment` | Sold-count per type per night against a capacity ceiling; the booking engine |
| `RoomPool` | The physical rooms and their housekeeping transitions |
| `Reservation` | Unit of work: booked type, assigned room and type, rate, state, remaining nights |
| `RoomAssignmentPolicy` | Strategy choosing which vacant room a guest gets |
| `LowestFloorFirst`, `PreferenceMatchPolicy` | Nearest to the lobby, or best match on guest preferences |
| `RatePlan` | Strategy for price and cancellation fee |
| `FlexibleRate`, `AdvancePurchaseRate` | Full price with free cancellation, or discounted and non-refundable |
| `HotelService` | Facade: availability, hold, confirm, cancel, check in, check out, close room, night audit |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

### `availability(room_type, stay) -> int`
Sellable rooms of that type for the whole stay. Reflects out-of-order rooms; may exceed physical
count if overbooking is configured.

### `hold(guest, room_type, stay, rate=None, preferences=()) -> Reservation`
Book a **type**, not a room. Which physical room you get is decided at check-in.
- **Guarantees** inventory of that type is committed for every night of the stay.

### `confirm(confirmation) -> Reservation`
- **Raises** `HoldExpiredError`; inventory is already released.

### `cancel(confirmation, today, rate=None) -> int`
Returns the cancellation fee in minor units — free cancellation returns `0`.
- **Raises** `InvalidTransitionError` once checked in.

### `check_in(confirmation) -> Reservation`
Where a booked type becomes a real room.
- **Caller must** accept that if no room of the booked type is inspected and vacant, the guest is
  walked or upgraded per policy rather than the call failing silently.
- **Raises** `NoRoomReadyError` when nothing can be assigned.

### `check_out(confirmation) -> Room`
- **Guarantees** the room is *not* immediately sellable — it enters housekeeping first.

### `housekeeping_cycle(number)` / `close_room(number)`
Move a room back to sellable, or take it out of order. **Guarantees** `close_room` lowers the
sellable ceiling for that type going forward — it is not merely cosmetic.

### `night_audit(business_date) -> list[Reservation]`
Run once nightly. **Guarantees** anyone booked for that night who never arrived becomes a no-show
and their inventory is released. Returns the affected reservations.

### `occupancy(night) -> dict[str, str]`
Snapshot.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — reserve a specific room number

A booking names a room. Room 101 owns a list of stays; reserving checks it for an overlap. The guest
knows their room the moment they book.

**What breaks.** Fragmentation. Room 101 is free the 10th–11th and 201 the 11th–13th, so a
10th–13th request is refused even though the hotel never sells more than two of its three standards
on any night. Then 102 goes out of order and forty confirmed guests are re-roomed by hand.

### V2 — `NightlyAllotment`: sell counts, not rooms

Inventory becomes a sold-count per `(RoomType, night)` against a capacity ceiling; `free` is the
minimum headroom across the stay. The 10th–13th booking now fits, and no booking mentions a room
number.

**What breaks.** Check-in. The count says three standards are sold and it is right, but 102 is out
of order and 101 is still `DIRTY`, so the third guest stands in the lobby while the ledger insists
there is a room.

### V3 — a `RoomPool` the counter never touches

Physical rooms carry `HousekeepingState`; only `INSPECTED` and vacant is `assignable`. `check_in`
resolves type to room, and when nothing of the booked type is assignable it walks *up* the ladder —
guest-cy books STANDARD and sleeps in DELUXE 301, still billed the standard rate.

**What breaks.** Nothing frees inventory when nobody arrives. A hold whose deposit never clears
keeps the last suite; a booked guest who no-shows keeps three nights off sale forever.

### V4 — the sweep, the audit, and two swapped rules

`_sweep_expired` reclaims lapsed holds and `night_audit` puts yesterday's no-shows back on sale.
`RoomAssignmentPolicy` and `RatePlan` are injected.

**What it costs.** Two sources of truth for one room, reconciled only at check-in, guarded by two
locks always taken inventory-then-pool. `close_room` lowers the ceiling but leaves already-sold
nights oversold rather than cancelling a guest — deliberate, and exactly why the ladder exists.

## Design patterns

**Strategy** appears at `RoomAssignmentPolicy` and `RatePlan`. Assignment is the rule the front
office rewrites constantly — near the lobby, away from the elevator, honour preferences, keep the
suites free — and `HotelService.check_in` delegates the choice rather than encoding one. Rate plans
own both price and cancellation penalty, because those two always change together; putting the fee
on the plan is what makes `AdvancePurchaseRate` a five-line class.

**State** appears twice and deliberately not as one enum. `HousekeepingState` belongs to the room
and `ReservationState` belongs to the reservation; they advance independently and the only
interaction is `Room.assignable`, which is the predicate check-in filters on. Collapsing them into
a single "room status" is the classic modelling error in this problem.

**Value Object** appears at `Stay`, which owns the half-open convention and the night enumeration,
so no caller ever writes a range loop that accidentally sells the departure night.

**Facade** describes `HotelService`: the interesting behaviour lives in `NightlyAllotment` and
`RoomPool`, and the service composes them and owns the transaction boundaries.

## Key decisions and trade-offs

I chose to sell types and assign rooms at check-in rather than assign at booking. It removes an
entire class of bugs — reshuffling confirmed guests when a room goes out of service — and it makes
upgrades a desk-level decision instead of an inventory rewrite. The cost is that a guest cannot be
promised room 1207 in advance, which matters for suites and for repeat corporate guests; for those
I would add an optional pinned assignment that decrements the same allotment but also reserves the
specific room, accepting that pinned reservations are the ones you have to move by hand.

I chose a per-night sold counter over an interval structure. A hotel's timeline is bounded (a year
of nights per type is a few hundred integers), every query is O(nights) with no comparisons, and
capacity changes are a single write. I would flip to intervals if I had to model a chain with a
multi-year horizon and sparse inventory, where materialising every night wastes memory.

I chose to let out-of-order rooms lower the ceiling without cancelling already-sold nights.
Retroactively invalidating a paid reservation is worse than being one room oversold for a few
nights, because the desk can absorb the latter with an upgrade — which is exactly what the demo
shows. The flip condition is a property with no upward slack: if the suite is out of order there is
nothing to upgrade into, and then the honest move is to walk the guest to another hotel, which
should be a modelled outcome rather than an exception.

I chose an explicit `night_audit` over expiring bookings by time. Hotels genuinely run on a
business date, not a wall clock, and no-show handling is a policy decision with money attached. An
explicit audit call is testable, idempotent per business date, and matches the way the operation
actually works. Hold expiry, which is a technical concern rather than a business one, stays on the
injected clock.

## Concurrency and failure modes

Two agents selling the last standard for the same night race inside `NightlyAllotment.sell`, which
checks and increments under `_inventory_lock`; the loser gets `SoldOutError`. Two desk clerks
checking in different guests race for the last inspected room inside `check_in`, which holds
`_pool_lock` across candidate selection and the occupancy write, so the loser falls through to the
upgrade ladder or gets `NoRoomReadyError`. These are separate locks on purpose: the website should
not stall because someone is checking in.

`close_room` is the one operation that needs both, and it takes pool then inventory — the reverse
of check-in's order. That is safe here only because `close_room` never re-enters the pool while
holding the inventory lock and both are `RLock`s on distinct objects; in a larger system I would
normalise on one global order and make the capacity recompute a separate step, because an
inconsistent order is a deadlock waiting for load.

The unhandled failures are the interesting ones. A crash between check-in and the key encoder
leaves a room marked occupied with a guest holding no key; recovery is manual and the state is at
least honest. A guest who extends their stay is not modelled: the extra night may be sold to
someone else, and the desk discovers it at 11am. The night audit is not idempotent across dates —
running it twice for the same business date is harmless, but skipping a date leaves stale bookings
that the next run sweeps late, which is why real systems make the audit a mandatory, logged step.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A guest arrives holding a confirmed standard, and every standard is either
> occupied, dirty, or out of order. Inventory says the room exists — the counter was decremented
> weeks ago — and the physical pool has nothing to hand over. Check-in has to resolve that gap,
> not raise on it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Rooms, room types, stays and reservations are objects; reservation state is a closed enum.
- A stay is half-open, so a departure and the next arrival on the same date do not collide.

### Senior — expected
- The booking engine sells a **count per type per night**; a physical room is bound at check-in, and the two structures have different lifetimes.
- Occupancy and cleanliness are separate state machines — vacant-and-dirty is a real state, and one status field cannot express it.
- Availability is a per-night minimum over the stay, not capacity minus overlapping reservations, which double-counts.
- Inventory and the physical pool have separate locks so the website does not stall behind the front desk, and anything needing both takes them in a documented order.

### Staff — differentiators
- Chooses deliberately to let an out-of-order room lower the ceiling *without* cancelling already-sold nights, and names the upgrade as the absorption mechanism.
- Distinguishes business date from wall clock: no-shows belong to an explicit, logged night audit; hold TTL belongs to the injected clock.
- Notices the property with no upward slack — the out-of-order suite has nothing to upgrade into — and says walking the guest should be a modelled outcome, not an exception.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Assigning a physical room at booking time. It is the intuitive model and it is what makes
maintenance events and upgrades painful; state the split out loud and the rest of the design falls
into place.

Modelling "is this room free" as a single status field with values like available, booked, dirty
and occupied. Occupancy and cleanliness are orthogonal — a room can be vacant and dirty, or
occupied and clean — and one enum forces you to invent nonsense states.

Selling the departure night. The half-open convention lives in `Stay` for exactly this reason.

Checking availability as "capacity minus reservations overlapping this range". That double-counts
reservations that overlap each other, and the correct answer is a per-night minimum.

Forgetting that an out-of-order room and an occupied room are both unassignable but only one of
them reduces what you can sell tomorrow.

## Follow-up questions

1. **How would you support overbooking by five percent?** Give `NightlyAllotment` an oversell factor
   per type and per night, and add a walk policy for the guests who arrive to nothing. The counting
   model already supports it; the hard part is the compensation rule, not the arithmetic.
2. **A guest wants to extend by two nights at check-out time — what happens?** Try to `sell` the
   extra nights of their assigned type; if that succeeds, extend `remaining_nights` and keep the
   room. If it fails, the guest must move rooms, which is exactly the reshuffle the type/room split
   confines to one guest instead of many.
3. **How do you handle a group booking of twenty rooms?** Sell twenty against the allotment as one
   reservation with a room count, and assign twenty rooms at check-in with a policy that clusters
   them by floor. The allotment already takes a `rooms` argument for this reason.
4. **How would you model connecting rooms?** That is an adjacency constraint on physical rooms, so
   it belongs entirely in `RoomAssignmentPolicy` — a policy that only returns rooms with a
   connecting partner also free. Inventory does not change.
5. **How do you decide who gets upgraded when several guests could be?** Today it is first come at
   the desk. Make it a policy input: loyalty tier, length of stay, rate paid. That is a second
   strategy consulted before the ladder walk, not a change to check-in.
6. **What changes when housekeeping is a scarce resource?** Cleaning stops being instantaneous and
   becomes a queue with staff capacity; `housekeeping_cycle` becomes an assignment problem and
   check-in has to reason about expected ready times rather than current state.
7. **How would you make this survive a database?** `NightlyAllotment` maps to a row per (type,
   night) with a conditional update, which gives you the same check-and-increment atomicity the
   lock gives here. `RoomPool` maps to a row per room with optimistic versioning on assignment.

## Complexity

`free` and `sell` are O(n) in the nights of the stay; `availability` is the same, independent of
how many reservations exist. `check_in` is O(R) over the rooms of the candidate types, times the
levels of the upgrade ladder; a per-type ready-list would make it O(1) amortised and is the obvious
optimisation for a large property. `night_audit` and `_sweep_expired` are O(B) in reservations,
which argues for indexing reservations by arrival date once a property has a year of history.
Space is O(T * N) counters plus O(R) rooms plus O(B) reservations.

## Run it

```bash
python3 problems/hotel-management/solution.py
```

The demo sells the last three standards, refuses the fourth, takes a room out of order, then checks
guests in and shows the payoff of the type/room split: the third guest is upgraded into a deluxe at
the standard rate. It then shows a dirty room blocking a check-in until housekeeping finishes, a
second assignment policy sending a preference-carrying guest to a different room entirely, a night
audit converting a no-show back into sellable inventory, and a TTL sweep releasing an unpaid hold.
