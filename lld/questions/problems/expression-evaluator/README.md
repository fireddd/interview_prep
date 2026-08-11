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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `TokenType` | Closed set of lexical categories |
| `Token` | One lexeme with its type, text, position and numeric value |
| `Tokenizer` | Scanner: source text to a token list |
| `Expr` | Abstract AST node with the `accept` visitor hook |
| `Literal`, `Variable`, `Unary`, `Binary`, `Call`, `Conditional` | The six node types |
| `Associativity` | Left or right |
| `InfixRule` | Binding power plus associativity for one infix operator |
| `Parser` | Pratt parser: tokens to an AST using the binding-power table |
| `Function` | Abstract callable with a declared arity |
| `SimpleFunction` | Fixed-arity wrapper around a Python callable |
| `VariadicFunction` | Wrapper that receives the whole argument sequence |
| `Environment` | Variable and function registry with a parent chain for scoping |
| `Visitor` | One method per node type |
| `Evaluator` | Visitor computing a value, with short-circuiting |
| `Printer` | Visitor rendering the tree back to fully parenthesised source |
| `VariableCollector` | Visitor gathering the free variables of an expression |
| `ExpressionEngine` | Facade: parse-once cache plus evaluate, explain and variables |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — substitute the variables and call `eval`

Regex the identifiers, replace them from a dict, hand the string to `eval`. Python already has a
correct precedence table, so `2 + 3 * 4` is 14 and you wrote four lines.

**What breaks.** The author of the expression now runs code in your process — one
`__import__("os")` in a feature-flag rule and the flag service is a shell. Blacklisting cannot fix
it, which is why the design starts over.

### V2 — recursive descent, one function per precedence level

`parse_equality` calls `parse_comparison` calls `parse_term` calls `parse_factor`, each computing
its value as it goes. Familiar, explicit, and precedence is visible in the call graph.

**What breaks.** Twelve precedence tiers means twelve nearly identical functions, and inserting `%`
edits two of them. Right-associative `^` is not a tweak but a structurally different rule. Worse,
computing during the parse makes `x != 0 && 10 / x > 1` divide by zero at `x = 0` — both operands
exist before anything looks at the operator — and there is nothing left over to cache, so a rule
evaluated a million times is parsed a million times.

### V3 — a table of binding powers, and a tree

The Pratt loop is one function: absorb the next operator while it binds at least as tightly as the
caller allows. `INFIX` holds binding power and `Associativity`, so adding `>>` is a dictionary
entry and associativity is an expression rather than a rule shape. It produces an immutable `Expr`
tree, and `Evaluator.visit_binary` calls `accept` on its children itself — which is precisely what
makes short-circuiting possible.

**What breaks.** The tree now has six node types and every new thing you want to do with it —
print it back to verify the precedence table, collect free variables to decide what to fetch —
means a seventh method added to all six classes.

### V4 — operations live outside the nodes

`Visitor` gives `Evaluator`, `Printer` and `VariableCollector` one method per node type, and the
collector was added without touching a node class. `ExpressionEngine` caches parsed trees, safe
because trees are immutable and all mutable state sits in the evaluator. `Function` checks arity on
the interface, so `sqrt(1, 2)` is an `ArityError` rather than a `TypeError` from inside `math`.

**What this costs.** Visitor inverts the cheap direction: a seventh node type now edits three
visitors. One numeric type keeps the dispatch tables small but makes `"admin" == role` — the thing
users most want to write — inexpressible, which is the first decision to revisit.

## Design patterns

**Interpreter, built on Composite.** The `Expr` hierarchy is a composite tree where `Binary` and
`Call` hold children of the same abstract type, so the tree nests without limit and every
traversal is uniform. This is the pattern the problem is named after in the Gang of Four book, and
it is the right one here precisely because the language is small and fixed.

**Visitor.** Behaviour lives in `Evaluator`, `Printer` and `VariableCollector` rather than in the
nodes. Three visitors is not decoration — it is the demonstration that the claim holds: the
collector was added without touching a single node class. Visitor makes adding *operations* cheap
and adding *node types* expensive, which is the correct trade for a language whose grammar is
stable and whose uses keep growing (evaluate, pretty-print, type-check, compile, differentiate).

**Strategy.** `Function` has two implementations — fixed arity and variadic — so registering a new
built-in is a constructor call. The arity check lives on the interface, which is why `sqrt(1, 2)`
produces `ArityError: sqrt takes 1..1 args, got 2` rather than a `TypeError` from inside `math`.

**Registry.** `Environment` holds variables and functions and chains to a parent. `INFIX` is a
registry of operators; adding `>>` is one dictionary entry and one lambda in `Evaluator._BINARY`,
with no change to the parser's control flow.

**Facade.** `ExpressionEngine` hides the three stages behind `evaluate`, `explain` and
`variables`, and owns the parse cache. Callers never assemble a tokenizer and a parser by hand.

## Key decisions and trade-offs

I chose a Pratt parser over recursive descent with one function per precedence level. Recursive
descent is more familiar and it costs you a new function every time you add a precedence tier —
`parse_equality` calls `parse_comparison` calls `parse_term` calls `parse_factor` — so a
twelve-level language is twelve nearly identical functions, and inserting a level means editing
two of them. Pratt puts precedence in a table and has one loop: `while the next operator binds at
least as tightly as my caller allows, absorb it`. Associativity is one expression —
`right_power` — instead of a structural difference between left-recursive and right-recursive
rules. I would still reach for recursive descent for a full language with statements, because
Pratt's advantage is specifically expressions.

I chose shunting-yard's rival rather than shunting-yard itself. The algorithms are equivalent in
power; shunting-yard produces RPN and needs a second pass (or an output stack of nodes) to build a
tree, and handling unary minus, function calls with variable arity, and the ternary all require
special cases bolted onto the operator stack. Pratt handles all three in the natural place —
`_prefix` and `_conditional` — and produces the tree directly. If the target were a stack machine
rather than a tree, I would flip.

I chose to put short-circuiting in the evaluator rather than making it a property of the tree. It
is worth being precise about why: a visitor that evaluated children before dispatching — a fold —
physically cannot short-circuit, because both operands are already computed by the time it looks
at the operator. `Evaluator.visit_binary` calls `accept` on children itself, which is what makes
`x != 0 && 10 / x > 1` safe at `x = 0`. The demo counts visited nodes to prove the right subtree
was never entered.

I chose one numeric type with 1.0/0.0 booleans. It keeps the evaluator to one dispatch table and
makes `(a > b) * 2` legal, which is either a feature or a horror depending on your taste. It is
the decision I would revisit first: a real rules engine wants a `Value` union with proper type
errors, because `"admin" == role` is the most common thing users actually write, and a float-only
evaluator cannot express it.

I chose to have errors carry a source position from tokenizer through evaluator. It costs a field
on most node types and it is the difference between "syntax error" and "expected ')' but found end
of input (at 6)". When users are typing expressions into a text box, the position *is* the
feature.

I chose to make unary minus bind looser than `^`, so `-2 ^ 2` is -4. This matches Python and
ordinary mathematical notation, and it is the single most common precedence bug in hand-written
parsers — the demo asserts both `-2 ^ 2 == -4` and `-2 * 3 == -6` because getting one right and
the other wrong is easy.

## Concurrency and failure modes

The AST is immutable — every node is a frozen slotted dataclass — so a parsed tree can be cached
once and evaluated concurrently from any number of threads. All the mutable state lives in the
`Evaluator` instance (its node counter) and in the `Environment`, and each evaluation constructs
its own evaluator. That is the design property worth stating: there is no lock in this file
because there is nothing shared and mutable on the evaluation path.

`ExpressionEngine._cache` is the exception. Two threads compiling the same new source will both
parse it and one will overwrite the other's entry — benign, because the trees are equivalent and
immutable. `self.parses` would undercount, which matters only for diagnostics. If the cache needed
a bound, an LRU with a lock or a `functools.lru_cache` on a module-level parse function would be
the move.

Failures are typed and positional at every stage: `TokenizeError` for a character the scanner does
not recognise, `ParseError` for well-formed tokens in an ill-formed order, and `EvaluationError`
with three subtypes for a tree that parses but cannot run. The demo exercises all eight.

What still breaks. Recursion depth: the parser and the evaluator both recurse on nesting depth, so
a thousand nested parentheses raise `RecursionError` rather than a clean "expression too complex".
A production evaluator either bounds depth explicitly during parsing or uses an explicit stack.
There is no evaluation timeout, and while this grammar has no loops, `2 ^ 2 ^ 2 ^ 2 ^ 2 ^ 2`
computes a number with tens of thousands of digits — a resource limit belongs on any evaluator
exposed to user input. Floating point means `0.1 + 0.2 != 0.3`, which will be reported as a bug by
someone; `Decimal` is the answer where money is involved. And an environment holding mutable
variables shared across threads has the usual race, which is why `evaluate` builds a child scope
rather than defining into the parent.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** `2 ^ 3 ^ 2` must be 512 and `-2 ^ 2` must be -4 — right-associativity, plus
> unary minus binding *looser* than exponentiation. And `x != 0 && 10 / x > 1` must not divide when
> `x` is 0, which is impossible if the evaluator computes both children before looking at the
> operator.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Tokenizing, parsing and evaluating are three stages with narrow interfaces, not one string scan.
- Precedence is honoured — `2 + 3 * 4` is 14 — and the parse result is a tree of typed nodes rather
  than nested tuples or a token list.

### Senior — expected
- Associativity is explicit and testable: right for `^`, left for `-`, and the tree can be printed
  back as fully parenthesised source to prove it.
- The evaluator calls `accept` on children itself instead of folding them, which is the only shape
  in which `&&`, `||` and the ternary can skip a branch.
- Adding an operator is a table entry plus a lambda, not a new grammar function per precedence
  tier.
- Failures are typed by stage and carry a source position, rather than one `SyntaxError` for
  everything.

### Staff — differentiators
- Rules out `eval` on remote-code-execution grounds before being asked, and says what the closed
  function registry buys in exchange.
- Explains that the tree's immutability is what makes the parse cache and concurrent evaluation
  safe, instead of reaching for a lock.
- Names the missing resource budget concretely — no depth limit, no evaluation ceiling, and
  `2 ^ 2 ^ 2 ^ 2 ^ 2 ^ 2` as the expression that exploits it.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Using `eval`. It is one line, it passes every test, and it is a remote code execution
vulnerability in any system where the expression comes from a user.

Tokenizing and parsing in one pass. It works for `2 + 3` and collapses the moment you need
lookahead, and the error messages can never distinguish a lexical problem from a grammatical one.

Trying `<` before `<=` in the operator alternation, so `a <= b` lexes as `<` followed by an
unexpected `=`. Longest-match-first is not optional, and the resulting error message points at the
wrong thing.

Getting associativity wrong for `^` and for `-`. `2 ^ 3 ^ 2` is 512, not 64; `10 - 4 - 3` is 3,
not 9. Both are one comparison in the Pratt loop, and both are worth an explicit test — printing
the tree back, as the demo does, is the cheapest possible proof.

Making unary minus bind tighter than exponentiation, so `-2 ^ 2` is 4. Half of all hand-written
evaluators get this wrong and nobody notices until a financial formula is off by a sign.

Evaluating on the node — `Binary.evaluate(env)` — instead of in a visitor. It works for one
operation and then you need a pretty-printer, a type-checker and a dependency collector, and each
one adds a method to every node class.

Folding children before dispatching on the operator, which makes short-circuit evaluation
impossible. It is a silent bug: everything works until someone writes a guard clause.

Losing the source position, so users get "invalid expression" for a 200-character formula.

## Follow-up questions

1. **How would you add a new operator, say `//` for integer division?** One entry in `INFIX` with
   its binding power, one lambda in `Evaluator._BINARY`, and one alternative in the tokenizer's
   operator regex — placed before `/`. No parser change at all, which is the argument for the
   table.
2. **How would you support strings and booleans as first-class values?** Replace `float` with a
   `Value` union and give the evaluator a type-checking dispatch. The parser and tokenizer barely
   change; the real work is deciding coercion rules, which is a language design question rather
   than a parsing one.
3. **How would you add user-defined functions and `let` bindings?** `Environment.child` already
   supports scoping; you need a `Lambda` node holding parameter names and a body, and a closure
   value capturing the defining environment. That is where this stops being an expression
   evaluator and becomes an interpreter.
4. **How would you do constant folding?** A fourth visitor returning `Expr`: if both children of a
   `Binary` are `Literal`, return a new `Literal` with the computed value. Because the tree is
   immutable, folding produces a new tree and the original stays valid — and because it is a
   visitor, no node class changes.
5. **How would you detect circular references between named formulas?** That is a layer above:
   build a dependency graph using `VariableCollector` on each formula and topologically sort it.
   The collector exists partly to show that the hook is already there.
6. **Where would you put a timeout or a complexity budget?** A counter on the `Evaluator` — it
   already counts nodes — checked against a limit, raising when exceeded. Doing it in the
   evaluator rather than with a watchdog thread keeps it deterministic.
7. **How would you compile instead of interpret?** A visitor emitting Python source or a bytecode
   list, then `compile()` on the generated source, cached alongside the tree. For a rules engine
   evaluating one expression across a million rows, that is a large win and it is additive.
8. **What changes if expressions can reference each other by name?** Variable lookup becomes a
   call back into the engine, which needs memoisation plus cycle detection, and the environment
   becomes a graph rather than a chain. That is exactly the spreadsheet problem.

## Complexity

Tokenizing is O(n) in source length, with a small constant per character from the ordered regex
alternation; a single combined pattern with named groups would cut the constant. Parsing is O(t)
in token count — each token is consumed once, there is no backtracking, and the recursion depth is
the expression's nesting depth. Evaluation is O(nodes), or fewer with short-circuiting, and O(d)
stack for depth d. The parse cache makes repeated evaluation of the same source O(nodes) with no
parsing at all, which is the property that matters when a pricing rule runs on every request.
Space is O(nodes) per cached tree and O(depth) for the traversal stack.

## Run it

```bash
python3 problems/expression-evaluator/solution.py
```

The demo tokenizes a small expression, then works through seven precedence and associativity cases
— printing each parse tree back as fully parenthesised source next to its value, so `2 ^ 3 ^ 2` is
visibly right-associative and `-2 ^ 2` is visibly -4. It then shows variables with a child scope
that shadows without leaking, built-in functions of fixed and variable arity, short-circuit
evaluation proved by counting visited nodes, a ternary that never touches its unused branch, a
third visitor collecting free variables without any node class changing, and the parse cache
serving five evaluations for zero parses. It closes by triggering all eight error types, each with
its source position.
