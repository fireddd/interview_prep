"""
Module 4.10: Visitor Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Visitor pattern do?
# A) Visits web pages
# B) Separates an algorithm from the object structure it operates on
# C) Creates objects
# D) Manages state transitions

# Q2: What is "double dispatch" in the Visitor pattern?
# A) Dispatching twice as fast
# B) The element calls visitor.visit(self), letting both types determine behavior
# C) Two decorators
# D) Two factory methods

# Q3: What Python feature provides a more Pythonic double dispatch?
# A) @classmethod
# B) functools.singledispatch
# C) @property
# D) yield

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Visitor separates algorithms from object structures
# Q2: B — Double dispatch: element.accept() calls visitor.visit(self)
# Q3: B — singledispatch provides Pythonic dispatch based on argument type


# ============================================================================
# EXERCISE 1: AST Visitor (Evaluate, Print, Type-Check)
# ============================================================================
# Task: Build an AST (Abstract Syntax Tree) with:
#   - Nodes: NumberNode, AddNode, MultiplyNode
#   - Visitors: Evaluator, PrettyPrinter, TypeChecker
#   - Each visitor operates on the same tree differently

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class ASTNode(ABC):
    @abstractmethod
    def accept(self, visitor):
        pass


class NumberNode(ASTNode):
    def __init__(self, value):
        self.value = value

    def accept(self, visitor):
        return visitor.visit_number(self)


class AddNode(ASTNode):
    def __init__(self, left, right):
        self.left = left
        self.right = right

    def accept(self, visitor):
        return visitor.visit_add(self)


class MultiplyNode(ASTNode):
    def __init__(self, left, right):
        self.left = left
        self.right = right

    def accept(self, visitor):
        return visitor.visit_multiply(self)


class ASTVisitor(ABC):
    @abstractmethod
    def visit_number(self, node):
        pass

    @abstractmethod
    def visit_add(self, node):
        pass

    @abstractmethod
    def visit_multiply(self, node):
        pass


class Evaluator(ASTVisitor):
    def visit_number(self, node):
        return node.value

    def visit_add(self, node):
        return node.left.accept(self) + node.right.accept(self)

    def visit_multiply(self, node):
        return node.left.accept(self) * node.right.accept(self)


class PrettyPrinter(ASTVisitor):
    def visit_number(self, node):
        return str(node.value)

    def visit_add(self, node):
        left = node.left.accept(self)
        right = node.right.accept(self)
        return f"({left} + {right})"

    def visit_multiply(self, node):
        left = node.left.accept(self)
        right = node.right.accept(self)
        return f"({left} * {right})"


class TypeChecker(ASTVisitor):
    def visit_number(self, node):
        return "int" if isinstance(node.value, int) else "float"

    def visit_add(self, node):
        left_type = node.left.accept(self)
        right_type = node.right.accept(self)
        if left_type == "float" or right_type == "float":
            return "float"
        return "int"

    def visit_multiply(self, node):
        left_type = node.left.accept(self)
        right_type = node.right.accept(self)
        if left_type == "float" or right_type == "float":
            return "float"
        return "int"


# ============================================================================
# EXERCISE 2: Pythonic Visitor with singledispatch
# ============================================================================
# Task: Implement the same AST evaluation using functools.singledispatch
#   instead of the classic Visitor pattern. Compare the approaches.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
from functools import singledispatch


class NumNode:
    def __init__(self, value):
        self.value = value


class SumNode:
    def __init__(self, left, right):
        self.left = left
        self.right = right


class ProductNode:
    def __init__(self, left, right):
        self.left = left
        self.right = right


@singledispatch
def evaluate(node):
    raise TypeError(f"Cannot evaluate {type(node)}")


@evaluate.register(NumNode)
def _(node):
    return node.value


@evaluate.register(SumNode)
def _(node):
    return evaluate(node.left) + evaluate(node.right)


@evaluate.register(ProductNode)
def _(node):
    return evaluate(node.left) * evaluate(node.right)


@singledispatch
def pretty_print(node):
    raise TypeError(f"Cannot print {type(node)}")


@pretty_print.register(NumNode)
def _(node):
    return str(node.value)


@pretty_print.register(SumNode)
def _(node):
    return f"({pretty_print(node.left)} + {pretty_print(node.right)})"


@pretty_print.register(ProductNode)
def _(node):
    return f"({pretty_print(node.left)} * {pretty_print(node.right)})"


def _verify():
    # Visitor: same tree, different visitors -> different algorithms
    tree = AddNode(MultiplyNode(NumberNode(3), NumberNode(4)), NumberNode(5))
    assert tree.accept(Evaluator()) == 17               # (3*4)+5
    assert tree.accept(PrettyPrinter()) == "((3 * 4) + 5)"
    assert tree.accept(TypeChecker()) == "int"

    tree2 = MultiplyNode(
        AddNode(NumberNode(2), NumberNode(3)),
        AddNode(NumberNode(4), NumberNode(1.5)),
    )
    assert tree2.accept(Evaluator()) == 27.5            # 5 * 5.5
    assert tree2.accept(PrettyPrinter()) == "((2 + 3) * (4 + 1.5))"
    assert tree2.accept(TypeChecker()) == "float"       # 1.5 propagates float

    # singledispatch visitor mirrors the classic-visitor results
    tree3 = SumNode(ProductNode(NumNode(3), NumNode(4)), NumNode(5))
    assert evaluate(tree3) == 17
    assert pretty_print(tree3) == "((3 * 4) + 5)"

    # unregistered types fall through to the base dispatcher -> TypeError
    try:
        evaluate(42)
        assert False, "expected TypeError for unregistered type"
    except TypeError:
        pass


if __name__ == "__main__":
    print("=== Exercise 1: Classic Visitor ===")
    tree = AddNode(
        MultiplyNode(NumberNode(3), NumberNode(4)),
        NumberNode(5),
    )

    evaluator = Evaluator()
    printer = PrettyPrinter()
    type_checker = TypeChecker()

    print(f"  Expression: {tree.accept(printer)}")
    print(f"  Result: {tree.accept(evaluator)}")
    print(f"  Type: {tree.accept(type_checker)}")

    tree2 = MultiplyNode(
        AddNode(NumberNode(2), NumberNode(3)),
        AddNode(NumberNode(4), NumberNode(1.5)),
    )
    print(f"\n  Expression: {tree2.accept(printer)}")
    print(f"  Result: {tree2.accept(evaluator)}")
    print(f"  Type: {tree2.accept(type_checker)}")

    print("\n=== Exercise 2: singledispatch Visitor ===")
    tree3 = SumNode(
        ProductNode(NumNode(3), NumNode(4)),
        NumNode(5),
    )
    print(f"  Expression: {pretty_print(tree3)}")
    print(f"  Result: {evaluate(tree3)}")

    _verify()
    print("[OK] exercise_day_33.py verification passed")
