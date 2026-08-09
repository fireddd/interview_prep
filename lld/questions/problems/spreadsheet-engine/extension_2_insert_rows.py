"""Extension 2 (Senior) — Insert rows: every reference in the sheet moves.

The user right-clicks row 2 and picks "Insert row above". Everything at or below row 2 slides down
one, and every formula anywhere in the sheet that pointed at a moved cell has to point at its new
address. `=A3*2` becomes `=A4*2` without the user touching it, and `=SUM(A1:A3)` becomes
`=SUM(A1:A4)` — it *grows*, because the new blank row landed inside it.

This is the follow-up the README raises, and the payoff for two earlier decisions. References live
in the parsed AST, not in the source text, so a shift is a tree rewrite rather than a regex over
formula strings that would happily rename `A3` inside the string literal `"see A3"`. And `RangeRef`
is one node holding two endpoints instead of an expanded list of `Reference`s, so `SUM(A1:A100000)`
shifts in constant work — and the growth rule falls out for free: shift both endpoints with the
same rule, and a range whose start is above the insertion point and whose end is below is exactly
the range that gets longer. There is no separate "does this range straddle the cut" branch.

Two things force this above SDE-1 tier.

*Atomicity.* An insert touches every cell, every parsed tree and both directions of the dependency
graph. A half-applied insert is unrecoverable — you cannot tell which references have already moved
— so the rewrite is built into a scratch `Sheet` beside the live one and swapped in with two
assignments under the lock. Anything that throws (a row pushed past the grid limit) throws during
the build, and the live sheet has not been touched. This is the same shape as `set`'s cycle
rollback, one level up.

*Re-rendering.* Moving the AST is not enough: `set`'s contract says the stored source and the
dependency edges cannot drift apart, so the shifted tree has to be written back out as formula text
the parser accepts. Hence `_render`, which is precedence-aware so that `=B1+B2*2` does not come
back as `=(B1+(B2*2))`. The round trip is asserted, not assumed.

Client contract delta: one new mutating call, `insert_rows(before_row, count)`, on a `Sheet`
subclass. `set`'s guarantee that an edit costs O(dependents) does *not* extend to it: an insert is
O(cells in the sheet), because a reference anywhere can name a moved cell, and that is inherent
rather than an implementation shortcut. It is atomic in the same sense `set` is — it either applies
completely or leaves the sheet byte-for-byte unchanged — and it raises `RowOverflowError` rather
than silently dropping cells off the bottom of the grid. `get`, `display` and every recalculation
guarantee are unchanged; values after an insert are what they would be had the user typed the
shifted formulas by hand.

Deletion is deliberately not here. Deleting a row that a formula references needs `#REF!`, and
`ErrorValue` is a closed enum in the core — the same wall extension 1 hit. Insert is the half of
the feature that needs no core edit.

    python3 problems/spreadsheet-engine/extension_2_insert_rows.py
"""
from __future__ import annotations

from solution import (
    BinaryOp,
    CellRef,
    Expr,
    FormulaParser,
    FunctionCall,
    LazyRecalculator,
    Literal,
    RangeRef,
    Reference,
    Sheet,
    SpreadsheetError,
    Value,
    _as_text,
)

MAX_ROW = 1_048_576  # the grid is finite; pushing a cell past the bottom must fail loudly


class RowOverflowError(SpreadsheetError):
    """An insert would push a cell or a reference past the last row of the grid."""


# ---------------------------------------------------------------------------
# Shifting: one rule, applied to every address in the sheet
# ---------------------------------------------------------------------------


def shift(ref: CellRef, before_row: int, count: int) -> CellRef:
    """Addresses at or below the cut move down; addresses above it do not move."""
    if ref.row < before_row:
        return ref
    if ref.row + count > MAX_ROW:
        raise RowOverflowError(f"{ref} would move past row {MAX_ROW}")
    return CellRef(ref.col, ref.row + count)


def shift_expr(expr: Expr, before_row: int, count: int) -> Expr:
    """Rebuild the tree with every address shifted. Structure and literals are untouched."""
    if isinstance(expr, Reference):
        return Reference(shift(expr.ref, before_row, count))
    if isinstance(expr, RangeRef):
        # Both endpoints, independently. A range straddling the cut therefore grows.
        return RangeRef(shift(expr.start, before_row, count), shift(expr.end, before_row, count))
    if isinstance(expr, BinaryOp):
        return BinaryOp(
            expr.op,
            shift_expr(expr.left, before_row, count),
            shift_expr(expr.right, before_row, count),
        )
    if isinstance(expr, FunctionCall):
        return FunctionCall(expr.name, tuple(shift_expr(a, before_row, count) for a in expr.args))
    return expr  # Literal: no address inside it, and no string surgery either


# ---------------------------------------------------------------------------
# Rendering the tree back to formula text
# ---------------------------------------------------------------------------

_PRECEDENCE = {
    "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1,
    "&": 2, "+": 2, "-": 2,
    "*": 3, "/": 3,
    "^": 4,
}


def _render(expr: Expr, outer: int = 0, right_operand: bool = False) -> str:
    """Formula text that re-parses to an equivalent tree, with the minimum parentheses."""
    if isinstance(expr, Literal):
        if isinstance(expr.value, bool):
            return "TRUE" if expr.value else "FALSE"
        if isinstance(expr.value, str):
            return f'"{expr.value}"'
        return _as_text(expr.value)
    if isinstance(expr, Reference):
        return str(expr.ref)
    if isinstance(expr, RangeRef):
        return f"{expr.start}:{expr.end}"
    if isinstance(expr, FunctionCall):
        return f"{expr.name}({','.join(_render(a) for a in expr.args)})"
    if isinstance(expr, BinaryOp):
        inner = _PRECEDENCE[expr.op]
        text = f"{_render(expr.left, inner)}{expr.op}{_render(expr.right, inner, True)}"
        # A tie needs brackets only on the right: a-(b-c) differs from a-b-c, a-b+c does not.
        return f"({text})" if inner < outer or (inner == outer and right_operand) else text
    raise TypeError(f"cannot render {type(expr).__name__}")


def render_formula(expr: Expr) -> str:
    return "=" + _render(expr)


# ---------------------------------------------------------------------------
# The sheet
# ---------------------------------------------------------------------------


class ReshapableSheet(Sheet):
    """`Sheet` plus structural edits.

    A subclass rather than a wrapper, and the reason is worth stating: the cell map, the graph and
    the lock are private, and an insert has to replace all three together. A composed façade could
    only read the sheet through `set`/`get` and would be rebuilding it from the outside with the
    lock released between calls — a reader could observe a half-shifted sheet. Structural edits
    belong inside the object that owns the lock.
    """

    def source(self, address: str) -> str:
        """The stored formula text — which an insert rewrites, so a UI can repaint the bar."""
        cell = self._cells.get(CellRef.parse(address))
        return cell.source if cell else ""

    def insert_rows(self, before_row: int, count: int = 1) -> int:
        """Slide rows `before_row`.. down by `count`, rewriting every reference. Returns cells moved.

        Atomic: the shifted sheet is built beside the live one and swapped in at the end, so a
        `RowOverflowError` leaves the caller with the sheet they had.
        """
        if before_row < 1 or count < 1:
            raise ValueError("insert_rows needs a positive row and count")
        with self._lock:
            live = {ref: cell.source for ref, cell in self._cells.items() if cell.source != ""}

            shifted: dict[CellRef, str] = {}
            for ref, src in live.items():  # raises before anything below is reached
                if src.startswith("="):
                    src = render_formula(shift_expr(FormulaParser.parse(src[1:]), before_row, count))
                shifted[shift(ref, before_row, count)] = src

            scratch = Sheet(functions=self.functions)  # its own eager recalculator, discarded after
            for ref in sorted(shifted):
                scratch.set(str(ref), shifted[ref])

            # The swap. Two assignments, both directions of the graph replaced together.
            self._cells = scratch._cells
            self.graph = scratch.graph
            return len(shifted)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

MODEL = [
    ("A1", "120"),
    ("A2", "95"),
    ("A3", "140"),
    ("B1", "=SUM(A1:A3)"),
    ("B2", "=A3*2"),
    ("C1", "=B1+B2"),
    ("D1", '=IF(SUM(A1:A3)>300,"ok","low")'),
]


def build(sheet: ReshapableSheet) -> ReshapableSheet:
    for address, src in MODEL:
        sheet.set(address, src)
    return sheet


def snapshot(sheet: ReshapableSheet, addresses: list[str]) -> dict[str, tuple[str, Value]]:
    return {a: (sheet.source(a), sheet.get(a)) for a in addresses}


def main() -> None:
    sheet = build(ReshapableSheet())
    assert sheet.get("B1") == 355.0 and sheet.get("C1") == 635.0
    print(f"before: B1 {sheet.display('B1')}  B2 {sheet.display('B2')}  C1 {sheet.display('C1')}")

    moved = sheet.insert_rows(before_row=2, count=1)
    assert moved == 7, moved
    print(f"\ninsert one row above row 2 -> rewrote {moved} cells")
    for address in ("B1", "B3", "C1", "D1"):
        print(f"  {address}  {sheet.source(address):<24} = {sheet.display(address)}")

    # The range grew; the plain reference only moved.
    assert sheet.source("B1") == "=SUM(A1:A4)", sheet.source("B1")
    assert sheet.source("B3") == "=A4*2", sheet.source("B3")
    assert sheet.source("C1") == "=B1+B3", sheet.source("C1")
    assert sheet.source("D1") == '=IF(SUM(A1:A4)>300,"ok","low")', sheet.source("D1")

    # A blank row inside a SUM is zero, not an error, so the total is unchanged.
    assert sheet.get("A4") == 140.0 and sheet.get("A2") is None
    assert sheet.get("B1") == 355.0 and sheet.get("B3") == 280.0 and sheet.get("C1") == 635.0
    print(f"  values survive the move: B1 {sheet.display('B1')}, C1 {sheet.display('C1')}")

    # The old edges are gone and the new ones exist -- the point of rebuilding the graph from the
    # rewritten trees rather than patching it. B3 reads A4 now; nothing reads A3 through B3.
    assert sheet.graph.precedents(CellRef.parse("B3")) == {CellRef.parse("A4")}
    assert sheet.graph.dependents(CellRef.parse("A3")) == {CellRef.parse("B1"), CellRef.parse("D1")}
    assert sheet.graph.dependents(CellRef.parse("B2")) == set(), "vacated address must be inert"
    assert sheet.get("B2") is None

    # Typing into the new blank row proves the range really grew: A2 is inside SUM(A1:A4) now.
    sheet.set("A2", "60")
    assert sheet.get("B1") == 415.0 and sheet.get("C1") == 695.0
    order = [str(r) for r in sheet.graph.affected_order(CellRef.parse("A2"))]
    print(f"  typing 60 into the new A2 recomputes {' -> '.join(order)}; C1 {sheet.display('C1')}")
    assert order[0] == "A2" and order[-1] == "C1", order

    # The rewrite is policy independent: same insert under the lazy recalculator, same values.
    lazy = build(ReshapableSheet(recalculator=LazyRecalculator()))
    lazy.insert_rows(before_row=2, count=1)
    lazy.set("A2", "60")
    for address in ("A2", "A4", "B1", "B3", "C1", "D1", "B2"):
        assert lazy.get(address) == sheet.get(address), address
        assert lazy.source(address) == sheet.source(address), address
    print("  the same insert under LazyRecalculator agrees cell for cell")

    # Round trip: what we wrote back out re-parses to the tree we shifted.
    reparsed = FormulaParser.parse(sheet.source("D1")[1:])
    assert render_formula(reparsed) == sheet.source("D1")
    tricky = FormulaParser.parse("A1-(A2-A3)*2+B1")
    assert _render(tricky) == "A1-(A2-A3)*2+B1", _render(tricky)
    print(f"  render is precedence aware: A1-(A2-A3)*2+B1 -> {_render(tricky)}")

    # Atomicity. An insert that would push a cell off the bottom leaves the sheet untouched.
    sheet.set(f"A{MAX_ROW}", "7")
    watched = ["A1", "A2", "A4", "B1", "B3", "C1", "D1", f"A{MAX_ROW}"]
    before = snapshot(sheet, watched)
    try:
        sheet.insert_rows(before_row=2, count=1)
    except RowOverflowError as exc:
        print(f"\nrejected: {exc}")
    else:
        raise AssertionError("overflow should have been rejected")
    assert snapshot(sheet, watched) == before, "a failed insert must change nothing"
    assert sheet.graph.precedents(CellRef.parse("B3")) == {CellRef.parse("A4")}
    print("  sources, values and both graph directions are exactly as they were")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
