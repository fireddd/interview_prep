# Extensions — Amazon Locker

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Wear-levelling compartment selection *(SDE-1)*

**Ask.** Field engineers report that locker doors fail in clusters: at every bank it is the same
handful of compartments, and they are always the ones that sort first. A latch is rated for a few
thousand cycles, and best fit is deterministic — with two identical free small compartments it
picks the same one every time, forever. Spread the wear so doors fail evenly and predictably, and
seed the counters from the hardware's own latch counters so a replaced door does not inherit the
old one's mileage.

**Requirements.**
1. Among compartments the current policy considers equally good, prefer the least-used one.
2. Keep the wrapped policy's actual preference intact — best fit stays best fit, accessible-first
   stays accessible-first. Only the arbitrary tiebreak changes.
3. Never let wear override fit. A parcel that only fits the medium goes in the medium no matter how
   worn it is and how fresh the smalls are.
4. Accept a starting cycle count per compartment, from the maintenance record.
5. Expose the imbalance so ops can see it converge.

**Contract delta.** None. `reserve` still returns a `Reservation` against a compartment the parcel
provably fits; only *which* of the equally good compartments it picks changes.

**Why this tier.** `SlotSelectionPolicy` is already the seam, and a rank tuple is already
"preference, then tiebreak" — this is a decorator that keeps the head and replaces the tail.
If you found yourself editing `LockerNetwork.reserve`, the Strategy was not being used.

Solution: [`extension_1_wear_levelling.py`](extension_1_wear_levelling.py)

## Extension 2 — Multi-compartment orders *(Senior)*

**Ask.** A customer orders a cookbook, a kettle and a microwave and they ship together. No
compartment holds all three, so the order needs three compartments at one bank — and the customer
must make one trip with one code. Either all three compartments are held or none is: a group that
half-reserves has taken capacity from the bank and given the customer nothing.

**Requirements.**
1. `reserve_order` takes N parcels and is atomic: all N compartments or none, with no window in
   which another courier can take one from under it. Roll back cleanly on failure.
2. `stock_order` returns exactly one plaintext code for the whole order. Per-door plaintexts must
   still leave the system at most once and must not be stored anywhere, including by this layer.
3. The group's three-attempt lockout applies to the group code, and a failed attempt opens no door.
4. `collect_order` checks every member before opening any door.
5. The order expires as a unit. `SizeAwareRetention` gives the large compartment a quarter of the
   small one's window, so left alone the customer arrives to find one parcel already returned and
   two doors that still open. Whatever you do here must never *extend* a window `stock` already
   computed.

**Contract delta.** New surface — `reserve_order`, `stock_order`, `collect_order`,
`reissue_order_code` — with single-parcel calls untouched. Two things a caller must now know: a
group's retention is the minimum over its compartments, not the per-compartment value the retention
policy returned; and `sweep()` still reports members individually, so a caller counting uncollected
parcels sees three while a caller dispatching a human should group by `order_id` first.

**Why this tier.** It is an ordering problem, not a coding problem: atomicity across N reservations,
a lock order that must not invert against `sweep`, one secret over N doors without ever storing a
plaintext, and a partial-expiry that only shows up when the retention policy is size-aware.

Solution: [`extension_2_group_orders.py`](extension_2_group_orders.py)

## Extension 3 — Attested emptiness *(Staff)*

**Ask.** The README already admits it: compartment state is *a belief about hardware*. Act on it.
Two of the three release paths free a compartment that may not be empty — a reservation the courier
never filled is indistinguishable from a drop that crashed before `stock` returned, and an
uncollected parcel frees the compartment *while the parcel is physically inside*, by design, until
a human drives out and removes it. In both cases the next customer's code opens a door onto a
stranger's parcel. Decide what the bank promises when its own record may be wrong, and make the
system say it.

**Requirements.**
1. Split "the record says free" from "we believe it is empty", and offer only the latter for
   reservation. Say exactly which sources count as evidence of emptiness.
2. Add a door sensor with three answers — empty, occupied, unknown — and treat unknown as a real
   answer, not an error. Reconciliation must be able to move a compartment in both directions.
3. Surface the case the record cannot explain: a compartment that reads free while the hardware
   says something is in it, with no expired reservation to account for it.
4. Give operators a lever, and make the capacity cost of the new promise visible and assertable —
   turn away a parcel the core would have accepted, and say so.
5. State the residual honestly: name the failure your design still does not catch.

**Contract delta.** `reserve` may now raise `NoSlotAvailableError` for a bank whose compartments all
read `FREE`; its meaning widens from *full* to *full or unverified*, so a routing layer that treats
it as "come back later" is now wrong. `sweep` gains a third consequence — freed compartments leave
the offered pool. New calls `reconcile(locker_id)` and `attest_empty(locker_id, slot_id, operator)`,
plus a `quarantined(locker_id)` view. `mark_returned` stops being paperwork and becomes the
attestation that returns a compartment to service.

**The tension.** `reserve` promises a compartment that fits, and the bank wants every working
compartment earning; privacy wants no door opened onto someone else's parcel. They conflict exactly
where the record and the hardware disagree, and that disagreement lives outside the process, so no
amount of care in the code resolves it — only evidence. The resolution: a compartment is offered
only while its emptiness is *positively attested* by one of three sources (a customer opened the
door for their own parcel, an operator asserted they emptied it, or a sensor read EMPTY); silence
never clears anything, and attestation is revocable with the newest evidence winning. The
approximation is stated rather than hidden — the guarantee is **"no compartment is offered without a
positive attestation of emptiness"**, not "no compartment offered is non-empty". A sensor that
wrongly reads EMPTY still breaks it, and promising otherwise from inside the process would be a lie.
Capacity pays the bill, the demo asserts the exact size of it, and `attest_empty` is the lever,
because the alternative to sending a human is not certainty — it is a faster lie.

Solution: [`extension_3_attested_empty.py`](extension_3_attested_empty.py)
