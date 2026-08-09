"""Extension 1 (SDE-1) — Discounted cash flow: NPV and IRR.

Finance users want `=A1+NPV(0.1,A2:A4)` and `=IRR(A1:A4)` in the grid.

This is what `FunctionRegistry` is for. Two `SheetFunction` implementations and two `register`
calls; the tokenizer, the parser, the dependency graph and both recalculators are untouched. The
proof that the seam is real is not that the formulas evaluate — it is that editing a cash-flow
cell makes the IRR cell recompute *by itself*. Dependency edges come from `references()` walking
the parsed tree, so a function that reads a range gets its edges for free and cannot forget to.

IRR is the interesting one: there is no closed form, so it is a root-find. Bisection rather than
Newton, because bisection cannot diverge and cannot depend on a starting guess — a spreadsheet
cell that returns a different number on a second recalculation is a bug report, and the contract
says the recalculation policy never changes what the values are.

One thing this seam cannot do, and it is worth knowing before you meet it at tier 3: `ErrorValue`
is a closed `Enum` in the core. A new function cannot invent `#NUM!`, so a cash-flow series with
no sign change — where no rate exists — has to come back as `#VALUE!`. Widening the enum is a core
edit, and a one-line one, but it is still a core edit, so it does not belong at this tier.

Client contract delta: none. Two new names resolve instead of returning `#NAME?`. Every existing
guarantee — topological recalculation, error propagation, blank-is-zero — applies unchanged.

    python3 problems/spreadsheet-engine/extension_1_cash_flow.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    CellRef,
    ErrorValue,
    FunctionRegistry,
    Sheet,
    SheetFunction,
    Value,
    _as_number,
    default_registry,
)

_LOW_RATE = -0.999_9  # anything at or below -1 makes the discount factor undefined
_HIGH_RATE = 10.0
_BISECTIONS = 200  # 11.0 / 2**200 — the answer is exact long before this


def _numbers(args: Sequence[Value]) -> list[float] | ErrorValue:
    """Flatten to floats the way `Aggregate` does: errors win, blanks are skipped."""
    out: list[float] = []
    for arg in args:
        if isinstance(arg, ErrorValue):
            return arg
        if arg is None or arg == "":
            continue
        n = _as_number(arg)
        if n is None:
            return ErrorValue.VALUE
        out.append(n)
    return out


def _discounted(cash_flows: Sequence[float], rate: float, first_period: int) -> float:
    return sum(cf / (1.0 + rate) ** (i + first_period) for i, cf in enumerate(cash_flows))


@dataclass(frozen=True, slots=True)
class NpvFunction(SheetFunction):
    """NPV(rate, value1, value2, ...) — the first value is discounted one full period.

    That off-by-one is Excel's convention and it trips everybody: an initial outlay at t=0 is
    written `=A1+NPV(rate, A2:A4)`, *outside* the call, not as its first argument.
    """

    @property
    def name(self) -> str:
        return "NPV"

    def apply(self, args: Sequence[Value]) -> Value:
        if not args:
            return ErrorValue.VALUE
        rate = _as_number(args[0]) if not isinstance(args[0], ErrorValue) else None
        if isinstance(args[0], ErrorValue):
            return args[0]
        if rate is None or rate <= -1.0:
            return ErrorValue.VALUE
        flows = _numbers(args[1:])
        if isinstance(flows, ErrorValue):
            return flows
        return _discounted(flows, rate, first_period=1)


@dataclass(frozen=True, slots=True)
class IrrFunction(SheetFunction):
    """IRR(value1, value2, ...) — the rate at which NPV, measured from t=0, is zero.

    Bisection on a bracket that is checked first. If the series does not change sign there is no
    root to find and the honest answer is an error, not a plausible-looking number.
    """

    @property
    def name(self) -> str:
        return "IRR"

    def apply(self, args: Sequence[Value]) -> Value:
        flows = _numbers(args)
        if isinstance(flows, ErrorValue):
            return flows
        if len(flows) < 2:
            return ErrorValue.VALUE

        low, high = _LOW_RATE, _HIGH_RATE
        f_low = _discounted(flows, low, first_period=0)
        f_high = _discounted(flows, high, first_period=0)
        if f_low == 0.0:
            return low
        if f_high == 0.0:
            return high
        if (f_low > 0) == (f_high > 0):
            return ErrorValue.VALUE  # no sign change in the bracket: no rate exists

        for _ in range(_BISECTIONS):
            mid = (low + high) / 2.0
            f_mid = _discounted(flows, mid, first_period=0)
            if (f_mid > 0) == (f_low > 0):
                low, f_low = mid, f_mid
            else:
                high = mid
        return (low + high) / 2.0


def cash_flow_registry() -> FunctionRegistry:
    """The default table plus the two new names. This is the entire integration."""
    registry = default_registry()
    registry.register(NpvFunction())
    registry.register(IrrFunction())
    return registry


def main() -> None:
    sheet = Sheet(functions=cash_flow_registry())
    assert "IRR" in sheet.functions.names() and "NPV" in sheet.functions.names()
    print(f"functions registered: {', '.join(sheet.functions.names())}")

    for address, source in [("A1", "-1000"), ("A2", "500"), ("A3", "500"), ("A4", "500")]:
        sheet.set(address, source)
    sheet.set("B1", "=IRR(A1:A4)")
    sheet.set("B2", "=A1+NPV(0.1,A2:A4)")
    sheet.set("B3", '=IF(IRR(A1:A4)>0.15,"invest","pass")')

    irr = sheet.get("B1")
    npv = sheet.get("B2")
    assert isinstance(irr, float) and abs(irr - 0.233_752) < 1e-5, irr
    assert isinstance(npv, float) and round(npv, 2) == 243.43, npv
    assert sheet.display("B3") == "invest"
    print(f"  -1000, 500, 500, 500 -> IRR {irr:.4%}, NPV@10% {npv:.2f}, verdict {sheet.display('B3')}")

    # The point of the tier: the new functions are wired into the DAG without asking to be.
    order = [str(r) for r in sheet.graph.affected_order(CellRef.parse("A4"))]
    assert order[0] == "A4" and set(order[1:]) == {"B1", "B2", "B3"}, order
    print(f"  editing A4 recomputes {' -> '.join(order)}")

    sheet.set("A4", "200")
    worse = sheet.get("B1")
    assert isinstance(worse, float) and worse < irr, (worse, irr)
    assert sheet.display("B3") == "pass"
    print(f"  A4 500 -> 200 drops IRR to {worse:.4%} and the verdict to {sheet.display('B3')}")

    # No sign change means no rate. Not a crash, not a guess — a spreadsheet error value.
    for address, source in [("C1", "100"), ("C2", "100"), ("C3", "100")]:
        sheet.set(address, source)
    sheet.set("C4", "=IRR(C1:C3)")
    sheet.set("C5", "=C4*2")
    assert sheet.get("C4") is ErrorValue.VALUE
    assert sheet.get("C5") is ErrorValue.VALUE, "the error must propagate like any other value"
    print(f"  all-positive series -> C4 {sheet.display('C4')}, and C5 inherits {sheet.display('C5')}")

    # Determinism: a second recalculation of the same inputs returns the identical float.
    sheet.set("A4", "500")
    assert sheet.get("B1") == irr, "bisection must be reproducible to the last bit"
    print("  restoring A4 reproduces the original IRR bit-for-bit")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
