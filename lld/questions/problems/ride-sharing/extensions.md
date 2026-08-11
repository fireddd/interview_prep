# Extensions — Ride Sharing (Uber)

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Airport FIFO queue *(SDE-1)*

**Ask.** Airport operations is complaining. At the terminal our nearest-car rule means a driver who
has waited ninety minutes in the holding lot loses the fare to a driver who just dropped off and is
still rolling past arrivals. Every airport in the world runs a first-in-first-out lot, and the
marshals want us to match that: inside the terminal geofence, the car that checked in first takes
the next trip. Everywhere else in the city, nothing changes.

**Requirements.**
1. Drivers check in to a terminal queue and are dispatched in check-in order while the pickup is
   inside the geofence.
2. Outside the geofence, matching behaves exactly as it does today — whatever policy is configured.
3. Re-checking in must not let a driver jump the queue, and a driver who rolls up to the curb
   without checking in must still be matchable, at the back.
4. The dispatcher must not learn what an airport is.

**Contract delta.** None. `assign` still returns an exclusively-held driver, still widens by rings,
still raises `NoDriverAvailableError`; only *which* car it picks changes, and only in the geofence.

**Why this tier.** `MatchingStrategy` is exactly this seam. A correct answer is one new class that
wraps another strategy, and zero lines changed in `RideService`.

Solution: [`extension_1_airport_queue.py`](extension_1_airport_queue.py)

## Extension 2 — Offer, accept, decline *(Senior)*

**Ask.** Today the system decides which driver gets the trip and the driver finds out afterwards.
Drivers hate it and it is not how dispatch works: the trip is *offered*, and the driver taps accept,
taps decline, or leaves the phone face-down on the passenger seat. Add that round trip. A driver
with an outstanding offer must be invisible to every other rider, and must come back into the pool
the moment the offer dies — a driver who ignores three offers cannot be parked out of the
marketplace.

**Requirements.**
1. `assign` offers the trip to the chosen driver and waits for accept, decline, or a timeout.
2. While an offer is outstanding the driver is exclusively held and cannot be offered to, or matched
   by, anyone else.
3. Decline, ignore, and timeout all release the hold at the driver's current location and move on to
   the next candidate; the refused driver is skipped for the rest of this assignment only.
4. An acceptance that arrives after the hold expired is rejected — by then the car may belong to
   somebody else.
5. If every reachable driver refuses, the trip is left exactly as it was found and is legal to retry.
   No car may be left held.

**Contract delta.** `assign` now returns on acceptance, not on reservation, so its latency includes
driver think-time. New guarantee: every hold either becomes an assignment or is released within the
offer timeout. `NoDriverAvailableError` gains a new cause (everyone declined) but keeps its old
meaning — "not yet", trip still `REQUESTED`.

**Why this tier.** It adds a lifecycle with an expiry on top of an existing compare-and-swap, and
every non-happy path is a compensating action. The interesting question is not the state machine,
it is: what exactly is released, when, and by whom, on each of the four ways an offer can die.

Solution: [`extension_2_driver_offers.py`](extension_2_driver_offers.py)

## Extension 3 — Starvation: the driver who is perpetually just-too-far *(Staff)*

**Ask.** A driver parks one ring out from a busy pickup and goes nine hours without a single trip.
They are online, they are in range, their rating is fine. Support has forty tickets like this. Fix
it — and tell us precisely what you are now promising drivers, and what it costs riders.

**Requirements.**
1. A driver who has gone longer than a configured interval without a dispatch must be able to win a
   trip they would otherwise never be offered.
2. The extra pickup distance a rider absorbs for this must be bounded by a number someone can argue
   about in a meeting, and the bound must hold on every dispatch, not on average.
3. The fix must not turn matching into a fleet scan, and must not exceed the `max_rings` budget the
   caller passed.
4. Whatever fairness computation is needed must not run on the request path.
5. State the new guarantee precisely, including the cases where it does not hold.

**Contract delta.** `max_rings` still bounds the search and there is still no fleet scan. But
"widens outward from the pickup, closest ring first" is spent: on a rescue request the whole ring
budget is evaluated in one pass, so a ring-2 car can win while a ring-1 car sits free. The new
promise is deliberately conditional — no driver goes longer than `starve_after_s` without a dispatch
*provided* a request arrives whose ring budget covers their cell and whose winner is within
`max_detour_km` of them.

**The tension.** The obvious answer — add a fairness term to `MatchingStrategy` — cannot work, and
seeing why is the whole problem. A strategy only ranks the candidates it is handed, and the
just-too-far driver is starving precisely because ring-1 always yields a match, so `assign` returns
before ring 2 is ever enumerated. They are not losing the ranking; they are not in the election.
Fairness therefore has to reach into candidate *generation*, which means giving up the
closest-ring-first ordering that keeps rider ETAs honest. The two requirements genuinely conflict.
The resolution is to spend the ordering, but only on requests where a background sweep says a
starving driver is actually reachable, and to cap the rider's cost at an explicit `max_detour_km`
that the demo asserts on every single dispatch. The guarantee is then stated with its condition
attached, because the unconditional version is false: a car parked where nobody hails cannot be
rescued by dispatch at any price, and the demo asserts that case stays broken rather than pretending
otherwise.

Solution: [`extension_3_starvation.py`](extension_3_starvation.py)
