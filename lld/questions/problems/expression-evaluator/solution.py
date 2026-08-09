"""Expression evaluator: tokenizer -> Pratt parser -> AST -> Visitor-based evaluation.

The central abstraction is the three-stage pipeline. A Tokenizer turns text into Tokens; a Pratt
(precedence-climbing) parser turns Tokens into an immutable Expr tree using per-token binding
powers; Visitors walk that tree to evaluate it, print it, or collect its free variables.
Patterns: Interpreter/Composite (Expr tree), Visitor (Evaluator, Printer, VariableCollector),
Strategy (Function implementations), Registry (Environment, function table), Builder (parser).
"""

from __future__ import annotations

import math
import operator
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Iterator, Mapping, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ExpressionError(Exception):
    """Base class carrying the source position, which is what makes an error useful."""

    def __init__(self, message: str, position: int = -1) -> None:
        super().__init__(f"{message} (at {position})" if position >= 0 else message)
        self.position = position


class TokenizeError(ExpressionError):
    """Unrecognised character."""


class ParseError(ExpressionError):
    """Well-formed tokens in an ill-formed order."""


class EvaluationError(ExpressionError):
    """Tree is valid but cannot be evaluated: unknown name, bad arity, divide by zero."""


class UndefinedVariableError(EvaluationError):
    pass


class UndefinedFunctionError(EvaluationError):
    pass


class ArityError(EvaluationError):
    pass


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


class TokenType(Enum):
    NUMBER = "number"
    IDENT = "ident"
    OP = "op"
    LPAREN = "("
    RPAREN = ")"
    COMMA = ","
    EOF = "eof"


@dataclass(frozen=True, slots=True)
class Token:
    type: TokenType
    text: str
    position: int
    value: float | None = None

    def __str__(self) -> str:
        return f"{self.type.value}:{self.text}"


_SPEC: tuple[tuple[TokenType, re.Pattern[str]], ...] = (
    (TokenType.NUMBER, re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")),
    (TokenType.IDENT, re.compile(r"[A-Za-z_]\w*")),
    (TokenType.LPAREN, re.compile(r"\(")),
    (TokenType.RPAREN, re.compile(r"\)")),
    (TokenType.COMMA, re.compile(r",")),
    # Longest-first inside the operator alternation: `<=` must be tried before `<`, or
    # `a <= b` lexes as `<` followed by `=` and the parser reports a baffling error.
    (TokenType.OP, re.compile(r"<=|>=|==|!=|&&|\|\||[+\-*/%^<>!?:]")),
)


class Tokenizer:
    """Scanner. Deliberately separate from the parser: the parser then never touches
    characters, and an error at this stage is unambiguously a lexical one."""

    def __init__(self, source: str) -> None:
        self._source = source
        self._pos = 0

    def __iter__(self) -> Iterator[Token]:
        return iter(self.tokens())

    def tokens(self) -> list[Token]:
        found: list[Token] = []
        while self._pos < len(self._source):
            if self._source[self._pos].isspace():
                self._pos += 1
                continue
            token = self._next()
            found.append(token)
        found.append(Token(TokenType.EOF, "", self._pos))
        return found

    def _next(self) -> Token:
        for kind, pattern in _SPEC:
            match = pattern.match(self._source, self._pos)
            if match:
                text, start = match.group(), self._pos
                self._pos = match.end()
                value = float(text) if kind is TokenType.NUMBER else None
                return Token(kind, text, start, value)
        raise TokenizeError(f"unexpected character {self._source[self._pos]!r}", self._pos)


# ---------------------------------------------------------------------------
# AST (Composite). Immutable, so a parsed expression can be cached and shared.
# ---------------------------------------------------------------------------


class Expr(ABC):
    """Node of the abstract syntax tree. `accept` is the Visitor hook: behaviour lives in
    visitors, not in the nodes, so adding 'compile to Python' or 'compute the derivative'
    does not touch a single node class."""

    @abstractmethod
    def accept(self, visitor: "Visitor") -> Any: ...


@dataclass(frozen=True, slots=True)
class Literal(Expr):
    value: float

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_literal(self)


@dataclass(frozen=True, slots=True)
class Variable(Expr):
    name: str
    position: int = -1

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_variable(self)


@dataclass(frozen=True, slots=True)
class Unary(Expr):
    op: str
    operand: Expr
    position: int = -1

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_unary(self)


@dataclass(frozen=True, slots=True)
class Binary(Expr):
    op: str
    left: Expr
    right: Expr
    position: int = -1

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_binary(self)


@dataclass(frozen=True, slots=True)
class Call(Expr):
    name: str
    args: tuple[Expr, ...]
    position: int = -1

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_call(self)


@dataclass(frozen=True, slots=True)
class Conditional(Expr):
    """`cond ? a : b`. Present specifically because it must NOT evaluate both branches,
    which is the case that proves the evaluator is a real interpreter and not a fold."""

    condition: Expr
    when_true: Expr
    when_false: Expr
    position: int = -1

    def accept(self, visitor: "Visitor") -> Any:
        return visitor.visit_conditional(self)


# ---------------------------------------------------------------------------
# Precedence table
# ---------------------------------------------------------------------------


class Associativity(Enum):
    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True, slots=True)
class InfixRule:
    """Binding power plus associativity. Pratt parsing needs exactly these two numbers:
    a left binding power to decide whether to keep consuming, and the power to recurse with."""

    precedence: int
    associativity: Associativity = Associativity.LEFT

    @property
    def right_power(self) -> int:
        return self.precedence if self.associativity is Associativity.RIGHT \
            else self.precedence + 1


# Higher binds tighter. Grouped so the table reads like the language reference.
INFIX: dict[str, InfixRule] = {
    "||": InfixRule(1),
    "&&": InfixRule(2),
    "==": InfixRule(3), "!=": InfixRule(3),
    "<": InfixRule(4), ">": InfixRule(4), "<=": InfixRule(4), ">=": InfixRule(4),
    "+": InfixRule(5), "-": InfixRule(5),
    "*": InfixRule(6), "/": InfixRule(6), "%": InfixRule(6),
    "^": InfixRule(7, Associativity.RIGHT),
}
# Unary minus binds tighter than `*` but *looser* than `^`, so `-2 ^ 2` is -(2^2) = -4,
# matching Python and ordinary mathematical notation. Setting this to 8 would give 4 and is
# the single most common precedence bug in hand-written expression parsers.
PREFIX_POWER = 7
TERNARY_POWER = 1  # `?:` is right-associative and binds looser than ||


# ---------------------------------------------------------------------------
# Pratt parser
# ---------------------------------------------------------------------------


class Parser:
    """Precedence-climbing (Pratt) parser.

    One method per token *role* — `_prefix` for a token in prefix position, `_infix` for a
    token in infix position — and one loop that compares binding powers. Adding an operator
    is a row in INFIX; there is no grammar rule per precedence level, which is the whole
    reason to prefer this over recursive descent for expressions."""

    def __init__(self, tokens: Sequence[Token]) -> None:
        self._tokens = list(tokens)
        self._index = 0

    @classmethod
    def parse_source(cls, source: str) -> Expr:
        return cls(Tokenizer(source).tokens()).parse()

    # -- token helpers -----------------------------------------------------
    @property
    def _current(self) -> Token:
        return self._tokens[self._index]

    def _advance(self) -> Token:
        token = self._tokens[self._index]
        self._index += 1
        return token

    def _expect(self, kind: TokenType, text: str | None = None) -> Token:
        token = self._current
        if token.type is not kind or (text is not None and token.text != text):
            expected = text or kind.value
            raise ParseError(f"expected {expected!r} but found {token.text or 'end of input'!r}",
                             token.position)
        return self._advance()

    # -- entry point -------------------------------------------------------
    def parse(self) -> Expr:
        expr = self._expression(0)
        if self._current.type is not TokenType.EOF:
            raise ParseError(f"unexpected trailing {self._current.text!r}",
                             self._current.position)
        return expr

    def _expression(self, min_power: int) -> Expr:
        """The Pratt loop: parse a prefix, then keep absorbing infix operators whose
        binding power is at least `min_power`. Everything about precedence and
        associativity is in that comparison and in `InfixRule.right_power`."""
        left = self._prefix()
        while True:
            token = self._current
            if token.type is TokenType.OP and token.text in INFIX:
                rule = INFIX[token.text]
                if rule.precedence < min_power:
                    break
                self._advance()
                right = self._expression(rule.right_power)
                left = Binary(token.text, left, right, token.position)
            elif token.type is TokenType.OP and token.text == "?" \
                    and TERNARY_POWER >= min_power:
                left = self._conditional(left)
            else:
                break
        return left

    def _conditional(self, condition: Expr) -> Expr:
        question = self._advance()
        when_true = self._expression(0)
        self._expect(TokenType.OP, ":")
        when_false = self._expression(TERNARY_POWER)  # right-associative
        return Conditional(condition, when_true, when_false, question.position)

    def _prefix(self) -> Expr:
        token = self._advance()
        if token.type is TokenType.NUMBER:
            assert token.value is not None
            return Literal(token.value)
        if token.type is TokenType.IDENT:
            if self._current.type is TokenType.LPAREN:
                return self._call(token)
            return Variable(token.text, token.position)
        if token.type is TokenType.LPAREN:
            inner = self._expression(0)
            self._expect(TokenType.RPAREN)
            return inner
        if token.type is TokenType.OP and token.text in ("-", "+", "!"):
            return Unary(token.text, self._expression(PREFIX_POWER), token.position)
        raise ParseError(f"unexpected {token.text or 'end of input'!r}", token.position)

    def _call(self, name: Token) -> Expr:
        self._expect(TokenType.LPAREN)
        args: list[Expr] = []
        if self._current.type is not TokenType.RPAREN:
            args.append(self._expression(0))
            while self._current.type is TokenType.COMMA:
                self._advance()
                args.append(self._expression(0))
        self._expect(TokenType.RPAREN)
        return Call(name.text, tuple(args), name.position)


# ---------------------------------------------------------------------------
# Environment and functions (Registry + Strategy)
# ---------------------------------------------------------------------------


class Function(ABC):
    """A callable with a declared arity, so `max(1)` fails with a useful message rather
    than a TypeError from inside the implementation."""

    name: str = "fn"
    min_args: int = 0
    max_args: int | None = None

    @abstractmethod
    def __call__(self, args: Sequence[float]) -> float: ...

    def check_arity(self, count: int, position: int) -> None:
        if count < self.min_args or (self.max_args is not None and count > self.max_args):
            upper = "any" if self.max_args is None else self.max_args
            raise ArityError(f"{self.name} takes {self.min_args}..{upper} args, got {count}",
                             position)


class SimpleFunction(Function):
    def __init__(self, name: str, fn: Callable[..., float], min_args: int,
                 max_args: int | None) -> None:
        self.name, self._fn = name, fn
        self.min_args, self.max_args = min_args, max_args

    def __call__(self, args: Sequence[float]) -> float:
        return float(self._fn(*args))


class VariadicFunction(Function):
    """Second implementation, showing the seam is real: takes the whole sequence."""

    def __init__(self, name: str, fn: Callable[[Sequence[float]], float],
                 min_args: int = 1) -> None:
        self.name, self._fn, self.min_args, self.max_args = name, fn, min_args, None

    def __call__(self, args: Sequence[float]) -> float:
        return float(self._fn(args))


class Environment:
    """Variable and function registry, with an optional parent for lexical scoping.
    Lookup walks the chain, so a local shadow does not mutate the enclosing scope."""

    def __init__(self, variables: Mapping[str, float] | None = None,
                 functions: Mapping[str, Function] | None = None,
                 parent: "Environment | None" = None) -> None:
        self._variables: dict[str, float] = dict(variables or {})
        self._functions: dict[str, Function] = dict(functions or {})
        self._parent = parent

    def child(self, **variables: float) -> "Environment":
        return Environment(variables, None, self)

    def define(self, name: str, value: float) -> None:
        self._variables[name] = value

    def register(self, function: Function) -> None:
        self._functions[function.name] = function

    def lookup(self, name: str, position: int) -> float:
        scope: Environment | None = self
        while scope is not None:
            if name in scope._variables:
                return scope._variables[name]
            scope = scope._parent
        raise UndefinedVariableError(f"undefined variable {name!r}", position)

    def function(self, name: str, position: int) -> Function:
        scope: Environment | None = self
        while scope is not None:
            if name in scope._functions:
                return scope._functions[name]
            scope = scope._parent
        raise UndefinedFunctionError(f"undefined function {name!r}", position)


def standard_environment(**variables: float) -> Environment:
    env = Environment(variables)
    env.define("pi", math.pi)
    env.define("e", math.e)
    for fn in (
        SimpleFunction("sqrt", math.sqrt, 1, 1),
        SimpleFunction("abs", abs, 1, 1),
        SimpleFunction("floor", math.floor, 1, 1),
        SimpleFunction("pow", math.pow, 2, 2),
        VariadicFunction("max", max),
        VariadicFunction("min", min),
        VariadicFunction("sum", lambda xs: float(sum(xs)), 0),
    ):
        env.register(fn)
    return env


# ---------------------------------------------------------------------------
# Visitors
# ---------------------------------------------------------------------------


class Visitor(ABC):
    """One method per node type. Adding a node type breaks every visitor at compile time
    in a typed language, and here at first traversal — which is the trade Visitor makes:
    easy to add operations, harder to add node types."""

    @abstractmethod
    def visit_literal(self, node: Literal) -> Any: ...

    @abstractmethod
    def visit_variable(self, node: Variable) -> Any: ...

    @abstractmethod
    def visit_unary(self, node: Unary) -> Any: ...

    @abstractmethod
    def visit_binary(self, node: Binary) -> Any: ...

    @abstractmethod
    def visit_call(self, node: Call) -> Any: ...

    @abstractmethod
    def visit_conditional(self, node: Conditional) -> Any: ...


def _truthy(value: float) -> bool:
    return value != 0.0


class Evaluator(Visitor):
    """Computes a value. Booleans are 1.0/0.0 so the language has one type; that is a
    deliberate simplification and the one I would revisit first."""

    _BINARY: dict[str, Callable[[float, float], float]] = {
        "+": operator.add, "-": operator.sub, "*": operator.mul, "%": operator.mod,
        "^": operator.pow,
        "<": lambda a, b: float(a < b), ">": lambda a, b: float(a > b),
        "<=": lambda a, b: float(a <= b), ">=": lambda a, b: float(a >= b),
        "==": lambda a, b: float(a == b), "!=": lambda a, b: float(a != b),
    }

    def __init__(self, env: Environment) -> None:
        self._env = env
        self.node_count = 0

    def evaluate(self, node: Expr) -> float:
        return node.accept(self)

    def visit_literal(self, node: Literal) -> float:
        self.node_count += 1
        return node.value

    def visit_variable(self, node: Variable) -> float:
        self.node_count += 1
        return self._env.lookup(node.name, node.position)

    def visit_unary(self, node: Unary) -> float:
        self.node_count += 1
        value = node.operand.accept(self)
        if node.op == "-":
            return -value
        if node.op == "+":
            return value
        return 0.0 if _truthy(value) else 1.0

    def visit_binary(self, node: Binary) -> float:
        self.node_count += 1
        # Short-circuit before touching the right operand: `x != 0 && 10 / x > 1` must not
        # divide when x is zero. A visitor that eagerly evaluates both children cannot do
        # this, which is why evaluation lives here and not in the nodes.
        if node.op == "&&":
            return 1.0 if _truthy(node.left.accept(self)) \
                and _truthy(node.right.accept(self)) else 0.0
        if node.op == "||":
            return 1.0 if _truthy(node.left.accept(self)) \
                or _truthy(node.right.accept(self)) else 0.0
        left, right = node.left.accept(self), node.right.accept(self)
        if node.op == "/":
            if right == 0:
                raise EvaluationError("division by zero", node.position)
            return left / right
        return self._BINARY[node.op](left, right)

    def visit_call(self, node: Call) -> float:
        self.node_count += 1
        function = self._env.function(node.name, node.position)
        function.check_arity(len(node.args), node.position)
        return function([arg.accept(self) for arg in node.args])

    def visit_conditional(self, node: Conditional) -> float:
        self.node_count += 1
        branch = node.when_true if _truthy(node.condition.accept(self)) else node.when_false
        return branch.accept(self)


class Printer(Visitor):
    """Renders the tree back to fully parenthesised source. This is the cheapest possible
    proof that precedence and associativity parsed the way you claim."""

    def render(self, node: Expr) -> str:
        return node.accept(self)

    def visit_literal(self, node: Literal) -> str:
        return f"{node.value:g}"

    def visit_variable(self, node: Variable) -> str:
        return node.name

    def visit_unary(self, node: Unary) -> str:
        return f"({node.op}{node.operand.accept(self)})"

    def visit_binary(self, node: Binary) -> str:
        return f"({node.left.accept(self)} {node.op} {node.right.accept(self)})"

    def visit_call(self, node: Call) -> str:
        return f"{node.name}({', '.join(a.accept(self) for a in node.args)})"

    def visit_conditional(self, node: Conditional) -> str:
        return (f"({node.condition.accept(self)} ? {node.when_true.accept(self)}"
                f" : {node.when_false.accept(self)})")


class VariableCollector(Visitor):
    """Third visitor, added without touching a node class — which is the claim Visitor
    makes and this file has to actually demonstrate."""

    def __init__(self) -> None:
        self.names: set[str] = set()

    def collect(self, node: Expr) -> set[str]:
        node.accept(self)
        return self.names

    def visit_literal(self, node: Literal) -> None:
        return None

    def visit_variable(self, node: Variable) -> None:
        self.names.add(node.name)

    def visit_unary(self, node: Unary) -> None:
        node.operand.accept(self)

    def visit_binary(self, node: Binary) -> None:
        node.left.accept(self)
        node.right.accept(self)

    def visit_call(self, node: Call) -> None:
        for arg in node.args:
            arg.accept(self)

    def visit_conditional(self, node: Conditional) -> None:
        node.condition.accept(self)
        node.when_true.accept(self)
        node.when_false.accept(self)


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------


class ExpressionEngine:
    """Parse once, evaluate many. Parsed trees are immutable, so caching them by source
    text is safe and is where the real speed-up is for a rules engine or a spreadsheet."""

    def __init__(self, env: Environment | None = None) -> None:
        self.env = env or standard_environment()
        self._cache: dict[str, Expr] = {}
        self.parses = 0

    def compile(self, source: str) -> Expr:
        if source not in self._cache:
            self._cache[source] = Parser.parse_source(source)
            self.parses += 1
        return self._cache[source]

    def evaluate(self, source: str, **variables: float) -> float:
        env = self.env.child(**variables) if variables else self.env
        return Evaluator(env).evaluate(self.compile(source))

    def explain(self, source: str) -> str:
        return Printer().render(self.compile(source))

    def variables(self, source: str) -> set[str]:
        return VariableCollector().collect(self.compile(source))


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    engine = ExpressionEngine()

    print("== tokenizing ==")
    tokens = Tokenizer("2 + 3 * x").tokens()
    print(f"  '2 + 3 * x' -> {[str(t) for t in tokens]}")
    assert [t.type for t in tokens] == [TokenType.NUMBER, TokenType.OP, TokenType.NUMBER,
                                        TokenType.OP, TokenType.IDENT, TokenType.EOF]

    print("\n== precedence and associativity, proved by re-printing the tree ==")
    cases = [
        ("2 + 3 * 4", "(2 + (3 * 4))", 14.0),
        ("2 * 3 + 4", "((2 * 3) + 4)", 10.0),
        ("2 ^ 3 ^ 2", "(2 ^ (3 ^ 2))", 512.0),      # right-associative
        ("10 - 4 - 3", "((10 - 4) - 3)", 3.0),      # left-associative
        ("-2 ^ 2", "(-(2 ^ 2))", -4.0),            # unary is looser than ^, as in Python
        ("-2 * 3", "((-2) * 3)", -6.0),             # but tighter than *
        ("(2 + 3) * 4", "((2 + 3) * 4)", 20.0),
        ("1 + 2 < 4 && 3 > 2", "(((1 + 2) < 4) && (3 > 2))", 1.0),
    ]
    for source, expected_tree, expected_value in cases:
        rendered = engine.explain(source)
        value = engine.evaluate(source)
        print(f"  {source:<22} -> {rendered:<30} = {value:g}")
        assert rendered == expected_tree, (source, rendered)
        assert value == expected_value, (source, value)

    print("\n== variables, scoping and functions ==")
    assert engine.evaluate("x * y + 1", x=3, y=4) == 13.0
    print(f"  x*y+1 with x=3,y=4 -> {engine.evaluate('x * y + 1', x=3, y=4):g}")
    assert abs(engine.evaluate("sqrt(pow(3, 2) + pow(4, 2))") - 5.0) < 1e-9
    print(f"  sqrt(pow(3,2)+pow(4,2)) -> {engine.evaluate('sqrt(pow(3, 2) + pow(4, 2))'):g}")
    assert engine.evaluate("max(1, 2 * 5, 3)") == 10.0
    print(f"  max(1, 2*5, 3) -> {engine.evaluate('max(1, 2 * 5, 3)'):g}")
    assert abs(engine.evaluate("pi * 2") - math.tau) < 1e-9
    print(f"  pi * 2 -> {engine.evaluate('pi * 2'):.6f}")
    # A child scope shadows without mutating the parent.
    engine.env.define("rate", 0.1)
    assert engine.evaluate("rate") == 0.1 and engine.evaluate("rate * 2", rate=0.5) == 1.0
    assert engine.evaluate("rate") == 0.1, "child scope must not leak into the parent"
    print("  child scope shadowed 'rate' without mutating the parent")

    print("\n== short-circuit evaluation ==")
    # If && evaluated both sides this would raise division by zero.
    assert engine.evaluate("x != 0 && 10 / x > 1", x=0) == 0.0
    print("  'x != 0 && 10 / x > 1' with x=0 -> 0 (right side never evaluated)")
    evaluator = Evaluator(engine.env.child(x=0))
    evaluator.evaluate(engine.compile("x != 0 && 10 / x > 1"))
    print(f"  nodes visited: {evaluator.node_count} (the whole tree has 9)")
    assert evaluator.node_count < 9, evaluator.node_count

    print("\n== ternary picks one branch ==")
    assert engine.evaluate("x > 0 ? 100 / x : -1", x=0) == -1.0
    assert engine.evaluate("x > 0 ? 100 / x : -1", x=4) == 25.0
    print("  'x > 0 ? 100 / x : -1' -> x=0 gives -1, x=4 gives 25")
    print(f"  tree: {engine.explain('x > 0 ? 100 / x : -1')}")

    print("\n== a third visitor, added without touching any node class ==")
    names = engine.variables("a * (b + sqrt(c)) - a")
    assert names == {"a", "b", "c"}, names
    print(f"  free variables of 'a * (b + sqrt(c)) - a' -> {sorted(names)}")

    print("\n== parse caching ==")
    before = engine.parses
    for _ in range(5):
        engine.evaluate("x * y + 1", x=1, y=1)
    assert engine.parses == before, engine.parses
    print(f"  5 more evaluations of a seen expression cost {engine.parses - before} parses")

    print("\n== errors carry a position ==")
    failures = [
        ("2 + $", TokenizeError),
        ("2 +", ParseError),
        ("(1 + 2", ParseError),
        ("1 2", ParseError),
        ("2 + unknown", UndefinedVariableError),
        ("nope(1)", UndefinedFunctionError),
        ("sqrt(1, 2)", ArityError),
        ("1 / 0", EvaluationError),
    ]
    for source, expected in failures:
        try:
            engine.evaluate(source)
            raise AssertionError(f"expected {expected.__name__} for {source!r}")
        except expected as exc:  # noqa: PERF203 - one case per line is the point
            print(f"  {source:<14} -> {expected.__name__}: {exc}")

    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
