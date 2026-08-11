# Extensions — Regex Matcher

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Case-insensitive matching *(SDE-1)*

**Ask.** Log-search users keep typing `error` and missing the lines that say `ERROR`. Add an
ignore-case mode so `hello` accepts `HeLLo`, without changing what a case-sensitive pattern does
today.

**Requirements.**
1. Provide a case-insensitive variant of `Regex` with the same five-method surface.
2. Folding applies to literals, bracketed classes and ranges. `\d`, `\s` and `.` are unaffected.
3. `[^a]` under ignore-case must reject both `a` and `A`. Getting this wrong is the whole test:
   the tempting `inner.matches(ch) or inner.matches(ch.swapcase())` wrapper accepts `A`, because
   `A` is genuinely not `a` and the `or` fires before the negation does.
4. The compiled NFA must be identical in size to the case-sensitive one — folding is a
   character-predicate change, not a machine change.
5. Syntax errors still come from the constructor and still carry the same index.

**Contract delta.** None. Same leftmost-longest semantics, same linear-time guarantee, same
`PatternSyntaxError` positions. The fold happens between parse and compile and nothing on the
matching path can tell.

**Why this tier.** `Matcher` is already the per-symbol Strategy seam — the README says adding a
POSIX class is "one new `Matcher`, no change to the NFA", and this is the same move. The only
real decision is that the fold has to go *inside* `CharClass`, alongside the members, so the
existing `hit != negated` line keeps the last word.

Solution: [`extension_1_ignore_case.py`](extension_1_ignore_case.py)

## Extension 2 — Named capture groups *(Senior)*

**Ask.** Callers want the pieces, not just a yes: `(?<year>\d\d\d\d)-(?<mon>\d\d)` should hand
back `year="2026"` and `mon="08"`. Support named groups without losing the linear-time property
the engine was chosen for.

**Requirements.**
1. New syntax `(?<name>...)`. Plain `(...)` must keep grouping *without* capturing.
2. Duplicate names, empty names and unsupported `(?...)` flags are syntax errors with positions.
3. Matching stays a single left-to-right pass. No backtracking, no re-scanning.
4. Captures set on an alternative that later dies must not appear in the winning match.
5. Decide and document the two disambiguation rules you cannot avoid: which capture survives when
   two threads merge on the same state, and which iteration of a repeated group wins.
6. Nested groups work: `(?<all>(?<pair>ab)+)` reports the right spans for both.

**Contract delta.** A new `CapturingRegex` facade rather than a new `MatchEngine` — the engine
seam returns `int | None` and cannot carry capture positions, and widening it would break both
shipped engines. `NamedMatch.group(name)` is a method; the base `Match.group` property (always
the whole match) is untouched. Time becomes `O(n · m · g)` for `g` groups: still linear in text.

**Why this tier.** This is follow-up 1 from the README, and it forces the tagged-NFA answer:
tag states plus a per-thread capture map. The Senior content is the ordering — a merge policy and
a repetition policy both have to be *chosen* and stated, and the reason no unwinding is needed is
that a dead thread takes its captures with it.

Solution: [`extension_2_named_groups.py`](extension_2_named_groups.py)

## Extension 3 — Backreferences, and which engine you are *(Staff)*

**Ask.** A user wants to find doubled words: `(?<w>\w+) \k<w>` should match `hello hello` and not
`hello world`. Add backreferences.

**Requirements.**
1. `\k<name>` matches the *text* the named group captured. References to groups that do not exist
   are syntax errors.
2. Decide what happens to the linear-time guarantee and say it out loud. Whatever you choose, a
   pathological pattern must fail loudly rather than hang.
3. Decide what happens to leftmost-longest. A backtracker is naturally leftmost-first, and
   `ab|abc` will disagree with the base engine on `abc`.
4. Patterns with no backreference must not pay for the feature — route them to the existing
   engine, and let the caller *assert* which engine they got.
5. `Regex(r"x\k<w>")` today matches the literal text `xk<w>`. Do not silently change that.

**Contract delta.** A second dialect in a separate class with a deliberately weaker contract —
leftmost-first, greedy, bounded by an explicit `step_budget` that raises `StepBudgetExceeded`
rather than running forever. The existing classes are unchanged. `compile_regex(pattern)` parses
once and routes, exposing `.engine_kind`.

**Why this tier.** The code is an afternoon; the promise is the work. Three separate guarantees in
the README fall over at once, and the candidate has to notice all three and renegotiate each.

**The tension.** `(?<x>a+)b\k<x>` recognises `aⁿbaⁿ`, which is not a regular language — no NFA of
any size accepts it, so this is a class boundary and not a missing feature. Backreferences
therefore require a machine that revisits input, and such a machine can be made to revisit it
exponentially often, killing guarantee 1. Once you are backtracking, alternation is ordered, so
guarantee 2 (leftmost-longest) goes too — recovering it would mean enumerating every match, which
is exactly the blow-up you were avoiding, and POSIX-longest *with* backreferences is NP-hard
anyway. And teaching the existing `Regex` to read `\k` as a reference would change the meaning of
patterns that work today, which guarantee 3 forbids in as many words. The resolution is two
dialects chosen statically, with the object naming which one you hold, and with the replacement
for "cannot blow up" being "fails at a step count you chose" — never "might hang", because an
unbounded backtracker converts a latency guarantee into an availability incident.

Solution: [`extension_3_backreferences.py`](extension_3_backreferences.py)
