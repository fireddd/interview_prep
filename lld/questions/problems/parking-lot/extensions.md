# Extensions — Parking Lot

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Season passes *(SDE-1)*

**Ask.** The operator sells a monthly pass. Holders drive in and out as often as they like and are
never charged. Everyone else pays exactly what they pay today. Passes are issued and revoked from
the back office at any time, including while a holder's car is sitting in the lot.

**Requirements.**
1. A pass holder's `checkout` returns `$0.00`; a non-holder's amount is unchanged.
2. Plates match case-insensitively — the app writes `pass-1`, the camera reads `PASS-1`.
3. Passes work on top of *any* pricing scheme, including one that does not exist yet.
4. Issuing or revoking a pass takes effect immediately, including mid-stay.
5. Nothing in `ParkingLot`, `park`, `checkout` or `exit_gate` changes.

**Contract delta.** None. `checkout` still returns a `Receipt` and every guarantee it makes still
holds; holders simply see a zero amount. `Receipt.priced_by` reports the composed strategy name,
which is how you can tell from a receipt that a pass was applied.

**Why this tier.** `FeeStrategy` is already the seam. A pass is a strategy that wraps another
strategy and short-circuits for known plates, so the answer is composition and nothing else. If you
find yourself adding `if plate in passes` inside the lot, the Strategy seam was there and you did
not use it.

Solution: [`extension_1_season_pass.py`](extension_1_season_pass.py)

## Extension 2 — Advance reservations with hold expiry *(Senior)*

**Ask.** Drivers book a bay from the app before they set off. The bay is theirs from the moment
they book until thirty minutes after their expected arrival; if they never turn up, it goes back on
sale. A walk-in must never be given a booked bay, and a booker who arrives must never be told the
lot is full.

**Requirements.**
1. `reserve(vehicle, hold_seconds)` withholds a bay that fits the vehicle and returns a `Hold`.
   A held bay is not allocatable to a walk-in.
2. `claim(hold_id)` converts a live hold into an ordinary `Ticket` on *that same bay*.
3. A hold that passes its expiry returns its bay to the free index; claiming it afterwards fails
   with a distinct error, distinguishable from claiming a hold that was already used.
4. `cancel(hold_id)` returns the bay immediately.
5. Reservations and walk-ins run concurrently. No bay may ever be simultaneously held and parked
   on, and `park`'s existing atomicity guarantee must survive unchanged.
6. One plate may hold at most one reservation and may not reserve while already inside.

**Contract delta.** `park` may now raise `LotFullError` while some bay is physically empty — held
capacity is real capacity. `availability()` and `free_spots` count held bays as unavailable, since
that is the number the display board must show. Expiry is swept lazily at the start of `park`,
`reserve` and `claim`, so between the expiry instant and the next call the board under-reports free
bays; `sweep_expired_holds()` is the hook a timer would drive. `checkout` and `exit_gate` are
untouched, and a claimed hold produces a ticket nothing downstream can distinguish from a walk-in.

**Why this tier.** A hold is a second way to consume capacity, which means the check-then-act race
`park` was designed against now has two racers. The forcing move is that the lot's lock is private:
a `ReservationDesk` façade holding a `ParkingLot` can only reserve *after* `park` has released the
lock, so atomicity does not compose from outside and the extension must subclass. Recognising that
— and then reusing the existing `AllocationStrategy` seam so `Level` never learns what a hold is —
is the senior-tier judgement.

Solution: [`extension_2_reservations.py`](extension_2_reservations.py)

## Extension 3 — Occupancy-based surge pricing *(Staff)*

**Ask.** The operator wants prices to rise when the lot is nearly full: a published tariff of
1× below half full, 1.5× from 50%, 2× from 80%. They also want the display board and the app to
keep quoting a price at the barrier, and they do not want to argue with drivers about the bill.

**Requirements.**
1. A completed stay is priced with a multiplier drawn from a fixed, published band table.
2. The multiplier is bounded — a driver can be told the worst case before entering.
3. `quote(ticket_id, seconds)` stays a pure projection and must return the same amount for the
   life of a ticket, however the lot's occupancy moves.
4. Money stays integer cents, with the rounding direction stated once.
5. `set_fee_strategy` still swaps pricing at runtime; existing stays must not be corrupted by it.
6. A stay with no recorded occupancy must price at base. A pricing bug may not surprise a customer
   upward.

**Contract delta.** `FeeStrategy.compute` is redefined as a pure function of
`(vehicle, duration, the entry snapshot recorded for that vehicle)` — the snapshot being written
exactly once per stay, inside `park`'s critical section, and immutable until the vehicle leaves.
`quote` *gains* a guarantee it never had: stability for the life of a ticket. What is lost is
context-freedom — you can no longer price a hypothetical plate the strategy has never seen, which
is why the missing case is defined rather than left open. And the base contract's "the strategy in
force at checkout wins" becomes only half true: the strategy is still late-bound, but the surge
band is early-bound at entry.

**Why this tier.** The code is a decorator and a band table; the work is choosing which promise to
break. Follow-up 7 in the README already names the problem — the fee strategy would need occupancy,
"which it deliberately does not have" — and every plausible answer costs something.

**The tension.** The README guarantees pricing is "a pure function of vehicle and duration" with
"no clock inside it", and occupancy is neither. There are two places to put it. **(a) Live
occupancy at checkout**: `compute` reads the lot, purity is gone, `quote` stops being reproducible,
and the number shown at the barrier is not the number billed — a driver pays for congestion caused
by people who arrived after them and which they could not act on. **(b) Occupancy captured at
entry and carried with the stay**: the band is fixed when the barrier lifts. I chose (b), because
the promise worth keeping here is *the price you were quoted is the price you pay*, and purity can
be preserved by widening the input rather than reaching for a global. The price of (b) is that the
strategy is no longer context-free and the lot must own the snapshot lifecycle — including
releasing it on `reclaim_abandoned`, not just on `exit_gate`. `main()` builds design (a) as well
and asserts that it quotes `$6.00` and bills `$12.00` for the same stay, because a rejected branch
is worth more when it is executable.

Solution: [`extension_3_surge_pricing.py`](extension_3_surge_pricing.py)
