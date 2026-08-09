"""Extension 1 (SDE-1) — Cold foam, and the reusable-cup discount.

Two new customisations, both of which must cost the core file nothing.

`ColdFoam` is a paid add-on whose price scales with the cup, exactly like `MilkChoice`: it reads
`self.size` through the chain rather than storing it, so `resized` reprices it for free. `PersonalCup`
is the interesting one — it is a *negative* surcharge. The shop takes 10c off when you bring your own
cup. That is a discount, and the README puts promotions out of scope at the order level (they are
`discount-engine`'s problem, applied to the subtotal). This one belongs on the drink because it is
per-drink and per-cup: two lattes on one order, one in your own tumbler, must not both get it.

If either class made you touch `Beverage`, `Condiment`, `Order` or `CoffeeShop`, the decorator seam
was not being used. The only thing that grows is the builder, and the README already says so: "a new
kind of customisation is one `Condiment` subclass and one builder method". The builder is extended
here by subclassing, over the public `menu.recipe`, so `Menu` is untouched too.

Client contract delta: none. `components()` still sums to `cost` — including when one of the
components is negative, which is the only thing about a discount-as-decorator worth checking.

    python3 problems/coffee-shop/extension_1_cold_foam.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    BaseDrink,
    Beverage,
    Condiment,
    DrinkBuilder,
    Menu,
    MilkKind,
    Money,
    Size,
    sum_money,
)


@dataclass(frozen=True)
class ColdFoam(Condiment):
    """Sweet cream cold foam. Priced per ounce of cup, because a venti gets more of it.

    Same shape as `MilkChoice`: `self.size` is delegated up the chain, so this class never stores
    the cup and `resized` reprices it without knowing this class exists.
    """

    flavour: str = "sweet cream"
    cents_per_ounce: int = 4

    def label(self) -> str:
        return f"{self.flavour} cold foam"

    def surcharge(self) -> Money:
        return Money(self.cents_per_ounce * self.size.ounces)

    def extra_seconds(self) -> int:
        return 10


@dataclass(frozen=True)
class PersonalCup(Condiment):
    """Customer brought their own tumbler: 10c off, and no cup to wash.

    A decorator with a negative surcharge. Nothing in `Condiment` says a surcharge must be
    positive, and that is the point — the seam is "adjust the price and add a line", not "add
    money". It sits on the drink rather than on the order because it applies per cup: one latte
    of two in your own tumbler earns it once.
    """

    discount: Money = Money(-10)

    def label(self) -> str:
        return "personal cup (-0.10)"

    def surcharge(self) -> Money:
        return self.discount


class CafeBuilder(DrinkBuilder):
    """`DrinkBuilder` plus one method per new condiment. That is the whole cost of an add-on."""

    def with_cold_foam(self, flavour: str = "sweet cream") -> CafeBuilder:
        self._drink = ColdFoam(self._drink, flavour)
        return self

    def with_personal_cup(self) -> CafeBuilder:
        self._drink = PersonalCup(self._drink)
        return self


def order(menu: Menu, name: str, size: Size = Size.TALL) -> CafeBuilder:
    """`Menu.order`, but handing back the extended builder. Uses only the public `menu.recipe`."""
    return CafeBuilder(BaseDrink(menu.recipe(name), size))


def main() -> None:
    menu = Menu.standard()

    drink = (
        order(menu, "Latte", Size.GRANDE)
        .with_milk(MilkKind.OAT)
        .with_cold_foam()
        .with_personal_cup()
        .build()
    )
    print(f"{drink.description()} = {drink.cost()}")
    for label, amount in drink.components():
        print(f"    {label:<34} {amount:>7}")

    # base 4.45 + oat 16oz*5c + foam 16oz*4c - 10c personal cup
    assert drink.cost() == Money(4_45) + Money(80) + Money(64) + Money(-10)
    assert drink.cost() == Money(5_79), drink.cost()
    assert drink.prep_seconds() == 75 + 5 + 10, drink.prep_seconds()

    # The receipt guarantee survives a negative line: the parts still sum to the whole.
    assert sum_money(amount for _label, amount in drink.components()) == drink.cost()
    assert Money(-10) in [amount for _label, amount in drink.components()]

    # Size-dependent add-ons reprice on resize; the flat discount does not move.
    venti = drink.resized(Size.VENTI)
    assert venti.cost() == Money(4_95) + Money(1_00) + Money(80) + Money(-10)
    assert venti.cost() == Money(6_65), venti.cost()
    assert drink.cost() == Money(5_79), "resized must not mutate the original"
    print(f"resized to venti: {venti.cost()} (foam alone goes 0.64 -> 0.80)")

    # Foam on its own, at three sizes, to show the per-ounce rule is the cup's and not the drink's.
    foams = {
        size: ColdFoam(BaseDrink(menu.recipe("Latte"), size)).surcharge()
        for size in (Size.TALL, Size.GRANDE, Size.VENTI)
    }
    assert foams == {Size.TALL: Money(48), Size.GRANDE: Money(64), Size.VENTI: Money(80)}, foams
    print("cold foam by cup: " + ", ".join(f"{s}={m}" for s, m in foams.items()))

    # Per-drink, not per-order: only the cup you brought earns the discount.
    plain = order(menu, "Drip Coffee", Size.TALL).build()
    byo = order(menu, "Drip Coffee", Size.TALL).with_personal_cup().build()
    assert plain.cost() == Money(2_45) and byo.cost() == Money(2_35)
    assert plain.cost() - byo.cost() == Money(10)
    print(f"two drip coffees: {plain.cost()} in a paper cup, {byo.cost()} in your own")

    # Surcharges still commute — the new condiments do not depend on chain position.
    swapped: Beverage = (
        order(menu, "Latte", Size.GRANDE)
        .with_personal_cup()
        .with_cold_foam()
        .with_milk(MilkKind.OAT)
        .build()
    )
    assert swapped.cost() == drink.cost(), (swapped.cost(), drink.cost())
    print(f"same add-ons in reverse order: {swapped.cost()} (identical)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
