"""
Module 0.1: Python Classes vs Java Classes
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What is the output of the following code?
#
# class Dog:
#     species = "Canis familiaris"
#     def __init__(self, name):
#         self.name = name
#
# d1 = Dog("Rex")
# d2 = Dog("Buddy")
# Dog.species = "Wolf"
# print(d1.species, d2.species)
#
# Options:
# A) Canis familiaris Canis familiaris
# B) Wolf Wolf X
# C) Wolf Canis familiaris
# D) Error

# Q2: What does the @staticmethod decorator indicate?
# A) The method can modify instance state
# B) The method can modify class state 
# C) The method cannot access instance or class state
# D) The method is private

# Q3: What is Python's convention for indicating a "private" attribute?
# A) Using the `private` keyword
# B) Prefixing with a single underscore _ X
# C) Prefixing with the keyword `protected`
# D) Using @private decorator

# Q4: What does name mangling do in Python (double underscore prefix)?
# A) Makes the attribute truly private and inaccessible x
# B) Renames the attribute to _ClassName__attribute internally
# C) Raises an error if accessed outside the class
# D) Encrypts the attribute value

# Q5: Which of these is true about Python's `self`?
# A) It's a keyword like Java's `this` X
# B) It must always be named `self`
# C) It's explicitly passed as the first parameter to instance methods
# D) It's automatically injected and doesn't appear in method signatures

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Class variable change reflects on all instances that haven't overridden it
# Q2: C — staticmethod has no access to cls or self
# Q3: B — Single underscore is the convention for "internal use"
# Q4: B — Python mangles __attr to _ClassName__attr to avoid subclass collisions
# Q5: C — self is explicit in Python, unlike Java's implicit this


# ============================================================================
# EXERCISE 1: Rewrite Java Shape Hierarchy in Python
# ============================================================================
# Task: Create a Shape hierarchy with:
#   - Base class Shape with an area() method
#   - Circle subclass with radius
#   - Rectangle subclass with width and height
#   - Use @classmethod as an alternative constructor
#   - Use @staticmethod for a utility method
#   - Use _convention for "private" attributes

# --- YOUR CODE HERE ---
# ============================================================================
# EXERCISE 1: Rewrite Java Shape Hierarchy in Python
# ============================================================================
# Task: Create a Shape hierarchy with:
#   - Base class Shape with an area() method
#   - Circle subclass with radius
#   - Rectangle subclass with width and height
#   - Use @classmethod as an alternative constructor
#   - Use @staticmethod for a utility method
#   - Use _convention for "private" attributes
from abc import ABC, abstractmethod
import math
class Shape(ABC):
    @abstractmethod
    def area(self):
        pass

class Circle(Shape):
    def __init__(self, radius):
        self._radius = radius
    def area(self):
        return math.pi*self._radius*self._radius

    @classmethod
    def init2(cls, diameter):
        return cls(diameter/2)

    @staticmethod
    def is_valid_radius(radius):
        return isinstance(radius, (int, float)) and radius > 0

class Rectangle(Shape):
    def __init__(self, l, b):
        self._l = l
        self._b = b

    def area(self):
        return self._l*self._b

    @classmethod
    def init2(cls, l, b):
        return cls(l, b)

    @staticmethod
    def is_valid_dimensions(l, b):
        return isinstance(l, (int, float)) and isinstance(b, (int, float)) and l > 0 and b > 0

c = Circle(2)
print(c.area())
r = Rectangle(1, 2)
print(r.area())
print(Circle.init2(2).area())
print(Rectangle.init2(1,2).area())
print(Rectangle.is_valid_dimensions(1, 2))


# ============================================================================
# SOLUTION 1
# ============================================================================
import math


class Shape:
    def area(self):
        raise NotImplementedError("Subclasses must implement area()")

    def __str__(self):
        return f"{self.__class__.__name__}(area={self.area():.2f})"


class Circle(Shape):
    def __init__(self, radius):
        self._radius = radius

    @classmethod
    def from_diameter(cls, diameter):
        return cls(diameter / 2)

    @staticmethod
    def is_valid_radius(value):
        return isinstance(value, (int, float)) and value > 0

    @property
    def radius(self):
        return self._radius

    def area(self):
        return math.pi * self._radius ** 2


class Rectangle(Shape):
    def __init__(self, width, height):
        self._width = width
        self._height = height

    @classmethod
    def square(cls, side):
        return cls(side, side)

    @staticmethod
    def is_valid_dimension(value):
        return isinstance(value, (int, float)) and value > 0

    @property
    def width(self):
        return self._width

    @property
    def height(self):
        return self._height

    def area(self):
        return self._width * self._height


# ============================================================================
# EXERCISE 2: Instance vs Class vs Static methods
# ============================================================================
# Task: Create an Employee class with:
#   - Instance method: get_email() returns "{name}@company.com"
#   - Class method: from_string("John-50000") creates an Employee
#   - Static method: is_valid_salary(salary) checks salary > 0
#   - Class variable: employee_count tracking total employees created

# --- YOUR CODE HERE ---

class Employee:
    employee_count = 0
    def __init__(self, name, salary):
        self.name = name
        self.salary = salary
        Employee.employee_count += 1

    @classmethod
    def from_string(cls, string):
        values = string.split("-")
        return cls(values[0], int(values[1]))

    @staticmethod
    def is_valid_salary(salary):
        return isinstance(salary, (int, float)) and salary > 0

    def get_email(self):
        return self.name+ "@company.com"

e = Employee("abc", "123")
print(e.get_email())

# ============================================================================
# SOLUTION 2
# ============================================================================

class Employee:
    employee_count = 0

    def __init__(self, name, salary):
        self._name = name
        self._salary = salary
        Employee.employee_count += 1

    @classmethod
    def from_string(cls, emp_string):
        name, salary = emp_string.split("-")
        return cls(name, int(salary))

    @staticmethod
    def is_valid_salary(salary):
        return isinstance(salary, (int, float)) and salary > 0

    def get_email(self):
        return f"{self._name.lower()}@company.com"


# ============================================================================
# EXERCISE 3: Python Duck Typing vs Java Interfaces
# ============================================================================
# Task: Create multiple "quackable" classes without any shared base class.
#   - Duck with quack() that prints "Quack!"
#   - Person with quack() that prints "I'm quacking like a duck!"
#   - RubberDuck with quack() that prints "Squeak!"
#   - Write a function make_it_quack(thing) that calls .quack() on anything

# --- YOUR CODE HERE ---

class Duck:
    def quack(self):
        print("duck quack")

class Person:
    def quack(self):
        print("Person quack")

class RubberDuck:
    def quack(self):
        print("RubberDuck quack")

def make_it_quack(thing):
    thing.quack()

d = Duck()
p = Person()
r = RubberDuck()
make_it_quack(r)

# ============================================================================
# SOLUTION 3
# ============================================================================

class Duck:
    def quack(self):
        print("Quack!")


class Person:
    def quack(self):
        print("I'm quacking like a duck!")


class RubberDuck:
    def quack(self):
        print("Squeak!")


def make_it_quack(thing):
    thing.quack()


def _verify():
    import math as _math
    import io
    import contextlib
    # Exercise 1: Shape hierarchy (SOLUTION classes)
    assert _math.isclose(Circle(5).area(), _math.pi * 25)
    assert Circle.from_diameter(10).radius == 5
    assert Circle.is_valid_radius(5) is True
    assert Circle.is_valid_radius(-1) is False
    assert Rectangle(4, 6).area() == 24
    assert Rectangle.square(5).area() == 25
    assert Rectangle.is_valid_dimension(0) is False
    assert "Circle" in str(Circle(1))
    # Exercise 2: Employee
    before = Employee.employee_count
    e = Employee.from_string("Bob-60000")
    assert e.get_email() == "bob@company.com"          # from_string + lowercased email
    assert Employee.employee_count == before + 1        # class-var counter increments
    assert Employee.is_valid_salary(100) is True
    assert Employee.is_valid_salary(-1) is False
    # Exercise 3: duck typing — each class prints its own sound
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        make_it_quack(Duck())
        make_it_quack(Person())
        make_it_quack(RubberDuck())
    out = buf.getvalue()
    assert "Quack!" in out
    assert "I'm quacking like a duck!" in out
    assert "Squeak!" in out


if __name__ == "__main__":
    print("=== Exercise 1: Shape Hierarchy ===")
    c = Circle(5)
    print(c)
    c2 = Circle.from_diameter(10)
    print(f"From diameter: {c2}")
    print(f"Valid radius? {Circle.is_valid_radius(-1)}")

    r = Rectangle(4, 6)
    print(r)
    sq = Rectangle.square(5)
    print(f"Square: {sq}")

    print("\n=== Exercise 2: Employee ===")
    e1 = Employee("Alice", 75000)
    e2 = Employee.from_string("Bob-60000")
    print(f"{e1.get_email()}, {e2.get_email()}")
    print(f"Total employees: {Employee.employee_count}")
    print(f"Valid salary? {Employee.is_valid_salary(-100)}")

    print("\n=== Exercise 3: Duck Typing ===")
    for obj in [Duck(), Person(), RubberDuck()]:
        make_it_quack(obj)

    _verify()
    print("[OK] exercise_day_01.py verification passed")
