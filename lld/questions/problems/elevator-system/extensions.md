# Extensions — Elevator System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Express zones *(SDE-1)*

**Ask.** The building has split its shafts into groups. One car serves the lobby and floors 1–10,
the other serves the lobby and floors 11–20. Somebody on floor 15 presses *down*; the low-rise car
must not answer it, no matter how close it happens to be standing. Both cars still serve the lobby,
because that is where all the traffic comes from.

**Requirements.**
1. A hall call is only ever assigned to a car whose zone covers the landing it was placed from.
2. Zones compose with all three shipped policies — nearest-car, LOOK and destination dispatch —
   without either side learning about the other.
3. When a call declares a destination, prefer a car that serves both ends of the trip, but do not
   refuse to send a car when no single car covers both. A cross-zone journey is a sky-lobby
   transfer problem, not something a dispatcher fixes by leaving somebody standing.
4. A floor that belongs to no zone is a wiring bug. Fail at construction, not at runtime.
5. If every car whose zone covers a floor is out of service, the call is **parked and retried**,
   exactly as when the fleet is full. `NoCarAvailableError` keeps meaning *no car at all is in
   service*.

**Contract delta.** None. `request` still returns a `Passenger`, `press_inside` still bypasses
dispatch entirely — so a rider who boards the low-rise car and presses 15 is taken to 15, because
physically restricting a shaft is a building problem — and the errors are unchanged.

**Why this tier.** `DispatchStrategy` is already the seam, and `_serviceable` is already filtering
cars for maintenance mode. README follow-up 7 says it outright: this is a predicate change, not a
new concept. If you found yourself adding `serviceable_floors` to `ElevatorCar` or an
`if car.is_high_rise` inside `LookDispatch`, the seam was there and you did not use it.

Solution: [`extension_1_express_zones.py`](extension_1_express_zones.py)

## Extension 2 — Fire service mode *(Senior)*

**Ask.** The alarm sounds. Every car drops whatever it is doing, runs non-stop to the recall floor,
opens up and stays there. The landing buttons go dead and so do the cabin buttons — nobody should
be in a lift during a fire. Then a firefighter arrives, takes one named car, and drives it by hand
on cabin buttons only. Later somebody gives the all-clear.

**Requirements.**
1. `trigger_alarm()` is atomic: either every in-service car is re-targeted to the recall floor or
   none is. A half-applied recall — two cars redirected, the third still climbing towards a call
   placed a microsecond earlier — is the failure to design against.
2. Phase I is **non-stop**. A car carrying somebody to floor 10 must not open its doors at floor 10
   on the way down. Its own cabin calls are abandoned along with its hall calls.
3. Riders aboard are carried down and let out at the recall floor. Landing queues are cleared —
   they take the stairs.
4. Phase I ends when every car that is *in service* is standing at the recall floor. A car already
   withdrawn for maintenance must not hold the recall open.
5. Phase II releases exactly one car to cabin control. Every other button in the building stays
   dead until reset.
6. Parked calls are dropped, not held. Replaying them after the all-clear would send cars to
   landings that were evacuated an hour ago.

**Contract delta.** Substantial, and all of it deliberate:
- `request` raises a new `FireServiceActive` in any phase but normal. This is a *third* "no car"
  condition and is not `NoCarAvailableError`: the fleet is healthy, it is refusing you. The call is
  rejected rather than parked.
- `press_inside` raises too during Phase I — the one place the base contract's "cabin buttons never
  go through dispatch" is overridden. In Phase II it works again, for the released car only.
- `take_out_of_service`'s promise that nobody is stranded is kept *differently*: riders are carried
  to the recall floor instead of being put out wherever the car had reached.
- Evacuees do **not** appear in `delivered` and do not increment `stats.delivered`. They are in a
  new `evacuated` view. Nobody reached the floor they asked for, and recording an evacuation as a
  delivery would corrupt the only wait-time series the building has.

**Why this tier.** This is the first extension where composition stops being free, and noticing
that is the point. README follow-up 1 says fire service is *a state on the bank, not a strategy* —
a `DispatchStrategy` returning `None` for everything looks similar and is wrong three times over:
cars already holding calls keep serving them, `_assign` parks the suppressed calls and replays them
at the all-clear, and `press_inside` is documented to skip dispatch so cabin buttons stay live. The
bank offers no way to say "forget your stops" and should not — `take_out_of_service` is the only
stop-clearing path and it strands riders on a landing, which during a fire is exactly the wrong
thing to do with the people in the shaft. Both classes get subclassed, and the answer to "which
seam do I need" is the actual question being asked.

Solution: [`extension_2_fire_service.py`](extension_2_fire_service.py)

## Extension 3 — Starvation guard *(Staff)*

**Ask.** The README's own hard case: under continuous requests in one direction, a request for the
opposite direction must eventually be served. Build the pathological input first — you must be able
to *show* somebody starving before you are allowed to fix it — then decide what the system promises
afterwards, and say what it still cannot promise.

**Requirements.**
1. A deterministic traffic schedule under which a specific rider is never picked up, and whose wait
   grows with how long you run it. Growing with runtime is the signature; a large constant is not
   starvation.
2. Demonstrate that the fix does **not** belong in `DispatchStrategy`, by starving the same rider
   identically under all three shipped policies.
3. Every accepted hall call is eventually served, for some precise definition of "eventually" that
   you are willing to write into the contract.
4. Off-peak, the guard costs nothing measurable and leaves no residue on the cars.
5. State the throughput price in a number.

**Contract delta.**
- `request` gains a **liveness guarantee it did not have**: every accepted hall call is eventually
  served. The base contract promised only assignment-or-parking, which is a promise about the
  controller's bookkeeping and not about anybody being picked up.
- `request` still does not guarantee a wait bound, and the guard does not add one. Say this out
  loud, because "no starvation" is routinely heard as "bounded wait".
- `ElevatorCar.capacity` becomes controller-managed. While an aged call is outstanding its car
  advertises one seat fewer, and `free_space` reads `-1` for the single exchange where the held
  seat changes hands. `free_space` still means "seats a new rider may take"; it is no longer
  "physical capacity minus load".
- `take_out_of_service` finally does what the README already claims: the base bank re-dispatches
  the people who were aboard but silently drops the landing calls the withdrawn car had accepted,
  so a waiting rider whose car goes on jacks is never picked up at all.

**The tension.** README follow-up 2 answers the starvation question with "add an age term to the
dispatch cost". For this system that is the wrong seam, and the file proves it rather than
asserting it: the identical schedule starves the identical rider under nearest-car, LOOK **and**
destination dispatch. It has to. The starving call is *already assigned* to a car — correctly, by
every policy — and that car comes, stops at his floor, and opens its doors for his direction. He
does not fit. `_exchange` re-issues the call, the button lights again, and it repeats every twenty
ticks forever. Starvation here is a **boarding** failure downstream of dispatch, and no scoring
function, however aged, can reach it.

So the guard lives at the passenger exchange, where the reservation can actually be made: once a
landing call has waited past `deadline`, the car holding it gives up one seat until that rider is
aboard. And the promise has to be renegotiated honestly, because it cannot be a time bound — if
riders arrive faster than the fleet can move them, every queue grows without limit and "served
within N ticks" is a lie the first morning peak exposes. What is promised instead is **bounded
overtaking**: once a call is the oldest past `deadline`, at most `capacity - 1` further riders
board its car ahead of it and its car serves it within one sweep; aged calls are targeted strictly
oldest-first, so remaining wait is a function of how many calls are older than yours — a number
that only ever decreases — and never of how long the arrival stream continues. That is the
difference between "you are fourth in line" and "you are fourth in line and the line is being
refilled from the front".

Solution: [`extension_3_starvation_guard.py`](extension_3_starvation_guard.py)
