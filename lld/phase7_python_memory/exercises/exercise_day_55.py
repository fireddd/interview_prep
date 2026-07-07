"""
Exercise — Module 7: Copy Semantics and Mutability
====================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_module_7.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: After `a = [1, 2, 3]; b = a`, what is `a is b`?
    a) False — b is a copy
    b) True — b is an alias for the same list
    c) Depends on the Python version
    d) Raises an error

Q2: What does copy.copy() do with a list of lists?
    a) Creates a new outer list with new inner lists
    b) Creates a new outer list but shares the inner lists
    c) Returns the exact same object
    d) Flattens the list

Q3: What is the output of this code?
        def f(x=[]):
            x.append(1)
            return x
        print(f(), f(), f())
    a) [1] [1] [1]
    b) [1] [1, 1] [1, 1, 1]
    c) [] [] []
    d) Error

Q4: Can you modify a list inside a tuple?
    a) No, tuples are completely immutable
    b) Yes — the tuple slot is immutable but the list's contents are mutable
    c) Only if the tuple has one element
    d) Only with copy.deepcopy

Q5: Which is the most efficient way to concatenate 10,000 strings?
    a) s += chunk in a loop
    b) "".join(parts)
    c) f-strings in a loop
    d) str.format() in a loop

Q6: What happens with copy.deepcopy() on an object graph containing cycles?
    a) It raises RecursionError
    b) It handles cycles via an internal memo dict
    c) It silently drops cyclic references
    d) It converts cycles to None

Q7: What does @dataclass(frozen=True) provide?
    a) Thread-safe mutable access
    b) Immutability + hashability (can be dict key / set element)
    c) Faster attribute access
    d) Automatic JSON serialization

Answers: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b, Q6=b, Q7=b

=============================================================================
EXERCISES
=============================================================================
"""

import copy
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Exercise 1: Diagnose aliasing vs copying
# ---------------------------------------------------------------------------

def classify_independence(original, candidate) -> str:
    """TODO: Determine the relationship between original and candidate.

    Return one of:
        "alias"        — candidate IS original (same object)
        "shallow_copy" — candidate is a different object, but inner
                         mutable elements are shared with original
        "deep_copy"    — candidate is fully independent (no shared
                         mutable sub-objects)

    Assume original is a list of lists (e.g., [[1,2],[3,4]]).
    Use 'is' checks and id() to determine the relationship.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Implement safe_copy that picks the right strategy
# ---------------------------------------------------------------------------

def safe_copy(obj):
    """TODO: Return a copy of obj using the cheapest sufficient strategy.

    Rules:
      - If obj is immutable (int, float, str, tuple of only immutables,
        frozenset, bytes, bool, NoneType), return obj itself (no copy needed).
      - If obj is a list/set/dict whose elements are ALL immutable,
        return a shallow copy.
      - Otherwise, return a deep copy.

    Hint: Write a helper is_deeply_immutable(x) that recursively checks.
    """
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Fix the mutable default argument bugs
# ---------------------------------------------------------------------------

class BuggyLogger:
    """This class has TWO mutable-default-argument bugs. Find and fix them.

    Bug 1: The entries list is shared across all instances.
    Bug 2: The tags set is shared across all calls to log().
    """

    def __init__(self, name: str, entries=[]):
        self.name = name
        self.entries = entries

    def log(self, message: str, tags=set()):
        tags.add(self.name)
        self.entries.append({"message": message, "tags": tags})

    def get_entries(self):
        return self.entries


# ---------------------------------------------------------------------------
# Exercise 4: Implement a frozen configuration object
# ---------------------------------------------------------------------------

@dataclass
class AppConfig:
    """TODO: Convert this to a FROZEN dataclass so that:
    1. Instances are immutable (assignment raises error)
    2. Instances can be used as dict keys / set elements
    3. The defaults list must use field(default_factory=...) since
       frozen dataclasses don't allow mutable defaults.

    Add a method `with_override(**kwargs)` that returns a NEW AppConfig
    with the specified fields changed (since the original is frozen).
    """
    host: str = "localhost"
    port: int = 8080
    debug: bool = False
    allowed_origins: tuple = ("http://localhost",)


# ---------------------------------------------------------------------------
# Exercise 5: Deep clone a graph with shared nodes
# ---------------------------------------------------------------------------

class GraphNode:
    def __init__(self, name: str):
        self.name = name
        self.neighbors: list["GraphNode"] = []

    def __repr__(self):
        neighbor_names = [n.name for n in self.neighbors]
        return f"GraphNode({self.name!r}, neighbors={neighbor_names})"


def clone_graph(root: GraphNode) -> GraphNode:
    """TODO: Create a deep copy of a graph starting from root.

    - Every node in the clone must be a NEW GraphNode object.
    - The neighbor relationships must be preserved (but pointing to clones).
    - Handle cycles (a node can be its own neighbor, or A→B→A).
    - Do NOT use copy.deepcopy(). Implement manually using a visited dict
      mapping id(original_node) → cloned_node.
    """
    pass


# =============================================================================
# SOLUTIONS
# =============================================================================


def classify_independence_solution(original, candidate) -> str:
    if original is candidate:
        return "alias"

    has_shared_mutable = False
    for i in range(len(original)):
        if isinstance(original[i], (list, dict, set, bytearray)):
            if original[i] is candidate[i]:
                has_shared_mutable = True
                break

    if has_shared_mutable:
        return "shallow_copy"
    return "deep_copy"


def _is_deeply_immutable(x) -> bool:
    if isinstance(x, (int, float, str, bytes, bool, type(None))):
        return True
    if isinstance(x, tuple):
        return all(_is_deeply_immutable(item) for item in x)
    if isinstance(x, frozenset):
        return all(_is_deeply_immutable(item) for item in x)
    return False


def safe_copy_solution(obj):
    if _is_deeply_immutable(obj):
        return obj

    if isinstance(obj, (list, set, dict)):
        elements = []
        if isinstance(obj, dict):
            elements = list(obj.values())
        elif isinstance(obj, (list, set)):
            elements = list(obj)

        if all(_is_deeply_immutable(e) for e in elements):
            return copy.copy(obj)

    return copy.deepcopy(obj)


class FixedLogger:
    def __init__(self, name: str, entries=None):
        self.name = name
        self.entries = entries if entries is not None else []

    def log(self, message: str, tags=None):
        if tags is None:
            tags = set()
        tags.add(self.name)
        self.entries.append({"message": message, "tags": tags})

    def get_entries(self):
        return self.entries


@dataclass(frozen=True)
class AppConfigSolution:
    host: str = "localhost"
    port: int = 8080
    debug: bool = False
    allowed_origins: tuple = ("http://localhost",)

    def with_override(self, **kwargs) -> "AppConfigSolution":
        current = {
            "host": self.host,
            "port": self.port,
            "debug": self.debug,
            "allowed_origins": self.allowed_origins,
        }
        current.update(kwargs)
        return AppConfigSolution(**current)


def clone_graph_solution(root: GraphNode) -> GraphNode:
    visited: dict[int, GraphNode] = {}

    def _clone(node: GraphNode) -> GraphNode:
        if id(node) in visited:
            return visited[id(node)]

        cloned = GraphNode(node.name)
        visited[id(node)] = cloned

        for neighbor in node.neighbors:
            cloned.neighbors.append(_clone(neighbor))

        return cloned

    return _clone(root)


# =============================================================================
# MAIN — Run Solutions
# =============================================================================

def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: classify alias vs shallow vs deep ---
    original = [[1, 2], [3, 4]]
    assert classify_independence_solution(original, original) == "alias"
    assert classify_independence_solution(original, copy.copy(original)) == "shallow_copy"
    assert classify_independence_solution(original, copy.deepcopy(original)) == "deep_copy"

    # --- Exercise 2: safe_copy picks the cheapest sufficient strategy ---
    assert safe_copy_solution(42) is 42, "immutable int returned as-is"
    t = (1, 2, 3)
    assert safe_copy_solution(t) is t, "tuple of immutables returned as-is"
    lst = [1, 2, 3]
    sc = safe_copy_solution(lst)
    assert sc is not lst and sc == lst, "list of immutables -> shallow copy"
    nested = [[1], [2]]
    dc = safe_copy_solution(nested)
    assert dc is not nested and dc[0] is not nested[0], "nested list -> deep copy"

    # --- Exercise 3: fixed logger gives each instance independent state ---
    f1, f2 = FixedLogger("a"), FixedLogger("b")
    f1.log("x")
    assert f1.entries is not f2.entries, "entries must not be shared"
    assert len(f2.entries) == 0
    assert f1.entries[0]["tags"] == {"a"}

    # --- Exercise 4: frozen dataclass is immutable, hashable, copy-on-write ---
    cfg = AppConfigSolution(host="h", port=1)
    try:
        cfg.port = 2
        assert False, "frozen dataclass assignment must raise"
    except AttributeError:
        pass
    assert hash(cfg) == hash(AppConfigSolution(host="h", port=1))
    cfg2 = cfg.with_override(port=9)
    assert cfg2.port == 9 and cfg.port == 1, "override returns a new, changed config"

    # --- Exercise 5: manual graph clone is independent and cycle-safe ---
    a, b = GraphNode("A"), GraphNode("B")
    a.neighbors = [b]
    b.neighbors = [a]  # cycle A <-> B
    ca = clone_graph_solution(a)
    assert ca is not a
    assert ca.neighbors[0] is not b, "cloned neighbor is a new object"
    assert ca.neighbors[0].neighbors[0] is ca, "cycle preserved among clones"


if __name__ == "__main__":
    print("=" * 70)
    print("Exercise Module 7 — Solutions")
    print("=" * 70)

    # --- Exercise 1: Classify independence ---
    print("\n--- Exercise 1: Classify Independence ---")
    original = [[1, 2], [3, 4]]

    alias = original
    shallow = copy.copy(original)
    deep = copy.deepcopy(original)

    print(f"  alias:   {classify_independence_solution(original, alias)}")
    print(f"  shallow: {classify_independence_solution(original, shallow)}")
    print(f"  deep:    {classify_independence_solution(original, deep)}")

    # --- Exercise 2: Safe copy ---
    print("\n--- Exercise 2: Safe Copy ---")
    test_cases = [
        (42, "int"),
        ("hello", "str"),
        ((1, 2, 3), "tuple of ints"),
        ([1, 2, 3], "list of ints"),
        ([[1], [2]], "list of lists"),
        ({"a": 1, "b": 2}, "dict of str→int"),
        ({"a": [1, 2]}, "dict with mutable value"),
    ]

    for obj, label in test_cases:
        result = safe_copy_solution(obj)
        if isinstance(obj, (int, float, str, bytes, bool, type(None), tuple, frozenset)):
            relationship = "returned as-is" if result is obj else "copied"
        elif isinstance(obj, (list, dict, set)):
            is_same = result is obj
            if is_same:
                relationship = "alias (immutable path)"
            else:
                has_deep = False
                if isinstance(obj, list):
                    for i, el in enumerate(obj):
                        if isinstance(el, (list, dict, set)) and el is not result[i]:
                            has_deep = True
                            break
                elif isinstance(obj, dict):
                    for k in obj:
                        v = obj[k]
                        if isinstance(v, (list, dict, set)) and v is not result[k]:
                            has_deep = True
                            break
                relationship = "deep copy" if has_deep else "shallow copy"
        else:
            relationship = "copied"
        print(f"  {label:30s} → {relationship}")

    # --- Exercise 3: Fix mutable default bugs ---
    print("\n--- Exercise 3: Fixed Logger ---")
    print("  Demonstrating the BUG first:")
    buggy1 = BuggyLogger("svc_a")
    buggy2 = BuggyLogger("svc_b")
    buggy1.log("started")
    buggy2.log("ready")
    print(f"    buggy1.entries: {buggy1.get_entries()}")
    print(f"    buggy2.entries: {buggy2.get_entries()}")
    print(f"    Same list? {buggy1.entries is buggy2.entries}  ← BUG!")

    print("\n  Now the FIXED version:")
    fixed1 = FixedLogger("svc_a")
    fixed2 = FixedLogger("svc_b")
    fixed1.log("started")
    fixed2.log("ready")
    print(f"    fixed1.entries: {fixed1.get_entries()}")
    print(f"    fixed2.entries: {fixed2.get_entries()}")
    print(f"    Same list? {fixed1.entries is fixed2.entries}  ← FIXED!")

    # --- Exercise 4: Frozen config ---
    print("\n--- Exercise 4: Frozen AppConfig ---")
    config = AppConfigSolution(host="api.example.com", port=443, debug=False)
    print(f"  config: {config}")
    print(f"  hash(config): {hash(config)}")

    try:
        config.port = 9999
    except AttributeError as e:
        print(f"  config.port = 9999 → {type(e).__name__}")

    new_config = config.with_override(debug=True, port=8443)
    print(f"  new_config: {new_config}")
    print(f"  original unchanged: {config}")

    config_set = {config, new_config, AppConfigSolution(host="api.example.com", port=443)}
    print(f"  Set of configs (deduped): {len(config_set)} unique")

    # --- Exercise 5: Graph clone ---
    print("\n--- Exercise 5: Graph Clone ---")
    a = GraphNode("A")
    b = GraphNode("B")
    c = GraphNode("C")
    a.neighbors = [b, c]
    b.neighbors = [c, a]
    c.neighbors = [a]

    print(f"  Original: {a}")
    cloned_a = clone_graph_solution(a)
    print(f"  Cloned:   {cloned_a}")

    print(f"  a is cloned_a: {a is cloned_a}")
    print(f"  a.neighbors[0].name: {a.neighbors[0].name}")
    print(f"  cloned_a.neighbors[0].name: {cloned_a.neighbors[0].name}")
    print(f"  Original B is Cloned B? {a.neighbors[0] is cloned_a.neighbors[0]}")

    cloned_b = cloned_a.neighbors[0]
    cloned_b_neighbor_a = cloned_b.neighbors[1]
    print(f"  Cycle preserved: cloned B→A is cloned A? {cloned_b_neighbor_a is cloned_a}")

    a.neighbors[0].name = "B_MODIFIED"
    print(f"  After modifying original B: cloned B name = {cloned_a.neighbors[0].name}  ← independent")

    print("\n" + "=" * 70)
    print("All exercises completed.")
    print("=" * 70)

    _verify()
    print("[OK] exercise_day_55.py verification passed")
