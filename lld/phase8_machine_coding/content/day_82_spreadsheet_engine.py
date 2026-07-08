"""
=============================================================================
Day 82 — Spreadsheet / Formula Engine (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Databricks, Airbnb, Google.

This is a 90-minute "machine coding" round: you build a working, tested program
end-to-end. Marks are for a running demo, clean SRP-respecting classes, and the
ability to bolt on the mid-round "live extension" without touching the engine.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the calculation engine of a spreadsheet (think the guts of Excel / Google
Sheets, minus the UI). Cells are addressed like "A1". A cell holds either a
literal number or a FORMULA referencing other cells, e.g. "=A1+B2*3" or
"=SUM(A1:A3)". Reading a cell returns its computed value. When a cell changes,
every cell that (transitively) depends on it RECALCULATES. Circular references
(A1=B1, B1=A1) are detected and rejected with a clear error.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. set_cell(addr, raw): raw is a literal number (int/float or its string form)
   OR a formula string beginning with "=". get_value(addr) returns the computed
   number (0 for an empty/never-set cell).
2. Formulas support + - * / with correct precedence and parentheses, cell
   references (A1, B2, ...), numeric literals, and functions over a range such
   as SUM(A1:A3). NO eval() — a real tokenizer + recursive-descent parser.
3. Dependency graph: setting a cell recomputes exactly the cells that depend on
   it, transitively, in topological order — NOT a full-sheet recompute.
4. Cycle detection: a set that would create a cycle (direct or transitive) is
   rejected with CycleError and leaves the sheet unchanged.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), no randomness. NO eval()/exec().

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- What is the value of an empty cell referenced by a formula? (Treat as 0.)
- Should a rejected (cyclic) set leave the previous formula intact? (Yes —
  validate against a trial graph, mutate only if acyclic.)
- Do we recompute the whole sheet on every edit, or only affected cells? (Only
  the affected sub-graph, in topological order — discuss the perf difference.)
- Are ranges only rectangular (A1:A3, A1:C1, A1:B2)? (Yes, rectangular blocks.)
- Division by zero — raise or produce a sentinel? (Raise EvalError.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Strings/dates/booleans as cell values (numbers only).
- UI, rendering, persistence, undo/redo, multi-sheet references.
- Concurrency / thread-safety (single-threaded model).
- Lazy/on-demand evaluation (we recompute eagerly on set).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add an AVG(range) / MIN(range) / MAX(range) function." Enabled by the
  function REGISTRY: register one more callable keyed by name. The tokenizer,
  parser, and engine do not change.
- (Others they might throw:) a COUNT function; a MOD operator; unary minus
  (already supported); absolute vs relative references.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Tokenizer, Parser, AST nodes, Engine each own one job.
- Extensibility & OCP: new function = one registry entry, zero engine edits.
- Correctness & edge cases: precedence, parentheses, transitive recompute,
  range SUM, cycle rejection, empty-cell-as-zero, divide-by-zero.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Token / Tokenizer        — raw formula string -> stream of tokens.
  Expr (AST) + subclasses  — Num, CellRef, RangeRef, BinOp, FuncCall, Neg.
  Parser                   — recursive-descent: tokens -> AST (precedence).
  FunctionRegistry         — name -> callable over a list of numbers (OCP seam).
  Cell                     — raw text, parsed AST (or None), cached value, deps.
  SpreadsheetEngine        — Facade: set_cell/get_value, dep graph, topo recompute.

Patterns & why:
  Interpreter        — the AST evaluates itself against a value-lookup callback.
  Recursive descent  — clean precedence without eval(); each grammar rule = a method.
  Registry (Strategy family) — functions injected by name; add one, engine unchanged (OCP).
  Facade             — SpreadsheetEngine is the single public surface.
  Dependency graph + topological sort — recompute only the affected sub-graph;
                       DFS with a visiting-set gives cycle detection for free.

Why topo recompute vs naive full recompute:
  Naive = re-evaluate every cell on each edit: O(cells * formula_size) per edit
  and wrong if evaluated in the wrong order. Topological recompute touches only
  the dirtied cell plus its transitive dependents, each exactly once, in an
  order where every input is already fresh — O(affected + edges) per edit.

TIME BUDGET (90 min):
  10 read/clarify + design classes
  20 tokenizer + AST node types
  20 recursive-descent parser (precedence, refs, ranges, funcs)
  20 engine: dep graph, topo recompute, cycle detection
  10 function registry (SUM) + wiring
  10 main() demo + asserts + AVG/MIN live extension
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional


# --- Errors -----------------------------------------------------------------

class FormulaError(Exception):
    """Base for all spreadsheet engine errors."""


class ParseError(FormulaError):
    """Malformed formula (bad tokens / grammar)."""


class EvalError(FormulaError):
    """Runtime evaluation failure (e.g. divide by zero, unknown function)."""


class CycleError(FormulaError):
    """A set that would create a circular reference."""


# --- Tokenizer --------------------------------------------------------------

@dataclass(frozen=True)
class Token:
    kind: str   # 'NUM' | 'CELL' | 'FUNC' | 'OP' | 'LPAREN' | 'RPAREN' | 'COMMA' | 'COLON'
    text: str


class Tokenizer:
    """Turns a formula body (without the leading '=') into a token list.

    Single responsibility: lexical analysis only. Knows nothing of grammar or
    evaluation. A CELL like 'A1' and a FUNC like 'SUM' are both alphanumeric,
    so we disambiguate by peeking for a following '('.
    """

    _OPS = set("+-*/")

    def tokenize(self, src: str) -> list[Token]:
        tokens: list[Token] = []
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
                tokens.append(Token("NUM", src[i:j]))
                i = j
            elif c.isalpha():
                j = i
                while j < n and src[j].isalnum():
                    j += 1
                word = src[i:j]
                # a name immediately followed by '(' is a function call
                k = j
                while k < n and src[k].isspace():
                    k += 1
                if k < n and src[k] == "(":
                    tokens.append(Token("FUNC", word.upper()))
                else:
                    tokens.append(Token("CELL", word.upper()))
                i = j
            elif c in self._OPS:
                tokens.append(Token("OP", c))
                i += 1
            elif c == "(":
                tokens.append(Token("LPAREN", c))
                i += 1
            elif c == ")":
                tokens.append(Token("RPAREN", c))
                i += 1
            elif c == ",":
                tokens.append(Token("COMMA", c))
                i += 1
            elif c == ":":
                tokens.append(Token("COLON", c))
                i += 1
            else:
                raise ParseError(f"unexpected character {c!r} in formula")
        return tokens


# --- AST (Interpreter pattern) ----------------------------------------------

class Expr(ABC):
    """An expression node that can evaluate itself and report its cell refs."""

    @abstractmethod
    def evaluate(self, lookup: Callable[[str], float],
                 funcs: "FunctionRegistry") -> float: ...

    @abstractmethod
    def references(self) -> set[str]:
        """All single-cell addresses this expression depends on (ranges expanded)."""


@dataclass
class Num(Expr):
    value: float

    def evaluate(self, lookup, funcs) -> float:
        return self.value

    def references(self) -> set[str]:
        return set()


@dataclass
class CellRef(Expr):
    addr: str

    def evaluate(self, lookup, funcs) -> float:
        return lookup(self.addr)

    def references(self) -> set[str]:
        return {self.addr}


@dataclass
class RangeRef(Expr):
    """A rectangular range like A1:B2, used only as a function argument."""
    start: str
    end: str

    def cells(self) -> list[str]:
        return _expand_range(self.start, self.end)

    def evaluate(self, lookup, funcs) -> float:
        # A bare range has no scalar value; only functions consume it.
        raise EvalError("a range cannot be used as a scalar value")

    def references(self) -> set[str]:
        return set(self.cells())


@dataclass
class Neg(Expr):
    operand: Expr

    def evaluate(self, lookup, funcs) -> float:
        return -self.operand.evaluate(lookup, funcs)

    def references(self) -> set[str]:
        return self.operand.references()


@dataclass
class BinOp(Expr):
    op: str
    left: Expr
    right: Expr

    def evaluate(self, lookup, funcs) -> float:
        a = self.left.evaluate(lookup, funcs)
        b = self.right.evaluate(lookup, funcs)
        if self.op == "+":
            return a + b
        if self.op == "-":
            return a - b
        if self.op == "*":
            return a * b
        if self.op == "/":
            if b == 0:
                raise EvalError("division by zero")
            return a / b
        raise EvalError(f"unknown operator {self.op!r}")

    def references(self) -> set[str]:
        return self.left.references() | self.right.references()


@dataclass
class FuncCall(Expr):
    name: str
    args: list[Expr]

    def evaluate(self, lookup, funcs) -> float:
        # Flatten arguments (ranges -> their cells) into a numeric list.
        values: list[float] = []
        for arg in self.args:
            if isinstance(arg, RangeRef):
                values.extend(lookup(c) for c in arg.cells())
            else:
                values.append(arg.evaluate(lookup, funcs))
        return funcs.call(self.name, values)

    def references(self) -> set[str]:
        refs: set[str] = set()
        for arg in self.args:
            refs |= arg.references()
        return refs


# --- Address helpers --------------------------------------------------------

def _split_addr(addr: str) -> tuple[str, int]:
    i = 0
    while i < len(addr) and addr[i].isalpha():
        i += 1
    col, row = addr[:i], addr[i:]
    if not col or not row or not row.isdigit():
        raise ParseError(f"bad cell address {addr!r}")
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


def _expand_range(start: str, end: str) -> list[str]:
    c1, r1 = _split_addr(start)
    c2, r2 = _split_addr(end)
    x1, x2 = _col_to_index(c1), _col_to_index(c2)
    lo_c, hi_c = min(x1, x2), max(x1, x2)
    lo_r, hi_r = min(r1, r2), max(r1, r2)
    cells: list[str] = []
    for x in range(lo_c, hi_c + 1):
        for r in range(lo_r, hi_r + 1):
            cells.append(f"{_index_to_col(x)}{r}")
    return cells


# --- Parser (recursive descent) ---------------------------------------------

class Parser:
    """Grammar (precedence low -> high):

        expr    := term (('+' | '-') term)*
        term    := factor (('*' | '/') factor)*
        factor  := '-' factor | primary
        primary := NUM | funccall | ref | '(' expr ')'
        funccall:= FUNC '(' arglist ')'
        arglist := arg (',' arg)*
        arg     := range | expr
        range   := CELL ':' CELL
        ref     := CELL

    Single responsibility: syntax only. Emits an AST; never evaluates.
    """

    def __init__(self, tokens: list[Token]):
        self._toks = tokens
        self._pos = 0

    def parse(self) -> Expr:
        node = self._expr()
        if self._pos != len(self._toks):
            raise ParseError("trailing tokens after a complete expression")
        return node

    # -- helpers --
    def _peek(self) -> Optional[Token]:
        return self._toks[self._pos] if self._pos < len(self._toks) else None

    def _advance(self) -> Token:
        tok = self._toks[self._pos]
        self._pos += 1
        return tok

    def _expect(self, kind: str) -> Token:
        tok = self._peek()
        if tok is None or tok.kind != kind:
            raise ParseError(f"expected {kind}, got {tok}")
        return self._advance()

    # -- grammar rules --
    def _expr(self) -> Expr:
        node = self._term()
        while (t := self._peek()) and t.kind == "OP" and t.text in "+-":
            op = self._advance().text
            node = BinOp(op, node, self._term())
        return node

    def _term(self) -> Expr:
        node = self._factor()
        while (t := self._peek()) and t.kind == "OP" and t.text in "*/":
            op = self._advance().text
            node = BinOp(op, node, self._factor())
        return node

    def _factor(self) -> Expr:
        t = self._peek()
        if t and t.kind == "OP" and t.text == "-":
            self._advance()
            return Neg(self._factor())
        return self._primary()

    def _primary(self) -> Expr:
        t = self._peek()
        if t is None:
            raise ParseError("unexpected end of formula")
        if t.kind == "NUM":
            self._advance()
            return Num(float(t.text))
        if t.kind == "FUNC":
            return self._funccall()
        if t.kind == "CELL":
            self._advance()
            _split_addr(t.text)  # validate shape early
            return CellRef(t.text)
        if t.kind == "LPAREN":
            self._advance()
            node = self._expr()
            self._expect("RPAREN")
            return node
        raise ParseError(f"unexpected token {t}")

    def _funccall(self) -> Expr:
        name = self._advance().text
        self._expect("LPAREN")
        args = [self._arg()]
        while (t := self._peek()) and t.kind == "COMMA":
            self._advance()
            args.append(self._arg())
        self._expect("RPAREN")
        return FuncCall(name, args)

    def _arg(self) -> Expr:
        # A range is CELL ':' CELL; otherwise a normal expression.
        t = self._peek()
        nxt = self._toks[self._pos + 1] if self._pos + 1 < len(self._toks) else None
        if t and t.kind == "CELL" and nxt and nxt.kind == "COLON":
            start = self._advance().text
            self._advance()  # colon
            end = self._expect("CELL").text
            return RangeRef(start, end)
        return self._expr()


# --- Function registry (OCP seam) -------------------------------------------

class FunctionRegistry:
    """name -> callable(list[float]) -> float. Add a function without touching
    the tokenizer, parser, or engine (Open/Closed Principle)."""

    def __init__(self):
        self._funcs: dict[str, Callable[[list[float]], float]] = {}

    def register(self, name: str, fn: Callable[[list[float]], float]) -> None:
        self._funcs[name.upper()] = fn

    def call(self, name: str, values: list[float]) -> float:
        fn = self._funcs.get(name.upper())
        if fn is None:
            raise EvalError(f"unknown function {name!r}")
        return fn(values)


def default_registry() -> FunctionRegistry:
    reg = FunctionRegistry()
    reg.register("SUM", lambda xs: float(sum(xs)))
    return reg


# --- Cell -------------------------------------------------------------------

@dataclass
class Cell:
    addr: str
    raw: str = ""                       # what the user typed
    ast: Optional[Expr] = None          # parsed formula, or None for a literal
    literal: float = 0.0                # value when not a formula
    value: float = 0.0                  # last computed value (cache)
    depends_on: set[str] = field(default_factory=set)  # cells this one reads


# --- Engine (Facade) --------------------------------------------------------

class SpreadsheetEngine:
    def __init__(self, funcs: Optional[FunctionRegistry] = None):
        self._cells: dict[str, Cell] = {}
        self._dependents: dict[str, set[str]] = {}  # cell -> cells that read it
        self._funcs = funcs or default_registry()
        self._tokenizer = Tokenizer()

    # -- public API ----------------------------------------------------------

    def set_cell(self, addr: str, raw) -> None:
        addr = addr.upper()
        _split_addr(addr)  # reject a bad target address up front
        raw_str = str(raw).strip()

        if raw_str.startswith("="):
            ast = self._parse(raw_str[1:])
            new_deps = ast.references()
        else:
            ast = None
            new_deps = set()

        # Validate: would this edit create a cycle? Test against a trial graph
        # BEFORE mutating anything, so a rejected set leaves the sheet intact.
        self._assert_no_cycle(addr, new_deps)

        # Commit the structural change.
        cell = self._cells.get(addr) or Cell(addr)
        self._detach_deps(cell)
        cell.raw = raw_str
        cell.ast = ast
        cell.depends_on = new_deps
        if ast is None:
            cell.literal = float(raw_str) if raw_str else 0.0
        self._cells[addr] = cell
        self._attach_deps(cell)

        # Recompute only this cell + its transitive dependents, in topo order.
        self._recompute_affected(addr)

    def get_value(self, addr: str) -> float:
        cell = self._cells.get(addr.upper())
        return cell.value if cell else 0.0

    # -- parsing -------------------------------------------------------------

    def _parse(self, body: str) -> Expr:
        tokens = self._tokenizer.tokenize(body)
        if not tokens:
            raise ParseError("empty formula")
        return Parser(tokens).parse()

    # -- dependency bookkeeping ---------------------------------------------

    def _attach_deps(self, cell: Cell) -> None:
        for dep in cell.depends_on:
            self._dependents.setdefault(dep, set()).add(cell.addr)

    def _detach_deps(self, cell: Cell) -> None:
        for dep in cell.depends_on:
            if dep in self._dependents:
                self._dependents[dep].discard(cell.addr)

    # -- cycle detection -----------------------------------------------------

    def _assert_no_cycle(self, addr: str, new_deps: set[str]) -> None:
        """DFS from addr over the would-be dependency edges. If we can reach
        addr again, the edit closes a cycle."""
        def deps_of(node: str) -> set[str]:
            if node == addr:
                return new_deps  # use the proposed deps for the edited cell
            c = self._cells.get(node)
            return c.depends_on if c else set()

        visiting: set[str] = set()
        done: set[str] = set()

        def visit(node: str) -> None:
            if node in done:
                return
            if node in visiting:
                raise CycleError(
                    f"circular reference detected involving {node}")
            visiting.add(node)
            for nxt in deps_of(node):
                visit(nxt)
            visiting.discard(node)
            done.add(node)

        visit(addr)

    # -- recomputation -------------------------------------------------------

    def _recompute_affected(self, start: str) -> None:
        order = self._topo_affected(start)
        for addr in order:
            self._evaluate_cell(addr)

    def _topo_affected(self, start: str) -> list[str]:
        """Topological order of {start} plus every transitive dependent, so
        each cell is evaluated only after all of ITS inputs are fresh."""
        # 1. collect the affected set (start + all downstream dependents)
        affected: set[str] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            if node in affected:
                continue
            affected.add(node)
            stack.extend(self._dependents.get(node, ()))

        # 2. topological sort within the affected sub-graph via DFS post-order
        order: list[str] = []
        seen: set[str] = set()

        def visit(node: str) -> None:
            if node in seen:
                return
            seen.add(node)
            cell = self._cells.get(node)
            if cell:
                for dep in cell.depends_on:
                    if dep in affected:
                        visit(dep)
            order.append(node)  # inputs appended before this node

        for node in affected:
            visit(node)
        return order

    def _evaluate_cell(self, addr: str) -> None:
        cell = self._cells.get(addr)
        if cell is None:
            return
        if cell.ast is None:
            cell.value = cell.literal
        else:
            cell.value = cell.ast.evaluate(self._lookup, self._funcs)

    def _lookup(self, addr: str) -> float:
        """Value of a referenced cell; an empty/never-set cell reads as 0."""
        cell = self._cells.get(addr)
        return cell.value if cell else 0.0


# --- Demo -------------------------------------------------------------------

def main() -> None:
    eng = SpreadsheetEngine()

    # ---- Literals -------------------------------------------------------
    eng.set_cell("A1", 10)
    eng.set_cell("A2", 20)
    eng.set_cell("A3", "5")           # string form of a literal
    assert eng.get_value("A1") == 10
    assert eng.get_value("A3") == 5
    assert eng.get_value("Z9") == 0    # never-set cell reads as 0
    print("[ok] literals + empty-cell-as-zero")

    # ---- Formula with precedence + parentheses --------------------------
    eng.set_cell("B1", "=A1+A2*3")     # 10 + 60 = 70
    eng.set_cell("B2", "=(A1+A2)*3")   # 90
    assert eng.get_value("B1") == 70
    assert eng.get_value("B2") == 90
    print("[ok] operator precedence + parentheses")

    # ---- Range SUM ------------------------------------------------------
    eng.set_cell("C1", "=SUM(A1:A3)")  # 10 + 20 + 5 = 35
    assert eng.get_value("C1") == 35
    print("[ok] SUM(range)")

    # ---- Transitive recompute on change ---------------------------------
    eng.set_cell("D1", "=B1+C1")       # 70 + 35 = 105
    assert eng.get_value("D1") == 105
    eng.set_cell("A1", 100)            # A1 feeds B1 -> D1, and A1 in C1 range
    # B1 = 100 + 60 = 160 ; C1 = 100 + 20 + 5 = 125 ; D1 = 160 + 125 = 285
    assert eng.get_value("B1") == 160
    assert eng.get_value("C1") == 125
    assert eng.get_value("D1") == 285
    print("[ok] transitive recompute in topological order")

    # ---- Division + divide-by-zero --------------------------------------
    eng.set_cell("E1", "=A2/A3")       # 20 / 5 = 4
    assert eng.get_value("E1") == 4
    eng.set_cell("E2", 0)
    try:
        eng.set_cell("E3", "=A2/E2")
        assert False, "expected divide-by-zero"
    except EvalError:
        pass
    print("[ok] division + divide-by-zero raises")

    # ---- Cycle rejection, sheet left unchanged --------------------------
    cyc = SpreadsheetEngine()
    cyc.set_cell("A1", "=B1")
    cyc.set_cell("B1", 7)
    assert cyc.get_value("A1") == 7
    try:
        cyc.set_cell("B1", "=A1")      # A1=B1, B1=A1 -> cycle
        assert False, "expected CycleError"
    except CycleError:
        pass
    assert cyc.get_value("B1") == 7    # rejected set left B1 intact
    assert cyc.get_value("A1") == 7
    print("[ok] cycle detected + rejected without corrupting sheet")

    # ---- Self reference is a cycle too ----------------------------------
    try:
        cyc.set_cell("C1", "=C1+1")
        assert False, "expected CycleError for self-reference"
    except CycleError:
        pass
    print("[ok] self-reference rejected")

    # ---- LIVE EXTENSION: add AVG + MIN, zero engine change --------------
    reg = default_registry()
    reg.register("AVG", lambda xs: sum(xs) / len(xs) if xs else 0.0)
    reg.register("MIN", lambda xs: min(xs) if xs else 0.0)
    ext = SpreadsheetEngine(funcs=reg)
    ext.set_cell("A1", 2)
    ext.set_cell("A2", 4)
    ext.set_cell("A3", 9)
    ext.set_cell("B1", "=AVG(A1:A3)")  # (2+4+9)/3 = 5
    ext.set_cell("B2", "=MIN(A1:A3)")  # 2
    assert ext.get_value("B1") == 5
    assert ext.get_value("B2") == 2
    # and it still recomputes transitively:
    ext.set_cell("A3", 99)             # AVG -> 35, MIN unchanged -> 2
    assert ext.get_value("B1") == 35
    assert ext.get_value("B2") == 2
    print("[ok] AVG/MIN live extension via registry (no engine change)")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - NO eval(). A tokenizer + recursive-descent parser gives correct precedence
#   (expr -> term -> factor) and safe, auditable evaluation. Each grammar rule
#   is one method; each AST node evaluates itself (Interpreter pattern).
# - Functions live in a registry keyed by name. Adding AVG/MIN/MAX mid-round is
#   one register() call — the tokenizer, parser, and engine never change (OCP).
# - The dependency graph (cell -> dependents) plus a topological sort means an
#   edit recomputes ONLY the affected sub-graph, each cell once, in an order
#   where every input is already fresh. Naive full-sheet recompute is both
#   slower (O(cells) per edit) and order-fragile.
# - Cycle detection is a DFS with a "visiting" set over the *proposed* edges;
#   validating on a trial graph before mutating means a rejected set leaves the
#   sheet byte-for-byte unchanged (transactional edit).
# - SRP throughout: Tokenizer (lex), Parser (syntax), Expr nodes (evaluate),
#   FunctionRegistry (functions), SpreadsheetEngine (graph + orchestration).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Topological sorting — computing a valid recalculation order
#   over the cell dependency DAG —
#   https://en.wikipedia.org/wiki/Topological_sorting
# - Refactoring.Guru: Observer pattern — propagating a changed cell's new
#   value to its dependents —
#   https://refactoring.guru/design-patterns/observer
# =============================================================================
