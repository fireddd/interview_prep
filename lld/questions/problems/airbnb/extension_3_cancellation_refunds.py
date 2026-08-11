"""Extension 3 (Staff) — Cancellation windows that do not pay the host twice.

The ask is ordinary: hosts want a cancellation policy (free until seven days out, 50% inside
that, nothing inside 48 hours). The trouble is that it collides with a guarantee the base design
already makes.

**The tension.** Two requirements are both right and cannot both hold:

  (a) `cancel` releases the dates *immediately* — "the dates return to the pool". Idle inventory
      is the one thing a marketplace cannot afford, and holding cancelled nights off the market
      until the refund window closes would waste the best-selling dates of the year.
  (b) The cancellation fee exists to compensate the host for nights they can no longer sell.

If a guest forfeits 50% and the released nights are then resold, the host is paid twice for the
same night and the guest paid for a bed someone else slept in. That is not a rounding error; it is
the single most complained-about behaviour in every marketplace that has shipped this feature.

**The resolution.** Keep (a) absolutely — inventory is released the instant `cancel` returns — and
weaken (b) from "a fee" to "a fee ceiling". The retained amount becomes *provisional*: it is an
upper bound on what the host keeps, drawn down night by night as the released nights resell. The
guarantee `cancel` now makes is:

    refunded_now is final and irrevocable. retained is a ceiling, not a charge: every cancelled
    night that resells refunds the guest whatever that night actually recovered, up to that
    night's share. A settlement is final only when every cancelled night has either resold or
    elapsed. refunded + retained == paid, always, at every intermediate state.

The two alternatives, and why not:

  * *Withhold the nights until the fee window closes.* Preserves (b) exactly, and it makes the
    engine refuse bookings for dates it is holding empty on the off-chance. This is inventory
    destruction in exchange for accounting simplicity.
  * *Make the fee final at cancel time.* One number, one call, no ledger — and the host is paid
    twice whenever the dates resell, which on a desirable listing is most of the time.

Client contract delta, stated plainly:

  * `cancel(booking_id, today)` takes the **business date** and returns a `Settlement` instead of
    a `Booking`. It has to: the injected clock is monotonic (correctly, for TTLs) and cannot
    answer "how many days before arrival is it". This mirrors `night_audit(business_date)` in the
    hotel problem — calendar questions take a calendar argument.
  * The returned number is not final. Callers that display "refunded X" must display
    `settlement.final` alongside it, or poll `settlement(booking_id)`.
  * `confirm` gains a side effect: confirming a booking can refund money to a *different*,
    already-cancelled guest. Nothing else in the system moves.

    python3 problems/airbnb/extension_3_cancellation_refunds.py
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

from solution import (
    Booking,
    BookingService,
    BookingState,
    DateRange,
    Listing,
    WeekendSurgePricing,
)

# ---------------------------------------------------------------------------
# Policy seam
# ---------------------------------------------------------------------------


class CancellationPolicy(ABC):
    """What fraction of the money the guest gets back at cancellation time."""

    @abstractmethod
    def refund_cents(self, booking: Booking, days_before_arrival: int) -> int: ...


class TieredRefund(CancellationPolicy):
    """Sliding scale by days before arrival, coarsest tier last.

    Expressed as (days_before, refunded_fraction) so a host switching from "flexible" to "strict"
    is a different tuple, not a different code path.
    """

    def __init__(self, tiers: Sequence[tuple[int, float]] = ((7, 1.0), (2, 0.5), (0, 0.0))) -> None:
        self._tiers = tuple(sorted(tiers, reverse=True))

    def refund_cents(self, booking: Booking, days_before_arrival: int) -> int:
        for threshold, fraction in self._tiers:
            if days_before_arrival >= threshold:
                return round(booking.quote_cents * fraction)
        return 0


# ---------------------------------------------------------------------------
# The provisional settlement
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Settlement:
    """What the guest has been given back so far, and what is still in play."""

    booking_id: str
    listing_id: str
    paid_cents: int
    refunded_cents: int
    retained_cents: int
    open_nights: dict[date, int] = field(default_factory=dict)  # night -> retained share

    @property
    def final(self) -> bool:
        return not self.open_nights

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        state = "final" if self.final else f"provisional, {len(self.open_nights)} nights open"
        return (
            f"{self.booking_id}: paid {self.paid_cents}, refunded {self.refunded_cents}, "
            f"retained {self.retained_cents} ({state})"
        )


def _split_evenly(total: int, nights: Sequence[date]) -> dict[date, int]:
    """Whole-cent split with the remainder on the earliest nights, so shares sum to `total`."""
    base, remainder = divmod(total, len(nights))
    return {night: base + (1 if idx < remainder else 0) for idx, night in enumerate(nights)}


class ResaleAwareBookingService(BookingService):
    """`BookingService` plus a cancellation ledger.

    Subclassing rather than wrapping because both overridden methods (`cancel`, `confirm`) are
    ones the base already owns; a wrapper would have to re-expose the whole facade to add a side
    effect to two calls.
    """

    def __init__(self, *args: object, policy: CancellationPolicy | None = None, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._policy = policy or TieredRefund()
        self._ledger: dict[str, Settlement] = {}

    # -- overridden lifecycle ---------------------------------------------

    def cancel(self, booking_id: str, today: date) -> Settlement:  # type: ignore[override]
        """Release the dates now; settle the money over time.

        The signature deliberately breaks the base class's: substituting this service where a
        plain `BookingService` is expected will fail loudly at the call site rather than quietly
        refunding against a monotonic timestamp.
        """
        with self._registry_lock:
            booking = self._bookings[booking_id]
            nights = list(booking.window.nights_iter())
        super().cancel(booking_id)  # inventory is back on the market before any money moves

        days_before = (booking.window.start - today).days
        refunded = self._policy.refund_cents(booking, days_before)
        retained = booking.quote_cents - refunded
        settlement = Settlement(
            booking_id=booking_id,
            listing_id=booking.listing_id,
            paid_cents=booking.quote_cents,
            refunded_cents=refunded,
            retained_cents=retained,
            open_nights=_split_evenly(retained, nights) if retained else {},
        )
        # Nights already in the past can never resell, so they are settled on arrival.
        for night in list(settlement.open_nights):
            if night < today:
                del settlement.open_nights[night]
        self._ledger[booking_id] = settlement
        return settlement

    def confirm(self, booking_id: str) -> Booking:
        """Confirming a booking can refund a stranger.

        Only *confirmed* stays draw down a retained fee. A hold is not revenue — it may expire —
        and refunding against one would hand money back for a night that then goes unsold.
        """
        booking = super().confirm(booking_id)
        self._credit_resale(booking)
        return booking

    # -- the ledger --------------------------------------------------------

    def settlement(self, booking_id: str) -> Settlement:
        return self._ledger[booking_id]

    def close_elapsed(self, today: date) -> list[Settlement]:
        """Nights that have arrived can no longer resell; whatever is still retained is final."""
        closed = []
        for settlement in self._ledger.values():
            if settlement.final:
                continue
            for night in [n for n in settlement.open_nights if n < today]:
                del settlement.open_nights[night]
            if settlement.final:
                closed.append(settlement)
        return closed

    def _credit_resale(self, booking: Booking) -> None:
        nightly = booking.quote_cents // booking.window.nights
        for settlement in self._ledger.values():
            if settlement.final or settlement.listing_id != booking.listing_id:
                continue
            if settlement.booking_id == booking.booking_id:
                continue
            for night in list(settlement.open_nights):
                if not (booking.window.start <= night < booking.window.end):
                    continue
                share = settlement.open_nights.pop(night)
                # The host recovered `nightly` for this night. Refund the smaller of the two:
                # the guest never gets back more than they forfeited, and the host is never asked
                # to hand over money the resale did not bring in.
                credit = min(share, nightly)
                settlement.refunded_cents += credit
                settlement.retained_cents -= credit


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _conserves(settlement: Settlement) -> bool:
    return settlement.refunded_cents + settlement.retained_cents == settlement.paid_cents


def main() -> None:
    now = [1_000.0]
    service = ResaleAwareBookingService(
        pricing=WeekendSurgePricing(weekend_multiplier=1.0),  # flat 12000/night keeps the sums legible
        clock=lambda: now[0],
        hold_ttl=600.0,
        policy=TieredRefund(),
    )
    service.publish(Listing("L1", "host-ana", "Lisbon", sleeps=4, base_nightly_cents=12_000))

    stay = DateRange(date(2026, 6, 12), date(2026, 6, 16))  # 4 nights
    kim = service.hold("L1", "guest-kim", stay)
    service.confirm(kim.booking_id)
    assert kim.quote_cents == 48_000

    # Cancelling well outside the window is free, final, and leaves no ledger entry open.
    early = service.hold("L1", "guest-early", DateRange(date(2026, 9, 1), date(2026, 9, 3)))
    service.confirm(early.booking_id)
    free = service.cancel(early.booking_id, today=date(2026, 8, 1))
    print(f"free cancellation 31 days out -> {free}")
    assert free.refunded_cents == 24_000 and free.retained_cents == 0 and free.final

    # Inside the window: half back now, half provisional.
    settlement = service.cancel(kim.booking_id, today=date(2026, 6, 9))
    print(f"cancelled 3 days out    -> {settlement}")
    assert settlement.refunded_cents == 24_000 and settlement.retained_cents == 24_000
    assert not settlement.final and len(settlement.open_nights) == 4
    assert set(settlement.open_nights.values()) == {6_000}
    assert _conserves(settlement)

    # (a) holds absolutely: the dates are sellable the instant cancel returns.
    listing = service._require("L1")
    assert listing.calendar.is_free(stay)
    print("the whole week is back in search immediately — no fee window blocks inventory")

    # A hold is not revenue: it must not draw down the retained fee.
    squatter = service.hold("L1", "guest-squat", DateRange(date(2026, 6, 12), date(2026, 6, 14)))
    assert service.settlement(kim.booking_id).refunded_cents == 24_000
    now[0] += 601.0
    service._sweep_expired()
    assert squatter.state is BookingState.EXPIRED
    assert service.settlement(kim.booking_id).refunded_cents == 24_000
    print("an unconfirmed hold over the cancelled nights refunds nothing, then expires")

    # A real resale of two of the four nights draws down exactly those two shares.
    resale = service.hold("L1", "guest-lee", DateRange(date(2026, 6, 13), date(2026, 6, 15)))
    service.confirm(resale.booking_id)
    settlement = service.settlement(kim.booking_id)
    print(f"06-13..15 resold        -> {settlement}")
    assert settlement.refunded_cents == 36_000, settlement.refunded_cents
    assert settlement.retained_cents == 12_000
    assert sorted(settlement.open_nights) == [date(2026, 6, 12), date(2026, 6, 15)]
    assert _conserves(settlement)

    # The host is paid once per night: 24000 from the resale, and the guest's share of those two
    # nights came back rather than being kept on top of it.
    credited_back = settlement.refunded_cents - 24_000
    double_charge = 12_000 - credited_back  # retained share of the resold nights, minus what came back
    assert credited_back == 12_000 and double_charge == 0
    print(f"host revenue for 06-13 and 06-14: {resale.quote_cents} cents, not {resale.quote_cents + 12_000}")

    # A cheaper resale refunds only what it actually recovered.
    service.publish(Listing("L2", "host-bo", "Lisbon", sleeps=2, base_nightly_cents=12_000))
    mo = service.hold("L2", "guest-mo", DateRange(date(2026, 7, 1), date(2026, 7, 3)))
    service.confirm(mo.booking_id)
    cheap_settlement = service.cancel(mo.booking_id, today=date(2026, 6, 30))
    assert cheap_settlement.retained_cents == 24_000 and cheap_settlement.open_nights == {
        date(2026, 7, 1): 12_000,
        date(2026, 7, 2): 12_000,
    }
    fire_sale = service.hold("L2", "guest-nia", DateRange(date(2026, 7, 1), date(2026, 7, 3)))
    fire_sale.quote_cents = 9_000  # host dropped the price to move the dates: 4500/night
    service.confirm(fire_sale.booking_id)
    print(f"same nights resold at a discount -> {cheap_settlement}")
    assert cheap_settlement.refunded_cents == 9_000 and cheap_settlement.retained_cents == 15_000
    assert cheap_settlement.final, "resold nights are closed even when the recovery is partial"
    assert _conserves(cheap_settlement)
    # The host ends up whole exactly once: 15000 kept plus 9000 resold equals the original stay.
    assert cheap_settlement.retained_cents + fire_sale.quote_cents == mo.quote_cents == 24_000

    # Nights that arrive unsold close the settlement at the ceiling.
    closed = service.close_elapsed(today=date(2026, 6, 16))
    settlement = service.settlement(kim.booking_id)
    print(f"after 06-16 the stay has passed -> {settlement}")
    assert settlement in closed and settlement.final
    assert settlement.refunded_cents == 36_000 and settlement.retained_cents == 12_000
    assert _conserves(settlement)

    # Known hole, stated rather than hidden: the credit is granted at confirm, so a resale that
    # later cancels has already paid the first guest. Settling at check-in instead of at confirm
    # closes it, and this model has no check-in.
    service.cancel(resale.booking_id, today=date(2026, 6, 12))
    assert service.settlement(kim.booking_id).refunded_cents == 36_000
    print("known hole: a resale that itself cancels does not claw the credit back")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
