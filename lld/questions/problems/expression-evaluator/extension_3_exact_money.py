"""Extension 3 (Staff) — Exact money, and the library you have to give up to get it.

The engine prices things. It is also `float` from end to end — `Function.__call__` returns
`float`, `Evaluator.evaluate` returns `float`, `ExpressionEngine.evaluate` is annotated `float`.
So:

    >>> ExpressionEngine().evaluate("0.1 + 0.2")
    0.30000000000000004

On a pricing sheet that is a cent that appears from nowhere, and a reconciliation nobody can
close. Finance wants exact decimal arithmetic.

**The tension.** You cannot have all three of these at once:

  1. exact decimal results,
  2. the existing function library, and
  3. one evaluation path.

`sqrt(2)` has no exact decimal value — it is irrational, and no scale you pick makes it exact.
Neither does `2 ^ 0.5`. Any design that quietly evaluates `sqrt` under a decimal context is not
exact, it is *rounded and pretending*, which is strictly worse than float because it looks
trustworthy. Meanwhile `%` and `/` are exact only sometimes: `10 / 4` is `2.5` exactly, `1 / 3`
never is.

**The resolution: exactness is a mode, and the mode is honest about its own limits.**

`ExactEvaluator` computes in `Decimal` under a fixed context. Every operation is either exact or
**refused with a message naming the operation** — never silently rounded. Division that does not
terminate raises `InexactOperationError` rather than truncating; irrational functions are simply
not registered in exact mode, so `sqrt` fails as an unknown function rather than lying.

The new guarantee is deliberately narrow and checkable:

    In exact mode, a result that is returned is exact. There is no third state where a number
    comes back that is nearly right.

That is worth more than a wider guarantee nobody can verify. A caller who needs `sqrt` uses float
mode and knows they are approximating; a caller pricing an invoice uses exact mode and gets an
error instead of a rounding artefact.

**Contract delta.**
- `ExactEngine.evaluate` returns `Decimal`, not `float`. This is a genuinely breaking signature
  change, which is why it is a separate engine rather than a flag on the existing one — a flag
  that changes your return type is a trap.
- The function library in exact mode is a strict subset. `sqrt`, `pow` with fractional exponents
  and anything transcendental are absent by design.
- Comparison and boolean operators still return `Decimal` 1 or 0, so `?:` keeps working unchanged.

    python3 problems/expression-evaluator/extension_3_exact_money.py
"""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, DivisionByZero, Inexact, InvalidOperation, localcontext

from solution import (
    Binary,
    Call,
    Conditional,
    EvaluationError,
    Expr,
    Literal,
    Parser,
    Unary,
    UndefinedFunctionError,
    UndefinedVariableError,
    Variable,
    Visitor,
)


class InexactOperationError(EvaluationError):
    """The operation cannot be represented exactly. Raised instead of rounding."""


ONE, ZERO = Decimal(1), Decimal(0)


def _loose_div(a: Decimal, b: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.traps[Inexact] = False
        return a / b


def _truthy(value: Decimal) -> bool:
    return value != 0


def _at_scale(value: Decimal, places: int) -> Decimal:
    """Round deliberately, in a context where rounding is permitted.

    The engine traps Inexact everywhere else; `round` and `div` are the two places a caller has
    explicitly asked for a scale, so they opt out — locally and visibly.
    """
    with localcontext() as ctx:
        ctx.traps[Inexact] = False
        return value.quantize(Decimal(1).scaleb(-places))


class ExactEvaluator(Visitor):
    """Decimal evaluation. Every result is exact or the expression is refused.

    A sixth visitor beside Evaluator, Printer, VariableCollector and Folder — the AST and the
    parser are untouched, which is the point of having had a Visitor seam in the first place.
    """

    #: exact-only. sqrt/pow-with-fraction are absent deliberately, not by oversight.
    FUNCTIONS = {
        "abs": (1, 1, lambda a: abs(a[0])),
        "min": (1, None, lambda a: min(a)),
        "max": (1, None, lambda a: max(a)),
        "sum": (1, None, lambda a: sum(a, ZERO)),
        "floor": (1, 1, lambda a: a[0].to_integral_value(rounding="ROUND_FLOOR")),
        # `round(x, n)` is exact by definition — it *states* the scale rather than hiding it.
        "round": (2, 2, lambda a: _at_scale(a[0], int(a[1]))),
        # The sanctioned way to divide when the result does not terminate: the caller
        # states the scale, so the rounding is in the expression and visible on the sheet
        # rather than hidden in the engine.
        "div": (3, 3, lambda a: _at_scale(_loose_div(a[0], a[1]), int(a[2]))),
    }

    def __init__(self, variables: Mapping[str, Decimal] | None = None, precision: int = 28) -> None:
        self.vars = dict(variables or {})
        self.precision = precision

    def evaluate(self, node: Expr) -> Decimal:
        with localcontext() as ctx:
            ctx.prec = self.precision
            # Trap rather than round. This single line is the whole guarantee.
            ctx.traps[InvalidOperation] = True
            # THE guarantee, in one line: any operation that cannot be represented exactly
            # raises instead of quietly rounding. Everything else in this file is plumbing.
            ctx.traps[Inexact] = True
            return node.accept(self)

    # -- visitor ----------------------------------------------------------
    def visit_literal(self, node: Literal) -> Decimal:
        # Decimal(str(...)) — Decimal(0.1) would import the float error we are removing.
        return Decimal(str(node.value))

    def visit_variable(self, node: Variable) -> Decimal:
        if node.name not in self.vars:
            raise UndefinedVariableError(f"undefined variable '{node.name}'", node.position)
        return self.vars[node.name]

    def visit_unary(self, node: Unary) -> Decimal:
        value = node.operand.accept(self)
        if node.op == "-":
            return -value
        if node.op == "+":
            return value
        if node.op == "!":
            return ZERO if _truthy(value) else ONE
        raise EvaluationError(f"unsupported unary {node.op!r}", node.position)

    def visit_binary(self, node: Binary) -> Decimal:
        if node.op == "&&":
            return ONE if _truthy(node.left.accept(self)) and _truthy(node.right.accept(self)) else ZERO
        if node.op == "||":
            return ONE if _truthy(node.left.accept(self)) or _truthy(node.right.accept(self)) else ZERO

        left, right = node.left.accept(self), node.right.accept(self)
        op = node.op
        try:
            if op == "+":
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if op == "/":
                if right == 0:
                    raise EvaluationError("division by zero", node.position)
                # The Inexact trap fires here for anything that does not terminate.
                # Testing "does multiplying back reproduce the numerator" looks equivalent
                # and is NOT: at 28 digits, 2/7 multiplied by 7 rounds back to exactly 2.
                return left / right
            if op == "%":
                if right == 0:
                    raise EvaluationError("modulo by zero", node.position)
                return left % right
            if op == "^":
                if right != right.to_integral_value():
                    raise InexactOperationError(
                        f"fractional exponent {right} is not exact in decimal", node.position
                    )
                return left ** int(right)
            if op in {"<", ">", "<=", ">=", "==", "!="}:
                table = {
                    "<": left < right, ">": left > right, "<=": left <= right,
                    ">=": left >= right, "==": left == right, "!=": left != right,
                }
                return ONE if table[op] else ZERO
        except Inexact as exc:
            hint = (f"; use div({left}, {right}, n) to state the scale explicitly"
                    if op == "/" else "")
            raise InexactOperationError(
                f"{left} {op} {right} is not exact in decimal{hint}", node.position) from exc
        except (InvalidOperation, DivisionByZero) as exc:
            raise InexactOperationError(f"{left} {op} {right} is not exact", node.position) from exc

        raise EvaluationError(f"unsupported operator {op!r}", node.position)

    def visit_call(self, node: Call) -> Decimal:
        if node.name not in self.FUNCTIONS:
            raise UndefinedFunctionError(
                f"'{node.name}' is not available in exact mode — it has no exact decimal result",
                node.position,
            )
        lo, hi, fn = self.FUNCTIONS[node.name]
        args = [a.accept(self) for a in node.args]
        if len(args) < lo or (hi is not None and len(args) > hi):
            raise EvaluationError(f"{node.name} arity", node.position)
        return fn(args)

    def visit_conditional(self, node: Conditional) -> Decimal:
        branch = node.when_true if _truthy(node.condition.accept(self)) else node.when_false
        return branch.accept(self)


class ExactEngine:
    """Parses with the existing Parser; evaluates exactly. Returns Decimal, not float."""

    def __init__(self, precision: int = 28) -> None:
        self.precision = precision

    def evaluate(self, source: str, **variables: str | int | Decimal) -> Decimal:
        env = {k: v if isinstance(v, Decimal) else Decimal(str(v)) for k, v in variables.items()}
        return ExactEvaluator(env, self.precision).evaluate(Parser.parse_source(source))


def main() -> None:
    from solution import ExpressionEngine

    floaty, exact = ExpressionEngine(), ExactEngine()

    # 1. the bug that motivates the whole extension
    assert floaty.evaluate("0.1 + 0.2") != 0.3
    assert exact.evaluate("0.1 + 0.2") == Decimal("0.3")
    print(f"float: 0.1+0.2 = {floaty.evaluate('0.1 + 0.2')!r}")
    print(f"exact: 0.1+0.2 = {exact.evaluate('0.1 + 0.2')}")

    # 2. a real invoice: 3 items at 19.99, 8.25% tax, exact to the cent
    line = exact.evaluate("qty * price", qty=3, price="19.99")
    assert line == Decimal("59.97"), line
    tax = exact.evaluate("round(net * rate, 2)", net=line, rate="0.0825")
    assert tax == Decimal("4.95"), tax
    assert line + tax == Decimal("64.92")
    print(f"invoice: net {line} + tax {tax} = {line + tax}")

    # the float path gets this subtly wrong
    f_tax = round(59.97 * 0.0825, 2)
    print(f"float tax on the same numbers: {f_tax}  (exact: {tax})")

    # 3. non-terminating division is REFUSED, not rounded — the core guarantee
    try:
        exact.evaluate("1 / 3")
        raise AssertionError("1/3 must be refused in exact mode")
    except InexactOperationError as exc:
        print(f"refused: {exc}")

    assert exact.evaluate("10 / 4") == Decimal("2.5")      # terminates, so allowed
    assert exact.evaluate("div(1, 3, 4)") == Decimal("0.3333")  # scale STATED by the caller
    print("10/4 = 2.5 exact;  div(1, 3, 4) = 0.3333 with the scale stated in the expression")

    # 4. irrational functions are absent, not silently approximated
    assert floaty.evaluate("sqrt(2)") > 1.414
    try:
        exact.evaluate("sqrt(2)")
        raise AssertionError("sqrt must be unavailable in exact mode")
    except UndefinedFunctionError as exc:
        print(f"refused: {exc}")

    try:
        exact.evaluate("2 ^ 0.5")
        raise AssertionError("fractional exponent must be refused")
    except InexactOperationError as exc:
        print(f"refused: {exc}")

    assert exact.evaluate("2 ^ 10") == Decimal(1024)  # integer exponent is exact

    # 5. everything else the language does still works, in Decimal
    assert exact.evaluate("x > 10 ? x * 2 : 0", x=20) == Decimal(40)
    assert exact.evaluate("(a + b) * c", a="1.1", b="2.2", c="3") == Decimal("9.9")
    assert exact.evaluate("max(1.5, 2.25, 0.5)") == Decimal("2.25")
    print("conditionals, precedence and functions all behave, in Decimal")

    # 6. and the guarantee itself: a returned value is exact, or nothing is returned
    for src in ["1/3", "2/7", "10/3"]:
        try:
            exact.evaluate(src)
            raise AssertionError(f"{src} should not have returned")
        except InexactOperationError:
            pass
    print("no expression returned a nearly-right number")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
