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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
