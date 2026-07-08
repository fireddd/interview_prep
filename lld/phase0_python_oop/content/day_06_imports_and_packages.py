"""
=============================================================================
MODULE 0.6: Python's Import System
=============================================================================

GOAL: Understand how imports work — where you can import, what actually
      happens under the hood, and how to structure imports in real projects.

Java: import is a compile-time directive that tells the compiler where a
      class lives. It's just a namespace shortcut — no code runs.

Python: import is a RUNTIME STATEMENT. It finds, loads, and EXECUTES
        the module, then binds a name in the current scope.

=============================================================================
1. WHAT HAPPENS WHEN YOU IMPORT
=============================================================================

  import os

Python does this:
  1. Check sys.modules cache — already imported? Return the cached version.
  2. Find the module file — search directories in sys.path
  3. Execute the module's code top-to-bottom (only on FIRST import)
  4. Cache the module object in sys.modules
  5. Bind the name 'os' in the current scope

KEY: Step 1 means a module's code runs ONCE no matter how many times
     you import it. This is why module-level instances are singletons.
"""

import sys

print("Modules already loaded:", len(sys.modules))
print("'os' in cache?", "os" in sys.modules)

import os  # first import: finds, executes, caches
print("'os' in cache after import?", "os" in sys.modules)

import os  # second import: just returns cached version (instant)


"""
=============================================================================
2. IMPORT STYLES — import vs from...import
=============================================================================

Python has several import forms. Each has a use case.
"""

# --- Style 1: import MODULE ---
# Binds the module name. Access members with module.name.
import os
import json

os.path.exists("/tmp")
json.dumps({"key": "value"})

# Pros: clear where each name comes from (os.path, json.dumps)
# Cons: verbose for frequently used names


# --- Style 2: from MODULE import NAME ---
# Binds specific names directly into current scope.
from datetime import datetime, timedelta
from collections import defaultdict

now = datetime.now()           # no prefix needed
d = defaultdict(list)

# Pros: concise
# Cons: less clear where names come from in large files


# --- Style 3: import MODULE as ALIAS ---
# Binds with a shorter name. Convention for well-known libraries.
# import numpy as np             # everyone knows np = numpy
# import pandas as pd
# import matplotlib.pyplot as plt

# Only use aliases that are widely recognized.
# Don't do: import os as o  (confusing)

import datetime as dt          # example that works without third-party libs
print(dt.datetime.now())


# --- Style 4: from MODULE import * (AVOID) ---
# Imports everything from the module into current scope.
# from os import *       ← DON'T DO THIS

# Why it's bad:
#   - Pollutes namespace: you don't know what names were imported
#   - Name collisions: two modules might export the same name
#   - Readability: impossible to tell where a name came from
#
# Only acceptable in interactive REPL sessions, never in production code.


"""
=============================================================================
3. WHERE YOU CAN PLACE IMPORTS
=============================================================================

Imports are statements — they can go anywhere code runs.
But WHERE you put them matters.
"""


# --- A. Top of file (standard, 99% of the time) ---

# import os
# from typing import List, Optional
# from dataclasses import dataclass

# PEP 8 order:
#   1. Standard library (os, sys, json, datetime)
#   2. Third-party (requests, numpy, flask)
#   3. Local/project (from myapp.models import User)
#   Blank line between each group.


# --- B. Inside a function (deferred import) ---

def export_report(data):
    """Heavy library — only import if someone actually calls this."""
    # In real code: import pandas as pd; df = pd.DataFrame(data); return df.to_csv()
    import json                               # deferred: runs on first call
    return json.dumps(data, indent=2)

# When to use:
#   - Heavy/optional dependencies (pandas, tensorflow) — avoid startup cost
#   - Breaking circular imports (see Section 5)
#   - Conditional imports (different behavior per platform)

# Performance note: the module is cached after first call.
# Subsequent calls hit sys.modules cache — negligible overhead.


# --- C. Inside a class body (almost never) ---

class Unusual:
    import json                               # json becomes a CLASS ATTRIBUTE

    def save(self):
        return Unusual.json.dumps({"x": 1})   # awkward access
        # or: self.json.dumps({"x": 1})       # also works but confusing

# This is legal but nobody does it. The import runs once when the class
# is defined, and json becomes an attribute on the class. Avoid this.


# --- D. Inside if __name__ == "__main__" (fine for scripts) ---

# if __name__ == "__main__":
#     import argparse
#     parser = argparse.ArgumentParser()
#     ...

# Keeps script-only dependencies out of the module's public imports.


# --- E. Conditional / platform imports ---

# import sys
# if sys.platform == "win32":
#     import winreg
# else:
#     import posixpath


"""
=============================================================================
4. PACKAGES — Directories as Modules
=============================================================================

A package is a directory with an __init__.py file (can be empty).

  my_project/
    __init__.py           ← makes this a package
    models/
      __init__.py
      user.py             ← defines class User
      order.py            ← defines class Order
    utils/
      __init__.py
      helpers.py          ← defines format_date()
    main.py
"""


# --- Absolute imports (preferred) ---
# Always spell out the full path from the project root.

# from my_project.models.user import User
# from my_project.models.order import Order
# from my_project.utils.helpers import format_date

# Pros: unambiguous, works from anywhere
# Cons: can be long


# --- Relative imports (within a package) ---
# Use dots to refer to the current/parent package.

# Inside order.py:
# from .user import User              # . = same package (models/)
# from ..utils.helpers import format_date   # .. = parent package (my_project/)

# .   = current package
# ..  = parent package
# ... = grandparent package

# Relative imports ONLY work inside packages (files with __init__.py).
# They do NOT work in scripts run directly with: python my_file.py


# --- __init__.py — the package initializer ---
# Runs when the package is first imported. Use it to expose a clean API:

# my_project/models/__init__.py
# from .user import User
# from .order import Order

# Now callers can do:
# from my_project.models import User, Order
# instead of:
# from my_project.models.user import User


"""
=============================================================================
5. CIRCULAR IMPORTS — The #1 Import Gotcha
=============================================================================

Circular imports happen when two modules import each other.
"""


# --- The problem ---

# customer.py
# from order import Order           ← triggers loading order.py
#
# class Customer:
#     def get_orders(self):
#         return Order.find_by_customer(self.id)

# order.py
# from customer import Customer     ← triggers loading customer.py
#                                      but customer.py is still loading!
#                                      → ImportError or AttributeError
#
# class Order:
#     def get_customer(self):
#         return Customer.find(self.id)


# --- Fix 1: Deferred import (most common) ---

class Order:
    def __init__(self, customer_id):
        self.customer_id = customer_id

    def get_customer(self):
        from types import SimpleNamespace  # stand-in for: from customer import Customer
        return SimpleNamespace(id=self.customer_id)


# --- Fix 2: Import the module, not the name ---

# Instead of:  from customer import Customer
# Do:          import customer
#
# class Order:
#     def get_customer(self):
#         return customer.Customer.find(self.id)
#
# This works because by the time get_customer() is called,
# customer.py has finished loading.


# --- Fix 3: Restructure (best long-term solution) ---
# Move shared code to a third module that both can import.
#
# models/base.py      ← shared base classes / interfaces
# models/customer.py  ← imports from base
# models/order.py     ← imports from base


# --- Fix 4: TYPE_CHECKING for type hints only ---
#
# from __future__ import annotations    ← must be at top of file
# from typing import TYPE_CHECKING
#
# if TYPE_CHECKING:
#     from datetime import datetime      ← only imported by type checker, not at runtime
#
# class Event:
#     def __init__(self, name: str, when: "datetime"):
#         self.name = name
#         self.when = when
#
# This lets you use type hints without triggering circular imports at runtime.

class Event:
    """Demo class — in real code, use TYPE_CHECKING as shown above."""
    def __init__(self, name: str, when=None):
        self.name = name
        self.when = when


"""
=============================================================================
6. HOW sys.path WORKS — Where Python Looks for Modules
=============================================================================

When you write `import foo`, Python searches these locations in order:
  1. sys.modules cache (already loaded?)
  2. Built-in modules (sys, os, etc.)
  3. Directories in sys.path:
     - Directory of the script being run
     - PYTHONPATH environment variable entries
     - Standard library directories
     - site-packages (pip-installed packages)
"""

print("\n--- sys.path (where Python searches for modules) ---")
for i, path in enumerate(sys.path[:5]):
    print(f"  {i}: {path}")
print("  ...")


"""
=============================================================================
7. IMPORT BEST PRACTICES
=============================================================================

1. Put imports at the TOP of the file (PEP 8)
   - Standard library → third-party → local, separated by blank lines

2. Prefer absolute imports
   - `from myapp.models import User` over `from .models import User`
   - Absolute is clearer and works from any context

3. Never use `from module import *` in production code
   - Pollutes namespace, hides dependencies, causes name collisions

4. One import per line (for clarity and better git diffs)
   
   # Good:
   from os import path
   from os import listdir
   
   # Also fine (multiple names from same module):
   from os import path, listdir
   
   # Bad:
   import os, sys, json   ← harder to read, worse diffs

5. Use deferred imports ONLY when needed
   - Circular import resolution
   - Heavy optional dependencies
   - NOT as a general practice (makes dependencies harder to find)

6. Use TYPE_CHECKING for type-hint-only imports
   - Avoids circular imports for annotations
   - Zero runtime cost

7. Don't import things you don't use
   - Linters (flake8, ruff) will flag unused imports


=============================================================================
COMPARISON: Java vs Python Imports
=============================================================================

| Feature                | Java                              | Python                          |
|------------------------|-----------------------------------|---------------------------------|
| When it runs           | Compile time (just a hint)        | Runtime (executes module code)  |
| Code execution         | No code runs on import            | Module code runs on first import|
| Caching                | N/A (compile-time)                | sys.modules (import once)       |
| Circular imports       | Handled by compiler               | Runtime error — must fix        |
| Wildcard import        | import java.util.*                | from module import * (avoid!)   |
| Where allowed          | Top of file only                  | Anywhere (top recommended)      |
| Package marker         | Directory = package               | __init__.py required (or namespace pkg)|
| Access control         | public/private controls visibility| Everything importable by default |
| Relative imports       | N/A                               | from .sibling import Name       |


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. import is a RUNTIME statement — it finds, executes, and caches modules
2. Modules execute ONCE and are cached in sys.modules
3. Put imports at the top (stdlib → third-party → local)
4. Use deferred imports for circular dependencies or heavy optional libs
5. from module import * is banned in production code
6. Circular imports are a code smell — restructure if possible
7. TYPE_CHECKING + from __future__ import annotations for type-hint-only imports
"""


if __name__ == "__main__":
    print("=== Module 0.6: Python's Import System ===\n")

    print("--- What happens on import ---")
    print(f"sys.modules has {len(sys.modules)} cached modules")
    print(f"'json' cached? {'json' in sys.modules}")
    import json
    print(f"After 'import json': cached? {'json' in sys.modules}")

    print("\n--- Import styles ---")
    print(f"os.getcwd(): {os.getcwd()}")
    print(f"datetime.now(): {datetime.now()}")
    print(f"defaultdict: {defaultdict(int)}")

    print("\n--- Deferred import demo ---")
    print(f"export_report: {export_report([{'a': 1}, {'a': 2}])[:50]}...")

    print("\n--- sys.path (first 5 entries) ---")
    for i, p in enumerate(sys.path[:5]):
        print(f"  {i}: {p}")

    print("\n--- Circular import fix: deferred import ---")
    order = Order(42)
    print(f"order.get_customer(): {order.get_customer()}")

    print("\n--- TYPE_CHECKING demo ---")
    e = Event("launch", None)
    print(f"Event: {e.name}, type hint works but no runtime import of datetime")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Language Reference: The import system -- packages, submodules,
#   finders/loaders, and sys.modules caching
#   https://docs.python.org/3/reference/import.html
# - Python Tutorial: Modules -- the module search path, __name__, and
#   package layout
#   https://docs.python.org/3/tutorial/modules.html
# - PEP 328 -- absolute vs explicit relative imports
#   https://peps.python.org/pep-0328/
# =============================================================================
