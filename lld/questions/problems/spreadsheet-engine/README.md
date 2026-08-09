# Spreadsheet Engine

> Build the calculation core of a spreadsheet: parse formulas, track which cell depends on which,
> and recompute exactly the cells an edit invalidates - in the right order.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/spreadsheet-engine)

## Problem

A user types `=SUM(A1:A3)` into C1, then changes A2, and expects C1 - and everything downstream of
C1 - to be correct before the keystroke finishes rendering. That single sentence contains the
whole problem. You need a formula language with a parser, a model of which cells read which other
cells, an ordering rule so that a cell is never computed before its inputs, and a story for what
happens when the user makes A1 depend on C1 which depends on A1.

The naive implementation recomputes the entire sheet on every edit. That is correct and it is what
most candidates reach for, and it falls over on a sheet with a hundred thousand cells. The right
model is a directed acyclic graph: each formula's references are edges, an edit dirties the
transitive closure of dependents, and a topological sort of that closure gives an evaluation order
where every cell's inputs are already final. Get that right and recalculation cost is proportional
to what actually changed, not to sheet size.

The second half is the formula language itself. It needs operator precedence (`1+2*3` is 7),
ranges (`A1:B3` expands to six cells), string concatenation, comparisons, and a function library
that a team will want to extend every sprint. If adding `STDEV` means editing the parser, the
design has failed. The interviewer will also push on errors: a division by zero must not raise
through the recalculation loop and abort the pass; it must become a value - `#DIV/0!` - that
propagates to every dependent cell exactly as a number would.

## Requirements

### Functional

1. Set a cell to a literal number, a literal string, or a formula beginning with `=`, and read
   back its computed value.
2. Parse formulas with correct precedence: comparisons, then `+`/`-`/`&`, then `*`//`, then `^`
   (right associative), then unary minus, then atoms.
3. Support cell references (`A1`), ranges as function arguments (`A1:B3`), numeric and string
   literals, and parenthesised subexpressions.
4. Maintain a dependency graph in both directions, updated on every edit, so that both
   "who do I read" and "who reads me" are O(1) lookups.
5. On an edit, recompute the changed cell and its transitive dependents in topological order, and
   nothing else.
6. Detect a cycle before it is committed, reject the edit with the offending path, and leave the
   sheet exactly as it was.
7. Represent failures as propagating error values (`#DIV/0!`, `#NAME?`, `#VALUE!`) rather than
   exceptions escaping the recalculation pass.
8. Provide a function registry so a new formula function is a registration, not a parser change.
9. Support at least two recalculation policies over the same graph.

### Non-functional

Recalculation cost must be proportional to the size of the affected subgraph, not the sheet. Reads
should be O(1) under the eager policy, because a UI repaints far more often than it edits. The
sheet is a shared mutable structure - cells, graph and cached values must move from one consistent
state to the next atomically, so a concurrent reader never sees an edit applied to the graph but
not yet to the values. Errors must be values, not exceptions, so one bad cell cannot abort a pass
over ten thousand good ones.

### Out of scope

Multiple sheets and cross-sheet references, absolute versus relative addressing and the
formula rewriting that copy-paste implies, row and column insertion (which shifts every reference
below it), persistence and file formats, formatting and styles, array formulas that spill into
neighbouring cells, iterative calculation of intentional cycles, and undo history.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `CellRef` | Frozen A1-style address; parses from and renders to text, keys the graph |
| `Cell` | Raw source, parsed expression and last computed value for one address |
| `ErrorValue` | Enum of propagating spreadsheet errors |
| `Expr` | Abstract parsed formula node; evaluates against an `EvalContext` |
| `Literal` | Constant number, string or boolean |
| `Reference` | A single cell read |
| `RangeRef` | A rectangular range; legal only as a function argument |
| `BinaryOp` | Arithmetic, comparison and concatenation, with error short-circuiting |
| `FunctionCall` | Named call; flattens range arguments before dispatch |
| `Token` | One lexeme produced by `tokenize` |
| `FormulaParser` | Recursive-descent parser, one method per precedence level |
| `SheetFunction` | Abstract named function callable from a formula |
| `Aggregate` | Numeric reduction; SUM, MIN, MAX, AVERAGE and COUNT are instances |
| `IfFunction` | Three-argument conditional |
| `ConcatFunction` | Text join preserving range order |
| `FunctionRegistry` | Name to `SheetFunction` map; the extension point |
| `DependencyGraph` | Bidirectional edges, cycle detection, topological affected order |
| `EvalContext` | What an `Expr` needs: cell values plus the function table |
| `Recalculator` | Abstract policy for when recomputation happens |
| `EagerRecalculator` | Recomputes the affected subgraph on every edit; reads are O(1) |
| `LazyRecalculator` | Marks the subgraph dirty and recomputes on read |
| `Sheet` | Facade: owns cells, graph and policy; `set`, `get`, `display` |
| `CircularReferenceError` | Raised on a rejected edit, carrying the cycle path |
| `FormulaSyntaxError` | Raised when a formula cannot be parsed |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Sheet(functions=None, recalculator=None)`
- **Guarantees** the recalculation policy changes *when* work happens and never *what the values
  are*. A sheet loaded eagerly and the same sheet loaded lazily agree on every cell. Swapping the
  policy is therefore a performance decision a caller can make freely.
- **Caller must** not share one recalculator instance between two sheets. It carries per-sheet
  dirty state and the types do not stop you.

### `set(address, source) -> None`
Source is a literal number, a literal string, or a formula beginning with `=`. This is the only
mutating call.
- **Guarantees atomicity.** After a successful `set`, the edited cell *and its entire transitive
  dependent set* are consistent with the new source — computed in topological order, so no cell is
  ever evaluated before a cell it reads. A diamond (D reads B and C, both of which read A)
  evaluates D exactly once, after both inputs are final.
- **Guarantees** nothing outside that subgraph is recomputed. The cost of an edit is proportional
  to what actually depends on it, not to the size of the sheet.
- **Guarantees** dependency edges are derived from the parsed formula, so they cannot drift from
  it. Changing `C1` from `=A1` to `=B1` stops `C1` recomputing when `A1` changes.
- **Raises** `CircularReferenceError`, carrying **the offending path**, not just a boolean. The
  edit is rolled back completely: source, parsed formula and both directions of the dependency
  graph are restored, and the sheet is indistinguishable from before the call. There is no partial
  application and no `#CIRC!` left behind.
- **Raises** `FormulaSyntaxError` **before any mutation** — a sheet that rejects a malformed
  formula is byte-for-byte unchanged.
- Not idempotent in cost, only in effect: setting the same source twice recomputes twice.

### `get(address) -> Value`
- **Guarantees** a computation failure is never an exception. Division by zero, an unknown function
  name and a non-numeric operand come back as `ErrorValue` members (`#DIV/0!`, `#NAME?`,
  `#VALUE!`) and propagate to dependents exactly as a number would. One bad cell cannot abort a
  pass over ten thousand good ones, and callers must handle an error where they expect a number.
- **Guarantees** an unset or empty cell reads as `None`, which behaves as `0` in numeric context
  and `""` in text context. It is not an error and not a missing-key failure — reading a blank
  address never raises.
- **Snapshot, not a subscription.** The value returned is the value at the moment of the call. Do
  not check-then-act: `if sheet.get("A1") == 0: sheet.set("B1", ...)` is two operations with a gap
  in between, and nothing holds the sheet still across it.
- Under a lazy policy the *first* read after an edit may compute an arbitrarily long chain; under
  an eager policy every read is a lookup. Same answer, very different latency profile.

### `display(address) -> str`
The rendered text a UI would paint, including the error token for a failed cell. A read; consumes
nothing and computes nothing that `get` would not.

### Known-weak guarantee: argument evaluation is eager
`=IF(A1=0, 0, B1/A1)` still produces `#DIV/0!`. Every argument is evaluated before the function
sees it, so no function can skip a branch. This is a real limitation of the contract, not an
implementation gap — short-circuiting would change what a function receives.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — store text, evaluate on read

Each cell keeps its source. `get` tokenizes, parses into an `Expr` tree and evaluates, recursing
into whatever cells the formula names. Values are always fresh because nothing is cached.

**What breaks.** `A1: =F1+1` while `F1: =A1+1` recurses until the interpreter dies. And the grid has
no idea what an edit touched: changing `A2` means re-evaluating all 10,000 cells on every
keystroke, because reads are the only thing that knows about references.

### V2 — record who reads whom

`expr.references()` yields each formula's precedents; `DependencyGraph` stores those and the
reverse edges. `find_cycle` runs before the edit commits and restores the old source and
precedents, so the rejected cycle leaves `A1` at 120 rather than half-written.

**What breaks.** The dependents are a *set*. Editing `A2` yields `{C1, C2, C3, D1}`, and set order
can evaluate `C3 = C2-C1` before `C2` refreshes — a delta computed from two generations, and `D1`
reading "decline" off a number that never existed.

### V3 — topological recalculation of the affected subgraph

`affected_order` collects the transitive dependents, then runs Kahn over that subset only. Each
cell recomputes once, after its precedents.

**What breaks.** Nothing on a live grid, and this is the version to ship. But loading a workbook
calls `set` ten thousand times, each eagerly recomputing its whole downstream — the demo's 11-cell
chain pays 1+2+…+11 recomputes to load, and off-screen cells pay too.

### V4 — recalculation timing as a policy

Order is an invariant; *when* is not. `EagerRecalculator` recomputes on change so reads are O(1)
cache hits; `LazyRecalculator` marks dirty and recomputes on read, loading that chain for zero.

**What it costs.** `Sheet` must expose `compute`, `cached` and `store_value` for a strategy to
drive, which widens the class. `LazyRecalculator` holds a mutable dirty set, so it is per-sheet
state, and the first read after an edit pays for the entire chain at once.

## Design patterns

**Interpreter** is the `Expr` hierarchy. Each node knows how to evaluate itself against an
`EvalContext` and how to enumerate the cells it reads. That second method is the one that pays for
the pattern: `references()` walks the same tree that `evaluate()` does, so the dependency edges
are derived from the parse rather than maintained by hand, and they cannot drift out of sync with
the formula.

**Composite** is how `BinaryOp` and `FunctionCall` hold children of type `Expr`. Nesting -
`=IF(SUM(A1:A3)>100, B1*2, 0)` - needs no special case; the tree walks uniformly for both
evaluation and reference extraction.

**Strategy** is `Recalculator`. `EagerRecalculator` and `LazyRecalculator` produce identical
values from identical edits and differ only in when the work happens. Both are driven through the
same three hooks on `Sheet` (`compute`, `cached`, `store_value`), which is what keeps the policy
genuinely swappable rather than a flag threaded through the sheet.

**Registry** is `FunctionRegistry`. The parser produces a `FunctionCall` for any identifier
followed by a parenthesis and never looks at the name; resolution happens at evaluation time, and
an unknown name becomes `#NAME?` rather than a parse failure. Adding `STDEV` is one `register`
call. `Aggregate` shows the second half of the idea: five of the seven built-in functions are
instances of one class parameterised by a reducer, because they differ in data, not behaviour.

**Facade** is `Sheet`. `set` hides tokenizing, parsing, edge relinking, cycle detection and
scheduling behind one call, and it is the only object that takes the lock.

## Key decisions and trade-offs

I chose to reject cycles at edit time and roll the edit back, rather than accept the edit and
paint `#CIRC!` into the offending cells. Rejecting keeps one invariant - the graph is always a DAG
- which means the topological sort can never fail and no recalculation pass needs a cycle guard.
The cost is that the user cannot type the first half of a mutually recursive pair and fix it
afterwards, which real spreadsheets do allow. I would flip if the product needed that editing
flow, and the change is contained: mark the strongly connected component, give its members the
error value, and exclude them from the sort.

I chose a bidirectional dependency graph over recomputing dependents by scanning. Storing
precedents alone makes cycle detection easy but forces a full sheet scan to answer "who reads A2,"
which is the question every edit asks. Storing both doubles the memory per edge and adds the
discipline of updating them together in `set_precedents`, which is exactly why that update lives
in one method that unlinks the old edges before linking the new ones. If memory ever mattered more
than edit latency - a very large, rarely edited sheet - I would drop the reverse index and rebuild
it lazily.

I chose eager recalculation as the default with lazy available, rather than the reverse. A
spreadsheet's read-to-write ratio is enormous: every scroll repaints hundreds of cells, and those
reads must not trigger evaluation. Lazy wins in exactly one situation, bulk loading, where
thousands of cells are set before anything is read - the demo loads an eleven-cell chain with zero
recomputes and then pays for all of it on the first read. In production I would use lazy during
file open and switch to eager once the sheet is interactive.

I chose errors as values over exceptions. An exception escaping `compute` would abort the
recalculation pass and leave the sheet half-updated, which is a much worse failure than one cell
showing `#DIV/0!`. `BinaryOp` short-circuits on an error operand and `Aggregate` returns the first
error it sees, so propagation is uniform without a try block anywhere in the evaluator. The
trade-off is that error values must be handled everywhere a number is expected, which is why
`_as_number` and `_as_text` are the only two coercion points.

I chose to flatten range arguments in `FunctionCall` rather than to give functions access to the
grid. Functions receive a flat sequence of values and cannot read cells, which makes them trivial
to unit test and impossible to use to smuggle an undeclared dependency past the graph. The price
is that lazy functions are impossible: `IF` evaluates both branches, so `=IF(A1=0, 0, B1/A1)` still
produces `#DIV/0!` in the unused arm. Supporting short-circuit evaluation means passing unevaluated
`Expr` nodes plus a context to the function, which is a real design change and worth naming.

## Concurrency and failure modes

The contended state is the triple of cell map, dependency graph and value cache. An edit mutates
all three, and a reader that arrives between the graph update and the value update would compute
against a topology that does not match the cached values. `Sheet` therefore takes a single `RLock`
around the whole of `set` and around `get`; it is reentrant because the eager recalculator calls
back into `Sheet.compute`, which calls `value_of`, which routes through the recalculator again.
This is a coarse lock and it serialises edits, which is the right default for a structure this
interconnected - fine-grained per-cell locks would have to be acquired in topological order to
avoid deadlock, and the order changes with every edit.

The rollback path is the interesting failure. `set` mutates the cell and the graph, then checks
for a cycle, then unwinds both if it finds one. That ordering is deliberate: cycle detection needs
the new edges in place to see the cycle. The unwind restores the previous source and re-parses it,
which is safe because it parsed successfully once. If parsing itself throws, it throws before any
mutation, so the sheet is untouched.

What still breaks: `LazyRecalculator` holds a dirty set outside the sheet's lock discipline, so
sharing one instance across two sheets is a bug the types do not prevent. Deeply nested formulas
recurse - `references()` and `evaluate()` both walk the tree - so a pathological formula can hit
the recursion limit; `affected_order` and the graph walks are iterative for exactly that reason.
And a long chain of dependents means one edit can trigger an unbounded amount of work, with no
budget or cancellation: in a real product that pass runs on a background thread with the ability
to abandon a stale generation.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two of them, and they share a root. First, the diamond: D reads B and C, both
> of which read A. Recomputing dependents depth-first evaluates D twice and the first time with a
> stale input — invisible on a chain, wrong the moment the graph branches and rejoins. Second, the
> rejected cycle: `A1 = B1`, `B1 = A1` must be refused *and* leave the sheet exactly as it was,
> which means the edit was already applied to the cell and to both directions of the graph before
> the cycle could be detected.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Formulas parse with correct precedence and read back a value; `=SUM(A1:A3)` works.
- References are a parsed address object rather than a string sliced at match time, and functions live in a table rather than an if-chain in the evaluator.

### Senior — expected
- An edit dirties the transitive dependents and recomputes them in **topological** order, not depth-first, not the whole sheet.
- The graph is bidirectional, and the old edges are unlinked when a formula changes — otherwise a stale precedent keeps recomputing the cell forever.
- Cycle detection is a graph walk, not a recursion-depth counter, and a rejected edit is rolled back on both the cell and the graph.
- Evaluation failures are propagating values, not exceptions; an escaping `ZeroDivisionError` would leave the affected set holding two generations of values.

### Staff — differentiators
- Argues the reject-versus-mark choice on cycles: rejecting preserves "the graph is always a DAG", which is what lets the topological sort be total, and the cost is an editing flow real spreadsheets allow.
- Notices a blank cell is zero in numeric context and empty string in text context — not an error — and that getting it wrong breaks `SUM` over any sparse column.
- Names the unbounded-work problem: one edit to a cell with ten thousand dependents has no budget and no cancellation, and says what generation counters and debouncing would buy.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Recomputing the whole sheet on every edit and calling it a design. It is correct, so it passes the
demo, and it demonstrates none of the thinking the question is asking for.

Detecting cycles with a recursion depth counter instead of a graph walk. "If we recurse more than
100 times, it is circular" works until someone builds a legitimate chain 101 cells long.

Recomputing dependents by walking the graph depth-first and evaluating as you go. Without a
topological order, a diamond - D reads B and C, both of which read A - evaluates D twice, and the
first time with a stale input. The bug is invisible on a chain and appears the moment the graph
branches and rejoins.

Forgetting to unlink the old edges when a formula changes. If C1 changes from `=A1` to `=B1` and
A1 keeps C1 in its dependents set, C1 recomputes on every A1 edit forever, and the leak compounds.

Letting exceptions escape evaluation. One `ZeroDivisionError` aborting the pass leaves half the
affected cells holding values from the previous generation, which is worse than any error string.

Expanding ranges at parse time into a list of `Reference` nodes. It works for `A1:A3` and it means
`SUM(A1:A100000)` builds a hundred thousand AST nodes, and it loses the information you need later
to rewrite the range when a row is inserted.

Treating an empty cell as an error rather than as zero. Every real spreadsheet reads a blank as
zero in numeric context and as the empty string in text context, and getting this wrong makes
`SUM` over a sparse column fail.

## Follow-up questions

1. **How would you support cross-sheet references like `Sheet2!A1`?** Widen the graph key from
   `CellRef` to a `(sheet_id, CellRef)` pair. Nothing else in `DependencyGraph` changes, which is
   the argument for having the key be a value object rather than a string.
2. **What happens when a row is inserted above a formula?** Every reference below the insertion
   point shifts down by one. Because references live in the AST rather than in the source text,
   this is a tree rewrite plus a re-render of the formula, not a string substitution - and it is
   the reason to keep `RangeRef` as one node instead of expanding it early.
3. **How would you add lazy argument evaluation so `IF` skips the untaken branch?** Change
   `SheetFunction.apply` to receive `Expr` nodes and the context instead of values, and let each
   function decide what to evaluate. Then the dependency graph must still include both branches,
   because the condition can change.
4. **How would you parallelise recalculation?** The topological order partitions into levels;
   every cell in a level is independent, so a level can be evaluated by a thread pool with a
   barrier between levels. The win is real only for wide sheets - a long chain has one cell per
   level.
5. **How would you support intentional circular references with iterative calculation?** Find
   strongly connected components with Tarjan, evaluate each component repeatedly until values
   converge within a tolerance or a maximum iteration count, and treat the component as a single
   node in the outer topological sort.
6. **How would you make undo work?** The edit unit is already well defined: previous source,
   previous precedents, new source, new precedents. Push that record onto a stack, and undo is
   replaying `set` with the old source. Value caches do not need saving because they are derived.
7. **Ten thousand cells depend on A1 and the user is dragging a slider bound to it. What now?**
   Debounce, and make the recalculation pass cancellable with a generation counter so a superseded
   pass abandons its work rather than racing the next one to write values.
8. **How would you test this?** Property tests over random DAGs - build a graph, evaluate it, then
   evaluate it again in a different insertion order and assert the values match. Plus a
   differential test where every formula also has a hand-written Python equivalent.

## Complexity

Parsing a formula is O(k) in formula length. `set` costs O(k) to parse plus O(p) to relink, where
p is the number of references, plus cycle detection which is O(V + E) over the precedent graph
reachable from the edited cell, plus the recalculation itself.

`affected_order` is O(A + E_A) where A is the affected set - the edited cell and its transitive
dependents - and E_A the edges among them, using Kahn's algorithm. Evaluation is O(sum of AST
sizes over A), and a range argument contributes its cell count. So a single edit costs
O(affected subgraph), never O(sheet), which is the entire point of the design.

Reads are O(1) under `EagerRecalculator` and O(affected chain) for the first read after an edit
under `LazyRecalculator`, amortising to O(1) thereafter. Space is O(cells) for the cell map plus
O(E) for the dependency edges, stored twice because the graph is bidirectional.

## Run it

```bash
python3 problems/spreadsheet-engine/solution.py
```

The demo builds a small revenue model with ranges, an `IF` and a delta row, prints the exact
topological recalculation order that one edit to A2 triggers, shows `#DIV/0!` and `#NAME?`
propagating to dependents instead of raising, rejects a circular edit and proves the sheet is
unchanged afterwards, and finally swaps in the lazy recalculator to load an eleven-cell chain with
zero recomputes.
