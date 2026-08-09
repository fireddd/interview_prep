# Food Delivery (Swiggy)

> Coordinate three independent parties — a customer, a kitchen, and a courier — around a single
> order, and put a believable number on when the food arrives.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/food-delivery)

## Problem

Design the order-orchestration core of a food delivery platform. A customer browses a restaurant,
builds a cart, and places an order. The restaurant accepts it and starts cooking. Somewhere in
parallel, a courier is assigned, rides to the restaurant, waits if the food is not ready, picks
up, and delivers. The customer watches a status bar and a countdown the whole time.

What makes this harder than ride sharing — the obvious cousin — is that there are three parties
and two independent clocks. The kitchen's timeline is driven by queue depth and dish complexity;
the courier's timeline is driven by distance and traffic. Those two clocks have to be joined at
the handover, and the ETA the customer sees is not their sum but their overlap: the courier rides
while the food cooks, so the promise is roughly `max(prep, pickup) + delivery`. Getting that
wrong in either direction is expensive — over-promise and you are late, under-promise and the
courier idles at the counter, which is the single largest source of wasted courier time in the
industry.

The second hard piece is courier assignment. One order per courier is simple and gives the best
per-order speed, but the unit economics only work at scale if a courier carries two or three
orders whose pickups and dropoffs happen to line up. That is batching, and it is a bounded-detour
heuristic: accept the second order only if the extra distance it adds to the existing route is
under some threshold. Batching must be a policy you can turn off per city, per hour, or per
product tier, which means it belongs behind an interface rather than inside the dispatcher.

## Requirements

### Functional

1. A restaurant publishes a menu of items with prices and prep times, and can stop accepting
   orders.
2. A customer places an order as a set of (item, quantity) lines against one restaurant;
   unknown items and closed restaurants are rejected with specific errors.
3. Confirming an order produces an itemised ETA split into prep, pickup and delivery legs.
4. Prep time is a function of the current kitchen queue depth, not a fixed per-item constant.
5. A pluggable assigner picks a courier; at minimum nearest-idle and detour-bounded batching
   must both be supported without changing the service.
6. Courier capacity is enforced: a full bag never receives another order.
7. The order advances PLACED to CONFIRMED to PREPARING to READY to PICKED_UP to DELIVERED, with
   cancellation legal only before pickup, and every other transition rejected.
8. Delivery and cancellation return capacity to the courier and decrement the kitchen queue.
9. Lifecycle events fan out to subscribers: a customer tracking feed and a kitchen dashboard.

### Non-functional

Assignment must be fast enough to run on every order placement and every courier state change;
in this model it is a scan of the courier pool, which is correct for one city zone and would be
replaced by a spatial index at scale. State transitions and courier capacity are shared mutable
state and must be serialised. The clock is injected so ETAs and elapsed times are reproducible.
Reads (order status polling) dominate writes by orders of magnitude.

### Out of scope

Payments, refunds, and courier payouts. Menu search, ranking, and recommendations. Real routing
and traffic — travel time is straight-line distance over an assumed speed, and a `RoutingService`
would slot in behind `Courier.travel_minutes`. Live courier GPS streaming. Multi-restaurant carts.
Ratings, tips, and support tickets. Persistence and crash recovery.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Location` | Immutable lat/lng with a cheap distance function. |
| `MenuItem` | Immutable catalogue entry: price and nominal prep time. |
| `OrderLine` | An item plus quantity, with a computed subtotal. |
| `Restaurant` | Menu ownership, order acceptance, and queue-aware prep estimation. |
| `Courier` | Location, capacity, current load, and travel-time computation. |
| `CourierStatus` | Closed set of courier availability states. |
| `Order` | The unit of work: lines, destination, state, courier, promised ETA. |
| `OrderState` | Closed set of order lifecycle states. |
| `EtaBreakdown` | Immutable three-leg estimate whose total models the prep/ride overlap. |
| `EtaEstimator` | Interface: produce an ETA for an order and an optional courier. |
| `DistanceBasedEta` | Baseline estimator from menu prep time and straight-line travel. |
| `BufferedEta` | Decorates any estimator with a padding factor and a flat buffer. |
| `CourierAssigner` | Interface: choose a courier for an order. |
| `NearestIdleAssigner` | One order per courier, closest to the kitchen wins. |
| `BatchingAssigner` | Detour-bounded batching onto a courier already carrying an order. |
| `OrderObserver` | Protocol for lifecycle subscribers. |
| `TrackingFeed` | Observer rendering the customer-facing status timeline. |
| `RestaurantDashboard` | Observer driving the kitchen tablet and maintaining `kitchen_load`. |
| `DeliveryService` | Facade joining the three sides and enforcing the lifecycle. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `place_order(customer_id, restaurant, cart, to) -> Order`
- **Caller must** supply a cart of `(item_id, quantity)` lines against **one** restaurant.
- **Guarantees** the order is priced from the menu at placement time and lands in `PLACED`. No
  courier is held and the kitchen queue is not yet touched — placing an order commits no capacity
  on either side of the marketplace.
- **Raises** `RestaurantClosedError`, and `ItemUnavailableError` naming the offending item. These
  are deliberately distinct: one is retryable later, the other never is. The order is not created
  in either case.

### `confirm(order) -> EtaBreakdown`
The restaurant accepting. This is where the promise is made.
- **Guarantees** the returned three-leg breakdown (prep, pickup, delivery) is the number the
  service will be judged against, and it is stamped onto the order — later calls do not re-quote.
- **Guarantees** prep time reflects the **current kitchen queue depth**, not the menu's nominal
  constant. The same cart confirmed at 3pm and at 8pm gets different, correct answers.
- **Honest weakness:** `total_minutes` assumes the courier ride to the restaurant fully overlaps
  the cooking. Confirm before a courier exists — which is the normal case — and the promise is
  optimistic by however long assignment is delayed.

### `assign_courier(order) -> Courier`
- **Caller must** call it at any point from `PLACED` through `READY`. Assignment is deliberately
  **not** a state: assigning late is a legitimate strategy and the contract does not forbid it.
- **Guarantees** the returned courier had capacity at the moment of return and that capacity is
  **already consumed**. Two concurrent calls can never both receive the last free slot on the
  same courier, whether the policy in force is one-order-per-courier or batching.
- **Guarantees** the choice respects whatever capacity and detour policy is configured; the
  caller does not get to see or influence it.
- **Raises** `NoCourierAvailableError`. The order is unchanged and the call is retryable — this
  means "no supply right now", not "this order is dead".

### `start_preparing(order)` / `mark_ready(order)` / `pick_up(order)` / `deliver(order) -> float`
The lifecycle, in that order.
- **Caller must** follow the sequence. `pick_up` additionally requires a courier to be assigned.
- `deliver` **guarantees** the courier's slot and the kitchen's queue slot are both released, and
  returns minutes elapsed since **placement** — the number to compare against the promise, which
  is why it is returned rather than logged.
- **Raises** `IllegalOrderTransitionError` on any out-of-order call, leaving the order exactly as
  it was; `NoCourierAvailableError` from `pick_up` if nobody was ever assigned. A double
  `deliver` raises rather than double-releasing capacity, and that is the point of the table.

### `cancel(order, reason) -> None`
- **Guarantees** legal only before pickup, and that capacity on both sides is returned. After
  pickup the food is in a bag on a bike and cancellation is a refund problem, not a state change.
- **Raises** `IllegalOrderTransitionError` once the order is `PICKED_UP` or `DELIVERED`.

### `subscribe(observer)` / `set_assigner(assigner)` / `register_courier(courier)`
Lifecycle events are delivered **synchronously, in order, on the calling thread**, before the
triggering call returns. This matters more here than it looks: the live kitchen-queue depth that
drives every ETA is maintained by a subscriber, so an observer that throws leaves that counter
drifted and every subsequent ETA from that restaurant wrong. `set_assigner` takes effect on the
next assignment.

### Read-only views
`orders` is a **snapshot** of the order registry. Order objects handed back are live and mutate
underneath a caller holding them; read `state` once and act on that value rather than re-reading
it mid-decision.

## Design evolution

### V1 — one linear pipeline of states

An order walks a straight line: PLACED, CONFIRMED, ASSIGNED, PREPARING, READY, PICKED_UP,
DELIVERED, each step checking the previous one.

**What breaks.** ASSIGNED is not a stage. A courier may be found before the restaurant accepts or
not until the bag is on the counter, and one courier carrying two orders is "assigned" to a
PREPARING order and a READY one at the same time.

### V2 — the lifecycle as a table, assignment as a fact

`_LEGAL` maps each state to its successors, and `order.courier` is a plain field fillable any time
up to READY. `pick_up` checks the transition *first*, so a PLACED order reports the lifecycle
violation rather than a misleading "no courier".

**What breaks.** The promised ETA. Adding prep time to travel time over-promises every order,
because the courier rides to the kitchen *while* the food cooks. And prep is no menu constant: the
same biryani is 18 minutes at a quiet kitchen and half an hour behind nine tickets.

### V3 — an ETA with parts, fed by real queue depth

`EtaBreakdown` keeps prep, pickup and delivery separate and totals them as
`max(prep, pickup) + delivery`. Kitchen time is the slowest dish plus backlog past
`parallel_stations`, with `kitchen_load` kept honest by the dashboard.

**What breaks.** Nearest-idle-courier is one order per courier: best delivery time, worst cost.
Batching a second order touches the courier's `active_orders` and the order's `courier` at once —
and two orders confirming together both see the one free seat.

### V4 — assignment as a swappable policy, applied atomically

`CourierAssigner` ranks; `DeliveryService` commits. `BatchingAssigner` scores the extra kilometres
an order adds to a route and falls back when nothing is under `max_detour_km`. The append, the
status flip and `order.courier` all happen inside one lock.

**What it costs.** That lock spans every courier and order and is held across the assigner's
scoring, so a heuristic walking the fleet serialises the marketplace. And `BatchingAssigner` needs
the order registry for detours, so unlike a pure ranker it reaches into service state.

## Design patterns

**Strategy** on `CourierAssigner` is the centrepiece. `DeliveryService.assign_courier` calls
`assign` and knows nothing about distance, detour or capacity policy, so switching a city from
single-order dispatch to batching is a constructor change. `EtaEstimator` is the second strategy
axis, and it is the one that gets replaced most often in reality — the interface is what lets a
gradient-boosted model land without touching the order lifecycle.

**Decorator** is how `BufferedEta` adds padding. It wraps any `EtaEstimator` rather than
subclassing `DistanceBasedEta`, so buffering composes with whatever estimator is underneath —
including the future ML one — and the padding policy is tunable per city without a class per
combination.

**State machine** is the `_LEGAL` table plus `Order.transition_to` and `Order.can_transition`.
Keeping it as data makes one thing obvious that prose does not: courier assignment is *not* a
state. An order can be assigned while CONFIRMED, PREPARING or READY, so assignment is an
orthogonal fact, and modelling it as a state would double the state count for no gain.

**Observer** decouples the service from the two very different consumers of the same events.
`TrackingFeed` renders customer copy; `RestaurantDashboard` fires kitchen tickets and — the
interesting part — maintains `kitchen_load`, so queue depth is derived from the event stream
rather than being a field somebody has to remember to increment.

**Facade** is `DeliveryService`. It sequences the three sides and owns the lock; it does not
compute prep time (the restaurant does), travel time (the courier does), ETAs (the estimator
does), or assignment (the assigner does).

## Key decisions and trade-offs

I chose to **model the ETA as three legs with an overlap rule** rather than as a single number,
because the customer app needs to show "preparing" and "on the way" separately and because a
missed promise has to be attributable to one side of the marketplace. The trade-off is that
`EtaBreakdown.total_minutes` encodes a modelling assumption — that pickup and prep fully overlap
— which is optimistic when the courier is assigned late. I would flip to an explicit
`assigned_at` term the moment we start assigning couriers after the kitchen has already started.

I chose to **derive prep time from live queue depth** (`Restaurant.prep_minutes` reads
`kitchen_load`) instead of trusting the per-item `prep_minutes` constant. A menu constant is
right at 3pm and catastrophically wrong at 8pm, and every late-delivery post-mortem in this
domain bottoms out in kitchen backlog. The cost is that ETA now depends on mutable shared state,
so the estimate is only as good as the dashboard's bookkeeping — which is exactly why that
bookkeeping lives in an observer on the event stream rather than being sprinkled through the
service.

I chose a **greedy detour heuristic for batching** over solving the assignment problem properly.
`BatchingAssigner` compares the courier's current direct route against the route via the new
order and accepts if the delta is under a threshold. It is O(couriers) per order and explainable
to an ops team. A proper formulation is a vehicle-routing problem with time windows, which is
NP-hard and needs a solver running over a batching window of thirty seconds or so; I would flip
when order density is high enough that greedy leaves obvious money on the table, and the seam for
that is already the `CourierAssigner` interface.

I chose **capacity as a simple integer with a list of order ids** rather than modelling a route
with ordered stops. It answers "can this courier take another order" in O(1) and keeps the demo
readable. It cannot answer "what is the optimal stop order", which is the next thing you would
need; the honest thing to say in the room is that a `Route` object holding an ordered list of
`Stop`s is the refactor, and that `BatchingAssigner._detour_km` is where it would land.

I chose to **make assignment independent of order state**. Assigning a courier at PLACED, at
CONFIRMED or at READY are all legal, because in reality the marketplace assigns as late as it can
get away with — an early assignment locks up supply while the food is still raw. Encoding
assignment as a state would have made that flexibility impossible to express.

## Concurrency and failure modes

The contended state is courier capacity. Two orders confirmed at the same instant can both see a
courier with one free slot; `DeliveryService.assign_courier` therefore runs selection and mutation
under one `RLock` acquisition, so the assigner never observes a courier that another thread is
mid-way through filling. Order state transitions are not individually locked because each order is
touched by one restaurant and one courier and the transition table makes a lost update visible
rather than silent — a double `deliver` raises rather than corrupting.

`kitchen_load` is maintained by an observer, which makes it eventually consistent with the true
queue: if a subscriber throws, the counter drifts and every subsequent ETA from that restaurant is
wrong. That is a real hazard of the Observer pattern here, and the mitigation is to make the
dashboard's handler total and idempotent, and to reconcile the counter periodically from the set
of orders actually in CONFIRMED or PREPARING.

What still breaks: a crash between `assign_courier` and the courier acknowledging leaves the
order holding a courier who never got the ping, and capacity leaks until a timeout reaper runs. A
courier who goes offline mid-delivery strands the order — there is no reassignment path here, and
a production system needs one that transitions the order back to READY and re-enters assignment.
Clock skew between the restaurant tablet and the server makes "ready at" unreliable, which is why
the service timestamps everything from its own injected clock rather than trusting the event
payload. And `_emit` is synchronous, so a slow observer stalls the dispatch path; the fix is a
bounded queue per subscriber.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two orders confirmed in the same instant against one courier who has a single
> free bag slot. Selection and capacity mutation must be one critical section — and batching makes
> it worse, because the detour check reads the courier's current load, so a stale read produces a
> route that was never feasible.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- An order carries lines, a destination and a state; a courier is assigned and the order reaches delivered.
- Order states and courier states are enums with a transition table, not string fields and booleans.

### Senior — expected
- Courier selection and the capacity decrement happen under one lock, so a full bag never takes another order.
- Assignment is orthogonal to order state — assignable at CONFIRMED, PREPARING or READY — because late assignment is the correct marketplace behaviour, not a bug.
- Prep time is derived from live kitchen queue depth, not the menu constant; the ETA is three legs with an explicit overlap rule, not a sum.
- Delivery and cancellation both return capacity to the courier and the kitchen; a double `deliver` raises rather than releasing twice.

### Staff — differentiators
- Names the ETA overlap assumption as an assumption, and says what breaks it (a courier assigned after the kitchen has started).
- Says batching is a bounded-detour heuristic standing in for a vehicle-routing problem, and where a `Route` of ordered stops would land when greedy stops paying.
- Notices that queue depth maintained by an observer is eventually consistent, so a dropped event silently poisons every subsequent ETA — and proposes reconciliation from orders actually in flight.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Adding prep time and travel time to get the ETA. It is the first thing most candidates write and
it is wrong by ten minutes on every order, because the courier is riding while the food cooks.
Saying "these overlap" out loud is a cheap, strong signal.

Treating prep time as a constant on the menu item. It makes the design look clean and it removes
the only interesting dynamic in the problem. Kitchen load is the variable that matters.

Modelling courier assignment as an order state. It looks natural, then you discover that an order
can be ASSIGNED and PREPARING at the same time, and you end up with a product state machine of a
dozen entries. Keep the two axes separate.

Building batching as an `if batching_enabled` branch inside the dispatcher. Batching is the thing
the interviewer will ask you to change — per city, per hour, per tier — and a branch means editing
the dispatcher every time.

Forgetting to release capacity on cancellation. Delivery is the path everyone tests; cancellation
is the path that leaks couriers in production until nobody can be assigned.

Letting the customer's cart span two restaurants without saying anything. It is a legitimate
scope cut, but state it — silently assuming one restaurant per order is the kind of narrowing the
interviewer is watching for you to make explicitly.

## Follow-up questions

1. **How do you handle a courier going offline mid-delivery?** Add a transition from PICKED_UP
   back to READY (a "handback"), re-enter assignment, and penalise the courier's reliability
   score. The reassignment path is genuinely missing from this design and worth naming.
2. **How would you batch across a time window instead of greedily?** Hold orders for N seconds in
   a pending pool and run the assigner over the batch rather than per order. That is a new
   `CourierAssigner` implementation plus a scheduler; the interface does not change, which is the
   point.
3. **How do you keep the promised ETA honest as conditions change?** Re-estimate on every state
   change and publish the delta through the observer channel, but only move the customer-visible
   number when the change exceeds a threshold — a countdown that jitters reads as broken.
4. **How would you prioritise a courier who is already waiting at that restaurant?** Add a term to
   the assigner scoring for couriers whose current location is the pickup location. It is a
   strategy change, not a structural one.
5. **How do you support scheduled orders?** Store the order with a target delivery time and inject
   it into the kitchen queue at `target - prep - travel`. Do not reserve a courier in advance;
   holding supply for a future order is how you starve the current hour.
6. **What changes for a multi-restaurant cart?** `Order` splits into a `Cart` with one `Order` per
   restaurant sharing a delivery address, and batching becomes mandatory rather than an
   optimisation. This is the one follow-up that forces a real remodelling.
7. **How do you detect a restaurant systematically under-reporting prep time?** Compare promised
   prep against observed READY timestamps per restaurant and feed a per-restaurant correction
   factor into the estimator — which is exactly the shape of `BufferedEta`, parameterised.
8. **How would you scale assignment beyond one zone?** Index couriers by grid cell as in the ride
   sharing problem and scan only the cells around the restaurant. The assigner interface already
   takes an iterable of candidates, so the change is in who supplies it.

## Complexity

Placing an order is O(L) in the number of cart lines. Confirmation and ETA estimation are O(L)
for the prep floor and O(1) for travel. `NearestIdleAssigner` is O(C) over the courier pool.
`BatchingAssigner` is O(C * K) where K is a courier's active-order count — bounded by capacity, so
effectively O(C) — and it computes the detour twice per candidate, which is an easy fix if C ever
gets large. All state transitions are O(1). Delivery and cancellation are O(K) for the list
removal. Space is O(R * M + C + O) for restaurants with menus, couriers and live orders.

## Run it

```bash
python3 problems/food-delivery/solution.py
```

The demo places an order, shows the three-leg ETA and the prep/pickup overlap, delivers it inside
the promise, then switches to the batching assigner and watches two nearby orders land on one
courier before capacity closes the batch. It then shows kitchen backlog stretching the prep
estimate, the buffered estimator padding the promise, and finally rejects a pickup before READY,
an order from a closed restaurant, and an item that is not on the menu.
