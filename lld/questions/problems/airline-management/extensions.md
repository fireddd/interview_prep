# Extensions — Airline Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Round trips priced as a unit *(SDE-1)*

**Ask.** Sales wants to publish SFO–JFK–SFO as one product: one price, one record locator, and a
return discount that only applies if the passenger stays over a couple of days. A round trip is not
two tickets stapled together — cancelling it must give back every leg at once, and the connection
discount that already exists must still apply within each half.

**Requirements.**
1. Model a round trip as a single itinerary that returns to its origin, with exactly one long gap
   (the stay) and legal connections everywhere else.
2. Reject anything that is not one: no stay, two stays, a gap that is neither a connection nor a
   stay, or a chain that never comes home.
3. Expose the outbound and inbound halves, the stay duration, and a stop count that does not count
   the stay as a stop.
4. Price each half with whatever `FareRule` is configured, discounting the return only when the
   stay clears a minimum.
5. Sell, cancel and board it through the existing calls, unchanged.

**Contract delta.** None. `hold`, `cancel` and `board` take an itinerary and do not care what shape
it is; `search` still returns one-way itineraries only, so the caller assembles a round trip from
two searches — which is how a real shopping engine builds them anyway.

**Why this tier.** Both seams already exist: `Itinerary` is a self-validating Value Object whose
connection window is a class constant, and `FareRule` is a Strategy that can be decorated. If you
found yourself adding a `trip_type` flag to `hold`, the Value Object seam was not being used.

Solution: [`extension_1_round_trip.py`](extension_1_round_trip.py)

## Extension 2 — Irregular operations: a leg cancels *(Senior)*

**Ask.** A flight is grounded at 11:00. The README already admits this is the unmodelled failure:
the PNRs referencing that leg keep their state and the passengers have no journey. Build the
missing flow — close the leg, work out who is stranded, move them onto whatever else goes there,
and refund the ones nobody can move. Some of them have already flown the first leg of a connection
and are sitting in the wrong city.

**Requirements.**
1. `cancel_leg(flight_no)` stops all further sales on that leg and returns the live PNRs that
   reference it, in an explicit re-accommodation order.
2. `rebook(locator, new_legs, fare_code=None)` swaps the *unflown* part of the journey. It must be
   all-or-nothing: if the alternative cannot take the passenger, they keep the itinerary and the
   seats they already had.
3. The record locator survives; a checked-in passenger drops back to ticketed because they must
   check in again for a different aircraft; the price never rises.
4. A re-accommodated journey may contain one overnight gap without becoming an illegal itinerary.
5. `refund_disrupted(locator)` returns the full fare and releases the remaining legs.
6. Two disrupted passengers racing for the last seat on the alternative: exactly one wins, and the
   loser still owns their original seats.

**Contract delta.** The existing calls are untouched. Three new operations, and one new guarantee:
re-accommodation is atomic across the old legs *and* the new ones. `refund_disrupted` deliberately
ignores `FareClass.refundable`, unlike `cancel` — refundability prices the passenger's right to
change their mind and says nothing about the airline changing its. `Itinerary.MAX_CONNECT` is
relaxed exactly once per re-accommodated journey, because the connection window is a *sales* rule
and a passenger waiting overnight after a cancellation was not sold anything.

**Why this tier.** The ordering is the whole problem. Release the dead seats first and a passenger
whose alternative turns out to be full ends up with nothing; take the new seats first and they
transiently hold two, with a crash window that leaks one. The answer is the one the core already
uses for `hold`: lock the union of old and new legs in the same global flight-number order,
validate every new leg, then mutate everything inside one critical section — no rollback path,
and no deadlock against an ordinary connecting sale. The second half is a policy that starves
somebody: three disrupted passengers, two seats, and the priority order decides which fare class
does not fly.

Solution: [`extension_2_irregular_ops.py`](extension_2_irregular_ops.py)

## Extension 3 — Denied boarding: replacing first-come-first-served *(Staff)*

**Ask.** Eight passengers are checked in for six seats — exactly the outcome overbooking exists to
produce. Today whoever scans last is denied and gets 200% of their fare. Revenue management points
out that the last two to arrive are usually the connecting full-fare passengers, and that a
volunteer would have sold the seat back for a voucher. Make the gate bump the right person.

**Requirements.**
1. A `BumpPolicy` strategy chosen before boarding: volunteers first (cheapest bid first), then
   lowest fare tier, then latest arrival.
2. Passengers may volunteer a price while boarding is open; a volunteer whose seat is never needed
   flies and is paid nothing.
3. The physical cabin is still the only thing that can refuse anyone, and the PNR state machine is
   still the only thing that writes `denied_boarding`.
4. An accepted volunteer is paid their bid; an involuntary denial is paid the statutory 200%.
5. A flight that is not oversold must behave exactly as it does today — no deferral, no cost.
6. Show the number: the same flight, the same arrivals, under the old rule and the new one.

**Contract delta.** `board(locator, flight_no)` is untouched for a gate with no controller.
`GateController.board` returns `"boarded"` or `"deferred"` — a state the old contract could not
express. `denied_boarding_compensation` still returns the statutory amount and still raises for a
passenger who was not denied; the auction price is read through `GateController.compensation`
instead, because making a legally fixed number configurable is the one thing that method must not
allow.

**The tension.** The contract promises that "boarding is first-come-first-served where the flight
is oversold". That clause promises a *procedure*, and it is the cheapest procedure to implement for
exactly one reason: FCFS can be decided incrementally, from one number — how many seats are left.
Every rule anyone actually wants needs the whole contender set, which does not exist until the gate
closes. So two requirements conflict outright: **board people as they arrive**, and **deny boarding
to the right person**. Boarding nobody until the gate closes satisfies (b) and empties the jet
bridge for forty minutes. Boarding everyone and offloading a seated passenger satisfies (a) and is
worse than the problem.

The resolution is to split the cabin. With `capacity` seats and `contested = checked_in - capacity`
oversold, the first `capacity - contested` arrivals board instantly and are *guaranteed*; everyone
after that is deferred into a contender pool the policy resolves at gate close. Only the passengers
who could genuinely have lost a seat wait, and the number who wait is bounded by `2 * contested`.
The renegotiated clause reads: *boarding is first-come-first-served for the first
`capacity - contested` arrivals, who are guaranteed a seat the moment they board; the remaining
seats are allocated by `BumpPolicy` among everyone still contending when the gate closes.*
`contested` is a snapshot taken when boarding opens and is never recomputed upward, because that
would retroactively un-guarantee somebody already sitting down — a late check-in therefore lands in
the contender pool by construction, which is what the approximation costs.

The policy deliberately does **not** decide who is denied. It decides the order in which contenders
meet the aircraft; the winners board first, the losers walk into the same `CabinInventory.board()`
capacity check and are refused by it exactly as before. A policy that wrote the denial itself would
be a second place where the physical-capacity invariant lives.

Solution: [`extension_3_denied_boarding.py`](extension_3_denied_boarding.py)
