"""
Module 3.3: Composite Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Composite pattern allow?
# A) Creating singletons
# B) Treating individual objects and compositions uniformly (tree structure)
# C) Adapting interfaces
# D) Lazy loading

# Q2: What are the typical components in Composite?
# A) Subject and Observer
# B) Component (interface), Leaf, and Composite (container)
# C) Builder and Director
# D) Handler and Chain

# Q3: Why does duck typing make Composite easier in Python?
# A) Python is faster
# B) No need for explicit Component interface; just implement the methods
# C) Python has built-in composites
# D) Python doesn't support trees

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Composite treats individuals and groups uniformly
# Q2: B — Component, Leaf, and Composite
# Q3: B — Duck typing means matching methods is enough


# ============================================================================
# EXERCISE 1: File System Tree
# ============================================================================
# Task: Build a file system with:
#   - File (leaf) with name and size
#   - Directory (composite) with name and children
#   - Both implement get_size() — directory sums children
#   - Both implement display(indent) — shows tree structure

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class FileSystemItem(ABC):
    def __init__(self, name):
        self._name = name

    @property
    def name(self):
        return self._name

    @abstractmethod
    def get_size(self):
        pass

    @abstractmethod
    def display(self, indent=0):
        pass


class File(FileSystemItem):
    def __init__(self, name, size):
        super().__init__(name)
        self._size = size

    def get_size(self):
        return self._size

    def display(self, indent=0):
        print(f"{'  ' * indent}📄 {self._name} ({self._size} bytes)")


class Directory(FileSystemItem):
    def __init__(self, name):
        super().__init__(name)
        self._children = []

    def add(self, item):
        self._children.append(item)
        return self

    def remove(self, item):
        self._children.remove(item)

    def get_size(self):
        return sum(child.get_size() for child in self._children)

    def display(self, indent=0):
        print(f"{'  ' * indent}📁 {self._name}/ ({self.get_size()} bytes)")
        for child in self._children:
            child.display(indent + 1)


# ============================================================================
# EXERCISE 2: Organization Hierarchy
# ============================================================================
# Task: Build an employee hierarchy:
#   - Employee (leaf) with name and salary
#   - Department (composite) with name and members
#   - total_salary() works for both
#   - headcount() returns count of all employees

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class OrganizationUnit(ABC):
    @abstractmethod
    def total_salary(self):
        pass

    @abstractmethod
    def headcount(self):
        pass

    @abstractmethod
    def display(self, indent=0):
        pass


class Employee(OrganizationUnit):
    def __init__(self, name, role, salary):
        self._name = name
        self._role = role
        self._salary = salary

    def total_salary(self):
        return self._salary

    def headcount(self):
        return 1

    def display(self, indent=0):
        print(f"{'  ' * indent}👤 {self._name} ({self._role}) - ${self._salary:,.0f}")


class Department(OrganizationUnit):
    def __init__(self, name):
        self._name = name
        self._members = []

    def add(self, member):
        self._members.append(member)
        return self

    def total_salary(self):
        return sum(m.total_salary() for m in self._members)

    def headcount(self):
        return sum(m.headcount() for m in self._members)

    def display(self, indent=0):
        print(f"{'  ' * indent}🏢 {self._name} (headcount: {self.headcount()}, salary: ${self.total_salary():,.0f})")
        for member in self._members:
            member.display(indent + 1)


# ============================================================================
# EXERCISE 3: Menu System
# ============================================================================
# Task: Build a restaurant menu:
#   - MenuItem (leaf) with name, price
#   - MenuCategory (composite) with name and items
#   - total_price() for combos/categories
#   - display() shows nested menu

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class MenuComponent(ABC):
    @abstractmethod
    def get_price(self):
        pass

    @abstractmethod
    def display(self, indent=0):
        pass


class MenuItem(MenuComponent):
    def __init__(self, name, price):
        self._name = name
        self._price = price

    def get_price(self):
        return self._price

    def display(self, indent=0):
        print(f"{'  ' * indent}• {self._name}: ${self._price:.2f}")


class MenuCategory(MenuComponent):
    def __init__(self, name, discount=0):
        self._name = name
        self._items = []
        self._discount = discount

    def add(self, item):
        self._items.append(item)
        return self

    def get_price(self):
        total = sum(item.get_price() for item in self._items)
        return total * (1 - self._discount)

    def display(self, indent=0):
        disc = f" ({int(self._discount*100)}% off)" if self._discount else ""
        print(f"{'  ' * indent}📋 {self._name}{disc} — ${self.get_price():.2f}")
        for item in self._items:
            item.display(indent + 1)


def _verify():
    # Exercise 1: directory size aggregates all descendant file sizes recursively
    d = Directory("root")
    sub = Directory("sub")
    sub.add(File("a.txt", 100))
    sub.add(File("b.txt", 50))
    d.add(sub)
    d.add(File("c.txt", 25))
    assert sub.get_size() == 150
    assert d.get_size() == 175
    # leaf and composite share the get_size() interface
    assert File("x", 42).get_size() == 42

    # Exercise 2: composite aggregates salary and headcount recursively
    dept = Department("D")
    dept.add(Employee("A", "r", 100))
    inner = Department("Inner")
    inner.add(Employee("B", "r", 200))
    inner.add(Employee("C", "r", 300))
    dept.add(inner)
    assert dept.headcount() == 3
    assert dept.total_salary() == 600
    assert Employee("solo", "r", 5).headcount() == 1

    # Exercise 3: category price sums items; discount applies to the whole category
    cat = MenuCategory("C")
    cat.add(MenuItem("x", 10.0))
    cat.add(MenuItem("y", 5.0))
    assert cat.get_price() == 15.0
    disc = MenuCategory("D", discount=0.1)
    disc.add(MenuItem("z", 10.0))
    assert abs(disc.get_price() - 9.0) < 1e-9


if __name__ == "__main__":
    print("=== Exercise 1: File System ===")
    root = Directory("project")
    src = Directory("src")
    src.add(File("main.py", 1500))
    src.add(File("utils.py", 800))

    tests = Directory("tests")
    tests.add(File("test_main.py", 600))

    root.add(src)
    root.add(tests)
    root.add(File("README.md", 200))

    root.display()
    print(f"\nTotal size: {root.get_size()} bytes")

    print("\n=== Exercise 2: Organization ===")
    eng = Department("Engineering")
    eng.add(Employee("Alice", "Lead", 150000))
    eng.add(Employee("Bob", "Senior Dev", 120000))
    eng.add(Employee("Charlie", "Junior Dev", 80000))

    sales = Department("Sales")
    sales.add(Employee("Diana", "Sales Lead", 110000))
    sales.add(Employee("Eve", "Sales Rep", 70000))

    company = Department("Acme Corp")
    company.add(eng)
    company.add(sales)
    company.add(Employee("Frank", "CEO", 200000))

    company.display()

    print("\n=== Exercise 3: Restaurant Menu ===")
    burgers = MenuCategory("Burgers")
    burgers.add(MenuItem("Classic Burger", 8.99))
    burgers.add(MenuItem("Cheese Burger", 9.99))
    burgers.add(MenuItem("Veggie Burger", 7.99))

    combo = MenuCategory("Lunch Combo", discount=0.1)
    combo.add(MenuItem("Burger", 8.99))
    combo.add(MenuItem("Fries", 3.99))
    combo.add(MenuItem("Drink", 1.99))

    menu = MenuCategory("Main Menu")
    menu.add(burgers)
    menu.add(combo)
    menu.add(MenuItem("Side Salad", 4.99))

    menu.display()

    _verify()
    print("\n[OK] exercise_day_19.py verification passed")
