# Amazon Locker

> Design self-service parcel lockers: pick the smallest compartment a parcel actually fits, let the
> courier drop it, and let the right person open it with a code before it times out.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/amazon-locker)

## Problem


A locker bank in a supermarket lobby has a few dozen compartments in four sizes. When a customer
chooses locker delivery, the system reserves a compartment before the van leaves the depot, the
courier drops the parcel and shuts the door, the customer gets a one-time code, and some time later
they open the door and take the parcel away. If they never come, somebody has to physically remove
the parcel and the compartment has to go back into service.

The resource here is not interchangeable, which is what makes it interesting. A compartment fits a
parcel or it does not, and "fits" means three dimensions in some rotation, not one number. Once you
can decide fit, the allocation policy matters more than the fit test: assign a paperback to the
extra-large compartment and the bank fills at noon and turns away the pushchair at two. Best fit —
the smallest adequate compartment — is the heuristic that keeps the large boxes available for the
parcels that need them, and the size ordering is what makes it one line.

The second half is the pickup path, which is a security problem wearing booking clothes. A code that
opens a metal door in a public lobby needs to be one-time, stored hashed rather than in the clear,
compared without leaking timing, and rate-limited so nobody walks the keypad. And there are two
independent expiries, not one: a reservation the courier never fills should quietly free the box,
while a parcel nobody collects frees the box *and* creates physical work for a human.

## Requirements


### Functional

1. Model compartment sizes with real dimensions and test parcel fit in any rotation.
2. Reserve the best compartment for a parcel through a pluggable selection policy.
3. Refuse a parcel that no compartment in the bank can hold, and distinguish that from a parcel
   that no locker anywhere could hold.
4. Stock a reservation, issuing a one-time pickup code that is stored only as a salted hash.
5. Verify a code in constant time, count wrong attempts, and lock the compartment after three.
6. Re-issue a code, which is the only way to clear a lockout.
7. Compute the pickup deadline through a pluggable retention policy.
8. Sweep both expiries — unfilled reservations and uncollected parcels — freeing compartments and
   flagging the latter for courier return.
9. Take a compartment out of service, and cancel a reservation.

### Non-functional

Locking is per locker bank, since compartments are contended only by parcels routed to the same
address and a bank holds tens of boxes; the lock is also the natural transaction boundary for
"choose a free compartment and take it". Fit testing and selection are O(slots) with no I/O. Codes
are never stored in plaintext and verification uses `hmac.compare_digest`. All expiry derives from
an injected clock, and code generation from an injectable seeded RNG so the demo is reproducible.

### Out of scope

Routing a parcel to a *particular* bank (this design allocates within one bank; the network-level
placement problem is a follow-up), courier route planning, hardware — door actuators, sensors,
offline operation and firmware — customer notification delivery, refrigerated or hazardous parcels,
returns drop-off, and payment.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `install(locker) -> Locker`
Register a bank of compartments.

### `take_out_of_service(locker_id, slot_id) -> Slot`
- **Guarantees** the compartment is never selected again and is **not** re-freed by a later expiry
  sweep — taking a box out of service survives the next pass.
- **Raises** `InvalidTransitionError` if the compartment currently holds a reservation.

### `reserve(locker_id, parcel, selection=None) -> Reservation`
Hold a compartment before the van leaves the depot.
- **Guarantees** the chosen compartment fits the parcel **in some rotation**. Fit is a correctness
  rule owned by the boundary, not by the selection policy, so no policy can put a parcel in a box it
  does not fit.
- **Raises** two errors that are deliberately different questions. `ParcelTooLargeError` means no
  compartment size exists anywhere that could hold it — a rejected order. `NoSlotAvailableError`
  means nothing free *at this bank* fits — a routing decision. Collapsing them turns a re-routable
  parcel into a cancelled one.
- The reservation carries its own fill deadline; nothing is written on failure.

### `stock(reservation_id) -> str`
The courier shuts the door.
- **Returns the plaintext pickup code exactly once.** It is stored only as a salted hash and cannot
  be retrieved afterwards, by this API or by anything else. Lose it and the only remedy is
  `reissue_code`.
- **Guarantees** the pickup deadline is computed and stored at this moment, from the retention
  policy — it does not run from the reservation.
- **Raises** `ReservationExpiredError` if the fill window lapsed; the compartment is already free and
  may hold someone else's parcel.

### `collect(locker_id, reservation_id, code) -> Slot`
Open the door.
- **Guarantees** the code is compared in constant time, wrong attempts are counted, and the
  compartment is released atomically with the collection — it cannot be opened twice.
- **Raises** `InvalidCodeError` (also for a right code at the wrong bank), and its message carries
  the attempt count so the keypad can warn before lockout. After three misses `CodeLockedError`, and
  a correct code no longer works — this is a real lockout, not a delay.
- **Raises** `ReservationExpiredError` once retention lapsed, even though the parcel may still be
  physically inside awaiting courier return.

### `reissue_code(reservation_id) -> str`
The support path, and **the only way to clear a lockout** — there is no path that resets the attempt
counter without minting a new secret. Invalidates the previous code immediately.

### `cancel(reservation_id) -> Reservation`
Frees the compartment. **Raises** `InvalidTransitionError` unless the reservation currently holds one.

### `sweep() -> tuple[list[Reservation], list[Reservation]]`
Two expiries, one pass, and the split is the contract. The **first** list is reservations the courier
never filled: a non-event, compartment freed, nothing else to do. The **second** is parcels nobody
collected: compartment freed *and* a physical object left behind that a human must retrieve. A caller
that treats the two lists the same has lost the only signal that work exists.

### `mark_returned(reservation_id) -> Reservation`
A human asserting they removed an uncollected parcel. **Raises** `InvalidTransitionError` unless the
reservation actually expired.

### Read-only views
`locker(locker_id)` exposes the bank's compartments and their states. Treat compartment state as a
**belief about hardware**, not the hardware itself: a free-looking compartment can physically contain
a parcel if a courier's drop crashed mid-flight.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
