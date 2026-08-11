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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Dimensions` | Value object with rotation-invariant `fits_in` and volume |
| `SlotSize` | Ordered closed set of compartment sizes, each carrying its dimensions |
| `SlotState` | free / reserved / occupied / out_of_service |
| `ReservationState` | reserved / stocked / collected / expired / returned / cancelled |
| `Parcel` | Immutable parcel: dimensions, recipient, phone |
| `Slot` | One compartment: size, shelf height, state, current reservation, accessibility |
| `SlotSelectionPolicy` | Strategy ranking the compartments a parcel fits |
| `SmallestAdequateSlot`, `AccessibleFirstSlot` | Best fit, or reachable-shelf first |
| `RetentionPolicy` | Strategy computing how long a parcel may sit |
| `FixedRetention`, `SizeAwareRetention` | Constant window, or shorter for larger compartments |
| `PickupCode` | Salted hash of a one-time code, constant-time verify, attempt counter, lockout |
| `CodeIssuer` | Generates codes and salts from an injectable RNG |
| `Reservation` | Unit of work: parcel, locker, slot, state, both deadlines, the code record |
| `Locker` | A physical bank of compartments plus its lock and inventory view |
| `LockerNetwork` | Facade: install, reserve, stock, collect, reissue, cancel, sweep, mark_returned |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — first free compartment that is big enough

`reserve` walks the compartment list, compares the parcel's length, width and height against each
box, and takes the first where all three are smaller.

**What breaks.** A 28×24×34 kettle is refused by the 45×35×25 medium because 34 > 25 — turned on its
side it fits easily, but comparing axes in the order someone typed them cannot see that. And a
24×18×3 paperback takes whichever box comes first: give it the large one and the bank is full of
paperbacks by noon and turns away the microwave at two.

### V2 — sorted-axis fit, and a policy that ranks candidates

`Dimensions.fits_in` sorts both triples before comparing, so rotation is free.
`SlotSelectionPolicy.choose` collects every compartment that fits and `SmallestAdequateSlot` takes
the smallest by `SlotSize.rank`; `AccessibleFirstSlot` reorders the same candidates without touching
the fitting rule.

**What breaks.** Compartments are allocated and never reclaimed. The courier reserves B1 and the van
never arrives — B1 is dead forever. Separately, the parcel *is* delivered and nobody collects it.
Two different clocks with two different consequences, and neither exists.

### V3 — two expiries, one sweep

`reserve_expires_at` covers depot-to-door; `pickup_expires_at` starts when the courier shuts the
door. `sweep` returns both lists separately because the outcomes differ: a lapsed reservation just
frees the box, while an uncollected parcel frees the box *and* becomes physical work, so it waits
for `mark_returned`. `SizeAwareRetention` gives a large box a shorter fuse than a small one.

**What breaks.** The door. Six digits stored in plaintext beside the reservation means one database
dump opens every compartment in the network, and someone at the keypad can simply count upwards.

### V4 — a hashed one-time code with an attempt budget

`PickupCode` stores a salted SHA-256 digest and compares with `hmac.compare_digest`, so a near-miss
cannot be narrowed down by timing. The plaintext is returned once by `stock` and never kept. Three
misses lock the compartment, and `reissue_code` — deliberately a support call — is the only way out.

**What it costs.** A lost text cannot be resent, only replaced, and the lockout is a denial of
service the real recipient can suffer — accepted, because the alternative is a keypad anyone can
walk. `sweep` also rescans every reservation ever taken, on every entry point.

## Design patterns

**Strategy** appears at `SlotSelectionPolicy` and `RetentionPolicy`. Selection is the interesting
one: the base class owns the *fit filter*, which is a correctness rule and must not vary, while
subclasses only rank, which is policy. That split means `AccessibleFirstSlot` cannot accidentally
put a parcel in a box it does not fit. Retention is a strategy because how long a parcel may sit is
a commercial and capacity decision — `SizeAwareRetention` gives the scarce large compartments a
shorter fuse, which the demo shows changing a deadline by a factor of four.

**Template method** structures `SlotSelectionPolicy.choose`: fixed filtering and error reporting,
varying rank. The same shape appears in the two-phase `sweep`, which classifies then releases.

**Value Object** is `Dimensions`, and it earns its place by putting rotation in one method. `fits_in`
sorts both triples and compares componentwise, so every caller gets rotation for free and nobody
writes a six-permutation loop.

**State machine** appears twice and deliberately as two enums: `SlotState` belongs to the hardware
and `ReservationState` to the logistics record. A compartment can be free while its last reservation
is still `expired` and awaiting a courier, which is exactly the situation a single status field
cannot express.

## Key decisions and trade-offs

I chose best fit over first fit or a per-size queue. First fit wastes large compartments on small
parcels, and per-size queues cannot express "this parcel needs a medium but the mediums are gone, so
give it a large" without duplicating the fit logic. Best fit with an ordered size enum is a `min`
over a filtered list, and the upgrade behaviour falls out for free. The cost is that it is greedy
and locally optimal: it will consume the last large box for a medium parcel when a large parcel is
already in the van. Fixing that needs demand forecasting per bank, which is a different problem, and
I would only reach for it if rejection rates justified it.

I chose to compare sorted dimension triples rather than enumerate rotations. It is provably
equivalent for axis-aligned rectangular boxes and it is three comparisons instead of six
permutations. It is also wrong for anything non-rectangular, which is why the parcel model is a
cuboid and irregular items are out of scope rather than silently mishandled.

I chose to store only a salted hash of the pickup code and to return the plaintext exactly once from
`stock`. A code in the database is a code in a support tool, a log line and a backup. The attempt
counter and lockout live on the code record rather than on the compartment, so re-issuing genuinely
resets the state and there is no path that clears attempts without generating a new secret.

I chose two distinct expiries rather than one "reservation timeout". They have different meanings
and different consequences: an unfilled reservation is a non-event and can be swept silently, while
an uncollected parcel frees the compartment but leaves a physical object behind that a human must
retrieve. Collapsing them loses the `RETURNED` state and, with it, the ability to tell whether a
compartment that reads free actually has a parcel sitting in it.

I chose a per-locker lock rather than per-compartment. Selection reads every compartment in the bank,
so per-compartment locks would mean acquiring all of them or accepting a torn view; a bank is small
and the operation is short, so the coarse lock is both correct and cheap. The shard boundary that
matters is the bank, and that is exactly what this gives.

## Concurrency and failure modes

The race is two couriers reserving the last medium compartment at the same bank. `reserve` performs
selection and the state write inside one acquisition of the locker lock, so the loser re-selects and
either gets a larger compartment or `NoSlotAvailableError`. `collect` takes the same lock across
code verification and the release, so a compartment cannot be opened twice.

The sweep classifies reservations under the registry lock and then releases compartments under each
locker lock, in that order. Nothing takes the registry lock while holding a locker lock, so the order
is consistent and there is no cycle.

The hard failure is physical divergence. If the courier opens the door and the process crashes before
`stock` returns, the record says reserved while a parcel sits inside; the reservation sweep will then
free a compartment that is not empty. Real systems close this with a door sensor and a reconciliation
scan, and the model's honest answer is that `SlotState` is a belief about hardware, not the hardware
itself. The same applies in reverse to `mark_returned`, which is a human asserting that they removed
something.

The code path has a deliberate weakness: a lockout is per reservation, so an attacker who knows many
reservation ids gets three attempts each. Rate limiting per keypad and per bank is the missing
control, and it belongs next to the lockout rather than in a separate service. Clock skew affects
retention windows only, and since both deadlines are stored absolute values from an injected clock, a
restart neither extends nor cancels them.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The resource is not interchangeable. A kettle fits a medium compartment only
> if you rotate it, and a paperback dropped into the extra-large box means the bank turns away a
> pushchair at two o'clock — a demo where every parcel gets a compartment passes while the
> allocation is quietly starving itself. Behind that sits a code that opens a metal door in a public
> lobby, which has to be one-time, hashed, timing-safe and attempt-limited.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Parcels, compartments, reservations and codes are objects; compartment size is real dimensions, not a label like "medium".
- Reserve → stock → collect works end to end and a collected compartment goes back into the pool.

### Senior — expected
- Fit is rotation-invariant and lives in one method (sorted triples compared componentwise), so no caller writes a six-permutation loop.
- Allocation is best fit — the smallest adequate compartment — with the upgrade-to-larger behaviour falling out of the size ordering rather than a second code path.
- The pickup code is stored as a salted hash, verified with a constant-time compare, counted, and locked out after three misses; the plaintext leaves the system once.
- Compartment state and reservation state are two enums: a compartment can read free while its last reservation is `expired` and awaiting a courier, which one status field cannot express.

### Staff — differentiators
- Separates the two expiries on the grounds of *consequence* — an unfilled reservation is a non-event, an uncollected parcel is physical work — and notes that collapsing them loses the ability to tell whether a free-looking box has something in it.
- Says compartment state is a belief about hardware: a crash between the courier opening the door and the record being written leaves a sweep that frees a box which is not empty, and only a door sensor plus reconciliation closes it.
- Names the lockout's limit — it is per reservation, so an attacker with many reservation ids gets three attempts each — and puts per-keypad and per-bank rate limiting next to the counter rather than in a separate service.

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
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Treating compartment size as a single scalar or as a label. It is three dimensions and a fit test,
and the rotation case is the first thing an interviewer probes.

First-fit allocation. It works in the demo and starves the large compartments in production.

Storing the pickup code in plaintext, comparing it with `==`, or allowing unlimited attempts. Any one
of those turns a locker into an unlocked box.

Using one expiry for the reservation and the parcel. They mean different things and only one of them
creates work for a person.

Modelling compartment state and reservation state as one enum. You immediately need a state that
means "free but there is still a parcel in it".

Freeing an out-of-service compartment during a sweep. `_release` checks for that, which is why taking
a box out of service survives the next expiry pass.

Forgetting that a parcel too big for this bank and a parcel too big for any bank are different
answers — one is a routing decision, the other is a rejected order.

## Follow-up questions

1. **How would you choose which bank a parcel goes to?** Filter banks by "has a compartment size that
   fits" and rank by distance to the customer and current free inventory. The fit predicate is
   already isolated on `Dimensions`, so the network-level search reuses it unchanged.
2. **How do you handle a parcel that needs two compartments?** You do not — but you do need to detect
   it. `ParcelTooLargeError` is raised against the largest size in the enum, which is the hook where a
   split-shipment or home-delivery fallback would be decided.
3. **How would you support returns drop-off?** The flow inverts: the customer reserves and stocks, the
   courier collects. The state machine is the same with the actors swapped, which suggests the
   reservation should carry a direction flag rather than growing a parallel class.
4. **What happens when the locker is offline?** Codes must be verifiable without the server, which
   means a signed, time-bounded token the keypad can validate locally, plus an upload queue for
   collection events. That is a real change: it moves verification from `PickupCode` into a
   cryptographic scheme.
5. **How would you prevent an attacker from brute-forcing across many compartments?** Rate limit per
   keypad and per bank in addition to per reservation, and add exponential backoff. The attempt
   counter is already the right place to hang it.
6. **How do you handle a customer who arrives after expiry but before the courier collects?** Add a
   grace state where the parcel is physically present but the reservation is expired; today the
   collect path refuses, which is safe but loses a customer-friendly outcome.
7. **How would you tune retention?** Make it demand-aware: `RetentionPolicy` already receives the slot
   and the parcel, so a policy can consult the bank's current utilisation and shorten windows when a
   bank is full. That is a new implementation, not a change to the sweep.
8. **How would you handle variable-size compartments or a bank with a different layout?** `SlotSize`
   is an enum today for readability; the allocation code only uses `dimensions` and `rank`, so
   per-bank compartment dimensions would be a small change confined to `Slot`.

## Complexity

`Dimensions.fits_in` is O(1) — two three-element sorts. `SlotSelectionPolicy.choose` is O(n) over the
compartments in a bank, which is tens; a per-size index would make it O(log n) at the cost of
duplicating the fit rule, which is not worth it at this size. `reserve`, `stock` and `collect` are
O(n), O(1) and O(1) respectively under the bank lock. `sweep` is O(R) over reservations; an expiry
heap keyed on the earlier of the two deadlines would make it O(k log R) for a network with millions
of live reservations. Space is O(slots + reservations), with each reservation holding one 32-byte
digest rather than a code.

## Run it

```bash
python3 problems/amazon-locker/solution.py
```

The demo reserves a small compartment for a paperback, rotates a kettle into a medium it does not
fit in its given orientation, refuses a pushchair this bank cannot hold and a parcel no locker could,
then exhausts the small compartments and shows the next parcel upgraded to a larger box. It swaps in
an accessibility-first policy, issues and verifies a pickup code, locks a compartment after three
wrong codes and recovers with a re-issue, shows the size-aware retention giving a large compartment a
quarter of the window, and runs the sweep that separates a reservation the courier never filled from
a parcel the customer never collected.
