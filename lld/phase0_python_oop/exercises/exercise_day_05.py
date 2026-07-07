"""
Module 0.5: Python Idioms That Replace Patterns
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the `yield` keyword turn a function into?
# A) A coroutine
# B) A generator X
# C) A closure
# D) An async function

# Q2: What is __init_subclass__ used for?
# A) Initializing subclass instances
# B) Running code when a subclass is defined (registration/validation) 
# C) Creating abstract methods
# D) Overriding the parent constructor

# Q3: How does __new__ differ from __init__?
# A) __new__ creates the instance, __init__ initializes it X
# B) They are the same
# C) __init__ creates the instance, __new__ initializes it
# D) __new__ is only for metaclasses

# Q4: Which pattern does Python's `with` statement most closely replace?
# A) Strategy Pattern
# B) Observer Pattern
# C) Template Method Pattern (for resource management) x
# D) Factory Pattern

# Q5: What does __slots__ do?
# A) Limits which attributes an instance can have, saving memory x
# B) Creates time slots for method execution
# C) Defines available methods
# D) Restricts inheritance

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — yield creates a generator (lazy iterator)
# Q2: B — __init_subclass__ hooks into subclass creation for registration
# Q3: A — __new__ allocates memory, __init__ sets attributes
# Q4: C — Context managers replace template method for resource cleanup
# Q5: A — __slots__ restricts attributes and saves memory


# ============================================================================
# EXERCISE 1: Generators Replacing Iterator Pattern
# ============================================================================
# Task: Create a BinaryTree with in-order traversal using:
#   Way 1: Iterator pattern (class with __iter__ and __next__)
#   Way 2: Generator (yield)
# Compare the complexity of both approaches

# --- YOUR CODE HERE ---


class TreeNode:
	def __init__(self, val, left=None, right=None):
		self.val = val
		self.left = left
		self.right = right

class BinaryTreeIterator:
	def __init__(self, root):
		self._stack = []
		self._push_left(root)

	def _push_left(self, node):
		while node:
			self._stack.append(node)
			node = node.left

	def __iter__(self):
		return self

	def __next__(self):
		if not self._stack:
			raise StopIteration
		node = self._stack.pop()
		self._push_left(node.right)
		return node.val

class BinaryTreeClassBased:
	def __init__(self, root):
		self.root = root

	def __iter__(self):
		return BinaryTreeIterator(self.root)


def inorder(node):
	if node:
		yield from inorder(node.left)
		yield node.val
		yield from inorder(node.right)

class BinaryTreeGenerator:
	def __init__(self, root):
		self.root = root

	def __iter__(self):
		return inorder(self.root)


root = TreeNode(4,TreeNode(2,TreeNode(1),TreeNode(3)),TreeNode(6,TreeNode(5),TreeNode(7)))
tree1 = BinaryTreeClassBased(root)
for val in tree1:
	print(val)
print("over")
tree2 = BinaryTreeGenerator(root)
for val in tree2:
    print(val)


# ============================================================================
# SOLUTION 1
# ============================================================================

class TreeNode:
    def __init__(self, value, left=None, right=None):
        self.value = value
        self.left = left
        self.right = right

    def __iter__(self):
        """Make a single node iterable: iter(node) yields the node itself. So deque(root) works like deque([root])."""
        yield self


class BinaryTreeIterator:
    def __init__(self, root):
        self._stack = []
        self._push_left(root)

    def _push_left(self, node):
        while node:
            self._stack.append(node)
            node = node.left

    def __iter__(self):
        return self

    def __next__(self):
        if not self._stack:
            raise StopIteration
        node = self._stack.pop()
        self._push_left(node.right)
        return node.value


class BinaryTreeClassBased:
    def __init__(self, root):
        self._root = root

    def __iter__(self):
        return BinaryTreeIterator(self._root)


def inorder_generator(node):
    # Pattern: recurse on ONE NODE → delegate to left, yield self, delegate to right.
    # The "unit" of recursion is the node; call stack = implicit stack for DFS.
    if node:
        yield from inorder_generator(node.left)
        yield node.value
        yield from inorder_generator(node.right)


class BinaryTreeGenerator:
    def __init__(self, root):
        self._root = root

    def __iter__(self):
        return inorder_generator(self._root)


# ============================================================================
# EXERCISE 2: Context Managers Replacing Template Method
# ============================================================================
# Task: Create a DatabaseTransaction context manager that:
#   - Connects to a mock DB on __enter__
#   - Commits on success, rolls back on exception
#   - Always closes the connection
# Also implement using contextlib.contextmanager decorator

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
from contextlib import contextmanager
from typing import Any


class DatabaseTransaction:
    def __init__(self, db_name):
        self._db_name = db_name
        self._connected = False

    def __enter__(self):
        print(f"Connecting to {self._db_name}...")
        self._connected = True
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            print(f"Rolling back due to: {exc_val}")
        else:
            print("Committing transaction")
        print(f"Closing connection to {self._db_name}")
        self._connected = False
        return False

    def execute(self, query):
        if not self._connected:
            raise RuntimeError("Not connected")
        print(f"Executing: {query}")


# Usage: instantiate with a db name, then use the instance in 'with'.
#   with DatabaseTransaction("mydb") as db:
#       db.execute("SELECT * FROM users")
# Wrong: with DatabaseTransaction as db  ← DatabaseTransaction is the class; you must call it.


# --- Using @contextmanager: reuse DatabaseTransaction, don't redefine execute ---
# The function-based context manager can delegate to the class and yield the same object.

@contextmanager
def db_transaction(db_name):
    """Thin wrapper: uses DatabaseTransaction so we don't duplicate connect/commit/rollback/execute."""
    with DatabaseTransaction(db_name) as db:
        yield db


# Usage (same db with .execute() as the class-based version):
#   with db_transaction("mydb") as db:
#       db.execute("SELECT * FROM users")


# ============================================================================
# EXERCISE 3: __init_subclass__ for Plugin Registration
# ============================================================================
# Task: Create a plugin system where:
#   - Base class Plugin uses __init_subclass__ to auto-register subclasses
#   - Each plugin has a name class attribute
#   - Plugin.get_plugin(name) returns the right subclass
#   - No manual registration needed

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class Plugin:
    _registry = {}

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if hasattr(cls, "name"):
            Plugin._registry[cls.name] = cls

    @classmethod
    def get_plugin(cls, name):
        plugin_cls = cls._registry.get(name)
        if not plugin_cls:
            raise ValueError(f"Unknown plugin: {name}")
        return plugin_cls()

    @classmethod
    def list_plugins(cls):
        return list(cls._registry.keys())

    def execute(self):
        raise NotImplementedError


class JSONPlugin(Plugin):
    name = "json"

    def execute(self):
        return "Processing JSON data"


class XMLPlugin(Plugin):
    name = "xml"

    def execute(self):
        return "Processing XML data"


class CSVPlugin(Plugin):
    name = "csv"

    def execute(self):
        return "Processing CSV data"


# ============================================================================
# EXERCISE 4: __new__ for Singleton & Flyweight
# ============================================================================
# Task: Implement a ConnectionPool singleton using __new__
#   - Only one instance should ever exist
#   - Subsequent calls return the same instance
#   - Verify with `is` operator

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 4
# ============================================================================

class ConnectionPool:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, max_connections=10):
        if self._initialized:
            return
        self._max_connections = max_connections
        self._connections = []
        self._initialized = True

    def __repr__(self):
        return f"ConnectionPool(max={self._max_connections}, active={len(self._connections)})"


# ============================================================================
# EXERCISE 5: __slots__ for Memory Efficiency
# ============================================================================
# Task: Create a Point class with __slots__ and compare memory usage
#   - PointRegular(x, y) without slots
#   - PointSlotted(x, y) with __slots__
#   - Create 100000 instances of each and compare memory

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 5
# ============================================================================
import sys


class PointRegular:
    def __init__(self, x, y):
        self.x = x
        self.y = y


class PointSlotted:
    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y


# ============================================================================
# EXERCISE 6: Level-Order (BFS) Tree Traversal — Iterator and Generators
# ============================================================================
# Task: Implement level-order (BFS) in three ways (keep all):
#   Way 1: Iterator (class with __iter__ and __next__), queue in instance state
#   Way 2: Iterative generator level_order(root) — explicit queue, no recursion
#   Way 3: Recursive generator (like inorder_generator) — recurse on levels, yield_from
#   - Assume nodes have .value, .left, .right (same TreeNode as Exercise 1)

# --- YOUR CODE HERE ---


from collections import deque
class TreeNode:
    def __init__(self, value, left=None, right=None):
        self.value = value
        self.left = left
        self.right = right

class BinaryTreeLevelIterator:
	def __init__(self, root):
		self.deque = deque()
		self.deque.append(root)

	def __iter__(self):
		return self

	def __next__(self):
		if(len(self.deque) == 0):
			raise StopIteration
		node = self.deque.popleft()
		if(node.left != None):
			self.deque.append(node.left)
		if(node.right != None):
			self.deque.append(node.right)
		return node.value


class BinaryTreeLevelOrder:
	def __init__(self, root):
		self.root = root

	def __iter__(self):
		return BinaryTreeLevelIterator(self.root)

root = TreeNode(4,TreeNode(2,TreeNode(1),TreeNode(3)),TreeNode(6,TreeNode(5),TreeNode(7)))
# tree1 = BinaryTreeLevelOrder(root)
# for val in tree1:
# 	print(val)

def levelorder(node):
	if node:
		return
	q = deque(root)
	while q:
		n = q.popleft()
		yield n.value
		if n.left:
			q.append(n.left)
		if n.right:
			q.append(n.right)

# tree1 = levelorder(root)
# for val in tree1:
# 	print(val)

def solve_level(nodes):
	if not nodes:
		return
	next_level = []
	for n in nodes:
		yield n.value
		if n.left:
			next_level.append(n.left)
		if n.right:
			next_level.append(n.right)
	yield from solve_level(next_level)
def level_order_recursive(root):
	if root is None:
		return
	return solve_level([root])

tree1 = level_order_recursive(root)
for val in tree1:
	print(val)
# ============================================================================
# SOLUTION 6
# ============================================================================
from collections import deque


class LevelOrderIterator:
    """Way 1: Iterator that yields node values in level-order (BFS). Queue in instance state."""

    def __init__(self, root):
        self._queue = deque()
        if root:
            self._queue.append(root)

    def __iter__(self):
        return self

    def __next__(self):
        if not self._queue:
            raise StopIteration
        node = self._queue.popleft()
        if node.left:
            self._queue.append(node.left)
        if node.right:
            self._queue.append(node.right)
        return node.value


class BinaryTreeLevelOrder:
    """Iterable wrapper: use 'for val in BinaryTreeLevelOrder(root)' for BFS order."""

    def __init__(self, root):
        self._root = root

    def __iter__(self):
        return LevelOrderIterator(self._root)


def level_order(root):
    """Way 2: Iterative generator. Yield node values in BFS order using a queue, no recursion."""
    if not root:
        return
    queue = deque([root])  # seed the BFS queue with the root node
    while queue:
        node = queue.popleft()
        yield node.value
        if node.left:
            queue.append(node.left)
        if node.right:
            queue.append(node.right)


# --- Way 3: Same idea as inorder_generator, but recurse on LEVELS instead of NODES ---
# Inorder:       recurse on one NODE   → yield from left, yield me, yield from right.
# Level-order:   recurse on a LIST of nodes (one level) → yield all, then yield from next level.

def level_order_level(nodes):
    """Yield values at this level, then recurse on the list of children (next level)."""
    if not nodes:
        return
    next_level = []
    for node in nodes:
        yield node.value
        if node.left:
            next_level.append(node.left)
        if node.right:
            next_level.append(node.right)
    yield from level_order_level(next_level)


def level_order_recursive(root):
    """Way 3: Level-order (BFS) in the same recursive + yield_from style as inorder_generator."""
    if not root:
        return
    yield from level_order_level([root])


# --- How to call (same tree as Exercise 1) ---
#   root = TreeNode(4, TreeNode(2, TreeNode(1), TreeNode(3)), TreeNode(6, TreeNode(5), TreeNode(7)))
#
#   Class-based (iterator):
#     tree1 = BinaryTreeLevelOrder(root)
#     for val in tree1:
#         print(val)   # 4, 2, 6, 1, 3, 5, 7
#
#   Generator (no wrapper):
#     for val in level_order(root):
#         print(val)
#
#   Recursive generator:
#     for val in level_order_recursive(root):
#         print(val)


# ============================================================================
# EXERCISE 7: Sliding Window — Class Iterator and Generator
# ============================================================================
# Task:
#   Part A: Implement a class SlidingWindow(iterable, size) that is an iterator.
#     - Each __next__ returns a tuple of `size` consecutive elements.
#     - Example: SlidingWindow([1,2,3,4,5], 3) → (1,2,3), (2,3,4), (3,4,5)
#   Part B: Implement a generator function sliding_window(iterable, size) that
#     yields the same windows using yield.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 7
# ============================================================================


class SlidingWindow:
    """Iterator that yields consecutive windows of size `size` from iterable."""

    def __init__(self, iterable, size):
        if size <= 0:
            raise ValueError("size must be positive")
        self._iterable = iter(iterable)
        self._size = size
        self._deque = deque(maxlen=size)
        self._exhausted = False
        # Fill initial window
        for _ in range(size):
            try:
                self._deque.append(next(self._iterable))
            except StopIteration:
                self._exhausted = True
                break

    def __iter__(self):
        return self

    def __next__(self):
        if self._exhausted or len(self._deque) < self._size:
            raise StopIteration
        window = tuple(self._deque)
        try:
            self._deque.append(next(self._iterable))
        except StopIteration:
            self._exhausted = True
        return window


def sliding_window(iterable, size):
    """Generator that yields consecutive windows of size `size` from iterable."""
    if size <= 0:
        raise ValueError("size must be positive")
    it = iter(iterable)
    window = deque(maxlen=size)
    for _ in range(size):
        try:
            window.append(next(it))
        except StopIteration:
            return
    yield tuple(window)
    for item in it:
        window.append(item)
        yield tuple(window)


def _verify():
    root = TreeNode(
        4,
        TreeNode(2, TreeNode(1), TreeNode(3)),
        TreeNode(6, TreeNode(5), TreeNode(7)),
    )
    # Exercise 1: in-order iterator and generator both yield sorted BST order
    assert list(BinaryTreeClassBased(root)) == [1, 2, 3, 4, 5, 6, 7]
    assert list(BinaryTreeGenerator(root)) == [1, 2, 3, 4, 5, 6, 7]
    # Exercise 6: all three level-order (BFS) variants agree
    bfs = [4, 2, 6, 1, 3, 5, 7]
    assert list(BinaryTreeLevelOrder(root)) == bfs
    assert list(level_order(root)) == bfs
    assert list(level_order_recursive(root)) == bfs
    # Exercise 2: DatabaseTransaction commits/rolls back and never suppresses exceptions
    with DatabaseTransaction("db") as db:
        assert db._connected is True
        db.execute("SELECT 1")
    assert db._connected is False
    raised = False
    try:
        with DatabaseTransaction("db"):
            raise RuntimeError("boom")
    except RuntimeError:
        raised = True
    assert raised, "DatabaseTransaction must propagate exceptions"
    # Exercise 3: __init_subclass__ auto-registration
    assert set(Plugin.list_plugins()) == {"json", "xml", "csv"}
    assert Plugin.get_plugin("json").execute() == "Processing JSON data"
    try:
        Plugin.get_plugin("nope")
        raise AssertionError("unknown plugin must raise ValueError")
    except ValueError:
        pass
    # Exercise 4: __new__ singleton
    a = ConnectionPool()
    b = ConnectionPool()
    assert a is b
    # Exercise 5: __slots__ removes per-instance __dict__
    assert not hasattr(PointSlotted(1, 2), "__dict__")
    assert hasattr(PointRegular(1, 2), "__dict__")
    # Exercise 7: sliding windows (class iterator + generator agree)
    expected = [(1, 2, 3), (2, 3, 4), (3, 4, 5)]
    assert list(SlidingWindow([1, 2, 3, 4, 5], 3)) == expected
    assert list(sliding_window([1, 2, 3, 4, 5], 3)) == expected
    assert list(sliding_window([1, 2], 3)) == []            # window bigger than input


if __name__ == "__main__":
    print("=== Exercise 1: Iterator vs Generator ===")
    root = TreeNode(
        4,
        TreeNode(2, TreeNode(1), TreeNode(3)),
        TreeNode(6, TreeNode(5), TreeNode(7)),
    )

    print("Class-based iterator:", list(BinaryTreeClassBased(root)))
    print("Generator-based:    ", list(BinaryTreeGenerator(root)))

    print("\n=== Exercise 2: Context Manager ===")
    with DatabaseTransaction("mydb") as db:
        db.execute("SELECT * FROM users")

    print()
    with db_transaction("mydb") as db:
        db.execute("SELECT 1")

    print("\n=== Exercise 3: Plugin Registry ===")
    print(f"Available plugins: {Plugin.list_plugins()}")
    for name in Plugin.list_plugins():
        plugin = Plugin.get_plugin(name)
        print(f"  {name}: {plugin.execute()}")

    print("\n=== Exercise 4: Singleton ===")
    pool1 = ConnectionPool(10)
    pool2 = ConnectionPool(20)
    print(f"Same instance? {pool1 is pool2}")
    print(f"Max connections: {pool1._max_connections}")

    print("\n=== Exercise 5: Slots Memory ===")
    regular = PointRegular(1, 2)
    slotted = PointSlotted(1, 2)
    print(f"Regular size: {sys.getsizeof(regular)} + dict {sys.getsizeof(regular.__dict__)}")
    print(f"Slotted size: {sys.getsizeof(slotted)} (no __dict__)")

    print("\n=== Exercise 6: Level-Order BFS ===")
    tree_bfs = BinaryTreeLevelOrder(root)
    print("BinaryTreeLevelOrder:", list(tree_bfs))
    print("level_order(root):   ", list(level_order(root)))
    print("level_order_recursive:", list(level_order_recursive(root)))

    print("\n=== Exercise 7: Sliding Window ===")
    print("Class-based:  ", list(SlidingWindow([1, 2, 3, 4, 5], 3)))
    print("Generator:    ", list(sliding_window([1, 2, 3, 4, 5], 3)))

    _verify()
    print("[OK] exercise_day_05.py verification passed")
