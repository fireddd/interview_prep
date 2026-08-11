"""Extension 3 (Staff) — Multi-currency groups, and the zero-sum guarantee under conversion.

**The tension.** The client contract makes one promise above all others:

    sum(balances().values()) == 0, exactly, always

A `Group` is single-currency, and `Money.__add__` raises `CurrencyMismatchError` across
currencies, so today that promise is cheap to keep. Now the trip is Lisbon: dinners in EUR, a car
in USD, and everyone wants one number in their home currency.

Converting breaks the promise, and not for a subtle reason. Per-currency balances each sum to
zero, so mathematically `sum(rate * balance)` is still zero — but you cannot hand somebody a
fractional cent. The moment each member's converted balance is rounded to minor units, the
residues do not cancel: three members holding EUR balances of +667/-333/-334 convert at 1.08 to
+720.36/-359.64/-360.72, and rounding those independently gives +720/-360/-361, which sums to
**-1**. A cent has been created out of nothing, and the ledger no longer balances.

**The resolution.** Two ledgers, and only one of them is real.

1. **Per-currency ledgers are authoritative and exact.** Each currency keeps its own `Group`, its
   own zero-sum invariant, and its own settlement plan. Debts are settled *within* a currency —
   `settle` never crosses one, because the rate at settlement time is a fact about the world, not
   about the group.
2. **The converted view is derived, and is explicitly a report.** It applies the same
   largest-remainder allocation the base solution already uses for splitting, so the residue is
   assigned deterministically rather than lost. That restores exact zero-sum on the report, at the
   cost of at most one minor unit per member versus a naive independent conversion.

The honest part is the naming. `balances()` returns the real ledgers; `report_in()` returns a
view, is documented as an estimate at a stated rate, and carries the rate it used so nobody
reconciles against a number whose provenance they cannot see.

**Contract delta.**
- `balances()` now returns `{member: {currency: Money}}` — exact, zero-sum per currency.
- `report_in(currency, rates)` is new, returns a single-currency `Report`, and is NOT a ledger.
- `settle` still refuses to cross currencies, and now says so with a precise error.

    python3 problems/splitwise/extension_3_multi_currency.py
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from solution import (
    CurrencyMismatchError,
    EqualSplit,
    Group,
    Money,
    SplitStrategy,
    Transfer,
)


@dataclass(frozen=True)
class Report:
    """A single-currency VIEW of a multi-currency group. Not a ledger.

    `balances` sums to exactly zero because the conversion residue was allocated by
    largest-remainder, not because the arithmetic happened to work out.
    """

    currency: str
    balances: dict[str, Money]
    rates: dict[str, float]
    residual_minor: int  # units redistributed to keep the report balanced

    def __str__(self) -> str:
        rows = ", ".join(f"{k} {v}" for k, v in sorted(self.balances.items()))
        return f"[{self.currency} report @ {self.rates}] {rows}"


class MultiCurrencyGroup:
    """One authoritative ledger per currency, plus derived single-currency reporting."""

    def __init__(self, name: str, members: Iterable[str], clock=lambda: 0.0) -> None:
        self.name = name
        self._members = list(members)
        self._clock = clock
        self._ledgers: dict[str, Group] = {}

    def _ledger(self, currency: str) -> Group:
        if currency not in self._ledgers:
            self._ledgers[currency] = Group(
                f"{self.name}:{currency}", self._members, currency=currency, clock=self._clock
            )
        return self._ledgers[currency]

    # ---- writes ----

    def add_expense(
        self,
        description: str,
        amount: Money,
        paid_by: Mapping[str, Money] | str,
        participants: Sequence[str],
        strategy: SplitStrategy,
    ):
        """Routed to the ledger for `amount.currency`. Each ledger stays exact and zero-sum."""
        return self._ledger(amount.currency).add_expense(
            description, amount, paid_by, participants, strategy
        )

    def settle(self, payer: str, payee: str, amount: Money):
        """Settlement is always within one currency.

        Raises CurrencyMismatchError if you try to clear a EUR debt with USD — the rate at
        settlement time is a fact about the world on that day, and silently picking one would
        put an unauditable number into an append-only log.
        """
        return self._ledger(amount.currency).settle(payer, payee, amount)

    # ---- authoritative reads ----

    def balances(self) -> dict[str, dict[str, Money]]:
        """{member: {currency: Money}} — exact. Every currency sums to zero independently."""
        out: dict[str, dict[str, Money]] = {m: {} for m in self._members}
        for cur, ledger in self._ledgers.items():
            for member, bal in ledger.balances().items():
                if bal.minor:
                    out[member][cur] = bal
        return out

    def plan(self, currency: str) -> list[Transfer]:
        """Settlement plan for one currency. There is no cross-currency plan by design."""
        return self._ledger(currency).who_owes_whom()

    def currencies(self) -> list[str]:
        return sorted(self._ledgers)

    # ---- derived view ----

    def report_in(self, currency: str, rates: Mapping[str, float]) -> Report:
        """Convert every ledger into `currency` and return a balanced report.

        `rates` maps source currency -> units of `currency` per unit of source. The rate for
        `currency` itself defaults to 1.0.

        The report is balanced by largest-remainder allocation of the rounding residue, so it
        sums to exactly zero. Any individual figure may differ by one minor unit from a naive
        independent conversion. That is the trade, and it is deliberate: a report that balances
        and is off by a cent is auditable; one that is individually 'right' and sums to -1 is not.
        """
        rates = {**rates, currency: 1.0}
        # A ledger with nothing outstanding needs no rate — an empty EUR book should not stop
        # you reporting in USD.
        live = {c: l for c, l in self._ledgers.items()
                if any(b.minor for b in l.balances().values())}
        missing = [c for c in live if c not in rates]
        if missing:
            raise CurrencyMismatchError(f"no rate supplied for {', '.join(sorted(missing))}")

        # exact converted value per member, in fractional minor units
        exact: dict[str, float] = {m: 0.0 for m in self._members}
        for cur, ledger in live.items():
            for member, bal in ledger.balances().items():
                exact[member] += bal.minor * rates[cur]

        floors = {m: int(v // 1) for m, v in exact.items()}
        residue = -sum(floors.values())  # exact total is 0, so this is what rounding lost

        # largest fractional part first, ties by name — same rule as `allocate` in the base
        order = sorted(self._members, key=lambda m: (-(exact[m] - floors[m]), m))
        for i in range(abs(residue)):
            floors[order[i % len(order)]] += 1 if residue > 0 else -1

        return Report(
            currency=currency,
            balances={m: Money(v, currency) for m, v in floors.items()},
            rates=dict(rates),
            residual_minor=residue,
        )


def main() -> None:
    g = MultiCurrencyGroup("lisbon", ["ana", "bo", "cy"])

    g.add_expense("dinner", Money(10000, "EUR"), "ana", ["ana", "bo", "cy"], EqualSplit())
    g.add_expense("car", Money(9000, "USD"), "bo", ["ana", "bo", "cy"], EqualSplit())

    # 1. every ledger is exact and independently zero-sum
    for cur in g.currencies():
        total = sum(b.minor for b in g._ledger(cur).balances().values())
        assert total == 0, (cur, total)
        print(f"{cur:>4} ledger nets to 0")

    bal = g.balances()
    assert bal["ana"]["EUR"] == Money(6666, "EUR"), bal["ana"]["EUR"]
    assert bal["ana"]["USD"] == Money(-3000, "USD"), bal["ana"]["USD"]
    print("ana:", {c: str(m) for c, m in bal["ana"].items()})

    # 2. settlement never crosses a currency
    try:
        Money(100, "EUR") + Money(100, "USD")
        raise AssertionError("cross-currency addition must raise")
    except CurrencyMismatchError:
        print("cross-currency arithmetic refused")

    # 3. the naive conversion really does break zero-sum
    rates = {"EUR": 1.08}
    naive = {m: round(sum(b.minor * rates.get(c, 1.0) for c, b in row.items()))
             for m, row in bal.items()}
    assert sum(naive.values()) != 0, naive
    print(f"naive independent rounding sums to {sum(naive.values()):+d}  <- a cent invented")

    # 4. the report restores it exactly
    rep = g.report_in("USD", rates)
    assert sum(v.minor for v in rep.balances.values()) == 0
    print(rep)
    print(f"report nets to 0 after reallocating {rep.residual_minor:+d} minor unit(s)")

    # 5. and no member is off by more than one minor unit from the naive figure
    for m in bal:
        assert abs(rep.balances[m].minor - naive[m]) <= 1, (m, rep.balances[m], naive[m])
    print("every member within 1 minor unit of the naive conversion")

    # 6. a missing rate is refused rather than assumed
    try:
        g.report_in("USD", {})
        raise AssertionError("missing rate must raise")
    except CurrencyMismatchError as exc:
        print(f"missing rate refused: {exc}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
