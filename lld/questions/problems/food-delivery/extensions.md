# Extensions — Food Delivery (Swiggy)

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Per-restaurant prep-time calibration *(SDE-1)*

**Ask.** Every restaurant tells us how long a dish takes and some of them are wrong in the same
direction every single day. A kitchen that says fifteen minutes and reliably takes twenty-three is
not lying, it is optimistic — but the customer is quoted *our* number, and we take the one-star
review. Learn the correction factor per restaurant from what actually happens, and apply it to the
promise.

**Requirements.**
1. Observe how long each restaurant really takes between confirmation and READY, and compare it to
   what it claimed.
2. Scale the prep leg of the ETA by a learned per-restaurant factor. Learning about one restaurant
   must not affect any other.
3. A restaurant that is honest must be quoted exactly what it claims — no blanket padding.
4. One pathological order (a five-hour catering job billed as a ten-minute wok) must not poison
   every quote that follows.
5. `Restaurant`, `Order` and `DeliveryService` must not change.

**Contract delta.** None. `confirm` still returns a three-leg `EtaBreakdown`, still stamps it once,
still reflects live queue depth. The prep leg simply stops being wrong for the same restaurant
twice.

**Why this tier.** `EtaEstimator` and `OrderObserver` are both already seams, and this is one class
plugged into both — the README itself calls it "exactly the shape of `BufferedEta`, parameterised".

Solution: [`extension_1_prep_calibration.py`](extension_1_prep_calibration.py)

## Extension 2 — Just-in-time dispatch *(Senior)*

**Ask.** `assign_courier` is legal any time from PLACED through READY, and the design is proud of
that — but nobody uses the freedom. Every caller assigns at confirm, so a courier is consumed at
minute zero for a biryani that will not exist until minute twenty-five, and stands in the kitchen
while a five-minute dosa three streets away goes unserved. Hold orders in a pending pool and release
each one at the moment the courier actually has to leave, bundling whatever else falls due at that
instant.

**Requirements.**
1. Each submitted order gets a release deadline derived from live prep time minus a travel margin.
   It must never be assigned later than that deadline, and never before it.
2. Orders falling due in the same flush are handed to the assigner in an order that lets co-located
   pickups batch.
3. An order cancelled or withdrawn while pending must consume no capacity and must never be
   assigned.
4. An order that falls due with no supply must be retried and then surfaced — a pending pool must
   not silently swallow work.
5. The hold is a bet on future supply, so cap it. Past the cap, dispatch anyway.
6. Capacity atomicity stays where it is. Do not touch `Courier` from the scheduler.

**Contract delta.** None for `DeliveryService` — every guarantee `assign_courier` makes is
unchanged and direct callers are unaffected. The new surface carries its own promises: `submit`
returns the deadline it will be released by, `tick` is the only thing that assigns, and a due order
with no supply ends in `unassigned` in its original state rather than disappearing.

**Why this tier.** It adds a lifecycle with an expiry alongside existing invariants, and the
interesting question is not the queue, it is what happens on each of the four ways a pending order
can stop being assignable — cancelled, already assigned, no supply, held too long.

Solution: [`extension_2_jit_dispatch.py`](extension_2_jit_dispatch.py)

## Extension 3 — The promise vs the truth *(Staff)*

**Ask.** At minute twenty the app is showing an arrival time we already know is fifteen minutes
wrong, because the courier was assigned late and the ETA was frozen at confirm. Support has the
transcripts. Make the customer-facing number honest — and tell us exactly what you are now promising
and what you are no longer promising, because the frozen number is what refunds are computed from.

**Requirements.**
1. The customer-facing ETA must reflect the work actually remaining at any point in the lifecycle,
   including a courier assigned after the kitchen has already started.
2. The number the business is accountable for must not move.
3. The displayed number must not jitter. A countdown that slides outward every thirty seconds is
   worse than a late delivery.
4. When the truth diverges from the promise beyond a threshold, someone must find out — once.
5. State the accuracy guarantee on the new number, including what it deliberately hides.

**Contract delta.** `confirm` and `order.promised_eta_minutes` are unchanged and still immutable —
that is load-bearing, since everything downstream treats the promise as a constant. Alongside it
sits a weaker, explicitly-labelled guarantee: the published live ETA is accurate to the model's
inputs at publication time and stale by at most the publication threshold of predicted arrival time,
and it is *not* the number the business is judged on. At most one breach event is raised per order.

**The tension.** Two contract clauses are in direct conflict. `confirm` promises the ETA is stamped
once and never re-quoted, which is exactly what makes it worth anything. But assignment is
deliberately not a lifecycle state — late assignment is correct marketplace behaviour — and
`total_minutes` assumes the courier's ride overlaps the cooking, so the later assignment happens the
more optimistic that frozen number becomes. The system is architected to make the promise wrong and
then forbidden from fixing it. Re-quoting destroys the promise's value; leaving it alone lies to the
customer. The resolution is to refuse the false choice: name two numbers, keep COMMITTED immutable
for accountability, publish LIVE for the app, and make the gap between them an event rather than a
silent drift. The approximation is the publication threshold — sub-threshold error is deliberately
hidden, and the demo asserts the bound rather than hoping for it. The overlap assumption itself is
fixed properly (overlap the ride with the prep time *left*, not the prep time quoted), with the
uncorrected estimator kept alongside as a control so the difference is a number, not an opinion.

Solution: [`extension_3_live_eta.py`](extension_3_live_eta.py)
