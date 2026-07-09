"""
=============================================================================
MODULE 4.11: Interpreter Pattern
=============================================================================

INTENT: Given a language, define a representation for its grammar along
        with an interpreter that uses the representation to interpret
        sentences in the language.

ANALOGY: A math teacher reading "3 + 4 * x" aloud. The teacher doesn't
         evaluate left-to-right blindly — they know the GRAMMAR (multiply
         binds tighter than add), build the structure in their head
         (a tree), then evaluate it given the value of x.

MENTAL MODEL — three stages:
        1. GRAMMAR   — the rules of the language ("expr = term (+ term)*").
        2. AST       — a tree of objects, one class per grammar rule.
                       Terminal nodes (Number, Variable) are leaves;
                       NonTerminal nodes (Add, Multiply, ...) hold children.
        3. EVALUATE  — every node has interpret(context); the root's
                       interpret() recursively walks the tree.
        The Context is the bag of variable values, e.g. {"x": 10}.

WHEN TO USE:
  - You have a simple, STABLE grammar that you evaluate repeatedly
    (business rules, feature-flag conditions, search filters, formulas).
  - The grammar is small enough that one class per rule is manageable.
  - You want to build the AST once and evaluate it many times with
    different contexts (compile-once, run-many).

WHEN NOT TO USE (be honest — this pattern is RARE in practice):
  - Real/large languages. One class per grammar rule explodes fast; a
    C-like grammar becomes dozens of classes. Reach for a real parser
    generator (ANTLR, PLY, Lark) or a hand-written recursive-descent
    parser feeding a Visitor instead.
  - Performance-critical evaluation. Tree-walking is slow; production
    engines compile to bytecode.
  - Untrusted input where you're tempted to reach for eval(). NEVER use
    eval() on user input — it executes arbitrary code. A tiny Interpreter
    is exactly how you build a SAFE mini-DSL instead.
  Interpreter is the pattern behind SQL WHERE clauses, spreadsheet
  formula engines, regex engines, and rule engines — but you rarely
  hand-roll it past a toy grammar.

PYTHON ANGLE: Python already gives you the AST machinery for free —
        the `ast` module parses Python into a tree, and you could walk
        it. For your OWN small language, the classic one-class-per-rule
        Interpreter is clean and readable. Python's duck typing means the
        AbstractExpression base is optional, but we keep it for clarity.

=============================================================================
1. THE GRAMMAR WE WILL IMPLEMENT
=============================================================================

We build a real working evaluator for arithmetic AND boolean expressions
over a variable context. Grammar (informal, with precedence low -> high):

    or_expr   := and_expr ( "or" and_expr )*
    and_expr  := not_expr ( "and" not_expr )*
    not_expr  := "not" not_expr | comparison
    comparison:= add_expr ( (">" | "<" | "==") add_expr )?
    add_expr  := mul_expr ( ("+" | "-") mul_expr )*
    mul_expr  := atom ( ("*" | "/") atom )*
    atom      := NUMBER | NAME | "(" or_expr ")"

Each rule becomes an AbstractExpression subclass whose interpret(context)
returns a value. Numbers evaluate to floats; comparisons/boolean ops
evaluate to bools. That single tree of interpret() calls IS the pattern.

WHY ONE CLASS PER RULE, RATHER THAN ONE RECURSIVE eval() FUNCTION?
You could write a single recursive function that walks the source text and
returns a number, never building a tree at all. For a one-shot calculation
that is genuinely simpler. Three things push you toward node objects.

  1. Compile once, run many. A rule like "age > 18 and country == 'IN'" is
     read from config at startup and evaluated on every request. A tree is
     parsed once and then evaluated thousands of times with different
     contexts; a string-walking evaluator re-parses on every single call.

  2. The tree is a value you can hold. Because Add and Multiply are objects,
     the parsed rule can be printed back (see __repr__ below), cached,
     compared, serialized, or optimized — constant-folding Add(Number(2),
     Number(3)) into Number(5) is a tree rewrite. A function that computes
     as it parses leaves nothing behind to inspect.

  3. New operations without touching interpret(). Once the grammar is a
     class hierarchy, a Visitor can walk it to pretty-print, type-check, or
     compile it to bytecode — the exact move day_33 argues for, and the
     reason real engines pair Interpreter with Visitor.

So the tree earns its keep when the expression outlives its evaluation. When
it does not, a plain recursive-descent evaluator is the right call.
"""

from abc import ABC, abstractmethod

Context = dict  # variable name -> value (float or bool)


class Expression(ABC):
    """AbstractExpression: every node knows how to interpret itself."""

    @abstractmethod
    def interpret(self, context: Context):
        ...


"""
=============================================================================
2. TERMINAL EXPRESSIONS (leaves — no children)
=============================================================================
"""


class Number(Expression):
    """A literal constant, e.g. 3 or 4.5."""

    def __init__(self, value: float):
        self.value = float(value)

    def interpret(self, context):
        return self.value

    def __repr__(self):
        return f"Number({self.value})"


class Variable(Expression):
    """A named lookup into the context, e.g. x -> context['x']."""

    def __init__(self, name: str):
        self.name = name

    def interpret(self, context):
        if self.name not in context:
            raise NameError(f"undefined variable: {self.name!r}")
        return context[self.name]

    def __repr__(self):
        return f"Variable({self.name!r})"


"""
=============================================================================
3. NON-TERMINAL EXPRESSIONS (compose child expressions)
=============================================================================

Each holds sub-expressions and combines their interpreted results.
Arithmetic nodes take two numeric children. Boolean nodes take boolean
children. We share a small BinaryOp base to avoid repetition.
"""


class BinaryOp(Expression):
    """Base for two-operand nodes. Subclass sets `symbol` and `_apply`."""

    symbol = "?"

    def __init__(self, left: Expression, right: Expression):
        self.left = left
        self.right = right

    @abstractmethod
    def _apply(self, a, b):
        ...

    def interpret(self, context):
        return self._apply(self.left.interpret(context),
                           self.right.interpret(context))

    def __repr__(self):
        return f"({self.left!r} {self.symbol} {self.right!r})"


# --- Arithmetic non-terminals ---

class Add(BinaryOp):
    symbol = "+"

    def _apply(self, a, b):
        return a + b


class Subtract(BinaryOp):
    symbol = "-"

    def _apply(self, a, b):
        return a - b


class Multiply(BinaryOp):
    symbol = "*"

    def _apply(self, a, b):
        return a * b


class Divide(BinaryOp):
    symbol = "/"

    def _apply(self, a, b):
        if b == 0:
            raise ZeroDivisionError("division by zero in expression")
        return a / b


# --- Comparison non-terminals (arithmetic in, boolean out) ---

class GreaterThan(BinaryOp):
    symbol = ">"

    def _apply(self, a, b):
        return a > b


class LessThan(BinaryOp):
    symbol = "<"

    def _apply(self, a, b):
        return a < b


class Equals(BinaryOp):
    symbol = "=="

    def _apply(self, a, b):
        return a == b


# --- Boolean non-terminals ---

class And(BinaryOp):
    symbol = "and"

    def _apply(self, a, b):
        return bool(a) and bool(b)


class Or(BinaryOp):
    symbol = "or"

    def _apply(self, a, b):
        return bool(a) or bool(b)


class Not(Expression):
    """Unary boolean negation — the one non-binary non-terminal."""

    def __init__(self, operand: Expression):
        self.operand = operand

    def interpret(self, context):
        return not bool(self.operand.interpret(context))

    def __repr__(self):
        return f"(not {self.operand!r})"


"""
=============================================================================
4. TOKENIZER — string -> list of tokens
=============================================================================

The Interpreter pattern is only about the AST + interpret(). But an AST is
useless without something to build it, so we ship a tiny tokenizer + parser
(a recursive-descent parser) that turns "3 + 4 * x" into Add/Multiply nodes.
"""

import re

# Multi-char operators first so ">" doesn't shadow ... (we only have "==").
_TOKEN_RE = re.compile(r"""
      (?P<NUMBER>\d+\.?\d*)          # 3, 4.5
    | (?P<OP>==|[+\-*/()<>])         # operators & parens
    | (?P<NAME>[A-Za-z_]\w*)         # x, price, and, or, not
    | (?P<SKIP>\s+)                  # whitespace (ignored)
""", re.VERBOSE)

_KEYWORDS = {"and", "or", "not"}


def tokenize(text: str) -> list[str]:
    """Split a source string into a flat list of token strings."""
    tokens = []
    pos = 0
    for m in _TOKEN_RE.finditer(text):
        if m.start() != pos:
            bad = text[pos:m.start()]
            raise SyntaxError(f"unexpected characters: {bad!r}")
        pos = m.end()
        if m.lastgroup == "SKIP":
            continue
        tokens.append(m.group())
    if pos != len(text):
        raise SyntaxError(f"unexpected trailing characters: {text[pos:]!r}")
    return tokens


"""
=============================================================================
5. PARSER — tokens -> AST (recursive descent, one method per grammar rule)
=============================================================================
"""


class Parser:
    """Builds an Expression tree from tokens following the grammar in (1)."""

    def __init__(self, tokens: list[str]):
        self._tokens = tokens
        self._i = 0

    # -- token cursor helpers --
    def _peek(self):
        return self._tokens[self._i] if self._i < len(self._tokens) else None

    def _advance(self):
        tok = self._peek()
        self._i += 1
        return tok

    def _expect(self, expected):
        tok = self._advance()
        if tok != expected:
            raise SyntaxError(f"expected {expected!r}, got {tok!r}")
        return tok

    # -- one method per grammar rule, lowest precedence first --
    def parse(self) -> Expression:
        node = self._or_expr()
        if self._peek() is not None:
            raise SyntaxError(f"unexpected token: {self._peek()!r}")
        return node

    def _or_expr(self):
        node = self._and_expr()
        while self._peek() == "or":
            self._advance()
            node = Or(node, self._and_expr())
        return node

    def _and_expr(self):
        node = self._not_expr()
        while self._peek() == "and":
            self._advance()
            node = And(node, self._not_expr())
        return node

    def _not_expr(self):
        if self._peek() == "not":
            self._advance()
            return Not(self._not_expr())
        return self._comparison()

    def _comparison(self):
        node = self._add_expr()
        cmp_ops = {">": GreaterThan, "<": LessThan, "==": Equals}
        if self._peek() in cmp_ops:
            op = cmp_ops[self._advance()]
            node = op(node, self._add_expr())
        return node

    def _add_expr(self):
        node = self._mul_expr()
        ops = {"+": Add, "-": Subtract}
        while self._peek() in ops:
            op = ops[self._advance()]
            node = op(node, self._mul_expr())
        return node

    def _mul_expr(self):
        node = self._atom()
        ops = {"*": Multiply, "/": Divide}
        while self._peek() in ops:
            op = ops[self._advance()]
            node = op(node, self._atom())
        return node

    def _atom(self):
        tok = self._peek()
        if tok is None:
            raise SyntaxError("unexpected end of input")
        if tok == "(":
            self._advance()
            node = self._or_expr()
            self._expect(")")
            return node
        self._advance()
        if re.fullmatch(r"\d+\.?\d*", tok):
            return Number(tok)
        if tok in _KEYWORDS:
            raise SyntaxError(f"keyword {tok!r} cannot start an atom")
        return Variable(tok)


def parse(text: str) -> Expression:
    """Convenience: source string -> AST. Build once, interpret many times."""
    return Parser(tokenize(text)).parse()


"""
=============================================================================
6. THE PAYOFF — compile once, evaluate many
=============================================================================

Because parse() returns a tree of objects, you pay parsing cost once and
then interpret() cheaply against many different contexts. This is exactly
how a rule engine or spreadsheet reuses a compiled formula per row.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Interpreter = one class per grammar rule + a shared interpret(context).
2. Terminals (Number, Variable) are leaves; NonTerminals (Add, And, Not)
   recurse into children. The AST IS the pattern.
3. Grammar -> AST -> evaluate. A separate tokenizer + parser builds the
   tree; interpret() walks it.
4. Great for small STABLE DSLs: business rules, filters, formulas.
5. It is RARE and does not scale — real languages use parser generators
   feeding a Visitor. Do not build a compiler this way.
6. It is the SAFE alternative to eval() for user-supplied expressions:
   you control exactly which operations exist.
"""

if __name__ == "__main__":
    print("=== Arithmetic: parse once, evaluate with a context ===")
    tree = parse("3 + 4 * x")
    print(f"  AST of '3 + 4 * x': {tree!r}")
    for x in (0, 1, 10):
        print(f"    x={x:<3} -> {tree.interpret({'x': x})}")

    print("\n=== Precedence & parentheses ===")
    for src, ctx in [
        ("2 + 3 * 4", {}),          # 14, not 20
        ("(2 + 3) * 4", {}),        # 20
        ("10 - 2 - 3", {}),         # 5 (left-associative)
        ("price * qty - fee", {"price": 9.5, "qty": 4, "fee": 3}),
    ]:
        print(f"  {src:<22} {ctx} -> {parse(src).interpret(ctx)}")

    print("\n=== Comparisons & boolean logic (a rule engine) ===")
    rule = parse("age > 18 and score > 700 or vip == 1")
    print(f"  rule: age > 18 and score > 700 or vip == 1")
    for ctx in [
        {"age": 25, "score": 750, "vip": 0},   # qualifies on age+score
        {"age": 16, "score": 800, "vip": 0},   # too young, score alone fails
        {"age": 16, "score": 400, "vip": 1},   # rescued by vip
    ]:
        print(f"    {ctx} -> {rule.interpret(ctx)}")

    print("\n=== not / nested parentheses ===")
    for src, ctx in [
        ("not x > 5", {"x": 3}),
        ("not (x > 5)", {"x": 10}),
        ("not x > 5 and y < 2", {"x": 1, "y": 1}),
    ]:
        print(f"  {src:<20} {ctx} -> {parse(src).interpret(ctx)}")

    print("\n=== Hand-built AST (no parser) — the raw pattern ===")
    # 3 + 4 * x, assembled directly from node objects
    manual = Add(Number(3), Multiply(Number(4), Variable("x")))
    print(f"  {manual!r}  with x=10 -> {manual.interpret({'x': 10})}")

    print("\n=== Errors are safe & explicit (unlike eval) ===")
    for bad in ["1 / 0", "y + 1", "1 +"]:
        try:
            parse(bad).interpret({})
        except (ZeroDivisionError, NameError, SyntaxError) as e:
            print(f"  {bad!r:<10} -> {type(e).__name__}: {e}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - SourceMaking -- Interpreter: represent a grammar and evaluate
#   sentences via a class per rule
#   https://sourcemaking.com/design_patterns/interpreter
# - Wikipedia -- Interpreter pattern: AST evaluation and when to reach
#   for a real parser instead
#   https://en.wikipedia.org/wiki/Interpreter_pattern
# - GoF, "Design Patterns" -- Interpreter chapter (no stable URL)
# =============================================================================
