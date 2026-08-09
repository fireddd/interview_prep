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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
