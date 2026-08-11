"""Extension 1 (SDE-1) — Case-insensitive matching.

`Regex("hello")` should be able to accept `"HeLLo"` without changing the parser, the AST, the
Thompson construction or either engine.

The seam is `Matcher`. The README says it out loud: "Adding a POSIX class like `[:alpha:]` means
one new `Matcher`, no change to the NFA." Case folding is the same shape — rewrite the leaf
matchers, recompile the identical tree, and the state count does not move by one.

The interesting part is *where* the fold goes. The tempting version wraps the whole matcher:

    matches(ch) := inner.matches(ch) or inner.matches(ch.swapcase())

That is wrong for negated classes, and the README warns about it. `[^a]` under that rule accepts
`"A"`, because `"A"` is genuinely not `"a"` and the `or` short-circuits before the negation is
applied. The fold has to go *inside* the class, alongside the members, so the existing
`hit != negated` line still gets the last word. `main` proves the naive version broken.

Client contract delta: none. `IgnoreCaseRegex` exposes exactly the five methods `Regex` does with
exactly the same guarantees — leftmost-longest, linear time, `PatternSyntaxError` from the
constructor only and carrying the same index. Folding is a compile-time rewrite, so nothing on
the matching path knows it happened.

    python3 problems/regex-matcher/extension_1_ignore_case.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    Alternate,
    AnyChar,
    CharClass,
    Concat,
    Group,
    Literal,
    MatchEngine,
    Matcher,
    Node,
    NfaSimulationEngine,
    PatternSyntaxError,
    Regex,
    Repeat,
    Symbol,
    ThompsonCompiler,
)


@dataclass(frozen=True, slots=True)
class OtherCase(Matcher):
    """True when the *case-flipped* character satisfies `inner`.

    Deliberately one-directional and deliberately positive-only: this is designed to be dropped
    into a `CharClass`'s `nested` tuple, where it becomes one more disjunct of the class's
    membership test and therefore sits *under* the class's own negation.
    """

    inner: Matcher

    def matches(self, ch: str) -> bool:
        other = ch.swapcase()
        return other != ch and self.inner.matches(other)

    def label(self) -> str:
        return f"~{self.inner.label()}"


def fold_matcher(m: Matcher) -> Matcher:
    """Return a case-insensitive equivalent of one matcher."""
    if isinstance(m, Literal):
        both = frozenset({m.ch.lower(), m.ch.upper()})
        return m if len(both) == 1 else CharClass(both)
    if isinstance(m, CharClass):
        # The positive twin holds the same members with negation stripped, so OtherCase asks
        # "is the flipped character a *member*" rather than "does the flipped character match",
        # and the outer class keeps ownership of the negation.
        positive = CharClass(m.singles, m.ranges, m.nested, negated=False)
        return CharClass(m.singles, m.ranges, m.nested + (OtherCase(positive),), m.negated, m.name)
    return m  # AnyChar and anything else a future extension adds are case-blind already.


def fold_ast(node: Node) -> Node:
    """Structural copy of the tree with every leaf matcher folded. Composite shape untouched."""
    if isinstance(node, Symbol):
        return Symbol(fold_matcher(node.matcher))
    if isinstance(node, Concat):
        return Concat(tuple(fold_ast(p) for p in node.parts))
    if isinstance(node, Alternate):
        return Alternate(tuple(fold_ast(o) for o in node.options))
    if isinstance(node, Repeat):
        return Repeat(fold_ast(node.child), node.quantifier)
    if isinstance(node, Group):
        return Group(fold_ast(node.child))
    return node  # Empty


class IgnoreCaseRegex(Regex):
    """`Regex` with an extra AST pass between parse and compile.

    Subclassed rather than composed for one reason: `Regex.__init__` parses *and* compiles, so
    there is no hook to slip a tree rewrite between the two phases. The cost is one throwaway
    compilation. A `_build_program(ast)` factory method on `Regex` would remove it, and that is
    the change I would ask for — but it is a change to the core, so it does not belong here.
    """

    def __init__(self, pattern: str, engine: MatchEngine | None = None) -> None:
        super().__init__(pattern, engine)  # parse + syntax errors with the same positions
        self.ast = fold_ast(self.ast)
        self.program = ThompsonCompiler().compile(self.ast)


def main() -> None:
    sensitive = Regex("hello")
    folded = IgnoreCaseRegex("hello")
    assert sensitive.fullmatch("HeLLo") is False
    assert folded.fullmatch("HeLLo") is True
    assert folded.fullmatch("hello") is True
    assert folded.fullmatch("hellO!") is False
    print(f"'hello'      case-sensitive vs HeLLo -> {sensitive.fullmatch('HeLLo')}")
    print(f"'hello'      folded         vs HeLLo -> {folded.fullmatch('HeLLo')}")

    # The NFA is untouched: same pattern, same state count. That is the whole claim of this tier.
    pattern = "a(bc|d)*e+"
    assert IgnoreCaseRegex(pattern).state_count == Regex(pattern).state_count == 16
    print(f"{pattern!r}  compiles to 16 states either way — folding never reaches the compiler")

    words = IgnoreCaseRegex("[a-z]+").findall("Foo BAR baz")
    assert words == ["Foo", "BAR", "baz"], words
    print(f"[a-z]+ folded over 'Foo BAR baz' -> {words}")

    digits = IgnoreCaseRegex(r"\d+")
    assert digits.fullmatch("123") is True and digits.fullmatch("12a") is False
    print(r"\d+ is case-blind and stays exact: '123' yes, '12a' no")

    # The negation trap, which is the actual content of this extension.
    neg = IgnoreCaseRegex("[^a]+")
    assert neg.fullmatch("bcd") is True
    assert neg.fullmatch("bAd") is False, "folded [^a] must reject 'A' as well as 'a'"
    print("[^a]+ folded rejects 'bAd' and accepts 'bcd'")

    naive_ast = Symbol(_NaiveFold(CharClass(frozenset("a"), negated=True)))
    naive_program = ThompsonCompiler().compile(naive_ast)
    assert NfaSimulationEngine().longest_match(naive_program, "A", 0) == 1
    print("  naive fold-the-whole-matcher wrongly accepts 'A' for [^a] — hence the nested fold")

    # Errors still come from the constructor, still carry the index into the pattern.
    try:
        IgnoreCaseRegex("a(b")
    except PatternSyntaxError as exc:
        assert exc.position == 3, exc.position
        print(f"bad pattern 'a(b' -> {exc}")
    else:
        raise AssertionError("'a(b' should not have compiled")

    assert isinstance(AnyChar(), Matcher) and fold_matcher(AnyChar()) == AnyChar()

    print("\nextension 1 ok")


@dataclass(frozen=True, slots=True)
class _NaiveFold(Matcher):
    """The wrong implementation, kept only so `main` can prove it wrong."""

    inner: Matcher

    def matches(self, ch: str) -> bool:
        return self.inner.matches(ch) or self.inner.matches(ch.swapcase())

    def label(self) -> str:
        return f"i{self.inner.label()}"


if __name__ == "__main__":
    main()
