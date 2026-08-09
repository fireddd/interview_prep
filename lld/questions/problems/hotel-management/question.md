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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
