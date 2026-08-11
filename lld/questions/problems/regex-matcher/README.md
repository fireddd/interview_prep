# Regex Matcher

> Build a regular expression engine: parse a pattern into an AST, compile it to an NFA, and run
> it against text without ever calling the standard library.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/regex-matcher)

## Problem

You are asked to implement the matching engine that sits behind an API like `Regex("a(bc|d)*e+")`
and answers "does this text match" in linear time. The supported subset is small and fixed:
literal characters, `.`, the quantifiers `*`, `+` and `?`, character classes such as `[a-z0-9_]`
and `[^aeiou]`, the shorthands `\d`, `\w` and `\s`, alternation with `|`, and grouping with
parentheses. Everything else - backreferences, lookaround, lazy quantifiers, anchors - is out.

What makes this non-trivial is that it is three programs wearing a trenchcoat. First a parser has
to turn a flat string into a tree that respects precedence: `ab|cd` is `(ab)|(cd)`, not `a(b|c)d`,
and `ab*` repeats only the `b`. Then a compiler has to turn that tree into a machine, and the
classic answer - Thompson's construction - produces an epsilon-NFA whose size is linear in the
pattern. Finally an executor has to run the machine, and the choice you make there is the
interesting one: naive backtracking is easy to write and blows up exponentially on patterns like
`(a+)+b`, while simulating all NFA states in parallel is barely harder and stays linear.

The interviewer is watching for whether you keep those three phases separate. Candidates who fuse
parsing and matching into one recursive function can usually make `a*b` work, and then cannot
extend to alternation without rewriting everything. Candidates who name the AST, the compiled
program and the engine as three artifacts get to answer "now add `{m,n}` repetition" with "that is
a new node type and one case in the compiler."

## Requirements

### Functional

1. Parse the supported subset into an AST, honouring the precedence `alternation < concatenation
   < quantifier < atom`, and reject malformed patterns with the offending index.
2. Support literals, `.`, escapes (`\.`, `\n`), and the shorthand classes `\d`, `\w`, `\s`.
3. Support bracketed classes with singles, ranges, nested shorthands and negation.
4. Support `*`, `+` and `?` applied to any atom, including a parenthesised group.
5. Support `|` at any nesting depth, including empty alternatives (`(a|)` matches the empty
   string).
6. Compile the AST to an epsilon-NFA using Thompson's construction, with a state count linear in
   pattern length.
7. Expose `fullmatch`, `match`, `search`, `finditer` and `findall` with leftmost-longest
   semantics.
8. Provide at least two interchangeable execution strategies over the same compiled program.

### Non-functional

Matching must be O(len(text) * len(states)) in the worst case - no input should be able to trigger
exponential behaviour. Compiled `Regex` objects are immutable after construction and therefore
safe to share across threads; the lazy-DFA engine caches mutable state and is documented as
single-threaded. Errors must carry the position in the pattern, because a regex engine that says
only "invalid pattern" is useless.

### Out of scope

Capturing groups and group extraction (parentheses group, they do not capture), backreferences
(which make the language non-regular and force backtracking), lookahead and lookbehind, anchors
`^` and `$`, lazy and possessive quantifiers, bounded repetition `{m,n}`, Unicode property
classes, and case-insensitive or multiline flags.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Matcher` | Abstract predicate over a single character; the symbol-matching seam |
| `Literal` | Matches one fixed character |
| `AnyChar` | Implements `.` - any character except newline |
| `CharClass` | Bracketed class: singles, ranges, nested classes, negation; also backs `\d`/`\w`/`\s` |
| `Node` | Abstract AST node with a `describe()` s-expression rendering |
| `Symbol` | Leaf node wrapping one `Matcher` |
| `Empty` | Leaf node for the empty string |
| `Concat` | Composite node: an ordered sequence of children |
| `Alternate` | Composite node: a choice between children |
| `Repeat` | Composite node: one child plus a `Quantifier` |
| `Group` | Composite node for parentheses; grouping only, no capture |
| `Quantifier` | Enum of the three postfix operators |
| `Parser` | Recursive-descent parser, one method per precedence level |
| `State` | One NFA state: epsilon edges plus consuming edges |
| `Program` | A compiled NFA - start state, single accept state, all states |
| `ThompsonCompiler` | Translates the AST into a `Program`, one fragment per node |
| `MatchEngine` | Abstract executor: longest match from an offset |
| `NfaSimulationEngine` | Parallel state-set simulation, linear time, no cache |
| `LazyDfaEngine` | Subset construction memoised on demand |
| `Regex` | Facade over parser, compiler and engine; the public API |
| `Match` | Value object holding start, end and the source text |
| `PatternSyntaxError` | Carries the index in the pattern where parsing failed |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `Regex(pattern, engine=None)`
Compilation happens here, once: parse, then Thompson construction. Every subsequent match pays
only for execution.
- **Caller must** pass a pattern in the supported subset. `{m,n}`, backreferences, lookaround and
  `^`/`$` are not "unsupported and ignored" — they are literals or syntax errors, never silently
  reinterpreted.
- **Guarantees** the object is immutable after construction. With the default engine it is safe to
  share across threads; passing a `LazyDfaEngine` makes the instance **single-threaded**, because
  that engine memoises transitions as it runs.
- **Raises** `PatternSyntaxError` — and only here, never from a match call. It carries the
  **index in the pattern**, so an unterminated group, a reversed range, an empty class and a
  quantifier with nothing to repeat are all reportable to the exact character.

### `fullmatch(text) -> bool`
True only if the entire text is consumed.
- **Guarantees** linear time in `len(text)` for **every** pattern and every input. There is no
  pathological input: `(a+)+b` against a long run of `a`s returns immediately rather than
  exploring exponentially many paths.

### `match(text) -> Match | None`
Anchored at position 0; the match may end before the text does.
- **Guarantees leftmost-longest (POSIX), not leftmost-first (Perl).** `Regex("ab|abc").match("abc")`
  returns the whole `abc`. Alternation order carries no meaning here. This differs from `re` and
  is a semantic choice, not a bug — do not write patterns that rely on ordering to disambiguate.

### `search(text) -> Match | None`
Leftmost start position, then longest end from there.
- **Guarantees** the returned start is the smallest index at which any match begins.

### `finditer(text) -> Iterator[Match]` / `findall(text) -> list[str]`
Non-overlapping matches, scanning left to right and resuming at the end of the previous one.
- **Guarantees** no returned match is empty. A pattern that can match the empty string
  (`a*`, `(a|)`) yields **nothing** at a position where only the empty match is available; the
  scan advances one character instead. `findall` over a pattern that matches everywhere therefore
  does not return one empty string per position — it is the deliberate escape from a
  non-terminating scan, and it means `findall` is not a partition of the input.

### Read-only views
`Match` is a frozen value object exposing `start`, `end` and `group`; there are no capture groups,
so `group` is always the whole match. `Regex.pattern`, `Regex.ast` and `Regex.state_count` are
inspection aids — `state_count` is linear in pattern length and is what proves the construction
did not blow up.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — walk pattern and text together

Two indices, one over the pattern, one over the text. On `*` try zero repetitions, then one, then
more, recursing. This is the classic whiteboard `isMatch(p, s)` and it genuinely handles literals,
`.` and `*`.

**What breaks.** `a(bc|d)*e+`. There is nowhere to put "this whole parenthesised thing repeats",
because the loop's unit of repetition is the previous *character*. Precedence is the same wound:
`ab|c` must mean `(ab)|c`, and a character cursor cannot express that.

### V2 — parse to an AST, interpret it

Recursive descent, one method per precedence level — `_alternation`, `_concat`, `_repeat`, `_atom`
— producing `Concat`, `Alternate`, `Repeat`, `Group`. Then walk the tree, trying alternatives and
backing up on failure.

**What breaks.** `(a+)+b` against 24 `a`s. The tree is correct and the matcher still explores
roughly 2^24 splits before concluding there is no `b` — a hang on a 24-byte input, and a live ReDoS
class rather than a curiosity. Backtracking is the defect, not the grammar.

### V3 — compile to an NFA, simulate every thread at once

`ThompsonCompiler` turns each node into a fragment with one entry and one exit state; matching
carries the whole live state set forward one character at a time via `epsilon_closure`. The 24-`a`
case returns immediately, and cost is bounded at O(len(text) × states) for every input.

**What breaks.** Nothing, correctness-wise — this is the version worth shipping. But each character
re-derives the same closure from the same state set, so one pattern over a log file repeats
identical subset arithmetic millions of times.

### V4 — the execution seam

Memoising `(state set, char) -> state set` builds the DFA lazily. That is not a replacement for V3
but a second implementation of the same job, so both sit behind `MatchEngine` and `Regex` takes
one.

**What it costs.** `LazyDfaEngine`'s cache grows with reachable subsets and is mutable, so an
instance holding it is single-threaded while a plain `Regex` is shareable. The design stops short
of capping that cache — production evicts and falls back to simulation; naming the bound is enough
here.

## Design patterns

**Interpreter** is the shape of the AST. Each `Node` subclass corresponds to one production of the
grammar, and the tree is a direct representation of the pattern's structure. The nodes stay dumb -
they know how to describe themselves and nothing else - because the semantics live in the
compiler, which keeps "what the pattern means" separable from "how we execute it."

**Composite** is how `Concat`, `Alternate` and `Repeat` hold children of the same abstract type.
This is what makes nesting free: `((ab|c)*d)+` needs no special case anywhere, because a `Repeat`
does not care whether its child is a `Symbol` or a twelve-level subtree.

**Strategy** appears twice, at two different granularities. `Matcher` is the per-symbol strategy:
`Literal`, `AnyChar` and `CharClass` are interchangeable, and the compiler and both engines only
ever call `matches(ch)`. Adding a POSIX class like `[:alpha:]` means one new `Matcher`, no change
to the NFA. `MatchEngine` is the per-execution strategy: `NfaSimulationEngine` and `LazyDfaEngine`
consume the identical `Program` and produce identical answers with different time and memory
profiles.

**Facade** is `Regex`. Callers never see a `Parser`, a `Program` or a closure computation; they
see `fullmatch` and `search`. The constructor does the three-phase pipeline once, so repeated
matching pays only for execution.

**Registry** in miniature: `SHORTHANDS` maps escape letters to `Matcher` instances. Adding `\h`
for hex digits is one dictionary entry, not a change to `_escape`.

## Key decisions and trade-offs

I chose Thompson NFA simulation over recursive backtracking because backtracking's worst case is
exponential and the pathological patterns are not exotic - `(a+)+b` against a run of `a`s is the
canonical ReDoS payload, and the demo shows it returning immediately here. The cost is that I give
up backreferences and capture groups, which genuinely require backtracking or a tagged-transition
NFA. I would flip to a backtracking engine, with a step budget as a safety valve, only if the
requirements included capture extraction, and I would say so out loud rather than pretending the
NFA can do it.

I chose to give every compiled fragment a dedicated entry and exit state rather than the classic
dangling-pointer patch list. The textbook formulation returns a fragment with a list of unpatched
out-pointers and later fills them in; it allocates fewer states but is fiddly and is where
hand-written implementations usually have their bug. My version allocates roughly 2x the states -
16 for `a(bc|d)*e+` - and in exchange `_fragment` is a readable switch with no mutation of
previously returned fragments. At this scale that trade is obviously right; if states were a
bottleneck I would add an epsilon-collapsing pass after compilation rather than complicate the
construction.

I chose leftmost-longest semantics over Perl's leftmost-first. An NFA simulation naturally
discovers the set of all accepting positions, so recording the largest one is free, and it makes
`fullmatch` a single comparison against `len(text)` instead of a separate anchored run. The
consequence is that alternation order does not matter here - `Regex("ab|abc")` matches `abc`
whole, where Python's `re` would stop at `ab`. That is POSIX behaviour and it is defensible, but
it must be stated, because a reviewer who expects Perl semantics will read it as a bug.

I chose to model `.` and `\d` as `Matcher` objects rather than as distinct AST node types. Making
them nodes would push a growing isinstance chain into the compiler; making them matchers means the
compiler has exactly one leaf case. The trade-off is a small indirection on the hot path - every
character test is a virtual call. If profiling mattered I would compile each `Matcher` down to a
256-entry boolean table for ASCII, keyed by ordinal, and keep the object graph only for
construction.

## Concurrency and failure modes

A constructed `Regex` is effectively immutable: the AST is frozen dataclasses, and the `Program`'s
states are mutated only during compilation, which finishes inside `__init__`. Sharing one `Regex`
across threads is therefore safe as long as the engine is stateless, which `NfaSimulationEngine`
is. `LazyDfaEngine` is not - it writes into `self._transitions` - and two threads racing there
would at worst duplicate work and at best interleave badly on a non-atomic dict resize. The honest
fix is either a lock around the cache, an immutable copy-on-write swap, or a per-thread engine;
the code documents the constraint rather than sprinkling a lock the single-threaded case does not
need.

The failure mode the lazy DFA really has is memory. Subset construction can produce exponentially
many distinct state sets in the pattern length, and nothing here evicts them. A production engine
caps the cache and falls back to plain simulation when full, which is exactly what RE2 does.

Parsing failures are the other surface. Every error carries an index, and the parser never
silently accepts garbage: an unterminated group, a quantifier with nothing to repeat, a reversed
range and an empty class all raise `PatternSyntaxError`. The subtle one is deep nesting -
`_alternation` and `_atom` are mutually recursive, so a pattern with thousands of nested
parentheses will hit Python's recursion limit. `epsilon_closure` is deliberately iterative for the
same reason, since closure depth grows with nesting too.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** `(a+)+b` against a run of twenty-four `a`s with no `b`. A backtracking matcher
> explores every way of splitting the run between the inner and outer `+` and hangs; the answer
> must come back immediately. The companion trap is the epsilon closure of a `*` fragment, which is
> cyclic — computed without a visited set it loops forever, and computed recursively it overflows.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- `a*b`-shaped patterns match, with `.` and literals, and a malformed pattern is rejected rather than half-parsed.
- The pattern becomes a tree of node types before anything is matched — not a character cursor walking pattern and text at once.

### Senior — expected
- Precedence is structural, one parser method per level: `ab|cd` parses as `(ab)|(cd)` and `ab*` repeats only `b`.
- Parse, compile and execute are three artifacts, so "now add `{m,n}`" is a node plus a compiler case, not a rewrite.
- Simulates the whole live state set in one pass instead of backtracking, and can say why that makes the time bound `O(n·m)`.
- The epsilon closure is iterative with a visited set, because `*` produces a cycle and deep nesting produces depth.

### Staff — differentiators
- Names the semantics chosen — leftmost-longest here — and notes it disagrees with Perl on `ab|abc`, rather than leaving it undiscovered.
- States what the NFA gives up: capture groups and backreferences are not "not done yet", they need a different machine (backtracking or a tagged NFA).
- Treats the lazy DFA's unbounded transition cache as the real production risk and proposes a cap with fallback to simulation, not eviction bookkeeping on the hot path.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Fusing the phases. The most common failure is a single recursive `is_match(pattern, text)`
function that walks both strings at once. It handles `.` and `*` and then dies on alternation,
because `|` requires knowing where the current alternative ends, which requires having parsed.

Getting quantifier binding wrong. `ab*` must repeat only `b`; `(ab)*` repeats both. Candidates who
apply the quantifier to the whole accumulated concatenation produce an engine that matches
`ababab` for `ab*`, and the bug survives every test that uses a single-character body.

Treating `*` as "one or more" or forgetting that it can match zero occurrences at the end of
input. The star fragment needs epsilon edges both into and around the body, and the loop-back edge
must come from the body's exit, not its entry.

Recursing to compute the epsilon closure and then being surprised by a stack overflow, or worse,
looping forever because the closure of a `*` fragment is cyclic and the visited set was forgotten.

Reaching for `re` to "handle the character classes." If the engine delegates any part of matching
to the standard library, the exercise is over; the class parsing is not the hard part and doing it
by hand costs twenty lines.

Claiming linear time while writing a backtracking matcher. If your `*` case calls itself in a loop
and returns on failure, you have a backtracker no matter what you called it, and the interviewer's
`(a+)+b` will prove it.

## Follow-up questions

1. **How would you add capture groups?** Not with this engine. You either move to backtracking
   with an explicit stack, or you use a tagged NFA (Laurikari's TNFA) where transitions carry
   register writes and the simulation tracks a position vector per thread. Say which you would
   pick and why the linear-time guarantee gets harder.
2. **How would you add `{m,n}` repetition?** Add a `Bounded` node holding min and max, and expand
   it in the compiler by cloning the child fragment - `a{2,4}` becomes `aa(a(a)?)?`. Note that
   this multiplies state count by `n`, which is why real engines cap the bound.
3. **How would you support anchors `^` and `$`?** They are zero-width assertions, so they cannot
   be ordinary consuming edges. Add an assertion edge type that the closure computation evaluates
   against the current position, or handle the common case by compiling an unanchored pattern with
   a `.*` prefix and tracking whether the caller anchored.
4. **The lazy DFA cache grows without bound. What do you do?** Cap it by entry count, and on
   overflow clear the whole cache rather than evicting individually - the states are cheap to
   recompute and LRU bookkeeping on the hot path costs more than it saves. Below the cap you get
   DFA speed, above it you degrade to simulation speed, never to wrong answers.
5. **How would you make matching case-insensitive?** A flag on `Regex` that wraps each `Matcher`
   in a `CaseFolding` decorator at compile time. Doing it at match time by lowercasing the input
   is wrong for negated classes and for non-ASCII folding.
6. **How would you return the shortest match instead of the longest?** Stop at the first position
   where the accept state enters the live set instead of recording the maximum. That is a
   one-line change to each engine, which is the argument for having the engine be an interface.
7. **How would you match against a stream rather than a string?** The simulation is already
   incremental - it only needs the current state set and the next character - so expose
   `feed(ch)` and `is_accepting()` on the engine. Backtracking cannot do this, which is another
   reason to prefer the NFA.
8. **How would you test this?** Differential testing against `re` on a generated corpus of
   patterns and inputs, restricted to the subset where semantics agree, plus property tests such
   as "if `x` matches `p` then `x` matches `p|q`" and "`(p)*` accepts the empty string."

## Complexity

Parsing is O(m) in pattern length with O(depth) stack. Compilation is O(m) and produces O(m)
states, each with at most two epsilon edges or one consuming edge. `epsilon_closure` is O(s + e)
in the states and edges reachable, bounded by O(m). A single `longest_match` is O(n * m) for text
length n, since each of the n positions does one closure over at most m states.

`fullmatch` and `match` are therefore O(n * m). `search` retries from every offset, so it is
O(n^2 * m) in the worst case; the standard fix is to compile `.*` in front of the pattern and run
once, at the cost of losing the leftmost-shortest start position. `findall` is O(n^2 * m) for the
same reason. Space is O(m) for the compiled program plus O(m) for the live state set; the lazy DFA
adds O(distinct subsets * alphabet observed), which is the price of its speed.

## Run it

```bash
python3 problems/regex-matcher/solution.py
```

The demo parses `a(bc|d)*e+` and prints its AST and NFA size, runs full matches and searches over
character classes and shorthands, shows `(a+)+b` returning immediately against 24 `a`s where a
backtracker would hang, swaps in the lazy-DFA engine and shows its transition cache going cold to
warm and then staying stable, and finishes by rejecting four malformed patterns with the exact
index of the error.
