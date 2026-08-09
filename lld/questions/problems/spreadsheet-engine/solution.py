"""Spreadsheet Engine -- formulas, a dependency DAG, and topological recalculation.

Central abstraction: a Sheet owns Cells whose formulas are parsed into an expression AST; the
references inside that AST form a directed graph maintained by DependencyGraph, and a
Recalculator walks the affected subgraph in topological order after every edit.
Patterns: Interpreter (Expr AST), Composite (BinaryOp/FunctionCall), Strategy (Recalculator:
eager vs lazy), Registry (FunctionRegistry), Facade (Sheet). Cycles are detected, not tolerated.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Values, errors, references
# ---------------------------------------------------------------------------


class ErrorValue(Enum):
    """Spreadsheet-visible error results. These propagate instead of raising."""

    DIV_ZERO = "#DIV/0!"
    NAME = "#NAME?"
    VALUE = "#VALUE!"


Value = float | str | bool | ErrorValue | None


class SpreadsheetError(Exception):
    """Base class for engine-level failures the caller must handle."""


class FormulaSyntaxError(SpreadsheetError):
    """The formula text could not be parsed."""


class CircularReferenceError(SpreadsheetError):
    """Applying an edit would introduce a cycle in the dependency graph."""

    def __init__(self, path: Sequence[CellRef]) -> None:
        super().__init__(" -> ".join(str(ref) for ref in path))
        self.path = tuple(path)


@dataclass(frozen=True, slots=True, order=True)
class CellRef:
    """An A1-style address. Frozen so it can key the dependency graph."""

    col: int
    row: int

    @staticmethod
    def parse(text: str) -> CellRef:
        i = 0
        while i < len(text) and text[i].isalpha():
            i += 1
        if i == 0 or i == len(text) or not text[i:].isdigit():
            raise FormulaSyntaxError(f"bad cell reference {text!r}")
        col = 0
        for ch in text[:i].upper():
            col = col * 26 + (ord(ch) - 64)
        return CellRef(col, int(text[i:]))

    def __str__(self) -> str:
        col, letters = self.col, ""
        while col:
            col, rem = divmod(col - 1, 26)
            letters = chr(65 + rem) + letters
        return f"{letters}{self.row}"


# ---------------------------------------------------------------------------
# Expression AST -- Interpreter / Composite
# ---------------------------------------------------------------------------


class Expr(ABC):
    """A parsed formula fragment. Evaluation is delegated to an EvalContext."""

    __slots__ = ()

    @abstractmethod
    def evaluate(self, ctx: EvalContext) -> Value: ...

    def references(self) -> Iterator[CellRef]:
        """Every cell this expression reads, used to build the dependency edges."""
        return iter(())


@dataclass(frozen=True, slots=True)
class Literal(Expr):
    value: Value

    def evaluate(self, ctx: EvalContext) -> Value:
        return self.value


@dataclass(frozen=True, slots=True)
class Reference(Expr):
    ref: CellRef

    def evaluate(self, ctx: EvalContext) -> Value:
        return ctx.value_of(self.ref)

    def references(self) -> Iterator[CellRef]:
        yield self.ref


@dataclass(frozen=True, slots=True)
class RangeRef(Expr):
    """Only legal as a function argument; evaluating it alone is a #VALUE! error."""

    start: CellRef
    end: CellRef

    def evaluate(self, ctx: EvalContext) -> Value:
        return ErrorValue.VALUE

    def cells(self) -> list[CellRef]:
        """Row-major order, because CONCAT over a range is order sensitive."""
        lo_c, hi_c = sorted((self.start.col, self.end.col))
        lo_r, hi_r = sorted((self.start.row, self.end.row))
        return [CellRef(c, r) for r in range(lo_r, hi_r + 1) for c in range(lo_c, hi_c + 1)]

    def references(self) -> Iterator[CellRef]:
        yield from self.cells()


@dataclass(frozen=True, slots=True)
class BinaryOp(Expr):
    op: str
    left: Expr
    right: Expr

    def evaluate(self, ctx: EvalContext) -> Value:
        lhs, rhs = self.left.evaluate(ctx), self.right.evaluate(ctx)
        for side in (lhs, rhs):
            if isinstance(side, ErrorValue):
                return side  # errors short-circuit and propagate outward
        if self.op in _COMPARISONS:
            return _COMPARISONS[self.op](lhs, rhs)
        if self.op == "&":
            return _as_text(lhs) + _as_text(rhs)
        a, b = _as_number(lhs), _as_number(rhs)
        if a is None or b is None:
            return ErrorValue.VALUE
        if self.op == "/" and b == 0:
            return ErrorValue.DIV_ZERO
        return _ARITHMETIC[self.op](a, b)

    def references(self) -> Iterator[CellRef]:
        yield from self.left.references()
        yield from self.right.references()


@dataclass(frozen=True, slots=True)
class FunctionCall(Expr):
    name: str
    args: tuple[Expr, ...]

    def evaluate(self, ctx: EvalContext) -> Value:
        fn = ctx.functions.lookup(self.name)
        if fn is None:
            return ErrorValue.NAME
        flat: list[Value] = []
        for arg in self.args:
            if isinstance(arg, RangeRef):
                flat.extend(ctx.value_of(c) for c in arg.cells())
            else:
                flat.append(arg.evaluate(ctx))
        return fn.apply(flat)

    def references(self) -> Iterator[CellRef]:
        for arg in self.args:
            yield from arg.references()


_ARITHMETIC: dict[str, Callable[[float, float], float]] = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
    "^": lambda a, b: a**b,
}
_COMPARISONS: dict[str, Callable[[Value, Value], bool]] = {
    "=": lambda a, b: _as_text(a) == _as_text(b),
    "<>": lambda a, b: _as_text(a) != _as_text(b),
    "<": lambda a, b: (_as_number(a) or 0) < (_as_number(b) or 0),
    ">": lambda a, b: (_as_number(a) or 0) > (_as_number(b) or 0),
    "<=": lambda a, b: (_as_number(a) or 0) <= (_as_number(b) or 0),
    ">=": lambda a, b: (_as_number(a) or 0) >= (_as_number(b) or 0),
}


def _as_number(value: Value) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if value is None or value == "":
        return 0.0  # empty cells read as zero, as in every real spreadsheet
    return None


def _as_text(value: Value) -> str:
    if value is None:
        return ""
    if isinstance(value, ErrorValue):
        return value.value
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# ---------------------------------------------------------------------------
# Function registry -- the "add a new formula function" seam
# ---------------------------------------------------------------------------


class SheetFunction(ABC):
    """A named function callable from a formula. Arguments arrive already flattened."""

    __slots__ = ()

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def apply(self, args: Sequence[Value]) -> Value: ...


@dataclass(frozen=True, slots=True)
class Aggregate(SheetFunction):
    """Numeric reduction over every argument. SUM, MIN, MAX, AVERAGE and COUNT are instances."""

    fn_name: str
    reduce: Callable[[list[float]], Value]

    @property
    def name(self) -> str:
        return self.fn_name

    def apply(self, args: Sequence[Value]) -> Value:
        numbers: list[float] = []
        for arg in args:
            if isinstance(arg, ErrorValue):
                return arg
            if arg is None or arg == "":
                continue
            n = _as_number(arg)
            if n is None:
                return ErrorValue.VALUE
            numbers.append(n)
        return self.reduce(numbers)


class IfFunction(SheetFunction):
    """IF(cond, then, else). Arguments are eagerly evaluated, so both branches must be safe."""

    __slots__ = ()

    @property
    def name(self) -> str:
        return "IF"

    def apply(self, args: Sequence[Value]) -> Value:
        if len(args) != 3:
            return ErrorValue.VALUE
        cond, then, otherwise = args
        if isinstance(cond, ErrorValue):
            return cond
        truthy = cond if isinstance(cond, bool) else bool(_as_number(cond))
        return then if truthy else otherwise


class ConcatFunction(SheetFunction):
    """CONCAT(...) joins every argument as text, preserving range order."""

    __slots__ = ()

    @property
    def name(self) -> str:
        return "CONCAT"

    def apply(self, args: Sequence[Value]) -> Value:
        for arg in args:
            if isinstance(arg, ErrorValue):
                return arg
        return "".join(_as_text(a) for a in args if a is not None and a != "")


class FunctionRegistry:
    """Name -> SheetFunction. Registration is the extension point; the parser stays untouched."""

    def __init__(self) -> None:
        self._functions: dict[str, SheetFunction] = {}

    def register(self, fn: SheetFunction) -> None:
        self._functions[fn.name.upper()] = fn

    def lookup(self, name: str) -> SheetFunction | None:
        return self._functions.get(name.upper())

    def names(self) -> list[str]:
        return sorted(self._functions)


def default_registry() -> FunctionRegistry:
    registry = FunctionRegistry()
    for fn in (
        Aggregate("SUM", sum),
        Aggregate("MIN", lambda xs: min(xs, default=0.0)),
        Aggregate("MAX", lambda xs: max(xs, default=0.0)),
        Aggregate("AVERAGE", lambda xs: sum(xs) / len(xs) if xs else ErrorValue.DIV_ZERO),
        Aggregate("COUNT", lambda xs: float(len(xs))),
        IfFunction(),
        ConcatFunction(),
    ):
        registry.register(fn)
    return registry


# ---------------------------------------------------------------------------
# Formula parser -- tokenizer plus recursive descent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Token:
    kind: str  # NUMBER | STRING | NAME | OP | LPAREN | RPAREN | COMMA | COLON | END
    text: str


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    while i < len(src):
        ch = src[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit() or (ch == "." and i + 1 < len(src) and src[i + 1].isdigit()):
            j = i
            while j < len(src) and (src[j].isdigit() or src[j] == "."):
                j += 1
            tokens.append(Token("NUMBER", src[i:j]))
            i = j
        elif ch.isalpha() or ch == "_":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            tokens.append(Token("NAME", src[i:j]))
            i = j
        elif ch == '"':
            j = src.find('"', i + 1)
            if j < 0:
                raise FormulaSyntaxError("unterminated string literal")
            tokens.append(Token("STRING", src[i + 1 : j]))
            i = j + 1
        elif src[i : i + 2] in ("<=", ">=", "<>"):
            tokens.append(Token("OP", src[i : i + 2]))
            i += 2
        elif ch in "+-*/^&=<>":
            tokens.append(Token("OP", ch))
            i += 1
        elif ch in "(),:":
            kind = {"(": "LPAREN", ")": "RPAREN", ",": "COMMA", ":": "COLON"}[ch]
            tokens.append(Token(kind, ch))
            i += 1
        else:
            raise FormulaSyntaxError(f"unexpected character {ch!r}")
    tokens.append(Token("END", ""))
    return tokens


class FormulaParser:
    """comparison := sum (cmp sum)* ; sum := term (('+'|'-'|'&') term)* ;
    term := power (('*'|'/') power)* ; power := unary ('^' unary)* ; unary := '-'? atom"""

    def __init__(self, tokens: Sequence[Token]) -> None:
        self._tokens = tokens
        self._i = 0

    @staticmethod
    def parse(formula: str) -> Expr:
        parser = FormulaParser(tokenize(formula))
        expr = parser._comparison()
        if parser._peek().kind != "END":
            raise FormulaSyntaxError(f"trailing input {parser._peek().text!r}")
        return expr

    def _comparison(self) -> Expr:
        node = self._sum()
        while self._peek().kind == "OP" and self._peek().text in _COMPARISONS:
            op = self._next().text
            node = BinaryOp(op, node, self._sum())
        return node

    def _sum(self) -> Expr:
        node = self._term()
        while self._peek().kind == "OP" and self._peek().text in "+-&":
            op = self._next().text
            node = BinaryOp(op, node, self._term())
        return node

    def _term(self) -> Expr:
        node = self._power()
        while self._peek().kind == "OP" and self._peek().text in "*/":
            op = self._next().text
            node = BinaryOp(op, node, self._power())
        return node

    def _power(self) -> Expr:
        node = self._unary()
        if self._peek().kind == "OP" and self._peek().text == "^":
            self._next()
            return BinaryOp("^", node, self._power())  # right associative
        return node

    def _unary(self) -> Expr:
        if self._peek().kind == "OP" and self._peek().text == "-":
            self._next()
            return BinaryOp("-", Literal(0.0), self._unary())
        return self._atom()

    def _atom(self) -> Expr:
        token = self._next()
        if token.kind == "NUMBER":
            return Literal(float(token.text))
        if token.kind == "STRING":
            return Literal(token.text)
        if token.kind == "LPAREN":
            inner = self._comparison()
            self._expect("RPAREN")
            return inner
        if token.kind == "NAME":
            if self._peek().kind == "LPAREN":
                self._next()
                args: list[Expr] = []
                if self._peek().kind != "RPAREN":
                    args.append(self._comparison())
                    while self._peek().kind == "COMMA":
                        self._next()
                        args.append(self._comparison())
                self._expect("RPAREN")
                return FunctionCall(token.text, tuple(args))
            if token.text.upper() in ("TRUE", "FALSE"):
                return Literal(token.text.upper() == "TRUE")
            start = CellRef.parse(token.text)
            if self._peek().kind == "COLON":
                self._next()
                return RangeRef(start, CellRef.parse(self._expect("NAME").text))
            return Reference(start)
        raise FormulaSyntaxError(f"unexpected token {token.text!r}")

    def _peek(self) -> Token:
        return self._tokens[self._i]

    def _next(self) -> Token:
        token = self._tokens[self._i]
        self._i += 1
        return token

    def _expect(self, kind: str) -> Token:
        token = self._next()
        if token.kind != kind:
            raise FormulaSyntaxError(f"expected {kind}, got {token.text!r}")
        return token


# ---------------------------------------------------------------------------
# Cells and the dependency graph
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Cell:
    ref: CellRef
    source: str = ""
    expr: Expr | None = None  # None means the source is a literal
    value: Value = None


class DependencyGraph:
    """Bidirectional adjacency over CellRefs: what a cell reads, and who reads it.

    Keeping both directions is the whole trick. Precedents give cycle detection, dependents
    give the recalculation frontier, and both are needed in O(1) per edit.
    """

    def __init__(self) -> None:
        self._precedents: dict[CellRef, set[CellRef]] = {}
        self._dependents: dict[CellRef, set[CellRef]] = {}

    def set_precedents(self, ref: CellRef, precedents: Iterable[CellRef]) -> None:
        for old in self._precedents.get(ref, set()):
            self._dependents[old].discard(ref)
        new = set(precedents)
        self._precedents[ref] = new
        for p in new:
            self._dependents.setdefault(p, set()).add(ref)

    def precedents(self, ref: CellRef) -> set[CellRef]:
        return self._precedents.get(ref, set())

    def dependents(self, ref: CellRef) -> set[CellRef]:
        return self._dependents.get(ref, set())

    def find_cycle(self, start: CellRef) -> list[CellRef] | None:
        """Depth-first walk over precedents. Returns the offending path for the error message.

        The stack is explicit, not the interpreter's. A spreadsheet's precedent chain is as deep
        as the user cares to make it — `A1=A2`, `A2=A3`, ... is a perfectly ordinary column-fill —
        and a recursive walk turns that into a `RecursionError` at around 1000 cells, which is
        both the wrong error and one this class cannot honestly promise not to raise.
        """
        path: list[CellRef] = []
        seen: set[CellRef] = {start}
        # Each frame is (ref, iterator over its unvisited precedents). Popping a frame is the
        # `path.pop()` of the recursive version.
        stack: list[tuple[CellRef, Iterator[CellRef]]] = [(start, iter(sorted(self.precedents(start))))]
        path.append(start)

        while stack:
            ref, children = stack[-1]
            advanced = False
            for p in children:
                if p == start:
                    return [*path, start]
                if p not in seen:
                    seen.add(p)
                    path.append(p)
                    stack.append((p, iter(sorted(self.precedents(p)))))
                    advanced = True
                    break
            if not advanced:
                stack.pop()
                path.pop()
        return None

    def affected_order(self, changed: CellRef) -> list[CellRef]:
        """Kahn's algorithm over the changed cell plus its transitive dependents."""
        affected: set[CellRef] = set()
        queue = deque([changed])
        while queue:
            ref = queue.popleft()
            if ref in affected:
                continue
            affected.add(ref)
            queue.extend(self.dependents(ref))
        indegree = {r: len(self.precedents(r) & affected) for r in affected}
        ready = deque(sorted(r for r, d in indegree.items() if d == 0))
        order: list[CellRef] = []
        while ready:
            ref = ready.popleft()
            order.append(ref)
            for dep in sorted(self.dependents(ref) & affected):
                indegree[dep] -= 1
                if indegree[dep] == 0:
                    ready.append(dep)
        return order


# ---------------------------------------------------------------------------
# Evaluation context and recalculation strategies
# ---------------------------------------------------------------------------


class EvalContext(ABC):
    """What an Expr needs in order to evaluate: cell values and the function table."""

    functions: FunctionRegistry

    @abstractmethod
    def value_of(self, ref: CellRef) -> Value: ...


class Recalculator(ABC):
    """When and in what order recomputation happens. Same results, different timing."""

    @abstractmethod
    def on_change(self, sheet: Sheet, changed: CellRef) -> None: ...

    @abstractmethod
    def value(self, sheet: Sheet, ref: CellRef) -> Value: ...


class EagerRecalculator(Recalculator):
    """Recompute the affected subgraph immediately, in topological order.

    Every read is then O(1), which is what a UI wants: the grid repaints from cached values.
    """

    def on_change(self, sheet: Sheet, changed: CellRef) -> None:
        for ref in sheet.graph.affected_order(changed):
            sheet.store_value(ref, sheet.compute(ref))

    def value(self, sheet: Sheet, ref: CellRef) -> Value:
        return sheet.cached(ref)


class LazyRecalculator(Recalculator):
    """Mark the affected subgraph dirty and recompute on read.

    Better for batch loads and for sheets where most cells are off-screen; the cost is that
    the first read after an edit pays for the whole chain.
    """

    def __init__(self) -> None:
        self._dirty: set[CellRef] = set()
        self.recomputes = 0

    def on_change(self, sheet: Sheet, changed: CellRef) -> None:
        self._dirty.update(sheet.graph.affected_order(changed))

    def value(self, sheet: Sheet, ref: CellRef) -> Value:
        if ref in self._dirty:
            self._dirty.discard(ref)  # discard first: precedents recurse back through here
            self.recomputes += 1
            sheet.store_value(ref, sheet.compute(ref))
        return sheet.cached(ref)


# ---------------------------------------------------------------------------
# Sheet -- the facade
# ---------------------------------------------------------------------------


class Sheet(EvalContext):
    """Cells, graph and recalculation policy behind set/get.

    The lock guards the cell map, the graph and the value cache together: an edit mutates all
    three and a concurrent read of a half-applied edit would see values from two generations.
    """

    def __init__(
        self,
        functions: FunctionRegistry | None = None,
        recalculator: Recalculator | None = None,
    ) -> None:
        self.functions = functions or default_registry()
        self.graph = DependencyGraph()
        self._recalc = recalculator or EagerRecalculator()
        self._cells: dict[CellRef, Cell] = {}
        self._lock = threading.RLock()

    # -- editing -------------------------------------------------------------

    def set(self, address: str, source: str) -> None:
        """Parse, relink dependencies, reject cycles, then recalculate."""
        ref = CellRef.parse(address)
        with self._lock:
            cell = self._cells.setdefault(ref, Cell(ref))
            previous_source, previous_precedents = cell.source, self.graph.precedents(ref)
            expr = FormulaParser.parse(source[1:]) if source.startswith("=") else None
            cell.source, cell.expr = source, expr
            self.graph.set_precedents(ref, expr.references() if expr else ())
            if cycle := self.graph.find_cycle(ref):
                cell.source, cell.expr = previous_source, self._reparse(previous_source)
                self.graph.set_precedents(ref, previous_precedents)
                raise CircularReferenceError(cycle)
            self._recalc.on_change(self, ref)

    @staticmethod
    def _reparse(source: str) -> Expr | None:
        return FormulaParser.parse(source[1:]) if source.startswith("=") else None

    # -- reading -------------------------------------------------------------

    def get(self, address: str) -> Value:
        with self._lock:
            return self._recalc.value(self, CellRef.parse(address))

    def display(self, address: str) -> str:
        return _as_text(self.get(address))

    def value_of(self, ref: CellRef) -> Value:
        return self._recalc.value(self, ref)

    # -- hooks used by the recalculators -------------------------------------

    def compute(self, ref: CellRef) -> Value:
        cell = self._cells.get(ref)
        if cell is None:
            return None
        if cell.expr is None:
            return _literal_value(cell.source)
        return cell.expr.evaluate(self)

    def cached(self, ref: CellRef) -> Value:
        cell = self._cells.get(ref)
        return cell.value if cell else None

    def store_value(self, ref: CellRef, value: Value) -> None:
        self._cells.setdefault(ref, Cell(ref)).value = value


def _literal_value(source: str) -> Value:
    if source == "":
        return None
    try:
        return float(source)
    except ValueError:
        return source


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    sheet = Sheet()
    print(f"functions registered: {', '.join(sheet.functions.names())}")

    print("\nquarterly revenue model")
    model = [("A1", "120"), ("A2", "95"), ("A3", "140")]
    model += [(f"B{i}", f"=A{i}*1.1") for i in (1, 2, 3)]
    model += [("C1", "=SUM(A1:A3)"), ("C2", "=SUM(B1:B3)"), ("C3", "=C2-C1")]
    model += [("D1", '=IF(C3>0,"growth","decline")')]
    for address, source in model:
        sheet.set(address, source)
    print(f"  C1 total actual   = {sheet.display('C1')}")
    print(f"  C2 total forecast = {round(float(sheet.get('C2')), 2)}")
    print(f"  C3 delta          = {round(float(sheet.get('C3')), 2)}")
    print(f"  D1 verdict        = {sheet.display('D1')}")
    assert sheet.get("C1") == 355.0
    assert sheet.display("D1") == "growth"

    print("\nedit A2 and watch the change ripple through the DAG")
    order = [str(r) for r in sheet.graph.affected_order(CellRef.parse("A2"))]
    print(f"  recalculation order: {' -> '.join(order)}")
    sheet.set("A2", "5")
    assert sheet.get("C1") == 265.0, sheet.get("C1")
    assert sheet.display("D1") == "growth"
    print(f"  C1 is now {sheet.display('C1')} and only {len(order)} cells were recomputed")

    print("\ntext, ranges and error propagation")
    sheet.set("E1", '="Q"&"1"')
    sheet.set("E2", "=CONCAT(A1:A3)")
    sheet.set("E3", "=A1/0")
    sheet.set("E4", "=E3+1")
    sheet.set("E5", "=NOSUCHFN(1)")
    print(f"  E1 {sheet.display('E1')}   E2 {sheet.display('E2')}")
    print(f"  E3 {sheet.display('E3')}  E4 {sheet.display('E4')} (errors propagate)")
    print(f"  E5 {sheet.display('E5')}  (unknown function, not a crash)")
    assert sheet.get("E4") is ErrorValue.DIV_ZERO
    assert sheet.get("E5") is ErrorValue.NAME

    print("\ncycle detection rolls the edit back")
    sheet.set("F1", "=A1+1")
    try:
        sheet.set("A1", "=F1+1")
    except CircularReferenceError as exc:
        print(f"  rejected: {exc}")
    else:
        raise AssertionError("cycle should have been rejected")
    assert sheet.get("A1") == 120.0, "A1 must keep its pre-edit value"
    assert sheet.get("F1") == 121.0
    print(f"  A1 still {sheet.display('A1')}, F1 still {sheet.display('F1')}")

    print("\nswapping in the lazy recalculator")
    lazy = LazyRecalculator()
    batch = Sheet(recalculator=lazy)
    batch.set("A1", "1")
    for i in range(2, 12):
        batch.set(f"A{i}", f"=A{i - 1}+1")
    assert lazy.recomputes == 0, "nothing computed until something is read"
    assert batch.get("A11") == 11.0
    print(f"  loaded an 11-cell chain with 0 recomputes, then one read cost {lazy.recomputes}")

    print("\nall spreadsheet assertions passed")


if __name__ == "__main__":
    demo()
