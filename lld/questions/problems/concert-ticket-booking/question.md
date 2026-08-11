# Concert Ticket Booking

> Design an on-sale: fifty thousand people hit refresh at ten o'clock for two thousand seats, and
> the system has to pick winners fairly without melting.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/concert-ticket-booking)

## Problem


A tour goes on sale at a published minute. Demand arrives as a spike measured in tens of thousands
of requests per second against a seat map with a few thousand rows in it. Every fan wants a
specific seat, wants to see it before they pay, and needs a couple of minutes with a payment form.
That combination — exclusive resources, a human-length checkout, and contention ratios of 30:1 — is
what makes this a different problem from every other booking system, even though the state machine
is the same three states.

Three things follow from the spike. First, you cannot let everyone touch the seat map: at that
contention level almost every request is a failed compare-and-set, and the system spends its entire
capacity producing "seat gone" errors. A virtual waiting room caps the number of concurrent
shoppers, so contention on the seat map is a function of admitted shoppers rather than of arriving
fans. Second, a hold must expire on its own. Fans abandon checkouts constantly, and a seat that
requires human intervention to come back is a seat that never comes back — but a timer per hold
does not survive an on-sale, so expiry has to be a data structure. Third, fairness becomes an
explicit design decision. Whoever you admit first wins, so the admission rule is policy, and the
answer differs between "first come first served" and "lottery among everyone who arrived in the
first minute".

The other adversary is bots. Ticket limits and short holds are not features, they are the
enforcement mechanism, and both belong in the core rather than in a fraud service bolted on later.

## Requirements


### Functional

1. Queue arriving fans and admit a bounded number of them into a shopping session with its own TTL.
2. Refuse any seat operation from a fan who is not currently admitted.
3. Hold a set of seats atomically: either every requested seat is taken, or none is.
4. Expire holds after a TTL and return the seats to the map without operator involvement.
5. Confirm a hold into an order, making the seats permanently sold.
6. Enforce a per-fan ticket limit across all live holds.
7. Compute the hold TTL through a pluggable policy that may react to current demand.
8. Support pluggable admission fairness (FIFO, lottery) without touching the seat map.
9. Report free seats and queue depth.

### Non-functional

Contention is the entire problem. Seats are locked by a per-section stripe so that a race on one
section does not serialise the venue; multi-section holds take the stripes in sorted order.
Expiry is a min-heap with lazy deletion, so a sweep costs O(k log n) for the k holds that actually
died rather than O(n) over every live hold. All time comes from an injected clock, and the demo
runs a real eight-thread race rather than asserting about locking in a comment.

### Out of scope

Payment processing, delivery and ticket transfer, dynamic pricing and resale, seat-map rendering
and best-available recommendation (the movie-ticket problem in this archetype covers contiguous
allocation), presale codes and access lists, and the CDN and edge-queue infrastructure that a real
waiting room would sit behind.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `join_queue(fan) -> int`
Returns the fan's position in line. **Guarantees** a repeat join by the same identity is collapsed
rather than buying a second place — the position returned is the one they already had.

### `admit_next() -> list[str]`
Returns the fans just admitted into the shopping room. **Guarantees** the number admitted is bounded
by free room capacity, not by queue length; who gets picked is the admission policy's decision and
callers must not assume queue order.

### `hold(fan, seat_ids) -> Hold`
The only mutating seat operation, and the only one that matters.
- **Caller must** be currently admitted. Being in the queue is not enough.
- **Guarantees** **all seats or none.** A hold that fails leaves every requested seat exactly as it
  found it — there is no partial claim to clean up.
- **Guarantees** the returned `Hold` carries its own `expires_at`. That instant is authoritative and
  is not extended by anything the caller does afterwards.
- **Raises** `NotAdmittedError` (queued or expired session), `SeatUnavailableError` (naming which
  seats went), `TicketLimitError` (this request plus live holds would exceed the per-fan cap). Three
  distinct errors because the client's next move differs for each: wait, re-pick, or buy fewer.

### `confirm(hold_id) -> Order`
Payment cleared.
- **Guarantees** the seats become permanently sold — `SOLD` is terminal and no sweep or release can
  take them back — and the fan's shopping-room slot is given up, admitting someone behind them.
- **Raises** `HoldExpiredError` when the hold has already been swept or consumed. Confirm and sweep
  race by design and exactly one wins; a caller that saw a live hold a millisecond ago may still get
  this.

### `release(hold_id) -> Hold`
Voluntary abandon; seats return immediately. **Raises** `InvalidTransitionError` if the hold is not
live — including when it already expired, which is not an error the caller needs to distinguish.

### `sweep() -> list[Hold]`
Reclaims abandoned checkouts and returns what died. Runs implicitly on the entry points, so a caller
never has to schedule it for correctness; call it explicitly only to reclaim promptly during a quiet
event.

### Read-only views
`queue_depth()`, `free_seats(section=None)` and `demand_ratio()` are **snapshots**, stale the instant
they return — during an on-sale, extremely stale. Never check `free_seats` and then hold on the
result; `hold` is the only authority.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
