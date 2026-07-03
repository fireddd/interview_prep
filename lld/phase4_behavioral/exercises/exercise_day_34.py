"""
Module 4.11: Interpreter Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Interpreter pattern do?
# A) Converts objects between incompatible interfaces
# B) Defines a grammar representation and an interpreter that evaluates
#    sentences in that grammar
# C) Adds new operations to a class hierarchy via double dispatch
# D) Restores an object to a previous state

# Q2: In the Interpreter pattern, what is the difference between a Terminal
#     and a NonTerminal expression?
# A) Terminals are abstract; NonTerminals are concrete
# B) Terminals are leaves (Number, Variable); NonTerminals compose child
#    expressions (Add, And, Not)
# C) Terminals evaluate to bool; NonTerminals evaluate to numbers
# D) There is no difference

# Q3: What does the `context` argument to interpret() represent?
# A) The parser's token stream
# B) The bag of variable values the expression is evaluated against
# C) The parent node in the AST
# D) The grammar rules

# Q4: Why is Interpreter considered a RARE pattern in production?
# A) It is illegal in most languages
# B) One class per grammar rule explodes for real languages; parser
#    generators + a Visitor scale better
# C) It cannot handle recursion
# D) It requires a database

# Q5: Why is a hand-rolled Interpreter safer than eval() for user input?
# A) It is faster
# B) eval() executes arbitrary code; an Interpreter only supports the exact
#    operations you implement
# C) eval() cannot parse numbers
# D) It isn't — they are equivalent

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Interpreter defines a grammar representation + an evaluator
# Q2: B — Terminals are leaves; NonTerminals hold child expressions
# Q3: B — context maps variable names to their current values
# Q4: B — one class per rule does not scale; use a parser + Visitor
# Q5: B — you whitelist operations; eval() runs arbitrary Python


from abc import ABC, abstractmethod


# ============================================================================
# EXERCISE 1: Extend the arithmetic grammar with a Modulo (%) operator
# ============================================================================
# Task: Given the AbstractExpression base below plus Number/Variable/Add,
#   implement a `Modulo` NonTerminal expression that computes left % right.
#   It must:
#     - subclass Expression
#     - store two child expressions (left, right)
#     - interpret(context) -> left.interpret(ctx) % right.interpret(ctx)
#     - raise ZeroDivisionError on a zero right operand
#
#   Then build the AST for "(a + 1) % 3" BY HAND (no parser needed) as
#   `expr1` and confirm the tests pass.

class Expression(ABC):
    @abstractmethod
    def interpret(self, context):
        ...


class Number(Expression):
    def __init__(self, value):
        self.value = float(value)

    def interpret(self, context):
        return self.value


class Variable(Expression):
    def __init__(self, name):
        self.name = name

    def interpret(self, context):
        return context[self.name]


class Add(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return self.left.interpret(context) + self.right.interpret(context)


# --- YOUR CODE HERE ---
# class Modulo(Expression): ...
# expr1 = ...


# ============================================================================
# SOLUTION 1
# ============================================================================
class Modulo(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        divisor = self.right.interpret(context)
        if divisor == 0:
            raise ZeroDivisionError("modulo by zero")
        return self.left.interpret(context) % divisor


# (a + 1) % 3
expr1 = Modulo(Add(Variable("a"), Number(1)), Number(3))


# ============================================================================
# EXERCISE 2: A tiny boolean rule-engine DSL over a record dict
# ============================================================================
# Task: Build the classes for a mini rule language that evaluates access
#   rules against a "record" context. Implement:
#     - Field(name)            terminal: looks up context[name]
#     - Const(value)           terminal: a literal
#     - GreaterThan(a, b)      a.interpret > b.interpret  -> bool
#     - AndRule(a, b)          both children truthy        -> bool
#     - OrRule(a, b)           either child truthy         -> bool
#   Then assemble a rule equivalent to:
#     "amount > 1000 and (country == 'US' or vip)"
#   as `fraud_rule`. You will also need an Equals node.
#   (Const values may be strings, so Equals must compare with ==.)

# --- YOUR CODE HERE ---
# class Field(...): ...
# class Const(...): ...
# ... GreaterThan, Equals, AndRule, OrRule ...
# fraud_rule = ...


# ============================================================================
# SOLUTION 2
# ============================================================================
class Field(Expression):
    def __init__(self, name):
        self.name = name

    def interpret(self, context):
        return context[self.name]


class Const(Expression):
    def __init__(self, value):
        self.value = value

    def interpret(self, context):
        return self.value


class GreaterThan(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return self.left.interpret(context) > self.right.interpret(context)


class Equals(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return self.left.interpret(context) == self.right.interpret(context)


class AndRule(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return bool(self.left.interpret(context)) and bool(self.right.interpret(context))


class OrRule(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return bool(self.left.interpret(context)) or bool(self.right.interpret(context))


# amount > 1000 and (country == 'US' or vip)
fraud_rule = AndRule(
    GreaterThan(Field("amount"), Const(1000)),
    OrRule(
        Equals(Field("country"), Const("US")),
        Field("vip"),
    ),
)


# ============================================================================
# EXERCISE 3: A postfix (RPN) evaluator that builds the SAME AST
# ============================================================================
# Task: Reverse Polish Notation makes parsing trivial (no precedence rules).
#   Implement `parse_rpn(tokens)` that consumes a list like
#       ["3", "4", "x", "*", "+"]     # == 3 + 4 * x
#   and returns an Expression AST built from Number/Variable/Add/Sub/Mul.
#   Algorithm: push operands; on an operator, pop two nodes and push the
#   combined NonTerminal node. Return the single remaining node.
#   Supported operators: + - *  (map to Add, Sub, Mul).
#   A bare word that isn't an operator is a Variable; a numeric token is a
#   Number.

class Sub(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return self.left.interpret(context) - self.right.interpret(context)


class Mul(Expression):
    def __init__(self, left, right):
        self.left, self.right = left, right

    def interpret(self, context):
        return self.left.interpret(context) * self.right.interpret(context)


def parse_rpn(tokens):
    # --- YOUR CODE HERE ---
    raise NotImplementedError


# ============================================================================
# SOLUTION 3
# ============================================================================
def parse_rpn_solution(tokens):
    ops = {"+": Add, "-": Sub, "*": Mul}
    stack = []
    for tok in tokens:
        if tok in ops:
            right = stack.pop()
            left = stack.pop()
            stack.append(ops[tok](left, right))
        elif tok.replace(".", "", 1).isdigit():
            stack.append(Number(tok))
        else:
            stack.append(Variable(tok))
    if len(stack) != 1:
        raise SyntaxError("malformed RPN expression")
    return stack[0]


# Wire the reference solution in so the tests exercise it. Replace the body
# of parse_rpn above with your own implementation to test yourself.
try:
    parse_rpn(["1"])
except NotImplementedError:
    parse_rpn = parse_rpn_solution


if __name__ == "__main__":
    print("=== Exercise 1: Modulo node ===")
    for a in (2, 5, 9):
        print(f"  (a + 1) % 3 with a={a} -> {expr1.interpret({'a': a})}")
    assert expr1.interpret({"a": 2}) == 0.0   # (2+1)%3
    assert expr1.interpret({"a": 5}) == 0.0   # (5+1)%3
    assert expr1.interpret({"a": 9}) == 1.0   # (9+1)%3 == 10%3
    try:
        Modulo(Number(5), Number(0)).interpret({})
        raise AssertionError("expected ZeroDivisionError")
    except ZeroDivisionError:
        pass

    print("\n=== Exercise 2: Fraud rule engine ===")
    records = [
        {"amount": 5000, "country": "US", "vip": False},   # amount + US
        {"amount": 5000, "country": "IN", "vip": True},    # amount + vip
        {"amount": 5000, "country": "IN", "vip": False},   # fails: no US/vip
        {"amount": 200,  "country": "US", "vip": True},    # fails: amount low
    ]
    expected = [True, True, False, False]
    for rec, exp in zip(records, expected):
        got = fraud_rule.interpret(rec)
        print(f"  {rec} -> {got}")
        assert got == exp, f"{rec}: expected {exp}, got {got}"

    print("\n=== Exercise 3: RPN builds an AST ===")
    ast = parse_rpn(["3", "4", "x", "*", "+"])   # 3 + 4 * x
    for x in (0, 1, 10):
        val = ast.interpret({"x": x})
        print(f"  '3 4 x * +' with x={x} -> {val}")
        assert val == 3 + 4 * x
    ast2 = parse_rpn(["10", "2", "-", "3", "-"])  # (10 - 2) - 3 == 5
    assert ast2.interpret({}) == 5.0

    print("\nAll exercise tests passed.")
