# Restaurant Management

> Design the host stand: fit a party onto tables that may have to be pushed together, predict how
> long they will sit, and quote an honest wait to the people at the door.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/restaurant-management)

## Problem


A restaurant takes reservations and walks in guests. The floor is a fixed set of tables of
different sizes, split across zones — main room, patio, bar — and some of those tables are next to
each other and can be pushed together. A party of six in a room whose largest table seats four is
not a rejection; it is a two-top joined to a four-top, provided the two are adjacent and in the
same zone.

So the allocation unit is not a table, it is a *combination* of tables, and the search is over
connected subsets of a small graph. That is the first hard part. The second is that unlike a hotel
night or a flight seat, the resource has no fixed release time: a table is blocked for as long as
the party sits there, which nobody knows in advance. Every downstream number — whether a 19:30
reservation is safe, what wait to quote the walk-in, how many covers you can book tonight — is
derived from an estimate that is wrong in both directions. A restaurant that assumes 90 minutes for
everyone either double-seats tables or leaves them empty.

The rest is the familiar hold, confirm, seat, complete lifecycle with restaurant-specific edges: a
clean-down gap between parties, a party that leaves early and hands the table back before its
window ends, and a walk-in waitlist that has to be quoted and then honoured in order.

## Requirements


### Functional

1. Model tables with size, zone and adjacency, and enumerate legal combinations for a party size.
2. Rank feasible combinations through a pluggable policy and reserve the best free one.
3. Estimate turn time per party size through a pluggable estimator, plus a fixed clean-down gap.
4. Hold a reservation with a TTL, confirm it, and expire it back onto the floor if unconfirmed.
5. Seat a confirmed party and complete the cover, feeding the actual duration back to the estimator.
6. Release the table early when a party leaves before its predicted end.
7. Quote a wait for a walk-in party as the earliest instant a legal combination is free.
8. Maintain a FIFO waitlist and seat the front party as soon as the floor allows.
9. Refuse outright any party that no legal combination can seat.

### Non-functional

Seating decisions happen at human speed — a few per minute — so the floor takes one coarse lock and
the design pays no lock-ordering complexity for it. Combination enumeration is bounded by a cap of
three tables per party, which keeps the search at C(n, 3) over a floor of tens of tables. Turn-time
learning is online and O(1) per completed cover. Hold expiry uses an injected clock so tests and
demos are deterministic.

### Out of scope

Menus, orders, kitchen tickets and billing; server sections and tip pooling; deposits and
no-show fees; multi-restaurant or franchise routing; the seating *forecast* problem of deciding how
many reservations to accept for a service; and physical accessibility constraints beyond zone.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

### `window_for(party_size, start) -> tuple[datetime, datetime]`
The seating window a party of that size would occupy — start and predicted end. Pure projection.

### `hold(guest, party_size, start) -> Reservation`
- **Guarantees** a table or legal combination of tables is committed for the whole predicted turn,
  not merely the start time.
- **Raises** `NoTableFitsError` when no combination can seat the party at any time;
  `SlotUnavailableError` when it fits but not at that slot. The distinction is deliberate — one is
  permanent, the other is a retry.

### `confirm(reservation_id)` / `cancel(reservation_id)`
- **Raises** `HoldExpiredError` / `InvalidTransitionError` respectively.

### `seat(reservation_id, now) -> Reservation`
Mark the party as seated.

### `complete(reservation_id, now) -> timedelta`
Close the cover. Returns actual turn duration.
- **Guarantees** the table returns to the pool immediately — possibly earlier than predicted — and
  the duration estimator learns from the actual. Later `quote_wait` calls reflect this.

### `quote_wait(party_size, now) -> timedelta`
Earliest instant a legal combination is free for a full predicted turn.
- **Raises** `NoTableFitsError` if the party can never be seated.

### `join_waitlist(guest, party_size, now) -> WalkIn`
### `seat_next_walk_in(now) -> Reservation | None`
- **Guarantees** strict front-of-queue order. Returns `None` when nothing can be seated now.
  Seating a later party first is explicitly not permitted, even if it fits better.

### `waitlist_depth() -> int`
Snapshot.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
