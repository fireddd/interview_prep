"""Extension 3 (Staff) — Backreferences, and admitting which engine you are.

The ask is one line long: support `\\k<name>`, so `(?<w>\\w+) \\k<w>` matches `"hello hello"` and
rejects `"hello world"`. Writing the matcher is an afternoon. Deciding what to promise afterwards
is the whole exercise, because a backreference is not a feature you can add to this engine — it
is a feature that *proves this engine cannot have it*.

THE TENSION
-----------
Three things the README promises, in its own words:

  1. `fullmatch` "guarantees linear time in len(text) for **every** pattern and every input. There
     is no pathological input."
  2. `match` "guarantees leftmost-longest (POSIX), not leftmost-first (Perl)."
  3. Unsupported constructs "are literals or syntax errors, **never silently reinterpreted**."

Backreferences break all three, and not by accident:

  1. `(?<x>a+)b\\k<x>` recognises `aⁿbaⁿ`, which is not a regular language. No NFA of any size
     accepts it, so there is no clever Thompson fragment waiting to be found. Backreferences
     require a machine that can revisit input, and a machine that revisits input can be made to
     revisit it exponentially often. This is not an implementation gap; it is a class boundary.
  2. Once you are backtracking, alternation is *ordered* — the first alternative that leads to a
     full match wins. Recovering leftmost-longest would mean enumerating every match and keeping
     the longest, which is exactly the exponential blow-up the design was chosen to avoid. POSIX
     longest-match semantics *with* backreferences is NP-hard in general.
  3. Today `Regex(r"x\\k<w>")` matches the literal text `"xk<w>"`, because `_escape` falls through
     to `Literal`. Teaching the existing `Regex` to read `\\k` as a backreference would silently
     change the meaning of a pattern that already works, which the contract forbids in as many
     words.

THE RESOLUTION
--------------
Two dialects, chosen statically, and the object tells you which one you got.

  * `Regex` and `CapturingRegex` (extension 2) are **unchanged**. They keep guarantees 1, 2 and 3
    intact. `\\k<w>` in a pattern handed to them still means the literal `k<w>`. In the *new*
    dialect `\\k<...>` is reserved: a reference to a group that does not exist is a
    `PatternSyntaxError`, never a literal. Guarantee 3 is therefore honoured in both directions —
    each dialect is self-consistent, and no pattern silently means two different things without
    saying which dialect it was compiled under.
  * `BacktrackingRegex` is a **different engine with a different, weaker contract**, stated on the
    class: leftmost-**first**, greedy, and time bounded only by an explicit `step_budget`. When
    the budget is exhausted it raises `StepBudgetExceeded`. That is the part I insist on: the
    replacement for "cannot blow up" is not "might hang", it is "fails loudly at a number you
    chose". An unbounded backtracker is the only genuinely unacceptable option here, because it
    turns a latency guarantee into an availability incident.
  * `compile_regex(pattern)` parses once and routes: a pattern with no backreference nodes goes to
    the linear engine, so nobody pays for a feature they did not use. `.engine_kind` is public,
    because a caller who needs the linear guarantee must be able to *assert* they got it rather
    than hope.

The new promise, in full: **matching is linear unless you used a backreference, and if you did,
the engine will answer within `step_budget` steps or raise — never neither.** Everything else
about the dialect (ordered alternation, greedy quantifiers, unset backreferences failing to
match) is documented rather than inferred, because a second dialect that is *almost* the first
one is worse than an obviously different one.

Client contract delta: a new class with a deliberately weaker contract; the existing classes
unchanged; a router that names which of the two you are holding. `NamedMatch` is reused from
extension 2 so both dialects hand back the same value object.

    python3 problems/regex-matcher/extension_3_backreferences.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from extension_2_named_groups import (
    Captures,
    CaptureNode,
    CapturingRegex,
    NamedGroupParser,
    NamedMatch,
)
from solution import (
    Alternate,
    Concat,
    Empty,
    Group,
    Node,
    PatternSyntaxError,
    Quantifier,
    Regex,
    RegexError,
    Repeat,
    Symbol,
)


class StepBudgetExceeded(RegexError):
    """The backtracker gave up. Carries the budget so the caller can raise it deliberately."""

    def __init__(self, pattern: str, budget: int) -> None:
        super().__init__(f"pattern {pattern!r} exceeded {budget} steps")
        self.budget = budget


# ---------------------------------------------------------------------------
# AST + parser
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Backref(Node):
    """`\\k<name>` — match the *text* a named group captured, not the pattern it was written as."""

    name: str

    def describe(self) -> str:
        return f"(ref {self.name})"


class BackrefParser(NamedGroupParser):
    """Extension 2's parser plus one atom.

    A reference is resolved against the groups closed *so far*, so `(?<a>x\\k<a>)` is rejected at
    parse time rather than failing mysteriously at match time. Numeric `\\1` is deliberately not
    supported: groups in this dialect are named-only, and offering both invites the classic
    "which group is 10" ambiguity.
    """

    def _atom(self) -> Node:
        if self._peek() == "\\" and self._peek(1) == "k":
            start = self._i
            self._advance()
            self._advance()
            self._expect("<")
            name_at = self._i
            chars: list[str] = []
            while (ch := self._peek()) is not None and ch != ">":
                chars.append(ch)
                self._advance()
            self._expect(">")
            name = "".join(chars)
            if not name:
                raise PatternSyntaxError("empty backreference name", name_at)
            if name not in self.group_names:
                raise PatternSyntaxError(f"backreference to unknown group {name!r}", start)
            return Backref(name)
        return super()._atom()


def has_backref(node: Node) -> bool:
    if isinstance(node, Backref):
        return True
    if isinstance(node, Concat):
        return any(has_backref(p) for p in node.parts)
    if isinstance(node, Alternate):
        return any(has_backref(o) for o in node.options)
    if isinstance(node, Repeat):
        return has_backref(node.child)
    if isinstance(node, (Group, CaptureNode)):
        return has_backref(node.child)
    return False


# ---------------------------------------------------------------------------
# The other engine
# ---------------------------------------------------------------------------

Continuation = Callable[[int, Captures], "tuple[int, Captures] | None"]


class _Backtracker:
    """Continuation-passing recursive matcher over the AST. One instance per match attempt.

    CPS rather than "return an end position" because `a*b` needs the tail of the pattern to have
    a say in how many `a`s the star should keep — that hand-back is what backtracking *is*, and
    writing it as an explicit continuation makes the exponential shape visible instead of hiding
    it in a loop.
    """

    def __init__(self, root: Node, text: str, pattern: str, budget: int) -> None:
        self._root = root
        self._text = text
        self._pattern = pattern
        self._budget = budget
        self.steps = 0

    def run(self, start: int, done: Continuation) -> tuple[int, Captures] | None:
        return self._match(self._root, start, {}, done)

    def _match(
        self, node: Node, pos: int, caps: Captures, k: Continuation
    ) -> tuple[int, Captures] | None:
        self.steps += 1
        if self.steps > self._budget:
            raise StepBudgetExceeded(self._pattern, self._budget)

        if isinstance(node, Symbol):
            if pos < len(self._text) and node.matcher.matches(self._text[pos]):
                return k(pos + 1, caps)
            return None
        if isinstance(node, Empty):
            return k(pos, caps)
        if isinstance(node, Group):
            return self._match(node.child, pos, caps, k)
        if isinstance(node, CaptureNode):
            name, opened = node.name, pos
            return self._match(
                node.child, pos, caps, lambda p, c: k(p, {**c, name: (opened, p)})
            )
        if isinstance(node, Backref):
            span = caps.get(node.name)
            if span is None or span[1] is None:
                return None  # unset reference fails; it does not match empty
            captured = self._text[span[0] : span[1]]
            if self._text.startswith(captured, pos):
                return k(pos + len(captured), caps)
            return None
        if isinstance(node, Concat):
            return self._sequence(node.parts, 0, pos, caps, k)
        if isinstance(node, Alternate):
            for option in node.options:  # ordered: first success wins, hence leftmost-first
                found = self._match(option, pos, caps, k)
                if found is not None:
                    return found
            return None
        if isinstance(node, Repeat):
            if node.quantifier is Quantifier.OPTIONAL:
                found = self._match(node.child, pos, caps, k)
                return found if found is not None else k(pos, caps)
            if node.quantifier is Quantifier.PLUS:
                child = node.child
                return self._match(
                    child, pos, caps, lambda p, c: self._star(child, p, c, k)
                )
            return self._star(node.child, pos, caps, k)
        raise RegexError(f"cannot match node {node!r}")

    def _sequence(
        self, parts: tuple[Node, ...], i: int, pos: int, caps: Captures, k: Continuation
    ) -> tuple[int, Captures] | None:
        if i == len(parts):
            return k(pos, caps)
        return self._match(parts[i], pos, caps, lambda p, c: self._sequence(parts, i + 1, p, c, k))

    def _star(
        self, child: Node, pos: int, caps: Captures, k: Continuation
    ) -> tuple[int, Captures] | None:
        def another(p: int, c: Captures) -> tuple[int, Captures] | None:
            if p == pos:
                return None  # a zero-width iteration would loop forever; stop unrolling
            return self._star(child, p, c, k)

        greedy = self._match(child, pos, caps, another)
        return greedy if greedy is not None else k(pos, caps)


class BacktrackingRegex:
    """The second dialect. Read the class docstring as a contract, because it is one.

    - **Semantics:** leftmost-first, greedy quantifiers, ordered alternation. `ab|abc` matches
      `ab` here and `abc` under `Regex`. This is Perl behaviour, and it disagrees with the base
      engine on purpose.
    - **Time:** unbounded in principle; bounded in practice by `step_budget`, after which
      `StepBudgetExceeded` is raised. There is no "slow but correct" mode.
    - **Captures:** `(?<name>...)` as in extension 2; `\\k<name>` refers back to captured *text*.
      An unset reference fails rather than matching empty.
    - **Thread safety:** a fresh `_Backtracker` per call, so the object itself is immutable and
      shareable. Only `last_steps` is written back, and it is an instrumentation aid.
    """

    engine_kind = "backtracking"

    def __init__(self, pattern: str, *, step_budget: int = 100_000) -> None:
        parser = BackrefParser(pattern)
        self.pattern = pattern
        self.ast = parser.parse()
        self.group_names = tuple(parser.group_names)
        self.step_budget = step_budget
        self.uses_backreferences = has_backref(self.ast)
        self.last_steps = 0

    def _run(self, text: str, start: int, anchored_end: bool) -> tuple[int, Captures] | None:
        end = len(text)

        def done(p: int, c: Captures) -> tuple[int, Captures] | None:
            return (p, c) if (not anchored_end or p == end) else None

        engine = _Backtracker(self.ast, text, self.pattern, self.step_budget)
        try:
            return engine.run(start, done)
        finally:
            self.last_steps = engine.steps

    def fullmatch(self, text: str) -> bool:
        return self._run(text, 0, anchored_end=True) is not None

    def match(self, text: str) -> NamedMatch | None:
        found = self._run(text, 0, anchored_end=False)
        return None if found is None else NamedMatch(0, found[0], text, found[1])

    def search(self, text: str) -> NamedMatch | None:
        for i in range(len(text) + 1):
            found = self._run(text, i, anchored_end=False)
            if found is not None:
                return NamedMatch(i, found[0], text, found[1])
        return None


class LinearRegex(CapturingRegex):
    """Extension 2's engine, labelled so `compile_regex` can hand back a uniform object."""

    engine_kind = "nfa"


def compile_regex(
    pattern: str, *, step_budget: int = 100_000
) -> LinearRegex | BacktrackingRegex:
    """Route to the weakest engine that can express the pattern, and say which one that was.

    The check is on the parsed tree, not on the pattern text: `"\\\\k<w>"` is a literal backslash
    followed by `k<w>` and must not be mistaken for a reference. That costs one extra parse on
    the linear path, which is the right price for not guessing.
    """
    if has_backref(BackrefParser(pattern).parse()):
        return BacktrackingRegex(pattern, step_budget=step_budget)
    return LinearRegex(pattern)


def main() -> None:
    # 1. Routing. The caller can assert which contract they hold.
    linear = compile_regex(r"a(bc|d)*e+")
    quadratic = compile_regex(r"(?<w>\w+) \k<w>")
    assert linear.engine_kind == "nfa" and isinstance(linear, LinearRegex)
    assert quadratic.engine_kind == "backtracking"
    print(f"a(bc|d)*e+          -> {linear.engine_kind}")
    print(f"(?<w>\\w+) \\k<w>      -> {quadratic.engine_kind}")

    assert quadratic.fullmatch("hello hello") is True
    assert quadratic.fullmatch("hello world") is False
    doubled = quadratic.search("say the the word")
    assert doubled is not None and doubled.group() == "the the", doubled.group()
    assert doubled.group("w") == "the"
    print(f"doubled word found: {doubled.group()!r} at offset {doubled.start}")

    # 2. Why no NFA can do this: a^n b a^n is not a regular language.
    palindromic = BacktrackingRegex(r"(?<x>a+)b\k<x>")
    assert palindromic.fullmatch("aaabaaa") is True
    assert palindromic.fullmatch("aaabaa") is False
    assert palindromic.fullmatch("aaabaaaa") is False
    print("(?<x>a+)b\\k<x> accepts aaabaaa and rejects aaabaa — a non-regular language")

    # 3. The linear-time guarantee, gone, and the budget that replaces it.
    payload = "a" * 20
    assert Regex("(a+)+b").fullmatch(payload) is False  # base engine: instant, still guaranteed
    budgeted = BacktrackingRegex("(a+)+b", step_budget=20_000)
    try:
        budgeted.fullmatch(payload)
    except StepBudgetExceeded as exc:
        assert exc.budget == 20_000
        assert budgeted.last_steps > 20_000, budgeted.last_steps
        print(f"(a+)+b over 20 a's: Regex -> False instantly; BacktrackingRegex -> {exc}")
    else:
        raise AssertionError("the backtracker should have blown the budget on (a+)+b")

    # 4. The second casualty: leftmost-longest vs leftmost-first, on the README's own example.
    posix = Regex("ab|abc").match("abc")
    perl = BacktrackingRegex("ab|abc").match("abc")
    assert posix is not None and posix.group == "abc"
    assert perl is not None and perl.group() == "ab", perl.group()
    print("'ab|abc' over 'abc': Regex -> 'abc' (longest), BacktrackingRegex -> 'ab' (first)")

    # 5. No silent reinterpretation, in either direction.
    assert Regex(r"x\k<w>").fullmatch("xk<w>") is True  # base dialect: still a literal 'k<w>'
    try:
        compile_regex(r"x\k<w>")  # new dialect: reserved syntax, so it refuses to guess
    except PatternSyntaxError as exc:
        assert exc.position == 1, exc.position
        print(r"Regex(r'x\k<w>') matches literal 'xk<w>'; compile_regex refuses it: " f"{exc}")
    else:
        raise AssertionError(r"compile_regex should reject x\k<w> rather than pick a meaning")

    # And the routing test reads the tree, not the text: '\\k<w>' is a literal backslash.
    escaped = compile_regex(r"x\\k<w>")
    assert escaped.engine_kind == "nfa"
    assert isinstance(escaped, LinearRegex) and escaped.fullmatch("x\\k<w>") is True
    print(r"compile_regex(r'x\\k<w>') -> nfa: the backref check runs on the AST, not the string")

    # 6. Stated edge cases, asserted rather than left to be discovered.
    unset = BacktrackingRegex(r"(?<a>x)|\k<a>")
    assert unset.fullmatch("") is False, "an unset backreference must fail, not match empty"
    assert unset.fullmatch("x") is True
    print("unset backreference fails rather than matching empty")

    for bad, why in [(r"\k<w>", "unknown group"), (r"(?<a>x)\k<>", "empty name")]:
        try:
            BacktrackingRegex(bad)
        except PatternSyntaxError as exc:
            print(f"  {bad!r:>14} -> {exc}")
        else:
            raise AssertionError(f"{bad!r} should not have compiled ({why})")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
