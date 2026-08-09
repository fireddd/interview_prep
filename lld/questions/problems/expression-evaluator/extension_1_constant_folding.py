"""Extension 1 (SDE-1) — Constant folding at compile time.

A pricing sheet holds ten thousand rules like `base * (1 + 0.2) + (5 * 12)`. They are parsed
once and evaluated on every recalculation, and most of each tree never changes. Fold the
constant subtrees when the expression is compiled so the hot path walks fewer nodes.

This costs nothing in the core because the design already says where an operation goes: a
`Visitor`. `Folder` is a fourth visitor next to `Evaluator`, `Printer` and
`VariableCollector`, and no node class, no parser rule and no precedence entry changes. It
is also built *out of* the existing parts — the decision "is this subtree constant" is
structural, and the actual arithmetic is delegated to `Evaluator` against an empty
`Environment`, so the folder can never disagree with the evaluator about what `2 ^ 3 ^ 2`
means. Reimplementing the operator table inside the optimiser is the classic way to make a
compiler that computes a different answer from its own interpreter.

Three things the folder must not do, and they are the whole interview:

  - **Never fold a call.** `Function` is documented as a callable with an arity, not as a
    pure function. Folding `sqrt(4)` is safe; folding `now()` or `roll()` is not, and
    nothing in the contract lets the folder tell them apart.
  - **Never raise for a subtree the evaluator would never have reached.** `1 / 0` is a
    constant subtree, and `x > 0 ? 1 / 0 : 2` is a legal expression that evaluates fine at
    `x = -1`. The folder attempts the evaluation and keeps the original node when it fails.
  - **Never change the shape a `Conditional` or a `&&` keeps.** `variables()` is documented
    to report names in branches that short-circuiting would skip, so folding `1 ? x : y`
    down to `x` would silently narrow that answer. Constant *values* collapse; constant
    *branches* stay.

Client contract delta: none. `evaluate` returns the same floats, `variables` returns the
same names, `explain` shows the same operator nesting minus the arithmetic already done, and
the same errors are raised from the same positions. The only observable change is that
`Evaluator.node_count` goes down, which is the point.

    python3 problems/expression-evaluator/extension_1_constant_folding.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    Binary,
    Call,
    Conditional,
    Environment,
    EvaluationError,
    Evaluator,
    Expr,
    ExpressionEngine,
    Literal,
    Unary,
    Variable,
    Visitor,
)


@dataclass(frozen=True, slots=True)
class _Folded:
    """A rewritten subtree plus whether it depends on anything outside itself.

    Carrying the flag alongside the node is what keeps this a single O(n) pass. Asking
    `isinstance(node, Literal)` instead would be wrong: `1 / 0` is a constant subtree that
    is not a literal, and it is exactly the case that has to keep working.
    """

    node: Expr
    constant: bool


class Folder(Visitor):
    """Rewrites a tree, collapsing every constant subtree into a `Literal`.

    A constant subtree is resolved by its *parent*, not by itself, so the folder always
    evaluates the largest constant subtree available rather than a chain of small ones.
    """

    def __init__(self) -> None:
        self.folds = 0

    def fold(self, node: Expr) -> Expr:
        return self._resolve(node.accept(self))

    def _resolve(self, folded: _Folded) -> Expr:
        if not folded.constant or isinstance(folded.node, Literal):
            return folded.node
        try:
            value = Evaluator(Environment()).evaluate(folded.node)
        except (EvaluationError, ArithmeticError, ValueError):
            # Constant, but not evaluable *here*. The evaluator may never reach it.
            return folded.node
        self.folds += 1
        return Literal(value)

    def visit_literal(self, node: Literal) -> _Folded:
        return _Folded(node, True)

    def visit_variable(self, node: Variable) -> _Folded:
        return _Folded(node, False)

    def visit_unary(self, node: Unary) -> _Folded:
        inner = node.operand.accept(self)
        if inner.constant:
            return _Folded(Unary(node.op, inner.node, node.position), True)
        return _Folded(Unary(node.op, self._resolve(inner), node.position), False)

    def visit_binary(self, node: Binary) -> _Folded:
        left, right = node.left.accept(self), node.right.accept(self)
        if left.constant and right.constant:
            return _Folded(Binary(node.op, left.node, right.node, node.position), True)
        return _Folded(
            Binary(node.op, self._resolve(left), self._resolve(right), node.position), False
        )

    def visit_call(self, node: Call) -> _Folded:
        # Arguments fold; the call never does. `Function` promises an arity, not purity.
        args = tuple(self._resolve(a.accept(self)) for a in node.args)
        return _Folded(Call(node.name, args, node.position), False)

    def visit_conditional(self, node: Conditional) -> _Folded:
        parts = [child.accept(self) for child in
                 (node.condition, node.when_true, node.when_false)]
        if all(p.constant for p in parts):
            return _Folded(Conditional(parts[0].node, parts[1].node, parts[2].node,
                                       node.position), True)
        condition, when_true, when_false = (self._resolve(p) for p in parts)
        return _Folded(Conditional(condition, when_true, when_false, node.position), False)


class FoldingEngine(ExpressionEngine):
    """Same facade, folded trees. Its own cache, because the base cache holds raw parses."""

    def __init__(self, env: Environment | None = None) -> None:
        super().__init__(env)
        self.folder = Folder()
        self._optimised: dict[str, Expr] = {}

    def compile(self, source: str) -> Expr:
        if source not in self._optimised:
            self._optimised[source] = self.folder.fold(super().compile(source))
        return self._optimised[source]


def main() -> None:
    plain = ExpressionEngine()
    engine = FoldingEngine()

    print("== constants collapse, everything else keeps its shape ==")
    shapes = [
        ("2 + 3 * 4 + x", "(14 + x)"),
        ("(60 * 60) * hours", "(3600 * hours)"),
        ("base * (1 + 0.2) + 5 * 12", "((base * 1.2) + 60)"),
        ("2 ^ 3 ^ 2", "512"),                       # right-assoc, same as the evaluator
        ("-2 ^ 2", "-4"),                           # unary looser than ^, same as the evaluator
    ]
    for source, expected in shapes:
        rendered = engine.explain(source)
        print(f"  {source:<24} -> {rendered}")
        assert rendered == expected, (source, rendered)

    print("\n== the folder never disagrees with the evaluator ==")
    battery = [
        ("2 + 3 * 4 + x", {"x": 6.0}, 20.0),
        ("base * (1 + 0.2) + 5 * 12", {"base": 100.0}, 180.0),
        ("(60 * 60) * hours", {"hours": 2.5}, 9000.0),
        ("max(1, 2 * 5, 3) + 0", {}, 10.0),
        ("x > 0 ? 100 / x : -1", {"x": 4.0}, 25.0),
        ("1 + 2 < 4 && 3 > 2", {}, 1.0),
    ]
    for source, variables, expected in battery:
        got = engine.evaluate(source, **variables)
        assert got == expected, (source, got)
        assert got == plain.evaluate(source, **variables), source
        print(f"  {source:<26} = {got:g}")

    print("\n== a constant subtree the evaluator would never reach is left alone ==")
    assert engine.explain("1 / 0") == "(1 / 0)", engine.explain("1 / 0")
    assert engine.explain("x > 0 ? 1 / 0 : 2") == "((x > 0) ? (1 / 0) : 2)"
    assert engine.evaluate("x > 0 ? 1 / 0 : 2", x=-1) == 2.0
    print("  '1 / 0'                 stays unfolded (no exception at compile time)")
    print("  'x > 0 ? 1 / 0 : 2'     compiles, and evaluates to 2 at x = -1")

    # ...but a constant subtree whose *evaluation* short-circuits past the bad part folds,
    # because the folder delegates to the evaluator and inherits its short-circuiting.
    assert engine.explain("0 && 1 / 0") == "0", engine.explain("0 && 1 / 0")
    assert engine.explain("1 || 1 / 0") == "1", engine.explain("1 || 1 / 0")
    print("  '0 && 1 / 0'            folds to 0 — && short-circuits inside the fold")

    print("\n== calls are never folded: Function promises arity, not purity ==")
    assert engine.explain("sqrt(4) + 2") == "(sqrt(4) + 2)", engine.explain("sqrt(4) + 2")
    assert engine.explain("sqrt(2 * 2) + 2") == "(sqrt(4) + 2)"   # the argument folds
    assert engine.evaluate("sqrt(2 * 2) + 2") == 4.0
    print("  'sqrt(2 * 2) + 2'       -> (sqrt(4) + 2): the argument folded, the call did not")

    print("\n== free variables are unchanged, including in dead branches ==")
    assert engine.variables("1 ? x : y") == {"x", "y"}, engine.variables("1 ? x : y")
    assert engine.explain("1 ? x : y") == "(1 ? x : y)"
    assert engine.variables("0 && x") == {"x"}
    print("  '1 ? x : y' still reports {'x', 'y'} — constant values fold, branches do not")

    print("\n== the payoff, in nodes walked ==")
    source = "(2 + 3 * 4 + 5) * qty + (10 - 4) / 2 - 60 * 60"
    before = Evaluator(plain.env.child(qty=2))
    value_before = before.evaluate(plain.compile(source))
    after = Evaluator(engine.env.child(qty=2))
    value_after = after.evaluate(engine.compile(source))
    # 19 * 2 + 3 - 3600. The folded tree walks fewer nodes and must still land on it exactly:
    # every folded subtree is integral, so no float rounding is introduced by folding.
    assert value_before == value_after == -3559.0, (value_before, value_after)
    # 9 literals + 1 variable + 9 binary nodes; folding leaves 19 * qty + 3 - 3600.
    assert before.node_count == 19, before.node_count
    assert after.node_count == 7, after.node_count
    print(f"  {source}")
    print(f"  = {value_after:g}, folded to {engine.explain(source)}")
    print(f"  nodes visited per evaluation: {before.node_count} -> {after.node_count}")
    print(f"  subtrees collapsed so far: {engine.folder.folds}")

    print("\n== errors still come from the same place, with a position ==")
    for source, kind in (("2 + unknown", "UndefinedVariableError"),
                         ("nope(1)", "UndefinedFunctionError"),
                         ("sqrt(1, 2)", "ArityError"),
                         ("1 / x", "EvaluationError")):
        try:
            engine.evaluate(source, x=0)
            raise AssertionError(f"expected {kind} for {source!r}")
        except EvaluationError as exc:
            assert type(exc).__name__ == kind, (source, type(exc).__name__)
            print(f"  {source:<14} -> {kind}: {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
