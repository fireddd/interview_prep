"""Extension 2 (Senior) — Named capture groups, without giving up linear time.

`(?<year>\\d\\d\\d\\d)-(?<mon>\\d\\d)` should hand back `year="2026"` and `mon="08"`.

The README lists this as follow-up 1 and gives the two honest answers: backtracking, or a
*tagged* NFA. This extension builds the tagged NFA (Laurikari's TNFA, stripped to essentials),
because it is the one that keeps the `O(n·m)` promise that the whole design was chosen for.

How it works. Two extra epsilon states bracket each capture's fragment, and a side table maps
their ids to `("open" | "close", name)`. The simulation then carries a *capture map per live
thread* instead of a bare state set: when the epsilon closure walks through a tagged state it
writes the current input position into that thread's map. A thread that dies takes its captures
with it, which is why nothing ever has to be unwound — the failed-branch bookkeeping that makes
capture support painful in a backtracker simply does not exist here.

Two disambiguation rules had to be *chosen*, not derived, and both are now part of the contract:

  * **Merge.** When two threads reach the same state at the same input position, the first to
    arrive keeps its captures. The closure walks epsilon edges depth-first in declaration order,
    and Thompson construction appends alternatives in source order, so "first" means "earliest
    alternative". The overall match extent is still leftmost-**longest**; only the group
    assignment *within* that extent is leftmost-first.
  * **Repetition.** Each input position starts a fresh closure, so re-entering a group's open
    tag on a later position simply overwrites. The **last** iteration wins, matching PCRE.

Client contract delta:
  * `(...)` still does not capture — the base contract says so and it stays true. Only the new
    `(?<name>...)` syntax captures, and it is a syntax error on the base `Regex`, so no existing
    pattern changes meaning.
  * A new `CapturingRegex` facade rather than a new `MatchEngine`. The engine seam is too narrow:
    `MatchEngine.longest_match` returns `int | None`, which cannot carry capture positions, and
    widening it would break both shipped engines. That is the price of having typed the seam to
    exactly what the original feature needed.
  * `NamedMatch.group(name=None)` is a *method*; the base `Match.group` is a property that is
    always the whole match. Two different types, so the base one is not broken.
  * Time is now `O(n · m · g)` for `g` named groups — still linear in the text, because copying a
    `g`-entry map is what replaced backtracking, not what was added on top of it.

    python3 problems/regex-matcher/extension_2_named_groups.py
"""
from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    Node,
    Parser,
    PatternSyntaxError,
    Program,
    State,
    ThompsonCompiler,
)

Captures = dict[str, tuple[int, int | None]]


# ---------------------------------------------------------------------------
# AST + parser
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CaptureNode(Node):
    """A group that remembers where it started and ended."""

    name: str
    child: Node

    def describe(self) -> str:
        return f"(cap {self.name} {self.child.describe()})"


class NamedGroupParser(Parser):
    """`Parser` plus one production: `(?<name> alternation )`.

    Overriding `_atom` is enough because `(` is only ever consumed there. Every other precedence
    level is inherited unchanged, which is the payoff for one-method-per-level recursive descent.
    """

    def __init__(self, pattern: str) -> None:
        super().__init__(pattern)
        self.group_names: list[str] = []

    def _atom(self) -> Node:
        if self._peek() == "(" and self._peek(1) == "?":
            self._advance()
            self._advance()
            if self._peek() != "<":
                raise PatternSyntaxError("only (?<name>...) groups are supported", self._i)
            self._advance()
            name_at = self._i
            chars: list[str] = []
            while (ch := self._peek()) is not None and ch != ">":
                chars.append(ch)
                self._advance()
            self._expect(">")
            name = "".join(chars)
            if not name:
                raise PatternSyntaxError("empty group name", name_at)
            if name in self.group_names:
                raise PatternSyntaxError(f"duplicate group name {name!r}", name_at)
            inner = self._alternation()
            self._expect(")")
            self.group_names.append(name)
            return CaptureNode(name, inner)
        return super()._atom()


# ---------------------------------------------------------------------------
# Compiler — the same Thompson construction plus a side table of tags
# ---------------------------------------------------------------------------


class TaggedCompiler(ThompsonCompiler):
    """Adds one fragment case. `State` is slotted and frozen in shape, so the tag lives beside
    the machine in a dict keyed by `State.id` rather than as a new field on `State`."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[int, tuple[str, str]] = {}

    def _fragment(self, node: Node) -> tuple[State, State]:
        if isinstance(node, CaptureNode):
            child_start, child_end = self._fragment(node.child)
            s, e = self._new(), self._new()
            s.epsilon.append(child_start)
            child_end.epsilon.append(e)
            self.tags[s.id] = ("open", node.name)
            self.tags[e.id] = ("close", node.name)
            return s, e
        return super()._fragment(node)


# ---------------------------------------------------------------------------
# Tagged simulation
# ---------------------------------------------------------------------------


class TaggedNfaEngine:
    """Parallel simulation where each live state carries a capture map.

    Not a `MatchEngine`: the return type is wider. Same shape of loop, same time bound in `n`.
    """

    def __init__(self, tags: dict[int, tuple[str, str]]) -> None:
        self._tags = tags
        self.closures = 0  # instrumentation: one per consumed character, i.e. linear

    def _closure(
        self, seeds: list[tuple[State, Captures]], pos: int
    ) -> dict[int, tuple[State, Captures]]:
        self.closures += 1
        out: dict[int, tuple[State, Captures]] = {}
        stack = list(reversed(seeds))  # so seeds are explored in the order given
        while stack:
            state, caps = stack.pop()
            tag = self._tags.get(state.id)
            if tag is not None:
                kind, name = tag
                if kind == "open":
                    caps = {**caps, name: (pos, None)}
                else:
                    span = caps.get(name)
                    if span is not None:
                        caps = {**caps, name: (span[0], pos)}
            if state.id in out:
                continue  # first arrival wins — the merge rule, stated in the docstring
            out[state.id] = (state, caps)
            for nxt in reversed(state.epsilon):
                stack.append((nxt, caps))
        return out

    def longest_match(
        self, program: Program, text: str, start: int
    ) -> tuple[int, Captures] | None:
        current = self._closure([(program.start, {})], start)
        best: tuple[int, Captures] | None = None
        if program.accept.id in current:
            best = (start, current[program.accept.id][1])
        for i in range(start, len(text)):
            ch = text[i]
            seeds = [
                (target, caps)
                for state, caps in current.values()
                for matcher, target in state.edges
                if matcher.matches(ch)
            ]
            if not seeds:
                break
            current = self._closure(seeds, i + 1)
            if program.accept.id in current:
                best = (i + 1, current[program.accept.id][1])
        return best


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NamedMatch:
    start: int
    end: int
    text: str
    captures: Captures = field(default_factory=dict)

    def group(self, name: str | None = None) -> str | None:
        """Whole match when `name` is omitted; `None` for a group that never closed."""
        if name is None:
            return self.text[self.start : self.end]
        span = self.span(name)
        return None if span is None else self.text[span[0] : span[1]]

    def span(self, name: str) -> tuple[int, int] | None:
        span = self.captures.get(name)
        if span is None or span[1] is None:
            return None
        return (span[0], span[1])

    def groupdict(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for name in self.captures:
            value = self.group(name)
            if value is not None:
                out[name] = value
        return out


class CapturingRegex:
    """Same five-method surface as `Regex`, plus captures. Immutable after construction."""

    engine_kind = "nfa"

    def __init__(self, pattern: str) -> None:
        parser = NamedGroupParser(pattern)
        self.pattern = pattern
        self.ast = parser.parse()
        self.group_names = tuple(parser.group_names)
        compiler = TaggedCompiler()
        self.program = compiler.compile(self.ast)
        self._engine = TaggedNfaEngine(compiler.tags)

    @property
    def state_count(self) -> int:
        return len(self.program.states)

    @property
    def closures_run(self) -> int:
        return self._engine.closures

    def fullmatch(self, text: str) -> bool:
        found = self._engine.longest_match(self.program, text, 0)
        return found is not None and found[0] == len(text)

    def match(self, text: str) -> NamedMatch | None:
        found = self._engine.longest_match(self.program, text, 0)
        return None if found is None else NamedMatch(0, found[0], text, found[1])

    def search(self, text: str) -> NamedMatch | None:
        for i in range(len(text) + 1):
            found = self._engine.longest_match(self.program, text, i)
            if found is not None:
                return NamedMatch(i, found[0], text, found[1])
        return None


def main() -> None:
    rx = CapturingRegex(r"(?<year>\d\d\d\d)-(?<mon>\d\d)")
    assert rx.group_names == ("year", "mon")
    hit = rx.search("shipped 2026-08 by cron")
    assert hit is not None
    assert hit.group() == "2026-08", hit.group()
    assert hit.group("year") == "2026" and hit.group("mon") == "08"
    assert hit.span("year") == (8, 12), hit.span("year")
    print(f"ast   {rx.ast.describe()}")
    print(f"date  {hit.group()!r} -> {hit.groupdict()} at offset {hit.start}")

    # Parentheses still group without capturing. The base contract survives verbatim.
    plain = CapturingRegex("(ab)+")
    plain_hit = plain.match("abab")
    assert plain_hit is not None and plain_hit.group() == "abab"
    assert plain_hit.groupdict() == {}, plain_hit.groupdict()
    print("(ab)+ still groups without capturing: groupdict() == {}")

    # The hard part 1: a losing alternative must not leak its captures into the winner.
    branch = CapturingRegex(r"(?<hit>a)b|(?<miss>a)c")
    m = branch.match("ac")
    assert m is not None and m.group() == "ac"
    assert m.group("miss") == "a"
    assert m.group("hit") is None, m.captures
    assert "hit" not in m.groupdict()
    print("(?<hit>a)b|(?<miss>a)c over 'ac' -> miss='a', hit unset (dead thread took it along)")

    # The hard part 2: the documented tie-breaks, spelled out as assertions.
    repeated = CapturingRegex(r"(?<d>\d)+")
    r = repeated.match("123")
    assert r is not None and r.group() == "123" and r.group("d") == "3", r.captures
    print("(?<d>\\d)+ over '123' -> whole '123', d='3'  (last iteration wins)")

    nested = CapturingRegex(r"(?<all>(?<pair>ab)+)")
    n = nested.match("abab")
    assert n is not None
    assert n.group("all") == "abab" and n.span("all") == (0, 4)
    assert n.group("pair") == "ab" and n.span("pair") == (2, 4), n.captures
    print("(?<all>(?<pair>ab)+) over 'abab' -> all=(0,4), pair=(2,4)")

    first = CapturingRegex(r"(?<x>a)|(?<y>a)")
    f = first.match("a")
    assert f is not None and f.group("x") == "a" and f.group("y") is None
    print("(?<x>a)|(?<y>a) over 'a' -> x wins  (earliest alternative on a merge)")

    # The hard part 3: none of this costs the linear-time guarantee.
    pathological = CapturingRegex(r"(?<x>a+)+b")
    text = "a" * 200
    assert pathological.match(text) is None
    assert pathological.closures_run == len(text) + 1, pathological.closures_run
    print(f"(?<x>a+)+b over 200 a's -> no match after exactly {pathological.closures_run} closures")

    for bad, where in [("(?<>a)", 3), ("(?<a>x)(?<a>y)", 10), ("(?:a)", 2), ("(?<a x", 6)]:
        try:
            CapturingRegex(bad)
        except PatternSyntaxError as exc:
            assert exc.position == where, (bad, exc.position)
            print(f"  {bad!r:>16} -> {exc}")
        else:
            raise AssertionError(f"{bad!r} should not have compiled")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
