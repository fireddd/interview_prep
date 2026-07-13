"""
=============================================================================
MODULE 6.2: SOLID Verification Checklist
=============================================================================

GOAL: A systematic checklist to verify your LLD designs follow SOLID
      principles. Use this to review any code you write.

=============================================================================
HOW TO READ THIS FILE (and what it deliberately is NOT)
=============================================================================

This is a REVIEW tool, not a lesson — the actual teaching of each principle
lives in phase 1 (days 07–11). Here we consolidate them into (a) a human
checklist you run by eye, and (b) small "smell detector" functions.

IMPORTANT — the detectors are HEURISTICS, not proofs. Every one of them works
by reading the class's SOURCE TEXT (`inspect.getsource`) and pattern-matching
strings like `isinstance(`, `elif`, `import `, or `self.x = SomeClass()`. That
means:
  - They flag *smells* (statistical hints of a problem), not violations. A class
    with 11 methods might be perfectly cohesive; a class with 3 might not be.
  - They produce FALSE POSITIVES (a legit `isinstance` guard) and FALSE
    NEGATIVES (a DIP violation hidden behind a factory call they can't see).
  - Real SOLID conformance is a judgment call about RESPONSIBILITIES and
    CONTRACTS, which no regex can decide. Use the numbers to start a
    conversation, never to end one.

One detector has a sharper caveat worth calling out — see `verify_lsp` below,
which constructs instances via `cls.__new__(cls)` (bypassing `__init__`).

=============================================================================
1. SRP — Single Responsibility Principle
=============================================================================

CHECKLIST:
  □ Can you describe each class's purpose in ONE sentence without "and"?
  □ Does each class have only ONE reason to change?
  □ Are different concerns (DB, email, business logic) in separate classes?
  □ Is each module (file) focused on one cohesive area?
  □ Are classes under ~200 lines?

CODE SMELL DETECTOR:
"""


def check_srp(cls):
    """Automated SRP smell detector."""
    issues = []

    # Check class name
    name = cls.__name__
    broad_names = ["Manager", "Handler", "Processor", "Helper", "Utils"]
    if any(b in name for b in broad_names) and name not in broad_names:
        issues.append(f"⚠️ Class name '{name}' suggests broad responsibility")

    # Check method count
    methods = [m for m in dir(cls) if not m.startswith("_") and callable(getattr(cls, m))]
    if len(methods) > 10:
        issues.append(f"⚠️ {len(methods)} public methods — consider splitting")

    # Check import diversity (heuristic)
    import inspect
    source = inspect.getsource(cls)
    import_keywords = ["import ", "from "]
    imports = sum(1 for line in source.split("\n") if any(k in line for k in import_keywords))
    if imports > 5:
        issues.append(f"⚠️ {imports} imports — class may span too many concerns")

    return issues or ["✅ SRP looks good"]


"""
=============================================================================
2. OCP — Open/Closed Principle
=============================================================================

CHECKLIST:
  □ Can you add new behavior WITHOUT modifying existing code?
  □ Are there if/elif chains that check type or kind?
  □ Do you use polymorphism, strategy, or registry instead of conditionals?
  □ Is the class extended through new classes, not modification?

CODE SMELL DETECTOR:
"""


def check_ocp(func_or_cls):
    """Check for OCP violations in code."""
    import inspect
    issues = []

    source = inspect.getsource(func_or_cls)
    lines = source.split("\n")

    # Count type-checking patterns
    type_checks = sum(1 for l in lines if "isinstance(" in l or "type(" in l)
    if type_checks > 2:
        issues.append(f"⚠️ {type_checks} isinstance/type checks — consider polymorphism")

    # Count if/elif chains
    elif_count = sum(1 for l in lines if "elif" in l)
    if elif_count > 3:
        issues.append(f"⚠️ {elif_count} elif branches — consider strategy/registry pattern")

    return issues or ["✅ OCP looks good"]


"""
=============================================================================
3. LSP — Liskov Substitution Principle
=============================================================================

CHECKLIST:
  □ Do all subclass tests pass when run against the base class contract?
  □ Do subclasses strengthen postconditions (not weaken)?
  □ Do subclasses weaken preconditions (not strengthen)?
  □ No raise NotImplementedError in inherited methods?
  □ No no-op (pass) implementations of inherited methods?
  □ Can you substitute any subclass for the parent without breakage?

LSP TEST HELPER:
"""


def verify_lsp(base_class, subclasses, test_fn):
    """
    Run the SAME test function against all subclasses.
    If any fails, LSP is violated.

    Usage:
        verify_lsp(Shape, [Circle, Rectangle],
                   lambda shape: shape.area() >= 0)
    """
    results = {}
    for cls in [base_class] + subclasses:
        try:
            # CAVEAT: `cls.__new__(cls)` allocates the object but SKIPS __init__,
            # so `instance` has NONE of the attributes __init__ would set. We do
            # this so the helper works without knowing each subclass's constructor
            # signature — but it means `test_fn` must only exercise behavior that
            # doesn't depend on initialized instance state (e.g. a pure method, or
            # a contract like `area() >= 0` on a class that reads no __init__ attrs).
            # For classes whose invariants live in __init__, construct real
            # instances (or fixtures) and pass them in instead.
            instance = cls.__new__(cls)
            test_fn(instance)
            results[cls.__name__] = "✅ Pass"
        except Exception as e:
            results[cls.__name__] = f"❌ Fail: {e}"
    return results


"""
=============================================================================
4. ISP — Interface Segregation Principle
=============================================================================

CHECKLIST:
  □ Do all implementations use ALL methods of their interface?
  □ Are there any pass/no-op implementations?
  □ Are interfaces small (3-5 methods max)?
  □ Can each client type be served by a smaller interface?
  □ Are Protocol types used for structural typing?

ISP DETECTOR:
"""

import inspect


def check_isp(cls, interface_cls):
    """Check if class properly uses all methods from its interface."""
    issues = []

    # Get abstract methods from interface
    interface_methods = {
        name for name, method in inspect.getmembers(interface_cls)
        if not name.startswith("_") and callable(method)
    }

    # Check for no-op implementations
    for method_name in interface_methods:
        if hasattr(cls, method_name):
            method = getattr(cls, method_name)
            try:
                source = inspect.getsource(method)
                if source.strip().endswith("pass") or "raise NotImplementedError" in source:
                    issues.append(f"⚠️ {cls.__name__}.{method_name}() is a no-op — ISP violation")
            except (TypeError, OSError):
                pass

    return issues or ["✅ ISP looks good"]


"""
=============================================================================
5. DIP — Dependency Inversion Principle
=============================================================================

CHECKLIST:
  □ Are dependencies injected through __init__ (not created inside)?
  □ Do high-level modules depend on abstractions (Protocol/ABC)?
  □ Can you test the class by injecting fakes/mocks?
  □ Is there NO direct import of concrete implementations in business logic?
  □ Are abstractions defined in the high-level module's package?

DIP DETECTOR:
"""


def check_dip(cls):
    """Check for DIP violations."""
    issues = []

    try:
        source = inspect.getsource(cls.__init__)
        lines = source.split("\n")

        # Check for direct instantiation in __init__
        for line in lines:
            stripped = line.strip()
            # Look for self.xxx = SomeClass() pattern
            if "self." in stripped and "(" in stripped and "=" in stripped:
                # Check if right side creates a new object (not a parameter)
                parts = stripped.split("=", 1)
                if len(parts) == 2:
                    rhs = parts[1].strip()
                    if rhs[0].isupper() and "(" in rhs and rhs not in ["None", "True", "False"]:
                        # Likely creating a concrete dependency
                        if "self" not in rhs and any(c.isupper() for c in rhs.split("(")[0]):
                            issues.append(f"⚠️ Possible DIP violation: {stripped}")
    except (TypeError, OSError):
        pass

    return issues or ["✅ DIP looks good"]


"""
=============================================================================
6. COMPLETE REVIEW CHECKLIST
=============================================================================
"""


def full_solid_review(cls):
    """Run all SOLID checks on a class."""
    print(f"\n{'=' * 60}")
    print(f"  SOLID Review: {cls.__name__}")
    print(f"{'=' * 60}")

    print("\n  📋 SRP (Single Responsibility):")
    for issue in check_srp(cls):
        print(f"    {issue}")

    print("\n  📋 OCP (Open/Closed):")
    for issue in check_ocp(cls):
        print(f"    {issue}")

    print("\n  📋 DIP (Dependency Inversion):")
    for issue in check_dip(cls):
        print(f"    {issue}")


"""
=============================================================================
7. DESIGN REVIEW QUESTIONS
=============================================================================

For each class in your design, ask:

  1. NAMING:    Does the name clearly describe what it does?
  2. SIZE:      Is it under 200 lines? Under 10 public methods?
  3. COHESION:  Do all methods use the same instance variables?
  4. COUPLING:  Can you test it in isolation?
  5. EXTENSION: Can new features be added without modification?
  6. CONTRACTS: Do subclasses honor the parent's contract?
  7. INTERFACES: Do clients only see what they need?
  8. INJECTION: Are dependencies passed in, not created?

For each design pattern used, ask:

  1. NECESSITY: Does the pattern solve a real problem here?
  2. SIMPLICITY: Could a simpler approach work (function, dict)?
  3. OVERENGINEERING: Am I adding abstraction for future needs that may never come?
  4. READABILITY: Would another developer understand this in 5 minutes?


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. SOLID is a set of GUIDELINES, not absolute rules
2. Use the checklist during code review, not just at design time
3. Automated smell detectors catch obvious issues
4. The best test for LSP: run parent's tests on all subclasses
5. Prefer simple solutions — only add patterns when complexity demands it
6. Review question: "If I need to add X, how many files do I change?"
   (Ideally: 1-2 files, not 10)
"""


# --- Example classes for demo ---

class GoodService:
    """Well-designed service following SOLID."""
    def __init__(self, repository, notifier):
        self._repo = repository
        self._notifier = notifier

    def process(self, data):
        self._repo.save(data)
        self._notifier.notify(data)


class BadManagerClass:
    """Violates multiple SOLID principles."""
    def __init__(self):
        self._db = {}  # creates own dependency
        self._cache = []

    def save_user(self, user): pass
    def delete_user(self, uid): pass
    def find_user(self, uid): pass
    def send_email(self, to, msg): pass
    def generate_report(self): pass
    def calculate_stats(self): pass
    def export_csv(self): pass
    def import_data(self, data): pass
    def validate_input(self, data): pass
    def log_action(self, action): pass
    def cache_result(self, key, val): pass


if __name__ == "__main__":
    print("=== SOLID Review Demo ===")

    full_solid_review(GoodService)
    full_solid_review(BadManagerClass)

    print(f"\n{'=' * 60}")
    print("  Use these checks when reviewing your LLD designs!")
    print(f"{'=' * 60}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia -- SOLID: concise definitions of all five principles for
#   quick design review
#   https://en.wikipedia.org/wiki/SOLID
# - Robert C. Martin -- "Design Principles and Design Patterns" (PDF):
#   the original SOLID essay
#   https://web.archive.org/web/20150906155800/http://www.objectmentor.com/resources/articles/Principles_and_Patterns.pdf
# - Martin Fowler -- "Inversion of Control Containers and the
#   Dependency Injection pattern": DIP in practice
#   https://martinfowler.com/articles/injection.html
# =============================================================================
