# Extensions — Expression Evaluator

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

All three exploit the same seam: `Visitor`. The AST and the Pratt parser are never modified.

## Extension 1 — Constant folding *(SDE-1)*

**Ask.** A pricing sheet holds ten thousand rules like `base * (1 + 0.2) + (5 * 12)`. They are
parsed once and evaluated on every recalculation, and most of each tree never changes. Fold the
constant subtrees at compile time so the hot path walks fewer nodes.

**Requirements.**
1. A subtree with no variables and no impure calls collapses to a `Literal`.
2. Folding never changes a result.
3. Report how many nodes were eliminated.

**Contract delta.** None. `evaluate` returns the same numbers; only `compile` output shrinks.

**Why this tier.** The design already says where an operation goes — a `Visitor`. `Folder` is a
fourth one beside `Evaluator`, `Printer` and `VariableCollector`.

Solution: [`extension_1_constant_folding.py`](extension_1_constant_folding.py)

## Extension 2 — Functions defined in the language itself *(Senior)*

**Ask.** Analysts want to write their own helpers instead of filing a ticket to get one compiled
in: `markup(x) = x * 1.2`, `invoice(x) = markup(net(x, 0.1))`.

**Requirements.**
1. A user function is a parsed body plus a parameter list, callable exactly like a built-in.
2. Arity errors are indistinguishable from built-in ones — the caller should not be able to tell
   whether `markup` was written in Python or in the sheet.
3. Bodies compose in both directions: user functions may call built-ins and each other.

**Contract delta.** `define` is new. Bad definitions raise at definition time, not first call.

**Why this tier.** Two rules carry it, and both are about scope and failure placement:

- **Parameters shadow, they do not leak.** The body evaluates in a child of the environment the
  function was *defined* in, not the one it was *called* from. Otherwise a body silently picks up
  a caller's variable when its own parameter is missing — dynamic scoping, and a debugging
  nightmare. `Environment.child` gives lexical capture for free.
- **Recursion is refused, not survived.** `f(x) = f(x) + 1` has no base case and this language has
  no way to express one. Left alone it is a `RecursionError` from deep inside the evaluator, which
  reads as a crash rather than a message about the user's own definition. `define` walks the new
  body's call graph and rejects cycles — direct *and* indirect — so the failure lands where the
  mistake was made.

Solution: [`extension_2_user_functions.py`](extension_2_user_functions.py)

## Extension 3 — Exact money *(Staff)*

**Ask.** The engine prices things, and `0.1 + 0.2` returns `0.30000000000000004`. On a pricing
sheet that is a cent from nowhere and a reconciliation nobody can close. Finance wants exact
decimal arithmetic.

**Requirements.**
1. Exact results for money arithmetic.
2. State clearly what happens when a result cannot be exact.
3. Do not silently change the meaning of existing float-mode expressions.

**The tension.** You cannot have all three of these at once:

1. exact decimal results,
2. the existing function library, and
3. one evaluation path.

`sqrt(2)` has no exact decimal value, and no scale you pick makes it one. Neither does `2 ^ 0.5`.
Any design that quietly evaluates `sqrt` under a decimal context is not exact — it is *rounded and
pretending*, which is worse than float because it looks trustworthy. And `/` is exact only
sometimes: `10 / 4` is `2.5` exactly, `1 / 3` never is.

The resolution is that **exactness is a mode, and the mode is honest about its own limits**. Every
operation is exact or refused, never rounded; irrational functions are simply absent rather than
approximated; and division that does not terminate raises, pointing the caller at `div(a, b, n)`
where the scale is stated *in the expression* and visible on the sheet.

The guarantee is deliberately narrow and checkable: **a result that is returned is exact — there
is no third state where a nearly-right number comes back.** `ExactEngine.evaluate` returns
`Decimal`, which is a breaking signature change, and therefore a separate engine rather than a
flag — a flag that changes your return type is a trap.

One implementation note worth the read: the obvious exactness test, "does multiplying the quotient
back reproduce the numerator", is **wrong**. At 28 digits, `2/7 × 7` rounds back to exactly `2`.
The correct primitive is Decimal's own `Inexact` trap.

Solution: [`extension_3_exact_money.py`](extension_3_exact_money.py)
