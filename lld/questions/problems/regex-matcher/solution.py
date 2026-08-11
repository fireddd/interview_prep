"""Regex Matcher -- a small regular expression engine built from scratch.

A Pattern is parsed by a recursive-descent Parser into an immutable AST, compiled by
ThompsonCompiler into an epsilon-NFA (Program), and executed by a pluggable MatchEngine.
Patterns: Interpreter (the Node AST), Composite (Concat/Alternate/Repeat wrap children),
Strategy (Matcher for symbols, MatchEngine for NFA vs lazy-DFA execution), Facade (Regex).
The stdlib `re` module is deliberately unused -- the machine is the whole point.
"""

from __future__ import annotations

import itertools
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RegexError(Exception):
    """Base class for every failure raised by this engine."""


class PatternSyntaxError(RegexError):
    """The pattern text is not a well-formed member of the supported subset."""

    def __init__(self, message: str, position: int) -> None:
        super().__init__(f"{message} (at index {position})")
        self.position = position


# ---------------------------------------------------------------------------
# Matchers -- "does one input symbol qualify" seam
# ---------------------------------------------------------------------------


class Matcher(ABC):
    """Predicate over a single character."""

    __slots__ = ()

    @abstractmethod
    def matches(self, ch: str) -> bool: ...

    @abstractmethod
    def label(self) -> str:
        """Short rendering, used when printing the AST."""


@dataclass(frozen=True, slots=True)
class Literal(Matcher):
    ch: str

    def matches(self, ch: str) -> bool:
        return ch == self.ch

    def label(self) -> str:
        return self.ch


@dataclass(frozen=True, slots=True)
class AnyChar(Matcher):
    """The `.` metacharacter: anything except a newline."""

    def matches(self, ch: str) -> bool:
        return ch != "\n"

    def label(self) -> str:
        return "."


@dataclass(frozen=True, slots=True)
class CharClass(Matcher):
    """A bracketed class: singles, ranges and nested classes, optionally negated."""

    singles: frozenset[str] = frozenset()
    ranges: tuple[tuple[str, str], ...] = ()
    nested: tuple[Matcher, ...] = ()
    negated: bool = False
    name: str = ""  # set for the shorthand classes so the AST prints \d not [0-9]

    def matches(self, ch: str) -> bool:
        hit = (
            ch in self.singles
            or any(lo <= ch <= hi for lo, hi in self.ranges)
            or any(n.matches(ch) for n in self.nested)
        )
        return hit != self.negated

    def label(self) -> str:
        if self.name:
            return f"\\{self.name}"
        body = "".join(sorted(self.singles))
        body += "".join(f"{lo}-{hi}" for lo, hi in self.ranges)
        body += "".join(n.label() for n in self.nested)
        return f"[{'^' if self.negated else ''}{body}]"


# Shorthand registry: adding \h for hex digits is one entry, not a parser change.
SHORTHANDS: dict[str, Matcher] = {
    "d": CharClass(ranges=(("0", "9"),), name="d"),
    "w": CharClass(frozenset("_"), (("a", "z"), ("A", "Z"), ("0", "9")), name="w"),
    "s": CharClass(frozenset(" \t\n\r\f\v"), name="s"),
}
CONTROL_ESCAPES: dict[str, str] = {"n": "\n", "t": "\t", "r": "\r", "f": "\f", "v": "\v"}


# ---------------------------------------------------------------------------
# AST -- Interpreter / Composite
# ---------------------------------------------------------------------------


class Quantifier(Enum):
    STAR = "*"
    PLUS = "+"
    OPTIONAL = "?"


class Node(ABC):
    """A node of the parsed pattern. Immutable; compilation is a separate pass."""

    __slots__ = ()

    @abstractmethod
    def describe(self) -> str:
        """S-expression rendering, so precedence is visible at a glance."""


@dataclass(frozen=True, slots=True)
class Symbol(Node):
    matcher: Matcher

    def describe(self) -> str:
        return self.matcher.label()


@dataclass(frozen=True, slots=True)
class Empty(Node):
    """The empty string, produced by `a|` or `()`."""

    def describe(self) -> str:
        return "eps"


@dataclass(frozen=True, slots=True)
class Concat(Node):
    parts: tuple[Node, ...]

    def describe(self) -> str:
        return "(seq " + " ".join(p.describe() for p in self.parts) + ")"


@dataclass(frozen=True, slots=True)
class Alternate(Node):
    options: tuple[Node, ...]

    def describe(self) -> str:
        return "(alt " + " ".join(o.describe() for o in self.options) + ")"


@dataclass(frozen=True, slots=True)
class Repeat(Node):
    child: Node
    quantifier: Quantifier

    def describe(self) -> str:
        return f"({self.quantifier.value} {self.child.describe()})"


@dataclass(frozen=True, slots=True)
class Group(Node):
    """Grouping only -- capture semantics are explicitly out of scope."""

    child: Node

    def describe(self) -> str:
        return f"(grp {self.child.describe()})"


# ---------------------------------------------------------------------------
# Parser -- recursive descent, one method per precedence level
# ---------------------------------------------------------------------------


class Parser:
    """alternation := concat ('|' concat)* ; concat := repeat* ; repeat := atom [*+?]* ;
    atom := literal | '.' | '[' class ']' | '(' alternation ')' | escape"""

    def __init__(self, pattern: str) -> None:
        self._src = pattern
        self._i = 0

    def parse(self) -> Node:
        node = self._alternation()
        if self._i != len(self._src):
            raise PatternSyntaxError(f"unexpected {self._src[self._i]!r}", self._i)
        return node

    def _alternation(self) -> Node:
        options = [self._concat()]
        while self._peek() == "|":
            self._advance()
            options.append(self._concat())
        return options[0] if len(options) == 1 else Alternate(tuple(options))

    def _concat(self) -> Node:
        parts: list[Node] = []
        while (ch := self._peek()) is not None and ch not in "|)":
            parts.append(self._repeat())
        if not parts:
            return Empty()
        return parts[0] if len(parts) == 1 else Concat(tuple(parts))

    def _repeat(self) -> Node:
        node = self._atom()
        while (ch := self._peek()) in ("*", "+", "?"):
            self._advance()
            node = Repeat(node, Quantifier(ch))
        return node

    def _atom(self) -> Node:
        ch = self._peek()
        if ch is None:
            raise PatternSyntaxError("unexpected end of pattern", self._i)
        if ch == "(":
            self._advance()
            inner = self._alternation()
            self._expect(")")
            return Group(inner)
        if ch == "[":
            return Symbol(self._char_class())
        if ch == ".":
            self._advance()
            return Symbol(AnyChar())
        if ch == "\\":
            return Symbol(self._escape())
        if ch in "*+?":
            raise PatternSyntaxError(f"quantifier {ch!r} has nothing to repeat", self._i)
        self._advance()
        return Symbol(Literal(ch))

    def _escape(self) -> Matcher:
        start = self._i
        self._advance()
        ch = self._peek()
        if ch is None:
            raise PatternSyntaxError("dangling backslash", start)
        self._advance()
        if ch in SHORTHANDS:
            return SHORTHANDS[ch]
        return Literal(CONTROL_ESCAPES.get(ch, ch))

    def _char_class(self) -> Matcher:
        open_at = self._i
        self._expect("[")
        negated = self._peek() == "^"
        if negated:
            self._advance()
        singles: set[str] = set()
        ranges: list[tuple[str, str]] = []
        nested: list[Matcher] = []
        while (ch := self._peek()) != "]":
            if ch is None:
                raise PatternSyntaxError("unterminated character class", open_at)
            if ch == "\\":
                matcher = self._escape()
                singles.add(matcher.ch) if isinstance(matcher, Literal) else nested.append(matcher)
                continue
            self._advance()
            if self._peek() == "-" and self._peek(1) not in (None, "]"):
                self._advance()
                hi = self._peek()
                assert hi is not None  # guaranteed by the lookahead above
                self._advance()
                if hi < ch:
                    raise PatternSyntaxError(f"reversed range {ch}-{hi}", open_at)
                ranges.append((ch, hi))
            else:
                singles.add(ch)
        self._expect("]")
        if not singles and not ranges and not nested:
            raise PatternSyntaxError("empty character class", open_at)
        return CharClass(frozenset(singles), tuple(ranges), tuple(nested), negated)

    def _peek(self, offset: int = 0) -> str | None:
        j = self._i + offset
        return self._src[j] if j < len(self._src) else None

    def _advance(self) -> None:
        self._i += 1

    def _expect(self, ch: str) -> None:
        if self._peek() != ch:
            raise PatternSyntaxError(f"expected {ch!r}", self._i)
        self._advance()


# ---------------------------------------------------------------------------
# Thompson construction -- AST to epsilon-NFA
# ---------------------------------------------------------------------------


@dataclass(eq=False, slots=True)
class State:
    """One NFA state. eq=False keeps identity hashing, which the closure set relies on."""

    id: int
    epsilon: list[State] = field(default_factory=list)
    edges: list[tuple[Matcher, State]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Program:
    """A compiled NFA: entry state, single accepting state, and every state allocated."""

    start: State
    accept: State
    states: tuple[State, ...]


class ThompsonCompiler:
    """Every node compiles to a fragment with exactly one entry and one exit state.

    The dedicated exit state costs a few epsilon edges but removes all dangling-pointer
    patching, which is where hand-written Thompson construction usually goes wrong.
    """

    def __init__(self) -> None:
        self._ids = itertools.count()
        self._states: list[State] = []

    def compile(self, node: Node) -> Program:
        start, accept = self._fragment(node)
        return Program(start, accept, tuple(self._states))

    def _new(self) -> State:
        state = State(next(self._ids))
        self._states.append(state)
        return state

    def _fragment(self, node: Node) -> tuple[State, State]:
        if isinstance(node, Symbol):
            s, e = self._new(), self._new()
            s.edges.append((node.matcher, e))
            return s, e
        if isinstance(node, Empty):
            s, e = self._new(), self._new()
            s.epsilon.append(e)
            return s, e
        if isinstance(node, Group):
            return self._fragment(node.child)
        if isinstance(node, Concat):
            entry, cursor = self._fragment(node.parts[0])
            for part in node.parts[1:]:
                s, e = self._fragment(part)
                cursor.epsilon.append(s)
                cursor = e
            return entry, cursor
        if isinstance(node, Alternate):
            s, e = self._new(), self._new()
            for option in node.options:
                os_, oe = self._fragment(option)
                s.epsilon.append(os_)
                oe.epsilon.append(e)
            return s, e
        if isinstance(node, Repeat):
            cs, ce = self._fragment(node.child)
            s, e = self._new(), self._new()
            if node.quantifier is Quantifier.PLUS:
                s.epsilon.append(cs)
                ce.epsilon.extend([cs, e])
            elif node.quantifier is Quantifier.STAR:
                s.epsilon.extend([cs, e])
                ce.epsilon.extend([cs, e])
            else:  # OPTIONAL
                s.epsilon.extend([cs, e])
                ce.epsilon.append(e)
            return s, e
        raise RegexError(f"cannot compile node {node!r}")


# ---------------------------------------------------------------------------
# Execution engines -- the second strategy seam
# ---------------------------------------------------------------------------


def epsilon_closure(states: Sequence[State]) -> frozenset[State]:
    """Everything reachable without consuming input. Iterative, so deep patterns are safe."""
    seen: set[State] = set()
    stack = list(states)
    while stack:
        state = stack.pop()
        if state in seen:
            continue
        seen.add(state)
        stack.extend(state.epsilon)
    return frozenset(seen)


class MatchEngine(ABC):
    """Runs a Program over text from an offset and returns the longest end index, or None."""

    @abstractmethod
    def longest_match(self, program: Program, text: str, start: int) -> int | None: ...


class NfaSimulationEngine(MatchEngine):
    """Parallel simulation: carry the live state set, one pass over the input.

    O(len(text) * len(states)) with no backtracking, so (a+)+b stays linear.
    """

    def longest_match(self, program: Program, text: str, start: int) -> int | None:
        current = epsilon_closure([program.start])
        best = start if program.accept in current else None
        for i in range(start, len(text)):
            ch = text[i]
            nxt = [t for s in current for m, t in s.edges if m.matches(ch)]
            if not nxt:
                break
            current = epsilon_closure(nxt)
            if program.accept in current:
                best = i + 1
        return best


class LazyDfaEngine(MatchEngine):
    """Subset construction memoised on demand: same language, transitions computed once.

    Memory grows with the number of reachable subsets, so a production version would cap the
    cache and fall back to plain simulation when it is full.
    """

    def __init__(self) -> None:
        self._transitions: dict[tuple[frozenset[State], str], frozenset[State]] = {}

    def longest_match(self, program: Program, text: str, start: int) -> int | None:
        current = epsilon_closure([program.start])
        best = start if program.accept in current else None
        for i in range(start, len(text)):
            key = (current, text[i])
            nxt = self._transitions.get(key)
            if nxt is None:
                moved = [t for s in current for m, t in s.edges if m.matches(text[i])]
                nxt = epsilon_closure(moved)
                self._transitions[key] = nxt
            if not nxt:
                break
            current = nxt
            if program.accept in current:
                best = i + 1
        return best

    @property
    def cached_transitions(self) -> int:
        return len(self._transitions)


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Match:
    start: int
    end: int
    text: str

    @property
    def group(self) -> str:
        return self.text[self.start : self.end]


class Regex:
    """Public API: compile once, then match. The engine is swappable per instance."""

    def __init__(self, pattern: str, engine: MatchEngine | None = None) -> None:
        self.pattern = pattern
        self.ast = Parser(pattern).parse()
        self.program = ThompsonCompiler().compile(self.ast)
        self._engine = engine or NfaSimulationEngine()

    @property
    def state_count(self) -> int:
        return len(self.program.states)

    def fullmatch(self, text: str) -> bool:
        """Longest-match semantics make this exact: if any run reaches the end, best == len."""
        return self._engine.longest_match(self.program, text, 0) == len(text)

    def match(self, text: str) -> Match | None:
        end = self._engine.longest_match(self.program, text, 0)
        return None if end is None else Match(0, end, text)

    def search(self, text: str) -> Match | None:
        for i in range(len(text) + 1):
            end = self._engine.longest_match(self.program, text, i)
            if end is not None:
                return Match(i, end, text)
        return None

    def finditer(self, text: str) -> Iterator[Match]:
        i = 0
        while i <= len(text):
            end = self._engine.longest_match(self.program, text, i)
            if end is None or end == i:  # skip misses and zero-width hits
                i += 1
                continue
            yield Match(i, end, text)
            i = end

    def findall(self, text: str) -> list[str]:
        return [m.group for m in self.finditer(text)]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    rx = Regex("a(bc|d)*e+")
    print(f"pattern {rx.pattern!r}")
    print(f"ast     {rx.ast.describe()}")
    print(f"nfa     {rx.state_count} states")
    assert rx.ast.describe() == "(seq a (* (grp (alt (seq b c) d))) (+ e))"

    print("\nfull matches against a(bc|d)*e+")
    for text, expected in [("ae", True), ("abcde", True), ("adbcee", True), ("abc", False)]:
        got = rx.fullmatch(text)
        print(f"  {text!r:>9} -> {got}")
        assert got is expected, text

    print("\nclasses and shorthands")
    ident = Regex(r"[a-zA-Z_]\w*")
    assert ident.fullmatch("_userName42") and not ident.fullmatch("42users")
    print("  [a-zA-Z_]\\w* accepts '_userName42', rejects '42users'")
    hit = Regex(r"\d\d\d\d-\d\d-\d\d").search("logged at 2026-08-02 by cron")
    assert hit is not None and hit.group == "2026-08-02"
    print(f"  \\d\\d\\d\\d-\\d\\d-\\d\\d found {hit.group!r} at offset {hit.start}")
    consonants = Regex("[^aeiou ]+").findall("the quick fox")
    assert consonants == ["th", "q", "ck", "f", "x"]
    print(f"  [^aeiou ]+ over 'the quick fox' -> {consonants}")

    print("\nwhy an NFA and not backtracking")
    assert Regex("(a+)+b").match("a" * 24) is None
    print("  (a+)+b against 24 a's returns immediately; a backtracker explores 2**24 paths")

    print("\nswapping the execution strategy")
    dfa = LazyDfaEngine()
    cached = Regex("(ab|a)*c", engine=dfa)
    assert cached.fullmatch("ababac")
    warm = dfa.cached_transitions
    for _ in range(20):
        assert cached.fullmatch("ababac")
    assert dfa.cached_transitions == warm, "a warm cache must not grow on identical input"
    print(f"  lazy DFA memoised {warm} transitions, stable across 20 further scans")

    print("\nmalformed patterns fail loudly")
    for bad in ["a(b", "*x", "[z-a]", "[]"]:
        try:
            Regex(bad)
        except PatternSyntaxError as exc:
            print(f"  {bad!r:>6} -> {exc}")
        else:
            raise AssertionError(f"{bad!r} should not have compiled")

    print("\nall regex assertions passed")


if __name__ == "__main__":
    demo()
