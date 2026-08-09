# Extensions — Hotel Management System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

All three keep the base's central split intact: you sell a **type** against `NightlyAllotment`, and
a **room** is only chosen at check-in by `RoomPool`. If an extension makes you reach for a specific
room number at booking time, it has been misread.

## Extension 1 — Seasonal rate and a cancellation ladder *(SDE-1)*

**Ask.** Revenue management wants weekend and high-season nights to cost more than a Tuesday in
February, and it wants the cancellation penalty to tighten as arrival approaches. Today the choice
is all-or-nothing: FLEX cancels free at any moment, ADV charges the full stay from the second you
book. They want free up to 14 days out, then 25%, then 50%, then 100% on the day.

**Requirements.**
1. Price *per night*, not `base * nights` — a Friday and a Saturday in a Thursday–Monday stay cost
   more than the weekdays around them.
2. A night that is both a weekend and a peak night takes the **larger** uplift, not the product of
   the two. Uplifts are a floor on what a night is worth, not compounding surcharges.
3. The cancellation fee is a percentage ladder keyed on days before arrival, evaluated against the
   same total the guest was quoted.
4. Everything stays in minor units. A float cent anywhere is a fail.

**Contract delta.** None. `hold(..., rate=...)` and `cancel(..., rate=...)` already accept any
`RatePlan`; only the numbers get more interesting.

**Why this tier.** It drops straight into the `RatePlan` Strategy seam, which was already shaped
for it — the plan is handed the whole `Stay` (so it can iterate nights) and owns `cancellation_fee`
alongside `total`. `HotelService`, `NightlyAllotment` and `RoomPool` are untouched. If you found
yourself adding an `is_weekend` branch inside `hold`, you were not using the seam.

The rough edge to *notice* rather than fix: `Reservation` stores `rate_code`, not the plan object,
so `cancel` makes the caller hand the plan back — pass the wrong one and you get the wrong fee. A
caller-side plan registry patches it; the real fix (the service resolving `rate_code` itself) is a
core change.

Solution: [`extension_1_seasonal_rate.py`](extension_1_seasonal_rate.py)

## Extension 2 — Walking a guest *(Senior)*

**Ask.** The suite is out of order, its guest arrives, and there is nothing above a suite to
upgrade into. Today `check_in` raises `NoRoomReadyError` and the guest is left in the lobby holding
an exception. Make walking — booking the guest into a partner hotel at our expense, with
compensation — a modelled outcome instead of a failure.

**Requirements.**
1. Check-in returns a `Placement` (PLACED / UPGRADED / WALKED) rather than raising at this boundary.
2. The upgrade ladder is always exhausted first: an upgrade is cheaper than a walk.
3. A walk books a partner via a policy, pays compensation, and **releases every remaining night**
   back into inventory so the room can be resold tonight.
4. The decision "is there a room? no — then walk" must be **one** atomic decision. A housekeeping
   completion landing in the gap means paying a competitor for a room you had.
5. Walking the same reservation twice must not credit inventory twice.

**Contract delta.** `FrontDesk.check_in` no longer raises `NoRoomReadyError`; callers must handle a
WALKED placement, in which case the guest is not in the building and the reservation is terminal.
`ReservationState` is a closed enum, so a walked reservation lands in `CANCELLED` — the same
inventory effect and an honest terminal meaning (the hotel did not house this guest) — with a
`WalkLedger` carrying the truth. Adding `ReservationState.WALKED` is the one core edit worth making.

**Why this tier.** The interesting parts are all ordering, not features. Atomicity forces the
wrapper to hold the service's `_pool_lock` across both halves of the decision — a private lock,
because the seam the core is missing is `check_in(on_unavailable=...)`. Lock order is pool →
inventory, the reverse of what the class docstring advertises, and it is safe only because
`check_in` releases the inventory lock before taking the pool lock, so nothing nests the other way.
Exactly-once release comes free by routing the credit through `cancel`, which is state-guarded, so
the second walk raises instead of double-crediting.

Solution: [`extension_2_walking.py`](extension_2_walking.py)

## Extension 3 — Overbooking, and choosing who gets walked *(Staff)*

**Ask.** Roughly one booking in seven never arrives, and an empty room earns nothing, so revenue
management wants to sell more rooms than the property has. Decide how far to oversell, per type,
and decide who gets walked when the bet loses — before they arrive, not at the desk at 11pm.

**Requirements.**
1. An oversell allowance per room type, derived from a no-show rate, with a stated bound on how many
   guests can end up without a room.
2. Nothing sells past the raised ceiling: `SoldOutError` still fires, the sold counter stays
   truthful. Overbooking raises the roof, it does not remove it.
3. The allowance must survive `close_room`, which writes `set_capacity(type, physical_count)` —
   i.e. it is wiped by exactly the event that makes overselling most dangerous.
4. Tonight's shortfall is computed *before* arrivals, after the upgrade ladder absorbs what it can,
   and the victims are chosen by an explicit policy with a protected list.
5. Demonstrate the bound, and demonstrate its precondition failing.

**Contract delta.** `hold`'s guarantee weakens from "inventory of that type is committed" to
"committed at a ceiling that may exceed the physical room count". `availability` may return more
than the property owns (the contract already permits this). `check_in` may end in a walk even for a
guest who did everything right. `night_audit` gains a companion, `prewalk`, that must run *before*
arrivals rather than at 3am.

**The tension.** The README says this design "deliberately does not oversell", and `hold`
**guarantees** inventory is committed for every night of the stay — a guest reads that as "a room of
the type I paid for will be waiting". Overbooking makes that false by construction; the entire point
is to sell rooms that may not exist. The guarantee cannot survive intact, so the work is deciding
what replaces it.

The resolution keeps the *counting* guarantee exactly as it is — the counter is truthful, the
ceiling is enforced — and renegotiates only the implied promise, backed by three commitments that
make the weaker version honest:

- **A bounded exposure.** The allowance is `floor(physical * no_show_rate)` — the floor, so we
  oversell strictly fewer rooms than the no-shows we expect. Worst case (nobody no-shows), the
  number of guests we cannot house is exactly the allowance. The demo proves this: with the ladder
  full, the shortfall equals the total allowance, 4, and not one more.
- **Never oversell a type with no upward slack.** The suite is the top of the upgrade ladder, so an
  oversold suite has no absorption mechanism and goes straight to a walk. The policy returns 0 for
  the grandest type, always.
- **Pick the victim in advance, never from the protected list.** Shortest stay, lowest rate, latest
  booking — a long stay would have to be walked again tomorrow, a high rate is a guest you cannot
  afford to lose, and the guest who booked first has held the promise longest. Loyalty guests and
  long stays are protected outright.

The new promise: *a confirmed reservation gets a room at this property, or a comparable room nearby
at our expense plus compensation, and we will tell you before you arrive whenever we can.* That is
strictly weaker than what the README claims today, and it is the promise every real hotel makes.

The bound also has a precondition worth stating out loud rather than hiding: it holds only while the
physical count does not fall *after* the sale. Two rooms lost to a burst pipe at 4pm push the
shortfall to 6 against an allowance of 4. So the honest statement is
`walks <= allowance + rooms lost after sale`, and the demo ends by showing exactly that.

Implementation note: `HotelService` builds its own `NightlyAllotment` with no seam to inject one, so
`OverbookedHotel` subclasses it and swaps the allotment before anything is sold. The missing seam is
an `allotment=` constructor parameter — the one core edit worth making here.

Solution: [`extension_3_overbooking.py`](extension_3_overbooking.py)
