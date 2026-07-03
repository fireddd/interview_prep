"""
Machine Coding Exercise — Day 82: Spreadsheet / Formula Engine
Time limit: 90 minutes

Asked (in various forms) at: Databricks, Airbnb, Google.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the calculation engine of a spreadsheet. Cells are addressed like "A1"
and hold either a literal number or a FORMULA that references other cells, e.g.
"=A1+B2*3" or "=SUM(A1:A3)". Reading a cell returns its computed value. When a
cell changes, every cell that transitively depends on it recalculates. Circular
references (A1=B1, B1=A1) are detected and rejected with a clear error.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. set_cell(addr, raw) where raw is a literal number OR a formula starting "=".
   get_value(addr) returns the computed number (0 for a never-set cell).
2. Formulas: + - * / with precedence and parentheses, cell references, numeric
   literals, and SUM(A1:A3) over a rectangular range. NO eval() — write a real
   tokenizer + recursive-descent parser.
3. Setting a cell recomputes only the affected cells (it + transitive
   dependents) in topological order, NOT the whole sheet.
4. Reject a set that creates a cycle (direct/transitive/self) with CycleError,
   leaving the sheet unchanged.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic, no input(), NO eval()/exec().

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add AVG(range) and MIN(range) WITHOUT changing the tokenizer, parser, or engine
— prove the function-registry seam holds (OCP).

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (tokenizer / parser / AST / engine) |
extensibility & OCP (new function = one registry entry) | correctness & edge
cases (precedence, transitive recompute, range SUM, cycle rejection,
empty-cell-as-zero, divide-by-zero) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is eval() the wrong tool here, beyond "it's unsafe"?
Q2. Which classic pattern lets each AST node compute its own value, and how
    does the parser encode operator precedence without a precedence table?
Q3. Why recompute in topological order instead of just re-running every cell?
Q4. How does a single DFS give you BOTH cycle detection and a valid recompute
    order?
Q5. When a set would create a cycle, why validate against a trial graph before
    mutating the cell's stored formula?

--- ANSWERS ---
A1. eval() can't model spreadsheet semantics: empty cells as 0, ranges,
    per-cell dependency tracking, or cycle detection — and it would execute
    arbitrary Python. A parser gives you an AST you can inspect for references
    and evaluate with your own rules.
A2. Interpreter pattern — each node's evaluate() computes itself. Precedence is
    encoded in the grammar's recursion depth: expr(+ -) calls term(* /) calls
    factor(unary) calls primary; lower-precedence rules sit higher up.
A3. Full recompute is O(cells) per edit and order-fragile: a cell may be
    evaluated before its inputs are fresh. Topological order guarantees every
    input is computed first, and you touch only the affected sub-graph.
A4. DFS with a "visiting" set: re-entering a node currently on the recursion
    stack means a back-edge = cycle; the post-order in which nodes finish is a
    reverse topological order.
A5. So a rejected edit is transactional — the sheet is left byte-for-byte
    unchanged. Mutating first then discovering the cycle would corrupt state.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional


class FormulaError(Exception):
    pass


class ParseError(FormulaError):
    pass


class EvalError(FormulaError):
    pass


class CycleError(FormulaError):
    pass


class Tokenizer:
    def tokenize(self, src: str) -> list:
        # TODO(you): produce tokens for NUM, CELL, FUNC, OP, parens, comma, colon.
        # Disambiguate CELL vs FUNC by peeking for a following '('.
        raise NotImplementedError


class Parser:
    def __init__(self, tokens: list):
        # TODO(you): store tokens + a position cursor
        raise NotImplementedError

    def parse(self):
        # TODO(you): recursive descent: expr -> term -> factor -> primary.
        # Return an AST whose nodes can evaluate() and report references().
        raise NotImplementedError


class FunctionRegistry:
    def register(self, name: str, fn) -> None:
        # TODO(you): store name -> callable(list[float]) -> float
        raise NotImplementedError

    def call(self, name: str, values: list) -> float:
        raise NotImplementedError


class SpreadsheetEngine:
    def __init__(self, funcs: Optional[FunctionRegistry] = None):
        # TODO(you): cell map, dependents map, tokenizer, function registry
        raise NotImplementedError

    def set_cell(self, addr: str, raw) -> None:
        # TODO(you): parse (if formula), reject cycles, update deps, recompute affected
        raise NotImplementedError

    def get_value(self, addr: str) -> float:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

@dataclass(frozen=True)
class _Tok:
    kind: str
    text: str


class _Tokenizer:
    _OPS = set("+-*/")

    def tokenize(self, src: str) -> list:
        toks: list = []
        i, n = 0, len(src)
        while i < n:
            c = src[i]
            if c.isspace():
                i += 1
                continue
            if c.isdigit() or (c == "." and i + 1 < n and src[i + 1].isdigit()):
                j = i
                while j < n and (src[j].isdigit() or src[j] == "."):
                    j += 1
                toks.append(_Tok("NUM", src[i:j])); i = j
            elif c.isalpha():
                j = i
                while j < n and src[j].isalnum():
                    j += 1
                word = src[i:j]
                k = j
                while k < n and src[k].isspace():
                    k += 1
                kind = "FUNC" if (k < n and src[k] == "(") else "CELL"
                toks.append(_Tok(kind, word.upper())); i = j
            elif c in self._OPS:
                toks.append(_Tok("OP", c)); i += 1
            elif c == "(":
                toks.append(_Tok("LPAREN", c)); i += 1
            elif c == ")":
                toks.append(_Tok("RPAREN", c)); i += 1
            elif c == ",":
                toks.append(_Tok("COMMA", c)); i += 1
            elif c == ":":
                toks.append(_Tok("COLON", c)); i += 1
            else:
                raise ParseError(f"unexpected character {c!r}")
        return toks


class _Expr(ABC):
    @abstractmethod
    def evaluate(self, lookup, funcs) -> float: ...
    @abstractmethod
    def references(self) -> set: ...


@dataclass
class _Num(_Expr):
    value: float
    def evaluate(self, lookup, funcs): return self.value
    def references(self): return set()


@dataclass
class _CellRef(_Expr):
    addr: str
    def evaluate(self, lookup, funcs): return lookup(self.addr)
    def references(self): return {self.addr}


@dataclass
class _RangeRef(_Expr):
    start: str
    end: str
    def cells(self): return _expand_range(self.start, self.end)
    def evaluate(self, lookup, funcs):
        raise EvalError("range is not a scalar")
    def references(self): return set(self.cells())


@dataclass
class _Neg(_Expr):
    operand: _Expr
    def evaluate(self, lookup, funcs): return -self.operand.evaluate(lookup, funcs)
    def references(self): return self.operand.references()


@dataclass
class _BinOp(_Expr):
    op: str
    left: _Expr
    right: _Expr
    def evaluate(self, lookup, funcs):
        a = self.left.evaluate(lookup, funcs)
        b = self.right.evaluate(lookup, funcs)
        if self.op == "+": return a + b
        if self.op == "-": return a - b
        if self.op == "*": return a * b
        if b == 0: raise EvalError("division by zero")
        return a / b
    def references(self): return self.left.references() | self.right.references()


@dataclass
class _FuncCall(_Expr):
    name: str
    args: list
    def evaluate(self, lookup, funcs):
        vals: list = []
        for arg in self.args:
            if isinstance(arg, _RangeRef):
                vals.extend(lookup(c) for c in arg.cells())
            else:
                vals.append(arg.evaluate(lookup, funcs))
        return funcs.call(self.name, vals)
    def references(self):
        r: set = set()
        for a in self.args:
            r |= a.references()
        return r


def _split_addr(addr: str):
    i = 0
    while i < len(addr) and addr[i].isalpha():
        i += 1
    col, row = addr[:i], addr[i:]
    if not col or not row or not row.isdigit():
        raise ParseError(f"bad address {addr!r}")
    return col, int(row)


def _col_to_index(col: str) -> int:
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx


def _index_to_col(idx: int) -> str:
    out = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def _expand_range(start: str, end: str) -> list:
    c1, r1 = _split_addr(start)
    c2, r2 = _split_addr(end)
    x1, x2 = _col_to_index(c1), _col_to_index(c2)
    lo_c, hi_c = min(x1, x2), max(x1, x2)
    lo_r, hi_r = min(r1, r2), max(r1, r2)
    return [f"{_index_to_col(x)}{r}"
            for x in range(lo_c, hi_c + 1)
            for r in range(lo_r, hi_r + 1)]


class _Parser:
    def __init__(self, tokens: list):
        self._toks = tokens
        self._pos = 0

    def parse(self) -> _Expr:
        node = self._expr()
        if self._pos != len(self._toks):
            raise ParseError("trailing tokens")
        return node

    def _peek(self):
        return self._toks[self._pos] if self._pos < len(self._toks) else None

    def _advance(self):
        t = self._toks[self._pos]; self._pos += 1; return t

    def _expect(self, kind: str):
        t = self._peek()
        if t is None or t.kind != kind:
            raise ParseError(f"expected {kind}, got {t}")
        return self._advance()

    def _expr(self):
        node = self._term()
        while (t := self._peek()) and t.kind == "OP" and t.text in "+-":
            op = self._advance().text
            node = _BinOp(op, node, self._term())
        return node

    def _term(self):
        node = self._factor()
        while (t := self._peek()) and t.kind == "OP" and t.text in "*/":
            op = self._advance().text
            node = _BinOp(op, node, self._factor())
        return node

    def _factor(self):
        t = self._peek()
        if t and t.kind == "OP" and t.text == "-":
            self._advance()
            return _Neg(self._factor())
        return self._primary()

    def _primary(self):
        t = self._peek()
        if t is None:
            raise ParseError("unexpected end")
        if t.kind == "NUM":
            self._advance(); return _Num(float(t.text))
        if t.kind == "FUNC":
            return self._funccall()
        if t.kind == "CELL":
            self._advance(); _split_addr(t.text); return _CellRef(t.text)
        if t.kind == "LPAREN":
            self._advance(); node = self._expr(); self._expect("RPAREN"); return node
        raise ParseError(f"unexpected token {t}")

    def _funccall(self):
        name = self._advance().text
        self._expect("LPAREN")
        args = [self._arg()]
        while (t := self._peek()) and t.kind == "COMMA":
            self._advance(); args.append(self._arg())
        self._expect("RPAREN")
        return _FuncCall(name, args)

    def _arg(self):
        t = self._peek()
        nxt = self._toks[self._pos + 1] if self._pos + 1 < len(self._toks) else None
        if t and t.kind == "CELL" and nxt and nxt.kind == "COLON":
            start = self._advance().text
            self._advance()
            end = self._expect("CELL").text
            return _RangeRef(start, end)
        return self._expr()


class _Registry:
    def __init__(self):
        self._funcs: dict = {}

    def register(self, name: str, fn) -> None:
        self._funcs[name.upper()] = fn

    def call(self, name: str, values: list) -> float:
        fn = self._funcs.get(name.upper())
        if fn is None:
            raise EvalError(f"unknown function {name!r}")
        return fn(values)


def _default_registry() -> _Registry:
    r = _Registry()
    r.register("SUM", lambda xs: float(sum(xs)))
    return r


@dataclass
class _Cell:
    addr: str
    raw: str = ""
    ast: Optional[_Expr] = None
    literal: float = 0.0
    value: float = 0.0
    depends_on: set = field(default_factory=set)


class _Engine:
    def __init__(self, funcs: Optional[_Registry] = None):
        self._cells: dict = {}
        self._dependents: dict = {}
        self._funcs = funcs or _default_registry()
        self._tok = _Tokenizer()

    def set_cell(self, addr: str, raw) -> None:
        addr = addr.upper()
        _split_addr(addr)
        s = str(raw).strip()
        if s.startswith("="):
            ast = self._parse(s[1:]); deps = ast.references()
        else:
            ast = None; deps = set()
        self._assert_no_cycle(addr, deps)
        cell = self._cells.get(addr) or _Cell(addr)
        self._detach(cell)
        cell.raw = s; cell.ast = ast; cell.depends_on = deps
        if ast is None:
            cell.literal = float(s) if s else 0.0
        self._cells[addr] = cell
        self._attach(cell)
        self._recompute(addr)

    def get_value(self, addr: str) -> float:
        c = self._cells.get(addr.upper())
        return c.value if c else 0.0

    def _parse(self, body: str) -> _Expr:
        toks = self._tok.tokenize(body)
        if not toks:
            raise ParseError("empty formula")
        return _Parser(toks).parse()

    def _attach(self, cell: _Cell):
        for d in cell.depends_on:
            self._dependents.setdefault(d, set()).add(cell.addr)

    def _detach(self, cell: _Cell):
        for d in cell.depends_on:
            if d in self._dependents:
                self._dependents[d].discard(cell.addr)

    def _assert_no_cycle(self, addr: str, new_deps: set):
        def deps_of(node):
            if node == addr:
                return new_deps
            c = self._cells.get(node)
            return c.depends_on if c else set()
        visiting: set = set(); done: set = set()

        def visit(node):
            if node in done:
                return
            if node in visiting:
                raise CycleError(f"circular reference involving {node}")
            visiting.add(node)
            for nxt in deps_of(node):
                visit(nxt)
            visiting.discard(node); done.add(node)
        visit(addr)

    def _recompute(self, start: str):
        for addr in self._topo(start):
            self._eval(addr)

    def _topo(self, start: str) -> list:
        affected: set = set(); stack = [start]
        while stack:
            node = stack.pop()
            if node in affected:
                continue
            affected.add(node)
            stack.extend(self._dependents.get(node, ()))
        order: list = []; seen: set = set()

        def visit(node):
            if node in seen:
                return
            seen.add(node)
            c = self._cells.get(node)
            if c:
                for d in c.depends_on:
                    if d in affected:
                        visit(d)
            order.append(node)
        for node in affected:
            visit(node)
        return order

    def _eval(self, addr: str):
        c = self._cells.get(addr)
        if c is None:
            return
        c.value = c.literal if c.ast is None else c.ast.evaluate(self._lookup, self._funcs)

    def _lookup(self, addr: str) -> float:
        c = self._cells.get(addr)
        return c.value if c else 0.0


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    eng = _Engine()

    # literals + empty-cell-as-zero
    eng.set_cell("A1", 10)
    eng.set_cell("A2", 20)
    eng.set_cell("A3", "5")
    assert eng.get_value("A1") == 10
    assert eng.get_value("A3") == 5
    assert eng.get_value("Z9") == 0

    # precedence + parentheses
    eng.set_cell("B1", "=A1+A2*3")
    eng.set_cell("B2", "=(A1+A2)*3")
    assert eng.get_value("B1") == 70
    assert eng.get_value("B2") == 90

    # SUM range
    eng.set_cell("C1", "=SUM(A1:A3)")
    assert eng.get_value("C1") == 35

    # transitive recompute
    eng.set_cell("D1", "=B1+C1")
    assert eng.get_value("D1") == 105
    eng.set_cell("A1", 100)
    assert eng.get_value("B1") == 160
    assert eng.get_value("C1") == 125
    assert eng.get_value("D1") == 285

    # division + divide-by-zero
    eng.set_cell("E1", "=A2/A3")
    assert eng.get_value("E1") == 4
    eng.set_cell("E2", 0)
    try:
        eng.set_cell("E3", "=A2/E2")
        assert False
    except EvalError:
        pass

    # cycle rejection leaves sheet unchanged
    cyc = _Engine()
    cyc.set_cell("A1", "=B1")
    cyc.set_cell("B1", 7)
    assert cyc.get_value("A1") == 7
    try:
        cyc.set_cell("B1", "=A1")
        assert False
    except CycleError:
        pass
    assert cyc.get_value("B1") == 7
    assert cyc.get_value("A1") == 7

    # self-reference
    try:
        cyc.set_cell("C1", "=C1+1")
        assert False
    except CycleError:
        pass

    # EXTENSION: AVG + MIN, zero engine change
    reg = _default_registry()
    reg.register("AVG", lambda xs: sum(xs) / len(xs) if xs else 0.0)
    reg.register("MIN", lambda xs: min(xs) if xs else 0.0)
    ext = _Engine(reg)
    ext.set_cell("A1", 2); ext.set_cell("A2", 4); ext.set_cell("A3", 9)
    ext.set_cell("B1", "=AVG(A1:A3)")
    ext.set_cell("B2", "=MIN(A1:A3)")
    assert ext.get_value("B1") == 5
    assert ext.get_value("B2") == 2
    ext.set_cell("A3", 99)
    assert ext.get_value("B1") == 35
    assert ext.get_value("B2") == 2


if __name__ == "__main__":
    tests()
    print("All tests passed.")
