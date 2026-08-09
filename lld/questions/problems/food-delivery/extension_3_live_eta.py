"""Extension 3 (Staff) — The promise vs the truth: a live ETA that does not jitter.

The contract says two things that cannot both stay true.

  (a) `confirm` stamps an ETA onto the order and "later calls do not re-quote". That number is what
      the customer sees, what support argues about, and what a refund is computed from. Its value
      comes from being immutable.
  (b) Assignment is deliberately not a lifecycle state, because assigning a courier late is correct
      marketplace behaviour. And `EtaBreakdown.total_minutes` assumes the courier's ride to the
      kitchen fully overlaps the cooking — an assumption the README flags as an honest weakness. The
      later assignment happens, the less of the ride overlaps, and the more optimistic the frozen
      promise becomes.

So the system is architected to make the promise wrong, and then forbidden from correcting it.

THE TENSION, and the resolution. You cannot fix this by re-quoting: a countdown that keeps sliding
outward is worse than a late delivery, because it tells the customer the number was never real.
Nor can you leave it alone: at minute twenty the app is showing an arrival time we already know is
fifteen minutes wrong. The resolution is to stop pretending there is one number and name two:

  COMMITTED — frozen at `confirm`, exactly as today. Never moves. This is the accountable number:
      refunds, ops SLAs, and the restaurant's on-time score are all computed against it.
  LIVE — recomputed on every lifecycle event from the work actually remaining. This is what the
      app renders.

and then to make the gap between them a first-class event rather than a silent drift: when LIVE
exceeds COMMITTED by more than `breach_minutes`, a breach is raised **once**, for ops or an
automatic credit. We do not repair the promise; we report that we broke it.

The approximation, stated: LIVE is published only when the predicted *arrival time* moves by at
least `publish_threshold_minutes`. A countdown ticking down is not news; an arrival time moving is.
This deliberately hides sub-threshold error from the customer, and the demo asserts the cost — a
whole delivery publishes two numbers, not seven.

The second half is the fix to the overlap assumption itself. `RemainingWorkEta` overlaps the ride
with the prep time *left*, not the prep time quoted. Without it the live number does not merely lag,
it is wrong in the other direction: it re-cooks food that is already cooked, and the demo asserts
both the wrong number and the right one so the difference is not a matter of opinion.

Client contract delta:
  - `confirm` and `order.promised_eta_minutes` are UNCHANGED and still immutable. That is load
    bearing: everything downstream that treats the promise as a constant keeps working.
  - NEW, weaker guarantee alongside it: the published live ETA is accurate to the model's inputs at
    publication time and is stale by at most `publish_threshold_minutes` of predicted arrival time.
    It is explicitly *not* the number the business is judged on.
  - NEW event: at most one `PromiseBreach` per order, raised the first time LIVE exceeds COMMITTED
    by `breach_minutes`. At most one, because a breach is a fact about an order, not a stream.
  - The live estimate is only as good as the courier location feed. With no pings between
    assignment and pickup, the pickup leg goes stale — the demo feeds pings explicitly rather than
    hiding that dependency.

    python3 problems/food-delivery/extension_3_live_eta.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    Courier,
    DeliveryService,
    DistanceBasedEta,
    EtaBreakdown,
    EtaEstimator,
    Location,
    MenuItem,
    NearestIdleAssigner,
    Order,
    Restaurant,
)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance_to_minute(self, minute: float) -> None:
        assert minute * 60.0 >= self._t, "the clock is monotonic"
        self._t = minute * 60.0


class RemainingWorkEta(EtaEstimator):
    """Decorator + observer: replaces the prep leg with the prep time actually left.

    This is the whole correction to the overlap assumption. `DistanceBasedEta` answers "how long
    would this order take from scratch", which is the right question at confirm and the wrong
    question at every moment after PREPARING begins.
    """

    def __init__(self, inner: EtaEstimator, clock: FakeClock) -> None:
        self._inner = inner
        self._clock = clock
        self._started_at: dict[str, float] = {}

    def estimate(self, order: Order, courier: Courier | None) -> EtaBreakdown:
        base = self._inner.estimate(order, courier)
        started = self._started_at.get(order.order_id)
        if started is None:
            return base  # not in the oven yet: the full prep is still ahead
        elapsed = (self._clock.now() - started) / 60.0
        return EtaBreakdown(
            round(max(0.0, base.prep_minutes - elapsed), 1),
            base.pickup_minutes,
            base.delivery_minutes,
        )

    def on_order_event(self, order: Order, event: str) -> None:
        if event == "PREPARING":
            self._started_at[order.order_id] = self._clock.now()


@dataclass(frozen=True, slots=True)
class PromiseBreach:
    order_id: str
    committed_minutes: float
    live_minutes: float
    at_minute: float

    @property
    def overrun_minutes(self) -> float:
        return round(self.live_minutes - self.committed_minutes, 1)


class PromiseLedger:
    """Observer holding the two numbers apart, and the publication policy between them.

    LIVE is expressed as minutes-from-confirm-to-arrival so it is directly comparable to COMMITTED;
    the app would render `live - elapsed` as the countdown. Comparing a countdown to a total is the
    mistake that makes this class look unnecessary.
    """

    def __init__(
        self,
        estimator: EtaEstimator,
        clock: FakeClock,
        publish_threshold_minutes: float = 2.0,
        breach_minutes: float = 5.0,
    ) -> None:
        self._estimator = estimator
        self._clock = clock
        self.publish_threshold_minutes = publish_threshold_minutes
        self.breach_minutes = breach_minutes
        self.committed: dict[str, float] = {}
        self._confirmed_at: dict[str, float] = {}
        self.published: dict[str, list[tuple[float, float]]] = {}
        self.breaches: list[PromiseBreach] = []
        self._breached: set[str] = set()

    def live_total(self, order: Order) -> float:
        """Predicted minutes from confirm to arrival, using the work that is actually left."""
        confirmed = self._confirmed_at.get(order.order_id, self._clock.now())
        elapsed = (self._clock.now() - confirmed) / 60.0
        remaining = self._estimator.estimate(order, order.courier).total_minutes
        return round(elapsed + remaining, 1)

    def on_order_event(self, order: Order, event: str) -> None:
        oid = order.order_id
        if event == "CONFIRMED":
            self._confirmed_at[oid] = self._clock.now()
            return  # the promise is stamped *after* this event fires; pick it up on the next one
        # Terminal states have no remaining work to predict, and an estimator asked anyway will
        # cheerfully quote the courier's ride back to the kitchen.
        if event in {"DELIVERED", "CANCELLED"}:
            return
        if order.promised_eta_minutes is None:
            return
        self.committed.setdefault(oid, order.promised_eta_minutes)
        live = self.live_total(order)
        series = self.published.setdefault(oid, [])
        minute = round(self._clock.now() / 60.0, 1)
        if not series or abs(live - series[-1][1]) >= self.publish_threshold_minutes:
            series.append((minute, live))
        if live - self.committed[oid] > self.breach_minutes and oid not in self._breached:
            self._breached.add(oid)
            self.breaches.append(PromiseBreach(oid, self.committed[oid], live, minute))

    def series(self, order: Order) -> list[float]:
        return [eta for _, eta in self.published.get(order.order_id, [])]


def main() -> None:
    clock = FakeClock()

    kitchen = Restaurant("r1", "Biryani House", Location(12.9716, 77.5946))
    kitchen.add_item(MenuItem("m1", "Dum Biryani", 320.0, prep_minutes=25))
    home = Location(12.9536, 77.5946)  # 2.0 km from the kitchen -> a 6.0 min ride at 20 kmph

    honest_eta = RemainingWorkEta(DistanceBasedEta(), clock)
    honest = PromiseLedger(honest_eta, clock, publish_threshold_minutes=2.0, breach_minutes=5.0)
    # The control: the same ledger fed by the unmodified estimator, i.e. what you get if you make
    # the number live but leave the overlap assumption in place.
    naive = PromiseLedger(DistanceBasedEta(), clock, publish_threshold_minutes=2.0,
                          breach_minutes=5.0)

    service = DeliveryService(NearestIdleAssigner(), DistanceBasedEta(), clock.now)
    service.subscribe(honest_eta)  # must see PREPARING before either ledger estimates
    service.subscribe(honest)
    service.subscribe(naive)

    # A courier 6.67 km away: a 20-minute ride to the kitchen. Nobody is closer.
    ravi = Courier("c1", "Ravi", Location(13.0317, 77.5946))
    service.register_courier(ravi)

    order = service.place_order("cust-1", kitchen, [("m1", 1)], home)
    committed = service.confirm(order)
    assert committed.total_minutes == 31.0, committed
    assert order.promised_eta_minutes == 31.0
    print(f"minute 0  COMMITTED {order.promised_eta_minutes} min "
          f"(prep {committed.prep_minutes} | pickup {committed.pickup_minutes} "
          f"| drop {committed.delivery_minutes})")

    service.start_preparing(order)
    assert honest.series(order) == [31.0], honest.series(order)
    assert honest.breaches == []

    # Minute 20: no courier was free until now. Twenty of the twenty-five prep minutes are gone,
    # so almost none of the twenty-minute ride overlaps the cooking any more.
    clock.advance_to_minute(20.0)
    service.assign_courier(order)
    assert order.courier is ravi

    # Ground truth: food ready at minute 25, courier arrives at 20 + 20 = 40, drops 6 min later.
    truth = 46.0
    assert honest.live_total(order) == truth, honest.live_total(order)
    assert naive.live_total(order) == 51.0, naive.live_total(order)
    print(f"minute 20 courier assigned. LIVE {honest.live_total(order)} min (true arrival), "
          f"naive estimator says {naive.live_total(order)} — it re-cooks 20 minutes of finished "
          "biryani")
    assert naive.live_total(order) != truth, "the overlap assumption is not a rounding error"

    assert len(honest.breaches) == 1, honest.breaches
    breach = honest.breaches[0]
    assert breach.committed_minutes == 31.0 and breach.live_minutes == 46.0
    assert breach.overrun_minutes == 15.0 and breach.at_minute == 20.0
    assert order.promised_eta_minutes == 31.0, "the committed promise is immutable, on purpose"
    print(f"          breach raised once: {breach.overrun_minutes} min over the "
          f"{breach.committed_minutes} min promise — reported, not repaired")

    # Minute 30: a location ping. The courier is 10 minutes out, the food has been ready for five.
    # The countdown moved (16 min left, not 26) but the *arrival time* did not, so nothing is
    # published. This is the jitter rule earning its keep.
    clock.advance_to_minute(30.0)
    ravi.location = Location(13.0016, 77.5946)  # 3.33 km -> 10.0 min
    service.mark_ready(order)
    assert honest.live_total(order) == truth, honest.live_total(order)
    assert honest.series(order) == [31.0, 46.0], honest.series(order)
    print(f"minute 30 ping: arrival still {truth} min -> nothing published "
          f"(countdown moved 26 -> 16, arrival did not)")

    clock.advance_to_minute(40.0)
    service.pick_up(order)  # courier is at the kitchen; the pickup leg collapses to zero
    assert honest.live_total(order) == truth, honest.live_total(order)
    clock.advance_to_minute(46.0)
    elapsed = service.deliver(order)
    assert elapsed == 46.0, elapsed

    # The whole point, in three assertions.
    assert honest.series(order) == [31.0, 46.0], honest.series(order)
    assert honest.series(order)[-1] == elapsed, "the last published number was the truth"
    assert len(naive.series(order)) > len(honest.series(order)), naive.series(order)
    assert naive.series(order)[-1] != elapsed, naive.series(order)
    print(f"minute 46 delivered. honest published {honest.series(order)} across seven lifecycle "
          f"events; naive published {naive.series(order)}")
    print(f"          committed {honest.committed[order.order_id]} | actual {elapsed} | "
          f"breaches {len(honest.breaches)}")

    # And the sub-threshold error we chose to hide is bounded by construction: every published
    # value differs from its predecessor by at least the threshold, so the customer is never shown
    # a number that wobbles by less than that.
    series = honest.series(order)
    jumps = [round(abs(b - a), 1) for a, b in zip(series, series[1:])]
    assert all(j >= honest.publish_threshold_minutes for j in jumps), jumps
    print(f"          published jumps {jumps}, all >= the {honest.publish_threshold_minutes} min "
          "threshold — the approximation is bounded, not hoped for")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
