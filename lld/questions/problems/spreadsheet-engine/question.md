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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
