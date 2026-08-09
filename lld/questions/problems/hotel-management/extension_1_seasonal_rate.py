"""Extension 1 (SDE-1) — Seasonal rate with a graduated cancellation ladder.

Revenue management wants weekend and high-season nights to cost more, and it wants the
cancellation penalty to tighten as arrival approaches instead of the current all-or-nothing
choice between FLEX (free) and ADV (100%).

Both live entirely inside `RatePlan`. The seam is already the right shape for this: the plan is
handed the whole `Stay`, so it can price *per night* rather than `base * nights`, and it owns the
cancellation fee alongside the price, which is why a laddered penalty is a few lines and not a new
subsystem. Nothing in `HotelService`, `NightlyAllotment` or `RoomPool` changes — if you found
yourself adding a `is_weekend` branch to `hold`, the Strategy seam was not being used.

One rough edge worth noticing rather than fixing: `Reservation` stores only `rate_code`, not the
plan object, so `cancel(confirmation, today, rate=...)` makes the *caller* hand the plan back. Pass
the wrong plan and you get the wrong fee. The plan registry in `main` is the caller-side patch;
the real fix would be for the service to resolve `rate_code` itself, which is a core change.

Client contract delta: none. `hold(..., rate=SeasonalRate(...))` and
`cancel(..., rate=SeasonalRate(...))` already accept any `RatePlan`; totals and fees just get
more interesting.

    python3 problems/hotel-management/extension_1_seasonal_rate.py
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Sequence

from solution import (
    FlexibleRate,
    HotelService,
    RatePlan,
    RoomType,
    Stay,
    build_property,
)


class SeasonalRate(RatePlan):
    """Per-night pricing with weekend and high-season uplift, plus a cancellation ladder.

    Multipliers are integer percentages so the arithmetic stays in minor units — no float cents.
    A night that is both a weekend night and a peak night takes the *larger* uplift, not the
    product: uplifts are a floor on what the night is worth, not compounding surcharges.
    """

    #: (days before arrival at or above which this applies, percent of total charged)
    DEFAULT_LADDER: Sequence[tuple[int, int]] = ((14, 0), (7, 25), (1, 50), (0, 100))

    def __init__(
        self,
        base_cents: dict[RoomType, int] | None = None,
        peak_nights: Iterable[date] = (),
        weekend_pct: int = 125,
        peak_pct: int = 160,
        ladder: Sequence[tuple[int, int]] | None = None,
    ) -> None:
        self._base = dict(base_cents or FlexibleRate.BASE)
        self._peak = frozenset(peak_nights)
        self._weekend_pct = weekend_pct
        self._peak_pct = peak_pct
        self._ladder = tuple(ladder or self.DEFAULT_LADDER)

    @property
    def code(self) -> str:
        return "SEASON"

    def night_pct(self, night: date) -> int:
        """A night is named by the date you sleep on it, so Friday and Saturday are the
        weekend nights — Sunday departure is already excluded by `Stay` being half-open."""
        pct = 100
        if night.weekday() in (4, 5):
            pct = max(pct, self._weekend_pct)
        if night in self._peak:
            pct = max(pct, self._peak_pct)
        return pct

    def nightly_cents(self, room_type: RoomType, night: date) -> int:
        return self._base[room_type] * self.night_pct(night) // 100

    def total_cents(self, room_type: RoomType, stay: Stay) -> int:
        return sum(self.nightly_cents(room_type, night) for night in stay.night_dates())

    def cancellation_fee_cents(self, total_cents: int, days_before_arrival: int) -> int:
        for threshold, pct in self._ladder:
            if days_before_arrival >= threshold:
                return total_cents * pct // 100
        return total_cents  # arrived and cancelled after the fact: the whole stay


def main() -> None:
    new_year = {date(2025, 12, 31), date(2026, 1, 1)}
    season = SeasonalRate(peak_nights=new_year)
    hotel = HotelService(build_property(), default_rate=season, clock=lambda: 0.0)
    plans: dict[str, RatePlan] = {season.code: season, "FLEX": FlexibleRate()}

    # Fri 03-13, Sat 03-14 at 125%; Sun 03-15 at flat rate. Departure Monday is not sold.
    weekend = Stay(date(2026, 3, 13), date(2026, 3, 16))
    res = hotel.hold("guest-ana", RoomType.STANDARD, weekend)
    hotel.confirm(res.confirmation)
    assert res.rate_code == "SEASON"
    assert res.total_cents == 22_500 + 22_500 + 18_000 == 63_000, res.total_cents
    assert FlexibleRate().total_cents(RoomType.STANDARD, weekend) == 54_000
    print(f"{res.confirmation} Fri-Mon standard: SEASON {res.total_cents}c vs FLEX 54000c")

    # Peak beats weekend where they overlap; it does not compound with it.
    nye = Stay(date(2025, 12, 31), date(2026, 1, 2))
    assert season.night_pct(date(2025, 12, 31)) == 160          # Wednesday, peak only
    assert season.night_pct(date(2026, 1, 1)) == 160            # Thursday, peak only
    assert season.night_pct(date(2026, 3, 14)) == 125           # Saturday, not peak
    assert season.total_cents(RoomType.SUITE, nye) == 2 * (45_000 * 160 // 100) == 144_000
    print(f"NYE suite two nights: {season.total_cents(RoomType.SUITE, nye)}c (160%, not 125%*160%)")

    # A peak night that is also a Saturday takes 160%, not 200%.
    saturday_peak = SeasonalRate(peak_nights={date(2026, 3, 14)})
    assert saturday_peak.nightly_cents(RoomType.STANDARD, date(2026, 3, 14)) == 28_800

    # The ladder tightens as arrival approaches. Same booking, four cancellation dates.
    fees = {
        lead: season.cancellation_fee_cents(res.total_cents, lead)
        for lead in (30, 14, 10, 3, 0, -1)
    }
    assert fees == {30: 0, 14: 0, 10: 15_750, 3: 31_500, 0: 63_000, -1: 63_000}, fees
    print(f"cancellation ladder on {res.total_cents}c: {fees}")

    # Cancelling for real releases inventory and charges the ladder rate, not the default plan's.
    before = hotel.availability(RoomType.STANDARD, weekend)
    fee = hotel.cancel(res.confirmation, today=date(2026, 3, 3), rate=plans[res.rate_code])
    assert before == 2 and hotel.availability(RoomType.STANDARD, weekend) == 3
    assert fee == 15_750, fee
    print(f"cancelled 10 days out: fee {fee}c, standards back to {hotel.availability(RoomType.STANDARD, weekend)}")

    # Hand the wrong plan back and you get the wrong number — the caller owns rate_code lookup.
    other = hotel.hold("guest-bo", RoomType.STANDARD, weekend)
    hotel.confirm(other.confirmation)
    assert plans["FLEX"].cancellation_fee_cents(other.total_cents, 10) == 0
    assert plans[other.rate_code].cancellation_fee_cents(other.total_cents, 10) == 15_750
    print("same reservation, FLEX plan would have said 0c: resolve rate_code, do not guess")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
