# Expression Evaluator

> Turn `x > 0 ? 100 / x : -1` into a tree, then walk the tree — with precedence,
> associativity, variables, functions and short-circuiting all falling out of the design.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/expression-evaluator)

## Problem


Expression evaluation is the piece of infrastructure that shows up inside every configurable
system: spreadsheet formulas, feature-flag targeting rules, alerting thresholds, pricing rules,
query filters, template conditionals. Somebody types a string, and your system has to turn it into
a number without giving them arbitrary code execution and without producing `2 + 3 * 4 == 20`.

The naive approach — regular expressions and `eval` — fails for two separate reasons. `eval` hands
the author your process. And a single-pass string scan cannot express precedence: multiplication
binds tighter than addition, exponentiation is right-associative while subtraction is left, unary
minus is somewhere in between, and every one of those is a decision the parser has to encode
somewhere.

The clean design is three stages with narrow interfaces: a tokenizer that never sees grammar, a
parser that never sees characters, and an evaluator that never sees syntax. The parser produces an
immutable tree, which is what allows the interesting properties — you can print it back to check
your precedence table, cache it and evaluate it a million times, collect its free variables to
decide what to fetch, or compile it. The interviewer is looking at whether you build those three
stages or one 200-line function, and whether your evaluator can short-circuit — because
`x != 0 && 10 / x > 1` is the case that separates an interpreter from a fold.

## Requirements


### Functional

1. Tokenize numbers (including decimals and exponents), identifiers, operators, parentheses and
   commas, tracking the source position of each token.
2. Parse arithmetic (`+ - * / % ^`), comparison (`< > <= >= == !=`), logical (`&& || !`), unary
   plus and minus, parentheses, function calls with arbitrary arguments, and a ternary
   conditional.
3. Honour precedence and associativity, including right-associative `^` and unary minus binding
   looser than `^` but tighter than `*`.
4. Resolve variables from an environment supporting nested scopes, where a child scope shadows
   without mutating its parent.
5. Call registered functions, checking arity before invocation.
6. Short-circuit `&&`, `||` and the ternary — the unevaluated branch must not run.
7. Support multiple operations over the same tree without modifying the node classes.
8. Report every failure with a specific exception type and a source position.
9. Cache parsed trees so repeated evaluation of the same source parses once.

### Non-functional

Parsing is a single pass with no backtracking, linear in token count. Trees are immutable, which
is what makes caching and sharing them across threads safe — the evaluator holds all mutable
state, so concurrent evaluation of one cached tree in different environments is safe without
locking. Adding an operator must be a table entry, not a new grammar function. Error messages
must be actionable: a position and a specific type, not `SyntaxError`.

### Out of scope

Numbers are floats and booleans are 1.0/0.0 — no integer/float distinction, no strings, no dates,
no null. No assignment, no user-defined functions, no statements or control flow beyond the
ternary. No constant folding or any other optimisation pass, no compilation to bytecode, and no
error recovery: the parser stops at the first problem rather than resynchronising. Cycle detection
between named formulas belongs to the spreadsheet problem, not here.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`ExpressionEngine` is the whole surface for embedding this in a rules engine, a spreadsheet or an
alerting threshold. `Environment` is the surface for configuring what an expression may see.

### `ExpressionEngine.evaluate(source, **variables) -> float`
- **Caller must** pass per-evaluation variables as keyword arguments. They land in a **child
  scope**, so they shadow the engine's environment without mutating it — two concurrent
  evaluations with different variables cannot see each other's.
- **Guarantees precedence and associativity as specified**, not as convenient: `^` is
  right-associative so `2 ^ 3 ^ 2` is 512, `-` is left so `10 - 4 - 3` is 3, and unary minus binds
  looser than `^` so `-2 ^ 2` is **-4**, matching Python and ordinary mathematical notation.
- **Guarantees short-circuiting** for `&&`, `||` and the ternary: the unevaluated branch is *never
  entered*, so `x != 0 && 10 / x > 1` is safe at `x = 0`. This is a promise about what does not
  run, and an evaluator that computes both children before dispatching on the operator physically
  cannot make it.
- **Guarantees no arbitrary code execution.** Only functions registered in the environment are
  callable, so an expression typed by a user cannot reach the host process.
- **Guarantees** a given source is parsed once. Repeat evaluation costs O(nodes) and no parsing.
- **Raises**, each carrying a **source position**: `TokenizeError` for a character the scanner does
  not recognise, `ParseError` for well-formed tokens in an ill-formed order, and
  `UndefinedVariableError` / `UndefinedFunctionError` / `ArityError` for a tree that parses but
  cannot run. The three tiers are deliberately distinct — a lexical, a grammatical and a runtime
  failure are different things to somebody typing into a text box, and the position is the feature.
- Everything is a `float` and booleans are 1.0 / 0.0, so `(a > b) * 2` is legal and
  `"admin" == role` is not expressible at all.
- **Does not guarantee bounded cost or termination.** `2 ^ 2 ^ 2 ^ 2 ^ 2 ^ 2` is a perfectly valid
  expression producing a number with tens of thousands of digits, and a thousand nested
  parentheses raise `RecursionError` rather than a clean "expression too complex". Anything
  accepting user input needs a budget the engine does not currently impose.

### `ExpressionEngine.compile(source) -> Expr`
- **Guarantees the returned tree is immutable.** Cache it, hold it forever, evaluate it
  concurrently from any number of threads against different environments — there is no shared
  mutable state on the evaluation path and therefore no lock.
- The engine's own cache is **unbounded and unlocked**: two threads compiling the same new source
  both parse it and one overwrites the other. Benign, because the trees are equivalent — but the
  parse counter undercounts and nothing ever evicts.

### `ExpressionEngine.explain(source) -> str`
- Returns the tree re-printed as fully parenthesised source. **Guarantees it reflects the parse
  actually used**, which makes it the cheapest possible proof that your precedence table is what
  you believe it is.

### `ExpressionEngine.variables(source) -> set[str]`
- The expression's free variables. **Guarantees** this is a static property of the tree, so a
  caller can decide what to fetch before evaluating — and it therefore reports variables in
  branches that short-circuiting would have skipped.

### `Environment.define(name, value)` / `register(function)` / `child(**variables)`
- **Guarantees** `child` shadows without mutating the parent. That is the isolation `evaluate`
  relies on, and the safe way to add variables.
- **Guarantees** a function's arity is checked **before** invocation, so `sqrt(1, 2)` is an
  `ArityError` naming the function and its accepted range rather than a `TypeError` escaping from
  inside `math`.
- An environment mutated with `define` while other threads read it has the ordinary race. Use
  `child`.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
