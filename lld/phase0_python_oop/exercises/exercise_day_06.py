"""
Module 0.6: Python's Import System
Exercises & Solutions

Companion to content/day_06_imports_and_packages.py. Work each exercise in the
"# --- YOUR CODE HERE ---" area, THEN compare against the reference SOLUTION
below it. Run this file with:  python3 exercise_day_06.py

Everything here is stdlib-only and self-cleaning: the exercises build throwaway
packages in a TemporaryDirectory, import them through the real import machinery,
and tear the modules back out of sys.modules so nothing leaks.
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: `import` in Python is best described as...
# A) A compile-time directive that only creates a namespace alias
# B) A runtime statement that finds, executes, and caches a module X
# C) A macro expanded before the file runs
# D) A no-op unless the module is on PYTHONPATH

# Q2: You `import json` three times in one process. How many times does
#     json's top-level module code actually execute?
# A) Three times
# B) Zero times
# C) Once — subsequent imports return the sys.modules cache X
# D) Once per thread

# Q3: A file uses `from .helpers import fmt`. When does that relative import work?
# A) Always, in any script
# B) Only when the file is imported AS PART OF A PACKAGE (not run directly) X
# C) Only inside if __name__ == "__main__"
# D) Only on Python 2

# Q4: Two modules import each other at top level and you hit ImportError.
#     Which is NOT a valid way to break the cycle?
# A) Move the import inside the function that needs it (deferred import)
# B) Import the module object, not the name, and dereference later
# C) Add `from module import *` at the top of both files X
# D) Extract the shared code into a third module both depend on

# Q5: What is the value of __name__ inside a file that another module imported
#     (as opposed to running it directly)?
# A) "__main__"
# B) The module's dotted name, e.g. "shop.order" X
# C) None
# D) "" (empty string)

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — import is a RUNTIME statement; it executes the module body once.
# Q2: C — First import runs the body; later imports hit the sys.modules cache.
# Q3: B — Relative imports resolve against __package__, which is only set when
#         the file is loaded as part of a package, never for `python file.py`.
# Q4: C — Wildcard import makes circular imports WORSE (it forces the whole
#         module to be evaluated at import time). The other three are real fixes.
# Q5: B — Only the entry-point module gets __name__ == "__main__"; an imported
#         module sees its own dotted module name.

import importlib
import os
import sys
import tempfile
import textwrap


# Small helper shared by the exercises: write a throwaway package to disk,
# put its parent on sys.path, and guarantee we remove every trace afterward.
def _with_temp_packages(files_by_pkg, body):
    """Build packages from {pkg_name: {filename: source}}, run body(), clean up.

    Returns whatever body() returns. Purges sys.modules and sys.path so repeated
    calls start from a clean slate and no __pycache__ survives (we sys.dont_
    write_bytecode around the import).
    """
    created_roots = set()
    old_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    with tempfile.TemporaryDirectory() as root:
        sys.path.insert(0, root)
        for pkg_name, files in files_by_pkg.items():
            created_roots.add(pkg_name.split(".")[0])
            pkg_dir = os.path.join(root, *pkg_name.split("."))
            os.makedirs(pkg_dir, exist_ok=True)
            for fname, src in files.items():
                with open(os.path.join(pkg_dir, fname), "w") as f:
                    f.write(textwrap.dedent(src))
        try:
            return body()
        finally:
            for mod in list(sys.modules):
                if mod.split(".")[0] in created_roots:
                    del sys.modules[mod]
            if root in sys.path:
                sys.path.remove(root)
            sys.dont_write_bytecode = old_dont_write


# ============================================================================
# EXERCISE 1: Packages, __init__.py, and absolute imports
# ============================================================================
# Task: You are given a package layout:
#
#     shop/
#       __init__.py
#       user.py     -> defines class User
#       order.py    -> defines class Order (an order references a User)
#
#   1. Write the SOURCE for shop/__init__.py so that callers can do
#      `from shop import User, Order` (re-export the two classes, set __all__).
#   2. Inside order.py, write the RELATIVE import that pulls in User.
#
#   Implement init_source() and order_import_line() to return those strings.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

def init_source():
    """Contents of shop/__init__.py — re-exports the package's public API."""
    return (
        "from .user import User\n"
        "from .order import Order\n"
        '__all__ = ["User", "Order"]\n'
    )


def order_import_line():
    """The relative import order.py uses to reach its sibling module."""
    return "from .user import User"


def _exercise1_files():
    return {
        "shop": {
            "__init__.py": init_source(),
            "user.py": """
                class User:
                    def __init__(self, name):
                        self.name = name
                    def __repr__(self):
                        return f"User({self.name!r})"
            """,
            "order.py": f"""
                {order_import_line()}

                class Order:
                    def __init__(self, user: User, total: float):
                        self.user = user
                        self.total = total
                    def __repr__(self):
                        return f"Order({{self.user}}, ${{self.total}})"
            """,
        }
    }


# ============================================================================
# EXERCISE 2: Import side effects & the sys.modules cache
# ============================================================================
# Task: A module's top-level code is a "side effect" that must run exactly once
#   no matter how many times it is imported. Implement count_executions(): it
#   imports the SAME module twice and returns how many times the body ran.
#   (Correct answer is 1 — prove it, don't hardcode it.)
#
#   Hint: have the throwaway module bump a counter that lives OUTSIDE the module
#   (so re-importing the cached module object cannot reset it), e.g. a slot on
#   the `builtins` module. Then import twice via importlib and read the counter.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

def count_executions():
    """Import a module twice; return how many times its body executed."""
    files = {
        "sideeffect": {
            "__init__.py": """
                import builtins
                builtins._DAY06_RUNS = getattr(builtins, "_DAY06_RUNS", 0) + 1
            """,
        }
    }

    def body():
        import builtins
        if hasattr(builtins, "_DAY06_RUNS"):
            del builtins._DAY06_RUNS
        mod_a = importlib.import_module("sideeffect")   # body runs here
        mod_b = importlib.import_module("sideeffect")   # cache hit, no re-run
        runs = builtins._DAY06_RUNS
        same_object = mod_a is mod_b
        del builtins._DAY06_RUNS
        return runs, same_object

    return _with_temp_packages(files, body)


# ============================================================================
# EXERCISE 3: Circular imports and how to break them
# ============================================================================
# Task: Two modules that import each other AT TOP LEVEL deadlock the import
#   machinery. Show the failure, then the fix.
#
#   Implement naive_circular_fails() -> True if importing a top-level-circular
#   package raises ImportError (the bug), and deferred_import_works() -> the
#   repr of an Order built from the FIXED package, where order.py breaks the
#   cycle by importing Customer *inside the method that needs it*.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

def naive_circular_fails():
    """Both modules do a top-level `from X import Y` -> circular ImportError."""
    files = {
        "circ_bad": {
            "__init__.py": "",
            "customer.py": """
                from circ_bad.order import Order   # needs order at import time

                class Customer:
                    def __init__(self, cid):
                        self.cid = cid
                    def first_order(self):
                        return Order(self.cid)
            """,
            "order.py": """
                from circ_bad.customer import Customer  # ...which needs customer

                class Order:
                    def __init__(self, cid):
                        self.cid = cid
            """,
        }
    }

    def body():
        try:
            importlib.import_module("circ_bad.customer")
            return False
        except ImportError:
            return True

    return _with_temp_packages(files, body)


def deferred_import_works():
    """order.py defers the Customer import into the method -> cycle broken."""
    files = {
        "circ_ok": {
            "__init__.py": "",
            "customer.py": """
                class Customer:
                    def __init__(self, cid):
                        self.cid = cid
                    def __repr__(self):
                        return f"Customer({self.cid})"
            """,
            "order.py": """
                class Order:
                    def __init__(self, cid):
                        self.cid = cid
                    def customer(self):
                        # Deferred import: runs at call time, after both
                        # modules have finished loading. No cycle.
                        from circ_ok.customer import Customer
                        return Customer(self.cid)
                    def __repr__(self):
                        return f"Order(customer={self.customer()})"
            """,
        }
    }

    def body():
        order_mod = importlib.import_module("circ_ok.order")
        return repr(order_mod.Order(42))

    return _with_temp_packages(files, body)


if __name__ == "__main__":
    print("=== Module 0.6 Exercises: Python's Import System ===\n")

    print("--- Exercise 1: packages & absolute imports ---")
    print("shop/__init__.py source:")
    for line in init_source().splitlines():
        print(f"    {line}")
    print(f"order.py relative import: {order_import_line()!r}")
    result = _with_temp_packages(
        _exercise1_files(),
        lambda: (lambda m: (m.User, m.Order))(importlib.import_module("shop")),
    )
    User, Order = result
    alice = User("Alice")
    print(f"from shop import User, Order  ->  {Order(alice, 99.5)!r}")

    print("\n--- Exercise 2: import runs the body exactly once ---")
    runs, same = count_executions()
    print(f"top-level code executed {runs} time(s); both imports same object? {same}")
    assert runs == 1 and same, "a module body must run once and be cached"

    print("\n--- Exercise 3: circular imports ---")
    print(f"naive top-level circular import raises ImportError? {naive_circular_fails()}")
    assert naive_circular_fails(), "expected the naive version to be circular"
    print(f"deferred-import fix builds an Order: {deferred_import_works()}")
    assert deferred_import_works() == "Order(customer=Customer(42))"

    print("\nAll exercises passed.")
