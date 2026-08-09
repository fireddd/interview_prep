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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
