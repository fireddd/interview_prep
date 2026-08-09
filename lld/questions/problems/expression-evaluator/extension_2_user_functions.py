"""Extension 2 (Senior) — Functions defined in the expression language itself.

Analysts want to write their own helpers, not file a ticket to get one compiled in:

    markup(x)      = x * 1.2
    net(x, rate)   = x - x * rate
    invoice(x)     = markup(net(x, 0.1))

Today a `Function` is a Python callable registered by an engineer. A user-defined function is a
*parsed expression plus a parameter list*, so calling it means binding arguments into a child
`Environment` and evaluating the stored body. `Environment.child` and lexical lookup already
exist; this extension supplies the missing piece and the two rules that keep it safe.

**Rule 1 — parameters shadow, they do not leak.** The body evaluates in a child of the environment
the function was *defined* in, not the one it was *called* from. Otherwise `markup(x)` silently
picks up a caller's `x` when its own parameter is missing, which is dynamic scoping and a
debugging nightmare. `Environment.child` gives lexical capture for free.

**Rule 2 — recursion is refused, not survived.** `f(x) = f(x) + 1` has no base case and the
language has no way to express one: there is a conditional operator but no way to stop the
recursive call being evaluated when a body is expanded eagerly. Left alone this is a
`RecursionError` from deep inside the evaluator, which surfaces as a crash rather than a message
about the user's own definition. `define` therefore walks the new body's call graph at definition
time and rejects a cycle, naming it — the failure lands where the mistake was made.

**Contract delta.** `evaluate` may now raise `RecursionError`-free `ExpressionError` subclasses
for a bad definition. Arity errors for user functions are identical to built-in ones, deliberately:
the caller cannot tell whether `markup` was written in Python or in the sheet, which is the point.

    python3 problems/expression-evaluator/extension_2_user_functions.py
"""
from __future__ import annotations

from collections.abc import Sequence

from solution import (
    ArityError,
    Environment,
    EvaluationError,
    Evaluator,
    Expr,
    ExpressionEngine,
    Function,
    Parser,
    UndefinedFunctionError,
    UndefinedVariableError,
    VariableCollector,
    standard_environment,
)


class CircularDefinitionError(EvaluationError):
    """A user function whose body reaches itself. Raised at definition time, not call time."""


class _CallCollector(VariableCollector):
    """VariableCollector already walks every node; we only need the Call names too."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: set[str] = set()

    def visit_call(self, node) -> None:  # type: ignore[override]
        self.calls.add(node.name)
        super().visit_call(node)

    def gather(self, node: Expr) -> tuple[set[str], set[str]]:
        free = self.collect(node)
        return set(free), set(self.calls)


class UserFunction(Function):
    """A parsed body plus parameter names, closed over its defining environment."""

    def __init__(self, name: str, params: Sequence[str], body: Expr, closure: Environment) -> None:
        self.name = name
        self.params = list(params)
        self.body = body
        self.closure = closure
        self.min_args = self.max_args = len(self.params)

    def __call__(self, args: Sequence[float]) -> float:
        # Lexical, not dynamic: child of the DEFINING environment (rule 1).
        scope = self.closure.child(**dict(zip(self.params, args)))
        return Evaluator(scope).evaluate(self.body)


class ExtensibleEngine(ExpressionEngine):
    """`ExpressionEngine` plus `define`. Everything else is inherited unchanged."""

    def __init__(self, env: Environment | None = None) -> None:
        super().__init__(env or standard_environment())

    def define(self, signature: str, body_source: str) -> UserFunction:
        """define("markup(x)", "x * 1.2") -> UserFunction

        Raises:
            CircularDefinitionError: if the body can reach this function again.
            ExpressionError: for a malformed signature or body.
        """
        name, params = _parse_signature(signature)
        body = Parser.parse_source(body_source)

        free, calls = _CallCollector().gather(body)
        unknown_params = free - set(params)
        for missing in sorted(unknown_params):
            # A free variable is legal only if the defining scope already has it — otherwise
            # the error would not appear until some unrelated call site.
            try:
                self.env.lookup(missing, -1)
            except UndefinedVariableError:
                raise UndefinedVariableError(
                    f"{name}: '{missing}' is neither a parameter nor defined here", -1
                ) from None

        for callee in sorted(calls):
            if callee == name or _reaches(self.env, callee, name, seen=set()):
                raise CircularDefinitionError(
                    f"{name} would call itself via {callee}; this language has no base case", -1
                )
            try:
                self.env.function(callee, -1)
            except UndefinedFunctionError:
                raise UndefinedFunctionError(f"{name}: unknown function '{callee}'", -1) from None

        fn = UserFunction(name, params, body, self.env)
        self.env.register(fn)
        return fn


def _parse_signature(signature: str) -> tuple[str, list[str]]:
    head, _, rest = signature.partition("(")
    if not rest.endswith(")"):
        raise ArityError(f"malformed signature {signature!r}", -1)
    params = [p.strip() for p in rest[:-1].split(",") if p.strip()]
    return head.strip(), params


def _reaches(env: Environment, start: str, target: str, seen: set[str]) -> bool:
    """Does `start` transitively call `target`? Only user functions have bodies to walk."""
    if start in seen:
        return False
    seen.add(start)
    try:
        fn = env.function(start, -1)
    except UndefinedFunctionError:
        return False
    if not isinstance(fn, UserFunction):
        return False
    _, calls = _CallCollector().gather(fn.body)
    if target in calls:
        return True
    return any(_reaches(env, c, target, seen) for c in calls)


def main() -> None:
    engine = ExtensibleEngine()

    engine.define("markup(x)", "x * 1.2")
    engine.define("net(x, rate)", "x - x * rate")
    engine.define("invoice(x)", "markup(net(x, 0.1))")

    assert engine.evaluate("markup(100)") == 120.0
    assert engine.evaluate("net(100, 0.1)") == 90.0
    assert abs(engine.evaluate("invoice(100)") - 108.0) < 1e-9
    print(f"markup(100)={engine.evaluate('markup(100)')}  invoice(100)={engine.evaluate('invoice(100)'):.2f}")

    # composes with built-ins in both directions
    assert engine.evaluate("max(markup(10), 15)") == 15.0
    engine.define("hyp(a, b)", "sqrt(a * a + b * b)")
    assert engine.evaluate("hyp(3, 4)") == 5.0
    print("hyp(3,4)=5.0 — user function calling a built-in")

    # arity is enforced exactly like a built-in; the caller cannot tell them apart
    for src, why in [("markup()", "too few"), ("markup(1, 2)", "too many")]:
        try:
            engine.evaluate(src)
            raise AssertionError(f"{src} must raise")
        except ArityError as exc:
            print(f"{src:<14} -> ArityError ({why})")

    # rule 1: lexical, not dynamic. A caller's `x` must not leak into the body.
    engine2 = ExtensibleEngine(standard_environment(base=1000.0))
    engine2.define("scaled(k)", "base * k")
    assert engine2.evaluate("scaled(2)") == 2000.0          # `base` from the defining scope
    assert engine2.evaluate("scaled(2)", base=1.0) == 2000.0  # caller's `base` does NOT win
    print("lexical capture holds: caller's base=1.0 ignored, still 2000.0")

    # rule 2: recursion refused at DEFINITION time, naming the definition
    try:
        engine.define("loop(x)", "loop(x) + 1")
        raise AssertionError("direct recursion must be refused")
    except CircularDefinitionError as exc:
        print(f"direct cycle refused: {exc}")

    engine.define("ping(x)", "x + 1")
    try:
        engine.define("pong(x)", "ping(x)")   # fine
        engine.define("ping2(x)", "pong(x)")  # fine
        # now close the loop: pong -> ping2 would make ping2 -> pong -> ping2
        engine.define("pong2(x)", "ping2(x)")
        engine.define("ping2(x)", "pong2(x)")
        raise AssertionError("indirect recursion must be refused")
    except CircularDefinitionError as exc:
        print(f"indirect cycle refused: {exc}")

    # a body naming something that exists nowhere fails at definition, not at first call
    try:
        engine.define("bad(x)", "x * missing_rate")
        raise AssertionError("unknown free variable must be refused at definition")
    except UndefinedVariableError as exc:
        print(f"unknown free variable refused at definition: {exc}")

    try:
        engine.define("bad2(x)", "nosuchfn(x)")
        raise AssertionError("unknown callee must be refused at definition")
    except UndefinedFunctionError as exc:
        print(f"unknown callee refused at definition: {exc}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
