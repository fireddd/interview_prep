"""Extension 3 (Staff) — Versioned rule sets: re-price a 2019 order in 2026 to the same cent.

A chargeback arrives three years after the order. The card network wants to know why the customer
was charged 84.40 and which promotions produced it. The archived `Quote` answers *what* — it is a
frozen bag of numbers — but it cannot answer *why*, and it cannot be recomputed, because the only
catalogue the engine has is today's.

**The tension.** The base contract is explicit that this is not promised:

> Re-quoting the same cart five minutes later may legitimately price differently because a window
> closed. Never re-derive at capture.

That sentence is correct and this extension does not repeal it. What it does is notice that the
same section also says `quote` is *a pure function of the cart, the snapshot and the clock reading*
— and a pure function is reproducible exactly when you can name its inputs. The base engine cannot,
because two of the three inputs are unnameable: the "snapshot" is whatever happened to be in a
mutable dict, and the clock reading is thrown away. So the fix is not to freeze the output harder.
It is to make the **inputs addressable** and record their addresses on the receipt.

**The resolution, and what it costs the caller.** Three deliberate contract changes:

1. **The registry becomes append-only.** `publish(...)` mints an immutable, numbered
   `CatalogVersion` with a content fingerprint; nothing is ever edited or deleted, `retire` becomes
   "publish a version without it". The old guarantee (a registration is visible to every quote
   started afterwards, invisible to those in flight) survives and gets sharper: the version number
   says exactly where the cut fell.
2. **The cap and the stacking policy move out of the engine and into the version.** In the base
   design they are constructor arguments — i.e. pricing inputs that live *outside* the versioned
   data, so changing the cap would silently make every prior order irreproducible while every
   fingerprint stayed valid. That is the change most likely to be missed, and it is the one that
   quietly breaks the promise. The price: `DiscountEngine(cap=...)` no longer means anything here;
   a cap change is a catalogue release, with a version number, like any other.
3. **Reproducibility is promised only for inputs the receipt can name, and that is enforced at
   publish time, not discovered at replay time.** A promotion that reads mutable state outside the
   cart — extension 2's funded campaign is the canonical one, where the award depends on how much
   budget was left at that instant — is not a pure function of (cart, version, now). Such an input
   must be captured on the receipt as `environment`, or the order is not repricable. `publish`
   refuses any promotion whose fields cannot be canonically rendered (a lambda, a mutable list, a
   live database handle), because a fingerprint that cannot see a field is a fingerprint that lies.

The fingerprint is conservative in one direction on purpose: `Decimal("0.20")` and `Decimal("0.2")`
price identically but hash differently. A false *difference* costs a redundant version row; a false
*sameness* would let two different rule sets share an address, and history would be silently wrong.

**The new guarantee.** `reprice(receipt)` returns a `Quote` byte-identical in totals, per-line
splits and award trail to the one the customer was charged from, for as long as the catalogue rows
survive — and `verify(receipt)` says so out loud. What is *not* promised: that today's price for
that cart is the same number, or that a receipt whose environment was not captured can be replayed
at all. The second case raises rather than guessing.

Client contract delta: `quote(cart)` is replaced by `price(cart, order_id, environment=...) ->
Receipt`; `register`/`retire` are replaced by `publish(...)`; `Quote` and every guarantee on it are
unchanged. New: `reprice(receipt) -> Quote`, `verify(receipt) -> bool`, `version(n)`.

    python3 problems/discount-engine/extension_3_versioned_catalog.py
"""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, fields, is_dataclass
from decimal import Decimal
from enum import Enum
from typing import Mapping, Sequence

from solution import (
    UNCAPPED,
    AmountOff,
    Cart,
    CartLine,
    CumulativeStacking,
    DiscountCap,
    DiscountEngine,
    Money,
    PercentageOff,
    PricingError,
    Promotion,
    Quote,
    StackingPolicy,
    TaggedLines,
    apportion,
    sum_money,
)


class UnrepricableError(PricingError):
    """A rule whose behaviour a fingerprint cannot see, or a receipt missing a named input."""


class VersionNotFoundError(PricingError):
    """History was truncated. The one failure that must never be answered with a guess."""


# Canonical rendering — the part that makes a fingerprint honest
# -----------------------------------------------------------------------------

_ATOMS = (str, int, bool, type(None))


def _canonical(value: object, path: str) -> str:
    """Render a promotion field as text, or refuse. Refusal is the feature."""
    if isinstance(value, _ATOMS):
        return f"{type(value).__name__}:{value!r}"
    if isinstance(value, float):  # active_from/until, including the infinities
        return f"float:{value!r}"
    if isinstance(value, Decimal):
        return f"Decimal:{value}"  # textual, not numeric — see the module docstring
    if isinstance(value, Money):
        return f"Money:{value.minor}:{value.currency}"
    if isinstance(value, Enum):
        return f"{type(value).__name__}:{value.value}"
    if isinstance(value, (frozenset,)):
        return "frozenset[" + ",".join(sorted(_canonical(v, path) for v in value)) + "]"
    if isinstance(value, tuple):
        return "(" + ",".join(_canonical(v, f"{path}[{i}]") for i, v in enumerate(value)) + ")"
    if is_dataclass(value) and not isinstance(value, type):
        if not getattr(value, "__dataclass_params__").frozen:
            raise UnrepricableError(f"{path}: {type(value).__name__} is mutable; freeze it")
        inner = ",".join(
            f"{f.name}={_canonical(getattr(value, f.name), f'{path}.{f.name}')}"
            for f in fields(value)
        )
        return f"{type(value).__name__}({inner})"
    raise UnrepricableError(
        f"{path}: {type(value).__name__} cannot be rendered canonically, so a version containing "
        f"it could not be replayed — capture it as receipt environment or make it a value object"
    )


def _render_promotion(promo: Promotion) -> str:
    if not isinstance(promo, Promotion):
        raise UnrepricableError(f"{promo!r} is not a Promotion")
    body = ",".join(
        f"{f.name}={_canonical(getattr(promo, f.name), f'{promo.id}.{f.name}')}"
        for f in fields(promo)
    )
    return f"{type(promo).__name__}({body})"


def _render_policy(policy: StackingPolicy) -> str:
    """Policies must be stateless, or the class name would not identify their behaviour."""
    if getattr(policy, "__dict__", {}):
        raise UnrepricableError(
            f"{type(policy).__name__} carries instance state; a stateful policy needs its own "
            f"fingerprint before it can be versioned"
        )
    return f"StackingPolicy:{type(policy).__name__}"


# The versioned catalogue
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CatalogVersion:
    """One immutable release of the whole pricing input: rules, cap and stacking policy."""

    number: int
    fingerprint: str
    promotions: tuple[Promotion, ...]
    cap: DiscountCap
    stacking: StackingPolicy
    published_at: float
    note: str = ""

    def engine_at(self, priced_at: float) -> DiscountEngine:
        """A throwaway engine pinned to this version and to one instant of time."""
        engine = DiscountEngine(stacking=self.stacking, cap=self.cap, clock=lambda: priced_at)
        for promo in self.promotions:
            engine.register(promo)
        return engine


@dataclass(frozen=True, kw_only=True)
class Ceilinged(Promotion):
    """Replay shim for an award that was limited by state outside the cart.

    Extension 2's funded campaigns are the reason this exists: the award depended on how much
    budget remained at that instant, which no version can contain. The receipt records the ceiling
    that was in force, and replay re-imposes it. Scaling by apportionment, not truncation, so the
    per-line splits reproduce to the cent.
    """

    inner: Promotion
    ceiling: Money

    @classmethod
    def wrap(cls, inner: Promotion, ceiling: Money) -> Ceilinged:
        return cls(
            inner=inner,
            ceiling=ceiling,
            **{f.name: getattr(inner, f.name) for f in fields(Promotion)},
        )

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        raw = self.inner.compute(cart, base)
        total = sum_money(raw, cart.zero)
        if total <= self.ceiling:
            return raw
        return apportion(self.ceiling.clamped_to(total), [m.minor for m in raw])


@dataclass(frozen=True, slots=True)
class Receipt:
    """Everything needed to recompute the price, plus what the price was.

    The archived figures are not the source of truth — they are the *assertion* that replay must
    reproduce. `cart` is held whole here for brevity; a real store persists it as an immutable
    order snapshot, because a cart edited after the fact re-prices to a different, honest, wrong
    number.
    """

    order_id: str
    cart: Cart
    version: int
    fingerprint: str
    priced_at: float
    environment: tuple[tuple[str, Money], ...]
    total: Money
    discount_total: Money
    per_line: tuple[tuple[str, Money], ...]
    trail: tuple[tuple[str, Money], ...]

    @staticmethod
    def _shape(quote: Quote) -> tuple[Money, Money, tuple, tuple]:
        return (
            quote.total,
            quote.discount_total,
            tuple((lq.line.sku, lq.discount) for lq in quote.lines),
            tuple((a.promotion_id, a.amount) for a in quote.awards),
        )

    def matches(self, quote: Quote) -> bool:
        return self._shape(quote) == (self.total, self.discount_total, self.per_line, self.trail)


class VersionedCatalog:
    """Append-only history of rule sets. Nothing is ever mutated; nothing is ever dropped."""

    def __init__(self, clock) -> None:
        self._clock = clock
        self._versions: list[CatalogVersion] = []
        self._lock = threading.RLock()

    def publish(
        self,
        promotions: Sequence[Promotion],
        *,
        cap: DiscountCap = UNCAPPED,
        stacking: StackingPolicy | None = None,
        note: str = "",
    ) -> CatalogVersion:
        policy = stacking or CumulativeStacking()
        ordered = sorted(promotions, key=lambda p: (-p.priority, p.id))
        ids = [p.id for p in ordered]
        if len(set(ids)) != len(ids):
            raise UnrepricableError(f"duplicate promotion ids in one version: {ids}")
        digest = hashlib.sha256()
        for part in (
            [_render_promotion(p) for p in ordered]
            + [_canonical(cap, "cap"), _render_policy(policy)]
        ):
            digest.update(part.encode())
            digest.update(b"\x1e")
        with self._lock:
            version = CatalogVersion(
                number=len(self._versions) + 1,
                fingerprint=digest.hexdigest()[:16],
                promotions=tuple(ordered),
                cap=cap,
                stacking=policy,
                published_at=self._clock(),
                note=note,
            )
            self._versions.append(version)
            return version

    @property
    def current(self) -> CatalogVersion:
        with self._lock:
            if not self._versions:
                raise VersionNotFoundError("nothing published yet")
            return self._versions[-1]

    def version(self, number: int) -> CatalogVersion:
        with self._lock:
            if not 1 <= number <= len(self._versions):
                raise VersionNotFoundError(f"catalogue version {number} was not retained")
            return self._versions[number - 1]


class VersionedEngine:
    """Prices against the current version and archives enough to replay it forever."""

    def __init__(self, catalog: VersionedCatalog, clock) -> None:
        self._catalog = catalog
        self._clock = clock

    def _price(self, version: CatalogVersion, cart: Cart, at: float,
               environment: Mapping[str, Money]) -> Quote:
        known = {p.id for p in version.promotions}
        unknown = set(environment) - known
        if unknown:
            raise UnrepricableError(
                f"environment names promotions absent from v{version.number}: {sorted(unknown)}"
            )
        engine = DiscountEngine(stacking=version.stacking, cap=version.cap, clock=lambda: at)
        for promo in version.promotions:
            ceiling = environment.get(promo.id)
            engine.register(Ceilinged.wrap(promo, ceiling) if ceiling is not None else promo)
        return engine.quote(cart)

    def price(
        self, cart: Cart, order_id: str, environment: Mapping[str, Money] | None = None
    ) -> tuple[Quote, Receipt]:
        version = self._catalog.current
        at = self._clock()
        env = dict(environment or {})
        quote = self._price(version, cart, at, env)
        total, discount_total, per_line, trail = Receipt._shape(quote)
        receipt = Receipt(
            order_id=order_id,
            cart=cart,
            version=version.number,
            fingerprint=version.fingerprint,
            priced_at=at,
            environment=tuple(sorted(env.items())),
            total=total,
            discount_total=discount_total,
            per_line=per_line,
            trail=trail,
        )
        return quote, receipt

    def reprice(self, receipt: Receipt) -> Quote:
        version = self._catalog.version(receipt.version)
        if version.fingerprint != receipt.fingerprint:
            raise UnrepricableError(
                f"v{receipt.version} fingerprint is {version.fingerprint}, receipt says "
                f"{receipt.fingerprint} — the catalogue row was edited in place"
            )
        return self._price(version, receipt.cart, receipt.priced_at, dict(receipt.environment))

    def verify(self, receipt: Receipt) -> bool:
        return receipt.matches(self.reprice(receipt))


# Demo
# -----------------------------------------------------------------------------


class Clock:
    def __init__(self, start: float) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


YEAR = 365 * 24 * 3600.0


def _cart(cart_id: str = "order-2019") -> Cart:
    return Cart(
        id=cart_id,
        lines=(
            CartLine("ESP-01", "Espresso beans 1kg", 2, Money(18_50), frozenset({"coffee"})),
            CartLine("MUG-07", "Ceramic mug", 4, Money(9_00), frozenset({"merch"})),
            CartLine("CRO-02", "Croissant", 6, Money(3_20), frozenset({"bakery"})),
        ),
        coupon_codes=frozenset({"WELCOME5"}),
    )


def main() -> None:
    clock = Clock(1_550_000_000.0)  # early 2019
    catalog = VersionedCatalog(clock)
    engine = VersionedEngine(catalog, clock)

    black_friday = PercentageOff(
        id="bf-2019",
        label="Black Friday 15%",
        rate=Decimal("0.15"),
        priority=20,
        active_until=clock() + 30 * 24 * 3600,  # a window that has long since closed
    )
    welcome = AmountOff(
        id="welcome-5",
        label="5.00 off with WELCOME5",
        amount=Money(5_00),
        coupon_code="WELCOME5",
        group="coupon",
        priority=10,
    )
    v1 = catalog.publish([black_friday, welcome], cap=DiscountCap(max_ratio=Decimal("0.50")),
                         note="2019 season")
    assert v1.number == 1 and len(v1.fingerprint) == 16

    cart = _cart()
    quote, receipt = engine.price(cart, order_id="ORD-1")
    # 92.20 - 15% (13.83) = 78.37, then 5.00 off the remainder -> 73.37.
    assert quote.subtotal == Money(92_20), quote.subtotal
    assert quote.discount_total == Money(18_83), quote.discount_total
    assert quote.total == Money(73_37), quote.total
    assert receipt.trail == (("bf-2019", Money(13_83)), ("welcome-5", Money(5_00))), receipt.trail
    print(f"2019: v{receipt.version} {receipt.fingerprint} -> {receipt.total} "
          f"({', '.join(f'{pid} -{amt}' for pid, amt in receipt.trail)})")

    # -- seven years and four catalogue releases later ------------------------
    clock.advance(7 * YEAR)
    spring = PercentageOff(id="spring-10", label="Spring 10%", rate=Decimal("0.10"), priority=20)
    bakery = PercentageOff(
        id="bakery-25",
        label="25% off bakery",
        rate=Decimal("0.25"),
        selector=TaggedLines("bakery"),
        priority=5,
    )
    v2 = catalog.publish([spring, welcome], cap=UNCAPPED, note="2026 season")
    v3 = catalog.publish([spring], cap=UNCAPPED, note="coupon retired")
    v4 = catalog.publish([spring, bakery], cap=DiscountCap(max_amount=Money(6_00)),
                         note="bakery push, tight cap")
    assert (v2.number, v3.number, v4.number) == (2, 3, 4)

    today, _ = engine.price(cart, order_id="ORD-2")
    assert today.discount_total == Money(6_00), today.discount_total  # v4's cap binds
    assert today.total == Money(86_20), today.total
    print(f"2026: v{catalog.current.number} prices the same cart at {today.total} — "
          f"the number in the archive is not today's number")

    # The whole point: the 2019 order re-prices to the identical figure, rule by rule, cent by cent.
    replay = engine.reprice(receipt)
    assert replay.total == Money(73_37) == receipt.total, replay.total
    assert tuple((lq.line.sku, lq.discount) for lq in replay.lines) == receipt.per_line
    assert tuple((a.promotion_id, a.amount) for a in replay.awards) == receipt.trail
    assert engine.verify(receipt) is True
    assert replay.allowance == Money(46_10), replay.allowance  # v1's 50% cap, not v4's 6.00
    print(f"replay of ORD-1 in 2026: {replay.total} identical, "
          f"per-line {[str(m) for _, m in receipt.per_line]}")

    # Clock pinning is load-bearing, not decoration: bf-2019's window closed in 2019. Priced at
    # today's instant it would be skipped and the customer would be re-priced 8.83 richer.
    wrong_time = engine._price(catalog.version(1), cart, clock(), {})
    assert wrong_time.total == Money(87_20), wrong_time.total
    assert any(s.promotion_id == "bf-2019" and "window" in s.reason for s in wrong_time.skipped)
    assert wrong_time.total != receipt.total
    print(f"same rules, today's clock: {wrong_time.total} — off by "
          f"{Money(wrong_time.total.minor - receipt.total.minor)}")

    # Version pinning is equally load-bearing.
    mispinned = Receipt(**{**{f.name: getattr(receipt, f.name) for f in fields(receipt)},
                           "version": 2, "fingerprint": catalog.version(2).fingerprint})
    assert engine.verify(mispinned) is False
    print("re-pricing ORD-1 against v2 does not reproduce it — verify() says so")

    # A fingerprint that cannot see a field is a fingerprint that lies, so publish refuses.
    class SecretRate(Promotion):
        """A rule whose behaviour lives in a callable the fingerprint cannot read."""

        def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
            return [cart.zero for _ in base]

    from dataclasses import dataclass as _dc

    @_dc(frozen=True, kw_only=True)
    class OpaqueRule(SecretRate):
        pick: object = None

    opaque = OpaqueRule(id="opaque", label="opaque", pick=lambda line: True)
    try:
        catalog.publish([opaque])
    except UnrepricableError as exc:
        print(f"publish refused: {str(exc)[:96]}...")
    else:
        raise AssertionError("a rule holding a lambda must not be publishable")
    assert catalog.current.number == 4  # the refusal left history untouched

    # State outside the cart — extension 2's funded campaigns — is capturable, but only if the
    # caller names it. An order priced under a half-drained budget replays exactly because the
    # ceiling that was in force is on the receipt.
    v5 = catalog.publish([spring], note="spring only")
    granted = {"spring-10": Money(4_00)}  # all the campaign had left that afternoon
    funded_quote, funded_receipt = engine.price(_cart("order-funded"), "ORD-3", granted)
    assert funded_quote.discount_total == Money(4_00), funded_quote.discount_total
    assert sum_money(funded_quote.awards[0].per_line, cart.zero) == Money(4_00)
    assert engine.verify(funded_receipt) is True
    unrecorded = engine._price(v5, funded_receipt.cart, funded_receipt.priced_at, {})
    assert unrecorded.discount_total == Money(9_22), unrecorded.discount_total
    assert not funded_receipt.matches(unrecorded)
    print(f"funded award {funded_receipt.discount_total} replays exactly; forget the environment "
          f"and you get {unrecorded.discount_total}")

    # History that was truncated is an error, never a guess.
    try:
        engine.reprice(Receipt(**{**{f.name: getattr(receipt, f.name) for f in fields(receipt)},
                                  "version": 99}))
    except VersionNotFoundError as exc:
        print(f"truncated history: {exc}")
    else:
        raise AssertionError("a missing version must raise, not re-price against something else")

    # Exactness, end to end.
    for _, amount in receipt.per_line + receipt.trail:
        assert isinstance(amount.minor, int) and not isinstance(amount.minor, float)
    assert sum_money([m for _, m in receipt.per_line], Money(0)) == receipt.discount_total
    assert receipt.total + receipt.discount_total == quote.subtotal

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
