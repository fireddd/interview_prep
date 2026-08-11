"""Extension 1 (SDE-1) — a cost-aware allocation policy plus a landed-cost estimator.

What it adds
------------
`FewestSplitsPolicy`, a third `AllocationPolicy` that prefers warehouses which can fill the
*whole* order alone, falling back to nearest-first among the ones that cannot. Splitting an
order across two sites means two parcels, two handling fees and two chances to be late, so a
slightly farther warehouse that ships one box beats a near one that ships two.

Alongside it, `ShipmentCoster` is a plain read-only helper that scores a finished
`Reservation`: a per-parcel handling fee plus a distance-weighted line cost. It reads the
reservation and the warehouse table, nothing else.

Client-contract delta
---------------------
None. `AllocationPolicy.order(candidates, warehouses) -> list[StockLevel]` is the existing
Strategy seam and `StockLedger.set_policy` is the existing injection point. Every method on
`StockLedger` keeps its exact signature and semantics; the only observable change is *which*
warehouses appear in `Reservation.allocations`, which was never promised to be stable. Callers
that never call `set_policy` see identical behaviour to before.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    WAREHOUSES,
    AllocationPolicy,
    FakeClock,
    MostStockFirstPolicy,
    NearestFirstPolicy,
    Reservation,
    StockLedger,
    StockLevel,
    Warehouse,
)


class FewestSplitsPolicy(AllocationPolicy):
    """Prefer a single-parcel shipment; break ties by distance.

    The policy cannot see the requested quantity — `order` only receives the candidate levels —
    so it is constructed with the quantity it is optimising for. That is deliberate: the ledger
    hands the policy an ordering problem, not an allocation problem, and keeping it that way
    means the policy can never oversell or double-count. A stale `target` degrades to
    nearest-first, which is a safe default rather than a bug.
    """

    def __init__(self, target: int, warehouses: Sequence[Warehouse] | None = None) -> None:
        self.target = target
        self._fallback = NearestFirstPolicy()

    def order(self, candidates: Sequence[StockLevel], warehouses: dict[str, Warehouse]) -> list[StockLevel]:
        nearest = self._fallback.order(candidates, warehouses)
        # Stable partition: whole-order fillers first (still in distance order), then the rest.
        return sorted(nearest, key=lambda lvl: 0 if lvl.available >= self.target else 1)


@dataclass(frozen=True, slots=True)
class ShipmentCost:
    parcels: int
    handling: int
    freight: int

    @property
    def total(self) -> int:
        return self.handling + self.freight


class ShipmentCoster:
    """Scores a reservation. Pure read-only composition over `Reservation` + `Warehouse`."""

    def __init__(self, warehouses: Sequence[Warehouse], parcel_fee: int = 40, per_unit_per_rank: int = 3) -> None:
        self._warehouses = {w.code: w for w in warehouses}
        self._parcel_fee = parcel_fee
        self._per_unit_per_rank = per_unit_per_rank

    def cost(self, reservation: Reservation) -> ShipmentCost:
        parcels = len(reservation.allocations)
        freight = sum(
            a.quantity * self._warehouses[a.warehouse].distance_rank * self._per_unit_per_rank
            for a in reservation.allocations
        )
        return ShipmentCost(parcels=parcels, handling=parcels * self._parcel_fee, freight=freight)


def _fresh_ledger() -> StockLedger:
    ledger = StockLedger(WAREHOUSES, policy=NearestFirstPolicy(), clock=FakeClock())
    for code, qty in (("BLR", 5), ("DEL", 20), ("MUM", 8)):
        ledger.stock_item("KEYBOARD", code)
        ledger.receive("KEYBOARD", code, qty, reference=f"PO-{code}")
    return ledger


def main() -> None:
    coster = ShipmentCoster(WAREHOUSES)

    # --- baseline: nearest-first splits 9 units across two warehouses -------
    near = _fresh_ledger()
    res_near = near.reserve("KEYBOARD", 9, reference="ORDER-N")
    plan_near = [(a.warehouse, a.quantity) for a in res_near.allocations]
    assert plan_near == [("BLR", 5), ("DEL", 4)], plan_near
    cost_near = coster.cost(res_near)
    assert cost_near.parcels == 2, cost_near
    assert cost_near.handling == 80, cost_near
    assert cost_near.freight == 5 * 1 * 3 + 4 * 2 * 3, cost_near  # 15 + 24
    assert cost_near.total == 119, cost_near
    print(f"nearest-first: {plan_near} -> {cost_near.parcels} parcels, cost {cost_near.total}")

    # --- fewest-splits picks the one site that can do it alone --------------
    single = _fresh_ledger()
    single.set_policy(FewestSplitsPolicy(target=9))
    res_single = single.reserve("KEYBOARD", 9, reference="ORDER-S")
    plan_single = [(a.warehouse, a.quantity) for a in res_single.allocations]
    assert plan_single == [("DEL", 9)], plan_single
    cost_single = coster.cost(res_single)
    assert cost_single.parcels == 1, cost_single
    assert cost_single.total == 40 + 9 * 2 * 3, cost_single  # 40 + 54
    assert cost_single.total == 94, cost_single
    assert cost_single.total < cost_near.total, (cost_single, cost_near)
    print(f"fewest-splits: {plan_single} -> {cost_single.parcels} parcel, cost {cost_single.total}")

    # --- when nobody can fill it alone, degrade to nearest-first exactly ----
    big = _fresh_ledger()
    big.set_policy(FewestSplitsPolicy(target=30))
    res_big = big.reserve("KEYBOARD", 30, reference="ORDER-BIG")
    plan_big = [(a.warehouse, a.quantity) for a in res_big.allocations]
    assert plan_big == [("BLR", 5), ("DEL", 20), ("MUM", 5)], plan_big
    assert coster.cost(res_big).parcels == 3, coster.cost(res_big)
    print(f"no single filler for 30: falls back to distance order {plan_big}")

    # --- small order: the nearest warehouse can fill it, so nothing changes -
    small = _fresh_ledger()
    small.set_policy(FewestSplitsPolicy(target=3))
    res_small = small.reserve("KEYBOARD", 3, reference="ORDER-XS")
    assert [(a.warehouse, a.quantity) for a in res_small.allocations] == [("BLR", 3)], res_small.allocations
    assert coster.cost(res_small).total == 40 + 3 * 1 * 3, coster.cost(res_small)
    print(f"3 units: BLR fills alone, cost {coster.cost(res_small).total}")

    # --- the policy is only an ordering; invariants are still the ledger's --
    guarded = _fresh_ledger()
    guarded.set_policy(FewestSplitsPolicy(target=100))
    try:
        guarded.reserve("KEYBOARD", 100, reference="ORDER-GREEDY")
        raise AssertionError("policy must not be able to oversell")
    except Exception as exc:  # InsufficientStockError, raised before ordering ever runs
        assert "requested 100" in str(exc), exc
        print(f"oversell still blocked by the ledger, not the policy: {exc}")

    # --- and the pre-existing policies are untouched -------------------------
    other = _fresh_ledger()
    other.set_policy(MostStockFirstPolicy())
    assert [(a.warehouse, a.quantity) for a in other.reserve("KEYBOARD", 9, "ORDER-M").allocations] == [("DEL", 9)]
    assert other.available("KEYBOARD") == 33 - 9, other.available("KEYBOARD")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
