"""
Module 1.3: Liskov Substitution Principle (LSP)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does LSP state?
# A) Subtypes must be replaceable for their base types without breaking behavior
# B) All classes should inherit from a common base
# C) Child classes should override all parent methods
# D) Liskov is a design pattern

# Q2: Which is a classic LSP violation?
# A) Dog extends Animal
# B) Square extends Rectangle (when setters change both width and height)
# C) FileLogger extends Logger
# D) Car extends Vehicle

# Q3: If a parent method never raises an exception, can the child's override raise one?
# A) Yes, always
# B) No, it violates LSP (strengthens preconditions)
# C) Only if it's a RuntimeError
# D) Only in Python

# Q4: A child class that ignores a parent method by making it a no-op is:
# A) Fine — it's still substitutable
# B) An LSP violation
# C) A valid use of polymorphism
# D) Only problematic in Java

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: A — Subtypes must be substitutable for their base types
# Q2: B — Square modifying both dimensions breaks Rectangle expectations
# Q3: B — Subclass shouldn't strengthen preconditions
# Q4: B — Making a method do nothing when callers expect behavior violates LSP


# ============================================================================
# EXERCISE 1: Identify and Fix the Rectangle/Square Violation
# ============================================================================
# Task: The Square below violates LSP. Fix it using composition or
#   separate abstractions.

class RectangleBad:
    def __init__(self, width, height):
        self._width = width
        self._height = height

    @property
    def width(self):
        return self._width

    @width.setter
    def width(self, value):
        self._width = value

    @property
    def height(self):
        return self._height

    @height.setter
    def height(self, value):
        self._height = value

    def area(self):
        return self._width * self._height


class SquareBad(RectangleBad):
    def __init__(self, side):
        super().__init__(side, side)

    @RectangleBad.width.setter
    def width(self, value):
        self._width = value
        self._height = value

    @RectangleBad.height.setter
    def height(self, value):
        self._width = value
        self._height = value


def print_area(rect: RectangleBad):
    rect.width = 5
    rect.height = 10
    assert rect.area() == 50, f"Expected 50, got {rect.area()}"


# print_area(SquareBad(1))  # Fails! LSP violation

# --- YOUR FIX HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class Shape(ABC):
    @abstractmethod
    def area(self):
        pass


class Rectangle(Shape):
    def __init__(self, width, height):
        self._width = width
        self._height = height

    @property
    def width(self):
        return self._width

    @width.setter
    def width(self, value):
        self._width = value

    @property
    def height(self):
        return self._height

    @height.setter
    def height(self, value):
        self._height = value

    def area(self):
        return self._width * self._height


class Square(Shape):
    def __init__(self, side):
        self._side = side

    @property
    def side(self):
        return self._side

    @side.setter
    def side(self, value):
        self._side = value

    def area(self):
        return self._side ** 2


# ============================================================================
# EXERCISE 2: Fix the Bird/Penguin Violation
# ============================================================================
# Task: Penguin can't fly, so having fly() raise an error is an LSP violation.
#   Fix this by restructuring the hierarchy.

class BirdBad:
    def __init__(self, name):
        self._name = name

    def fly(self):
        return f"{self._name} is flying"

    def eat(self):
        return f"{self._name} is eating"


class PenguinBad(BirdBad):
    def fly(self):
        raise NotImplementedError("Penguins can't fly!")


# --- YOUR FIX HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Bird(ABC):
    def __init__(self, name):
        self._name = name

    @abstractmethod
    def eat(self):
        pass

    @abstractmethod
    def move(self):
        pass


class FlyingBird(Bird):
    def move(self):
        return f"{self._name} flies through the air"

    def eat(self):
        return f"{self._name} pecks at food"


class SwimmingBird(Bird):
    def move(self):
        return f"{self._name} swims in the water"

    def eat(self):
        return f"{self._name} catches fish"


class Eagle(FlyingBird):
    pass


class Penguin(SwimmingBird):
    pass


class Sparrow(FlyingBird):
    pass


# ============================================================================
# EXERCISE 3: LSP in Collections
# ============================================================================
# Task: ReadOnlyList extends list but raises on mutation methods.
#   This violates LSP. Fix it with proper abstraction.

class ReadOnlyListBad(list):
    def append(self, item):
        raise TypeError("Cannot modify read-only list")

    def __setitem__(self, index, value):
        raise TypeError("Cannot modify read-only list")


# --- YOUR FIX HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================
from collections.abc import Sequence


class ReadOnlyList(Sequence):
    def __init__(self, items):
        self._items = list(items)

    def __getitem__(self, index):
        return self._items[index]

    def __len__(self):
        return len(self._items)

    def __repr__(self):
        return f"ReadOnlyList({self._items})"


if __name__ == "__main__":
    print("=== Exercise 1: Rectangle & Square (Fixed) ===")
    r = Rectangle(5, 10)
    s = Square(7)
    for shape in [r, s]:
        print(f"{shape.__class__.__name__}: area = {shape.area()}")

    print("\n=== Exercise 2: Birds (Fixed) ===")
    birds = [Eagle("Eagle"), Penguin("Penguin"), Sparrow("Sparrow")]
    for bird in birds:
        print(f"{bird._name}: {bird.move()}, {bird.eat()}")

    print("\n=== Exercise 3: ReadOnlyList ===")
    rol = ReadOnlyList([1, 2, 3, 4, 5])
    print(f"Item 0: {rol[0]}")
    print(f"Length: {len(rol)}")
    print(f"Slice: {rol[1:3]}")
    for item in rol:
        print(f"  {item}")
