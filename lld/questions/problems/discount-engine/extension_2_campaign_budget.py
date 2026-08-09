"""Extension 2 (Senior) — Funded campaigns: a promotion with a finite pool of money.

Finance funds "20% off, up to 100.00 of margin give-away" and expects the engine to stop at 100.00
across *all* carts, not per cart. That is a different animal from `DiscountCap`: the cap is a
per-quote ceiling computed from the cart in front of you, while a campaign budget is shared,
mutable, cross-request state that two checkout threads can drain at the same time.

Three things this forces, none of which the base engine has:

1. **A lifecycle.** Pricing a cart is not spending money. A quote takes a *hold* on the pool;
   the order placement that follows either captures it or lets it expire. Without holds, two
   threads both price against a full pool and the campaign overspends; with holds that never
   expire, abandoned carts strand the budget forever.
2. **Atomicity, and the fact that the award depends on the reservation.** You cannot price first
   and reserve after: if only 4.00 is left, the correct award *is* 4.00, so the grant has to feed
   back into pricing. The loop here prices, reserves what it can, and re-prices against exactly
   what was granted. It terminates because ceilings only ever shrink, and the final pass is priced
   against the amount actually held — so `award <= hold` is guaranteed, not hoped for.
3. **A starvation policy, stated out loud.** This is first-come-first-served. One large cart can
   take the whole pool and the next customer sees nothing. Fair-share (cap each cart at
   `remaining / expected_carts`) is the alternative and is worse for the customer who is standing
   at the till. FCFS is chosen deliberately; the skip trail is what makes it explicable.

Composition, not surgery. `FundedPromotion` is a `Promotion` decorator that clamps its inner rule
to a ceiling — and it clamps on *both* calls the engine makes, so an exhausted campaign is also
ranked at its true remaining worth and does not beat a rival offer it can no longer pay for.
`BudgetedEngine` subclasses `DiscountEngine` for two reasons worth naming: `quote` has to become a
loop (a single pass cannot see the grant), and `_eligibility` is overridden so an exhausted campaign
says "campaign budget exhausted" instead of the base engine's misleading "no qualifying items" —
the skip trail is part of the contract, so a new skip reason has to be a real reason.

Client contract delta:
  * `quote(cart)` on a `BudgetedEngine` is **no longer a pure function of (cart, snapshot, clock)**
    — it now also reads the pools. It still reserves nothing; it is the price you would get if you
    checked out right now, which may already be stale.
  * New method `checkout(cart) -> Reservation`, which is the mutating one: it holds funds and the
    caller must `capture(...)` it or let it lapse. Everything the base `Quote` guarantees
    (exact per-line splits, cap, skip trail) still holds on `reservation.quote`.
  * New skip reason: `"campaign budget exhausted (<spent> of <funded> spent)"`.

    python3 problems/discount-engine/extension_2_campaign_budget.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, fields, replace
from decimal import Decimal
from itertools import count
from typing import Callable, Sequence

from solution import (
    Cart,
    CartLine,
    DiscountCap,
    DiscountEngine,
    FakeClock,
    Money,
    PercentageOff,
    PricingError,
    Promotion,
    Quote,
    StackingPolicy,
    apportion,
    sum_money,
)

_MAX_PASSES = 4


class BudgetError(PricingError):
    """A hold that was captured twice, released twice, or never existed."""


# The pool
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Hold:
    """An immutable snapshot of a claim on a pool. The pool owns the mutable record."""

    id: str
    promotion_id: str
    amount: Money
    expires_at: float


class CampaignBudget:
    """Funded money for one promotion: funded = spent + held + available, always, to the cent.

    Every method takes the lock for the whole read-modify-write. `available` is *not* a property
    a caller may cache — by the time it returns, another thread may have taken it. That is why
    `reserve_up_to` grants and reports in one step instead of offering a check-then-take.
    """

    _ids = count(1)

    def __init__(self, promotion_id: str, funded: Money, hold_seconds: float = 900.0) -> None:
        if funded.minor < 0:
            raise BudgetError(f"{promotion_id}: cannot fund a negative campaign")
        self.promotion_id = promotion_id
        self.funded = funded
        self.hold_seconds = hold_seconds
        self._zero = Money(0, funded.currency)
        self._spent = 0
        self._holds: dict[str, list] = {}  # id -> [minor, expires_at]
        self._lock = threading.Lock()

    # -- reads (snapshots; true only at the instant they return) --------------

    def available(self, now: float) -> Money:
        with self._lock:
            self._reclaim(now)
            return Money(self._available_locked(), self.funded.currency)

    def spent(self) -> Money:
        with self._lock:
            return Money(self._spent, self.funded.currency)

    def held(self) -> Money:
        with self._lock:
            return Money(sum(h[0] for h in self._holds.values()), self.funded.currency)

    def _available_locked(self) -> int:
        return self.funded.minor - self._spent - sum(h[0] for h in self._holds.values())

    def _reclaim(self, now: float) -> list[str]:
        lapsed = [hid for hid, h in self._holds.items() if h[1] <= now]
        for hid in lapsed:
            del self._holds[hid]
        return lapsed

    # -- writes ---------------------------------------------------------------

    def reclaim_expired(self, now: float) -> list[str]:
        """Abandoned carts give their money back. Called at the top of every checkout."""
        with self._lock:
            return self._reclaim(now)

    def reserve_up_to(self, hold: Hold | None, target: Money, now: float) -> Hold:
        """Top an existing hold up towards `target`, granting whatever is left. Never over-grants.

        Returns a hold for `min(target, held + available)`. A partial grant is the normal case
        under contention, not an error — the caller re-prices against what it actually got.
        """
        if target.currency != self.funded.currency:
            raise BudgetError(f"{self.promotion_id}: {target.currency} into a {self.funded.currency} pool")
        with self._lock:
            self._reclaim(now)
            expires = now + self.hold_seconds
            if hold is None:
                granted = max(0, min(target.minor, self._available_locked()))
                hid = f"{self.promotion_id}#{next(self._ids)}"
                self._holds[hid] = [granted, expires]
                return Hold(hid, self.promotion_id, Money(granted, self.funded.currency), expires)
            record = self._holds.get(hold.id)
            if record is None:  # it lapsed while we were pricing; take a fresh one
                granted = max(0, min(target.minor, self._available_locked()))
                self._holds[hold.id] = [granted, expires]
                return Hold(hold.id, self.promotion_id, Money(granted, self.funded.currency), expires)
            delta = target.minor - record[0]
            if delta > 0:
                record[0] += max(0, min(delta, self._available_locked()))
            else:
                record[0] = max(0, target.minor)  # shrinking always succeeds
            record[1] = expires
            return Hold(hold.id, self.promotion_id, Money(record[0], self.funded.currency), expires)

    def capture(self, hold: Hold) -> Money:
        """The order was placed. Held becomes spent, permanently."""
        with self._lock:
            record = self._holds.pop(hold.id, None)
            if record is None:
                raise BudgetError(f"{hold.id}: no such hold (already captured, released or expired)")
            self._spent += record[0]
            return Money(record[0], self.funded.currency)

    def release(self, hold: Hold) -> None:
        """The cart was abandoned deliberately. Idempotent, like `retire`."""
        with self._lock:
            self._holds.pop(hold.id, None)


# The promotion decorator
# -----------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class FundedPromotion(Promotion):
    """Clamps any promotion to a ceiling, apportioning the clamp over the rule's own line split.

    Scaling rather than dropping mirrors what the engine's `DiscountCap` already does when it
    binds, so a half-funded campaign behaves like a partially capped award: the price stays
    continuous and the per-line shares still sum exactly to the amount.
    """

    inner: Promotion
    ceiling: Money

    @classmethod
    def wrap(cls, inner: Promotion, ceiling: Money) -> FundedPromotion:
        carried = {f.name: getattr(inner, f.name) for f in fields(Promotion)}
        return cls(inner=inner, ceiling=ceiling, **carried)

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        raw = self.inner.compute(cart, base)
        total = sum_money(raw, cart.zero)
        if total <= self.ceiling:
            return raw
        return apportion(self.ceiling.clamped_to(total), [m.minor for m in raw])


# The engine
# -----------------------------------------------------------------------------


class _PricingPass(DiscountEngine):
    """A single deterministic pricing run with the campaigns already clamped.

    Exists only so `_eligibility` can name the real reason a campaign did not fire.
    """

    def __init__(self, exhausted: frozenset[str], **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._exhausted = exhausted

    def _eligibility(self, promo: Promotion, cart: Cart, now: float) -> str | None:
        reason = super()._eligibility(promo, cart, now)
        if reason is not None:
            return reason
        if promo.id in self._exhausted:
            return self._exhausted_reason(promo.id)
        return None

    _reasons: dict[str, str] = {}

    def _exhausted_reason(self, promotion_id: str) -> str:
        return self._reasons[promotion_id]


@dataclass(frozen=True, slots=True)
class Reservation:
    """A quote plus the money held to honour it. Capture it or let it lapse."""

    quote: Quote
    holds: tuple[Hold, ...]

    def hold_for(self, promotion_id: str) -> Money:
        for hold in self.holds:
            if hold.promotion_id == promotion_id:
                return hold.amount
        return Money(0, self.quote.cart.currency)


class BudgetedEngine(DiscountEngine):
    """`DiscountEngine` where named promotions draw from a shared pool.

    Subclassed rather than wrapped because `quote` genuinely changes shape — one pass cannot
    produce the right number when the right number depends on how much money is left.
    """

    def __init__(
        self,
        budgets: Sequence[CampaignBudget] = (),
        stacking: StackingPolicy | None = None,
        cap: DiscountCap | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        kwargs: dict[str, object] = {"stacking": stacking}
        if cap is not None:
            kwargs["cap"] = cap
        if clock is not None:
            kwargs["clock"] = clock
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._budgets = {b.promotion_id: b for b in budgets}

    def fund(self, budget: CampaignBudget) -> BudgetedEngine:
        self._budgets[budget.promotion_id] = budget
        return self

    def budget_for(self, promotion_id: str) -> CampaignBudget:
        return self._budgets[promotion_id]

    def _price(self, cart: Cart, ceilings: dict[str, Money]) -> Quote:
        exhausted = frozenset(pid for pid, c in ceilings.items() if not c.is_positive)
        reasons = {
            pid: f"campaign budget exhausted ({self._budgets[pid].spent()} of "
            f"{self._budgets[pid].funded} spent)"
            for pid in exhausted
        }
        engine = _PricingPass(
            exhausted, stacking=self._stacking, cap=self._cap, clock=self._clock
        )
        engine._reasons = reasons
        for promo in self.promotions:  # already in (-priority, id) order; re-sorted identically
            ceiling = ceilings.get(promo.id)
            engine.register(FundedPromotion.wrap(promo, ceiling) if ceiling is not None else promo)
        return engine.quote(cart)

    def quote(self, cart: Cart) -> Quote:
        """Read-only price: what this cart costs if nobody else is checking out. Reserves nothing."""
        now = self._clock()
        return self._price(cart, {pid: b.available(now) for pid, b in self._budgets.items()})

    def checkout(self, cart: Cart) -> Reservation:
        """Price and reserve atomically enough that the pool can never go negative.

        Ceilings only shrink across passes, so this converges; and the pass that is returned is
        always priced against ceilings the pool has already granted, which is what makes
        `award <= hold` an invariant rather than a race.
        """
        now = self._clock()
        for budget in self._budgets.values():
            budget.reclaim_expired(now)

        ceilings = {pid: b.available(now) for pid, b in self._budgets.items()}
        holds: dict[str, Hold] = {}
        quote = self._price(cart, ceilings)
        for _ in range(_MAX_PASSES):
            wants = {
                a.promotion_id: a.amount for a in quote.awards if a.promotion_id in self._budgets
            }
            settled = True
            for pid, budget in self._budgets.items():
                want = wants.get(pid, Money(0, cart.currency))
                current = holds.get(pid)
                if current is not None and current.amount == want:
                    continue
                hold = budget.reserve_up_to(current, want, now)
                holds[pid] = hold
                if hold.amount < want:  # someone else got there first
                    ceilings[pid] = hold.amount
                    settled = False
            if settled:
                break
            quote = self._price(cart, ceilings)
        else:
            # Did not settle in _MAX_PASSES (heavy contention). Price authoritatively against
            # exactly what is held: FundedPromotion cannot exceed those ceilings, so this pass is
            # always honourable, then shrink each hold to what it actually used.
            ceilings = {pid: h.amount for pid, h in holds.items()}
            quote = self._price(cart, ceilings)
            for pid, hold in list(holds.items()):
                award = next((a.amount for a in quote.awards if a.promotion_id == pid), None)
                holds[pid] = self._budgets[pid].reserve_up_to(
                    hold, award or Money(0, cart.currency), now
                )

        live = tuple(h for h in holds.values() if h.amount.is_positive)
        for hold in holds.values():
            if not hold.amount.is_positive:
                self._budgets[hold.promotion_id].release(hold)
        return Reservation(quote, live)

    def capture(self, reservation: Reservation) -> Money:
        """Order placed: every hold becomes spend. Returns what the campaigns actually paid."""
        total = Money(0, reservation.quote.cart.currency)
        for hold in reservation.holds:
            total = total + self._budgets[hold.promotion_id].capture(hold)
        return total


# Demo
# -----------------------------------------------------------------------------


def _cart(cart_id: str) -> Cart:
    return Cart(
        id=cart_id,
        lines=(
            CartLine("ESP-01", "Espresso beans 1kg", 2, Money(18_50), frozenset({"coffee"})),
            CartLine("MUG-07", "Ceramic mug", 4, Money(9_00), frozenset({"merch"})),
            CartLine("CRO-02", "Croissant", 6, Money(3_20), frozenset({"bakery"})),
        ),
    )


def main() -> None:
    clock = FakeClock()
    autumn = PercentageOff(id="autumn-20", label="Autumn 20% off", rate=Decimal("0.20"))
    pool = CampaignBudget("autumn-20", Money(100_00), hold_seconds=600.0)
    engine = BudgetedEngine(budgets=[pool], clock=clock)
    engine.register(autumn)

    cart = _cart("cart-1")
    # Cart is 92.20; 20% of each line, rounded per line: 740 + 720 + 384 = 1844.
    first = engine.checkout(cart)
    assert first.quote.subtotal == Money(92_20), first.quote.subtotal
    assert first.quote.discount_total == Money(18_44), first.quote.discount_total
    assert first.hold_for("autumn-20") == Money(18_44), first.hold_for("autumn-20")
    assert pool.available(clock()) == Money(81_56), pool.available(clock())
    assert pool.spent() == Money(0)  # held, not spent — pricing is not spending
    print(f"checkout 1: -{first.quote.discount_total}, held {first.hold_for('autumn-20')}, "
          f"pool available {pool.available(clock())}")

    # The hold expires if nobody captures it. This is the whole reason holds have a clock.
    clock.advance(601)
    assert pool.available(clock()) == Money(100_00), pool.available(clock())
    print(f"hold lapsed after 601s: pool back to {pool.available(clock())}")

    # Capture is what actually spends it, and a captured hold never comes back.
    second = engine.checkout(_cart("cart-2"))
    paid = engine.capture(second)
    assert paid == Money(18_44), paid
    assert pool.spent() == Money(18_44) and pool.held() == Money(0)
    clock.advance(10_000)
    assert pool.available(clock()) == Money(81_56), pool.available(clock())
    try:
        engine.capture(second)
    except BudgetError as exc:
        print(f"double capture refused: {exc}")
    else:
        raise AssertionError("capturing the same hold twice must fail")

    # -- contention: twelve tills, one pool, no overspend ---------------------
    drain = CampaignBudget("autumn-20", Money(100_00), hold_seconds=600.0)
    contended = BudgetedEngine(budgets=[drain], clock=clock)
    contended.register(autumn)
    barrier = threading.Barrier(12)
    results: list[Reservation] = []
    lock = threading.Lock()

    def till(n: int) -> None:
        barrier.wait()
        reservation = contended.checkout(_cart(f"till-{n}"))
        with lock:
            results.append(reservation)

    threads = [threading.Thread(target=till, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    zero = Money(0)
    granted = sum_money((r.hold_for("autumn-20") for r in results), zero)
    # Twelve carts want 18.44 each = 221.28 against a pool of 100.00. The pool is drained to the
    # cent and not one cent past it — that is the race being closed.
    assert granted == Money(100_00), granted
    assert drain.available(clock()) == zero, drain.available(clock())
    assert drain.held() == Money(100_00)
    for reservation in results:
        quote = reservation.quote
        award = next((a for a in quote.awards if a.promotion_id == "autumn-20"), None)
        held = reservation.hold_for("autumn-20")
        # Never award money that was not reserved...
        assert (award.amount if award else zero) == held, (award, held)
        # ...and the per-line split of a partially funded award still sums exactly.
        if award is not None:
            assert sum_money(award.per_line, zero) == award.amount
        assert quote.discount_total == held
        assert quote.total == quote.subtotal - held
        assert isinstance(quote.total.minor, int)
    served = sum(1 for r in results if r.hold_for("autumn-20").is_positive)
    partial = [r for r in results if zero < r.hold_for("autumn-20") < Money(18_44)]
    print(f"12 concurrent tills, 100.00 pool: {served} served, {len(partial)} partially funded, "
          f"granted exactly {granted}")

    # Starvation is real and explicable: a till that arrives now gets nothing, and the skip trail
    # says why in words a support agent can read aloud.
    late = contended.checkout(_cart("till-late"))
    assert late.holds == ()
    assert late.quote.discount_total == zero
    reason = next(s.reason for s in late.quote.skipped if s.promotion_id == "autumn-20")
    assert reason == "campaign budget exhausted (0.00 USD of 100.00 USD spent)", reason
    print(f"late till: {reason}")

    # An exhausted campaign must also stop *ranking* as if it were funded, or BestOfferOnly would
    # pick a promotion that cannot pay. Ranking uses the clamped value, so the rival wins.
    from solution import BestOfferOnly  # noqa: PLC0415 — local to keep the point next to the test

    flat = PercentageOff(id="flat-5", label="5% off everything", rate=Decimal("0.05"))
    rival = BudgetedEngine(budgets=[drain], stacking=BestOfferOnly(), clock=clock)
    rival.register(autumn).register(flat)
    q = rival.quote(_cart("cart-9"))
    assert [a.promotion_id for a in q.awards] == ["flat-5"], q.awards
    assert q.discount_total == Money(4_61), q.discount_total
    print(f"with the pool dry, BestOfferOnly picks {q.awards[0].label!r} at -{q.discount_total}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
