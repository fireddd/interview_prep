# Extensions — Spreadsheet Engine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Discounted cash flow: NPV and IRR *(SDE-1)*

**Ask.** The finance team models projects in this grid and wants the two functions they actually
use: `=A1+NPV(0.1,A2:A4)` for the net present value of a cash-flow column, and `=IRR(A1:A4)` for
the rate that makes it break even. Editing any cash-flow cell must update both, the way editing a
cell updates a `SUM`.

**Requirements.**
1. `NPV(rate, ...)` discounts its first value by one full period — Excel's convention, so an
   initial outlay at t=0 is added outside the call.
2. `IRR(...)` has no closed form; solve it numerically, and return the same float every time the
   same inputs are recalculated.
3. A series with no sign change has no rate. Return a spreadsheet error, not a plausible number.
4. Errors propagate to dependents exactly as `#DIV/0!` does today.
5. Nothing in the tokenizer, the parser, the dependency graph or either recalculator changes.

**Contract delta.** None. Two names resolve instead of returning `#NAME?`. Every existing
guarantee — topological recalculation, error propagation, blank-is-zero — applies unchanged.

**Why this tier.** `FunctionRegistry` is the seam and the whole answer is two `register` calls. The
proof it is a real seam is not that the formulas evaluate but that the new cells join the DAG
without being told to: `references()` walks the parsed tree, so a function that reads a range gets
its dependency edges for free and cannot forget to declare them. Worth noticing where the seam
stops: `ErrorValue` is a closed enum, so a new function cannot invent `#NUM!`.

Solution: [`extension_1_cash_flow.py`](extension_1_cash_flow.py)

## Extension 2 — Insert rows *(Senior)*

**Ask.** The user right-clicks row 2 and picks "Insert row above". Everything at or below row 2
slides down one, and every formula anywhere in the sheet that named a moved cell now names its new
address — without the user editing a single formula. `=A3*2` becomes `=A4*2`. `=SUM(A1:A3)` becomes
`=SUM(A1:A4)`, because the new blank row landed inside it.

**Requirements.**
1. `insert_rows(before_row, count)` moves cell contents down and rewrites every reference in the
   sheet, including references in cells that did not themselves move.
2. A range straddling the insertion point grows; a range entirely below it moves; a range entirely
   above it is untouched.
3. The stored formula source is rewritten too, not just the parsed tree — a UI reads the source
   back into the formula bar, and the contract says source and edges cannot drift apart.
4. Both directions of the dependency graph reflect the new addresses. The vacated address must have
   no dependents and no precedents left on it.
5. The operation is atomic: an insert that would push a cell past the last row of the grid raises
   and leaves the sheet byte-for-byte unchanged.
6. Values after an insert equal what the user would get by typing the shifted formulas by hand,
   under either recalculation policy.

**Contract delta.** One new mutating call on a `Sheet` subclass. `set`'s cost guarantee does *not*
extend to it: an insert is O(cells in the sheet), because a reference anywhere may name a moved
cell, and that is inherent rather than a shortcut. It is atomic in the same sense `set` is, and it
raises `RowOverflowError` rather than dropping cells off the bottom. `get`, `display` and every
recalculation guarantee are unchanged. Deletion is deliberately excluded: it needs `#REF!`, and
`ErrorValue` is closed.

**Why this tier.** It is the payoff for two earlier decisions and it punishes getting either wrong.
References live in the AST rather than the source text, so this is a tree rewrite and not a regex
that would happily rename `A3` inside the string `"see A3"`; and `RangeRef` is one node with two
endpoints rather than an expanded list, so `SUM(A1:A100000)` shifts in constant work — and range
growth then falls out of shifting both endpoints with the same rule, with no "does this straddle
the cut" branch anywhere. The forcing move is atomicity: a half-applied insert is unrecoverable
because you cannot tell which references have already moved, so the rewrite is built into a scratch
sheet beside the live one and swapped in under the lock. That also settles subclass-versus-wrapper:
a façade outside the object would rebuild the sheet with the lock released between calls.

Solution: [`extension_2_insert_rows.py`](extension_2_insert_rows.py)

## Extension 3 — Deferred, budgeted, cancellable recalculation *(Staff)*

**Ask.** Ten thousand cells depend on `A1` and the user is dragging a slider bound to it. At sixty
frames a second the eager policy recomputes six hundred thousand cells a second and the UI dies.
Make editing cheap, make a recalculation pass interruptible, and say precisely what the sheet still
promises when a pass is abandoned halfway.

**Requirements.**
1. `set` invalidates instead of evaluating; fifty edits to one cell collapse into one recomputation.
2. A read is always exact, including of a cell no pass has reached yet.
3. `flush(budget)` warms the cache and may stop early; `stale_count()` reports outstanding work so
   a UI can render "calculating…".
4. A pass abandons when a newer edit arrives, and abandoning costs no correctness and needs no
   rollback of the partial pass.
5. The rejected-cycle rollback stays total. A `CircularReferenceError` must leave the new
   recalculator state — stale marks, generation, edit count — exactly as it was, and must not eat
   recomputation that was already pending when the rejected edit arrived.
6. Values still match the eager policy cell for cell.

**Contract delta.** `set`'s completeness guarantee is replaced:

> `set` guarantees that the edited cell and its transitive dependent set are **invalidated** before
> it returns, and that no subsequent `get` ever observes a value computed from a superseded input.
> It no longer guarantees that the work has been done.

`get`, `display`, error propagation and the cycle rollback are unchanged; `get` is simply no longer
O(1) after an edit. New: `stale_count()`, `flush(budget=None, on_cell=None) -> FlushReport`.

**The tension.** The stated guarantee — after a successful `set`, the whole transitive dependent set
is consistent — puts the cost of the dependent subgraph on the writer's critical path, which is
exactly the cost a slider cannot pay, and an interrupted eager pass leaves two generations of values
in the sheet. Keeping the promise and debouncing in the UI moves the correctness argument into the
view layer and still cannot interrupt a pass already running. The resolution weakens the promise on
the write side and keeps it on the read side: correctness moves into `value()`, which recomputes a
stale cell on read and recurses into stale precedents. That demotes the pass from *the definition of
correctness* to *a cache-warming optimisation*, which is what makes budgets and cancellation legal —
a partly warmed cache is still a correct sheet, so a generation counter suffices and there is
nothing to unwind. The weakened promise is made observable (`stale_count`, `flush`) rather than
merely weaker, which is the difference between a renegotiated contract and a lie.

The second half of the tension is the rollback. `set` mutates the cell and both graph directions,
*then* detects a cycle, then unwinds all three — and it knows nothing about a stale set. Any
bookkeeping done before `super().set()` returns is bookkeeping you must unwind yourself on the
exception path. The natural optimisation "an edit supersedes the pending recompute of the cell being
edited, so drop its stale mark first" is correct on every happy path and corrupts the sheet on the
rejected one: the edit rolls back, the cell keeps its old formula and its stale input, and the mark
that would have refreshed it is gone. `OptimisticDeferredSheet` in the solution is that bug, run
side by side with the correct sheet — one reads 20.0, the other 100.0. The rule: derive recalculator
state only inside `on_change`, which `set` calls after the cycle check as its last act, and keep the
existing rollback total by never giving it anything new to restore.

Solution: [`extension_3_deferred_recalc.py`](extension_3_deferred_recalc.py)
