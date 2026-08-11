# Extensions — Car Rental

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Upgrade rules that protect the fleet *(SDE-1)*

**Ask.** `FreeUpgradeLadder` walks the entire class ladder, so a branch whose only remaining cars
are vans hands a van to somebody who booked an economy. Fleet management wants two rules: never
give a protected class away as a free upgrade, and never jump more than one class.

**Requirements.**
1. Protected classes are never used to satisfy a free upgrade.
2. An upgrade may span at most one class.
3. When no legal upgrade exists, the booking fails exactly as it does today.

**Contract delta.** None. `hold` still raises `NoVehicleAvailableError`; only which cars qualify changes.

**Why this tier.** The upgrade ladder is already a strategy. This is a new one.

Solution: [`extension_1_upgrade_rules.py`](extension_1_upgrade_rules.py)

## Extension 2 — Taking cars off the road for service *(Senior)*

**Ask.** Cars need servicing, windscreens, recalls. A shop visit is inventory withheld from a
branch for a window — and it must obey the same rule a rental does.

**Requirements.**
1. A maintenance window withholds a specific car for a date range.
2. **It may not strand an already-confirmed reservation.** Booking the shop on Tuesday when the
   last economy leaves Wednesday is the same bug as a walk-up taking the last car.
3. Availability reflects maintenance immediately.

**Contract delta.** `availability` may now be lower than physical stock for reasons other than rentals.

**Why this tier.** New state that must respect the suffix-minimum invariant the base solution
already maintains.

Solution: [`extension_2_maintenance.py`](extension_2_maintenance.py)

## Extension 3 — Changing the drop-off branch mid-rental *(Staff)*

**Ask.** The customer is halfway to Los Angeles and wants to drop the car in San Jose instead.

**Requirements.**
1. Revert the pending credit at the old destination, apply it at the new one, reprice the one-way fee.
2. Refuse the change when it would strand a confirmed reservation at the old destination.
3. State what the customer is promised when the change is refused mid-journey.

**The tension.** Mechanically this is three lines, and the README's own follow-up says so. What
makes it Staff work is that the car is *already in motion*: the old destination's future supply was
promised to somebody else on the strength of a drop-off that is no longer happening. You cannot
refuse the physical fact, only decide who absorbs it.

Solution: [`extension_3_destination_change.py`](extension_3_destination_change.py)
