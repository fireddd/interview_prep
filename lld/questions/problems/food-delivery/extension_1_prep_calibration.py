"""Extension 1 (SDE-1) — Per-restaurant prep-time calibration.

Every restaurant on the platform tells you how long a dish takes, and some of them are lying.
Not maliciously — a kitchen that says fifteen minutes and reliably takes twenty-three is just
optimistic about itself — but the customer is quoted our number, not theirs, and we eat the
one-star review. So learn the correction factor per restaurant from what actually happens and
apply it to the promise.

This is a decorator on `EtaEstimator` that is *also* an `OrderObserver`: it plugs into two seams
that already exist and edits nothing. Follow-up 7 in the README describes it as "exactly the shape
of `BufferedEta`, parameterised", and that is the tell — if you found yourself adding a
`correction` field to `Restaurant` or a branch inside `confirm`, the seam was not being used.

Client contract delta: none. `confirm` still returns a three-leg `EtaBreakdown`, still stamps it
once, still reflects live queue depth. The prep leg simply stops being wrong for the same
restaurant twice.

    python3 problems/food-delivery/extension_1_prep_calibration.py
"""
from __future__ import annotations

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
    """Seconds under test control, so 'observed prep time' is a decision and not a stopwatch."""

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance_minutes(self, minutes: float) -> None:
        self._t += minutes * 60.0


class PrepCalibratingEta(EtaEstimator):
    """Decorator + observer: scales the prep leg by a learned per-restaurant factor.

    Composition, so it wraps any estimator — the distance baseline today, a gradient-boosted
    model next quarter — and the learning is an exponentially weighted mean, which is the cheapest
    thing that forgets old behaviour when a kitchen hires a second chef.

    The clamp is not decoration. One catering order that sat for two hours would otherwise teach
    the model that this restaurant is six times slower than it claims, and every customer after
    that gets an absurd quote. Bounding the factor is what makes an online learner safe to leave
    unattended.
    """

    def __init__(
        self,
        inner: EtaEstimator,
        alpha: float = 0.5,
        clamp: tuple[float, float] = (0.5, 2.0),
    ) -> None:
        self._inner = inner
        self.alpha = alpha
        self.clamp = clamp
        self._factor: dict[str, float] = {}
        self._confirmed_at: dict[str, float] = {}
        self._claimed_prep: dict[str, float] = {}
        self.samples: list[tuple[str, float]] = []
        self._clock_source: FakeClock | None = None

    def bind_clock(self, clock: FakeClock) -> None:
        self._clock_source = clock

    def factor_for(self, restaurant_id: str) -> float:
        return self._factor.get(restaurant_id, 1.0)

    # -- EtaEstimator -------------------------------------------------------

    def estimate(self, order: Order, courier: Courier | None) -> EtaBreakdown:
        base = self._inner.estimate(order, courier)
        # Remember what the restaurant *claimed*, uncorrected — that is what we learn against.
        self._claimed_prep[order.order_id] = base.prep_minutes
        factor = self.factor_for(order.restaurant.restaurant_id)
        return EtaBreakdown(
            round(base.prep_minutes * factor, 1), base.pickup_minutes, base.delivery_minutes
        )

    # -- OrderObserver ------------------------------------------------------

    def on_order_event(self, order: Order, event: str) -> None:
        assert self._clock_source is not None, "call bind_clock before subscribing"
        now = self._clock_source.now()
        if event == "CONFIRMED":
            self._confirmed_at[order.order_id] = now
        elif event == "READY":
            self._record(order, now)

    def _record(self, order: Order, ready_at: float) -> None:
        started = self._confirmed_at.pop(order.order_id, None)
        claimed = self._claimed_prep.pop(order.order_id, None)
        if started is None or not claimed:
            return
        observed_minutes = (ready_at - started) / 60.0
        ratio = observed_minutes / claimed
        rid = order.restaurant.restaurant_id
        blended = (1 - self.alpha) * self.factor_for(rid) + self.alpha * ratio
        low, high = self.clamp
        self._factor[rid] = round(min(high, max(low, blended)), 4)
        self.samples.append((rid, round(ratio, 3)))


def main() -> None:
    clock = FakeClock()
    calibrator = PrepCalibratingEta(DistanceBasedEta(), alpha=0.5)
    calibrator.bind_clock(clock)

    service = DeliveryService(NearestIdleAssigner(), calibrator, clock.now)
    service.subscribe(calibrator)  # same object, the other seam
    service.register_courier(Courier("c1", "Ravi", Location(12.9700, 77.5930)))

    slow = Restaurant("slow", "Slow Wok", Location(12.9716, 77.5946))
    slow.add_item(MenuItem("w1", "Wok Noodles", 200.0, prep_minutes=10))
    honest = Restaurant("honest", "Punctual Dosa", Location(12.9718, 77.5948))
    honest.add_item(MenuItem("d1", "Masala Dosa", 120.0, prep_minutes=10))
    home = Location(12.9600, 77.5900)

    def cook(restaurant: Restaurant, item: str, real_minutes: float) -> Order:
        order = service.place_order("cust", restaurant, [(item, 1)], home)
        service.confirm(order)
        service.start_preparing(order)
        clock.advance_minutes(real_minutes)
        service.mark_ready(order)
        return order

    first = service.place_order("cust", slow, [("w1", 1)], home)
    naive = service.confirm(first)
    assert naive.prep_minutes == 10.0, naive.prep_minutes
    print(f"cold start: Slow Wok quoted at its claimed {naive.prep_minutes} min prep")
    service.start_preparing(first)
    clock.advance_minutes(15.0)
    service.mark_ready(first)

    # Slow Wok claims 10 and takes 15, every single time. Punctual Dosa is exactly what it says.
    for _ in range(3):
        cook(slow, "w1", 15.0)
        cook(honest, "d1", 10.0)

    slow_factor = calibrator.factor_for("slow")
    honest_factor = calibrator.factor_for("honest")
    assert 1.4 <= slow_factor <= 1.5, slow_factor
    assert honest_factor == 1.0, honest_factor
    assert [r for rid, r in calibrator.samples if rid == "slow"] == [1.5, 1.5, 1.5, 1.5]
    print(f"after 4 orders each: Slow Wok factor {slow_factor}, Punctual Dosa {honest_factor} "
          "— learning is per restaurant, not global")

    calibrated = service.confirm(service.place_order("cust", slow, [("w1", 1)], home))
    assert calibrated.prep_minutes == round(10.0 * slow_factor, 1), calibrated.prep_minutes
    assert calibrated.prep_minutes > 14.0, calibrated.prep_minutes
    print(f"next Slow Wok order promises {calibrated.prep_minutes} min prep, not 10.0")

    dosa = service.confirm(service.place_order("cust", honest, [("d1", 1)], home))
    assert dosa.prep_minutes == 10.0, dosa.prep_minutes
    print(f"Punctual Dosa still promises {dosa.prep_minutes} min — no penalty for being honest")

    # One pathological order must not poison every quote that follows: the clamp holds.
    cook(slow, "w1", 300.0)  # a five-hour catering job billed as a 10-minute wok
    assert calibrator.samples[-1] == ("slow", 30.0), calibrator.samples[-1]
    assert calibrator.factor_for("slow") == 2.0, calibrator.factor_for("slow")
    poisoned = service.confirm(service.place_order("cust", slow, [("w1", 1)], home))
    assert poisoned.prep_minutes == 20.0, poisoned.prep_minutes
    print(f"a 30x outlier arrives; factor clamps at {calibrator.clamp[1]} and the quote stops at "
          f"{poisoned.prep_minutes} min instead of running away")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
