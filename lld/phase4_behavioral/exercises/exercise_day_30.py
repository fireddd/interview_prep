"""
Module 4.7: Iterator Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: In Python, how do you make an object iterable?
# A) Inherit from list
# B) Implement __iter__ and __next__
# C) Use @iterable decorator
# D) Define a for_loop method

# Q2: What is a generator in Python?
# A) A class that generates random numbers
# B) A function that uses yield to lazily produce values
# C) A special type of list
# D) A factory method

# Q3: What does yield from do?
# A) Imports from another module
# B) Delegates to a sub-generator
# C) Stops iteration
# D) Creates a factory

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — __iter__ and __next__ make objects iterable
# Q2: B — Generators use yield for lazy evaluation
# Q3: B — yield from delegates to another iterable


# ============================================================================
# EXERCISE 1: Binary Tree In-Order Iterator
# ============================================================================
# Task: Create a BinarySearchTree that supports:
#   - insert(value)
#   - for value in tree (in-order traversal)
#   - Implement with both __iter__/__next__ AND generator
#   - Also support reverse iteration: reversed(tree)

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

class BSTNode:
    def __init__(self, value):
        self.value = value
        self.left = None
        self.right = None


class BinarySearchTree:
    def __init__(self):
        self._root = None
        self._size = 0

    def insert(self, value):
        if self._root is None:
            self._root = BSTNode(value)
        else:
            self._insert_recursive(self._root, value)
        self._size += 1

    def _insert_recursive(self, node, value):
        if value < node.value:
            if node.left is None:
                node.left = BSTNode(value)
            else:
                self._insert_recursive(node.left, value)
        else:
            if node.right is None:
                node.right = BSTNode(value)
            else:
                self._insert_recursive(node.right, value)

    def _inorder(self, node):
        if node:
            yield from self._inorder(node.left)
            yield node.value
            yield from self._inorder(node.right)

    def _reverse_inorder(self, node):
        if node:
            yield from self._reverse_inorder(node.right)
            yield node.value
            yield from self._reverse_inorder(node.left)

    def __iter__(self):
        return self._inorder(self._root)

    def __reversed__(self):
        return self._reverse_inorder(self._root)

    def __len__(self):
        return self._size

    def __contains__(self, value):
        return any(v == value for v in self)


# ============================================================================
# EXERCISE 2: Pagination Iterator
# ============================================================================
# Task: Create a PaginatedIterator that:
#   - Takes a large list and a page_size
#   - Yields one page (list of items) at a time
#   - Supports for page in paginator syntax

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Paginator:
    def __init__(self, items, page_size):
        self._items = items
        self._page_size = page_size

    def __iter__(self):
        for i in range(0, len(self._items), self._page_size):
            yield self._items[i:i + self._page_size]

    @property
    def total_pages(self):
        return (len(self._items) + self._page_size - 1) // self._page_size


# ============================================================================
# EXERCISE 3: Infinite Generators
# ============================================================================
# Task: Create generators for:
#   - fibonacci() — infinite fibonacci sequence
#   - cycle(items) — cycles through items forever
#   - take(n, iterable) — takes first n items from any iterable

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

def fibonacci():
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b


def cycle(items):
    while True:
        yield from items


def take(n, iterable):
    for i, item in enumerate(iterable):
        if i >= n:
            break
        yield item


def _verify():
    # Iterator: in-order traversal yields sorted values; reversed yields descending
    bst = BinarySearchTree()
    for v in [5, 3, 7, 1, 4, 6, 8]:
        bst.insert(v)
    assert list(bst) == [1, 3, 4, 5, 6, 7, 8]
    assert list(reversed(bst)) == [8, 7, 6, 5, 4, 3, 1]
    assert 4 in bst and 9 not in bst           # __contains__ via iteration
    assert len(bst) == 7
    assert list(bst) == [1, 3, 4, 5, 6, 7, 8]  # re-iterable (fresh generator each time)

    # Paginator: fixed-size pages, final page may be short, count is exact
    pages = list(Paginator(list(range(1, 24)), page_size=5))
    assert len(pages) == 5
    assert pages[0] == [1, 2, 3, 4, 5]
    assert pages[-1] == [21, 22, 23]
    assert Paginator(list(range(23)), 5).total_pages == 5
    assert Paginator([], 5).total_pages == 0

    # Infinite generators, bounded by take()
    assert list(take(10, fibonacci())) == [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]
    assert list(take(7, cycle(["A", "B", "C"]))) == ["A", "B", "C", "A", "B", "C", "A"]
    assert list(take(0, fibonacci())) == []


if __name__ == "__main__":
    print("=== Exercise 1: BST Iterator ===")
    bst = BinarySearchTree()
    for val in [5, 3, 7, 1, 4, 6, 8]:
        bst.insert(val)

    print(f"In-order:  {list(bst)}")
    print(f"Reversed:  {list(reversed(bst))}")
    print(f"Contains 4? {4 in bst}")
    print(f"Size: {len(bst)}")

    print("\n=== Exercise 2: Pagination ===")
    items = list(range(1, 24))
    paginator = Paginator(items, page_size=5)
    for i, page in enumerate(paginator, 1):
        print(f"  Page {i}/{paginator.total_pages}: {page}")

    print("\n=== Exercise 3: Infinite Generators ===")
    print(f"Fibonacci (first 10): {list(take(10, fibonacci()))}")
    print(f"Cycle: {list(take(7, cycle(['A', 'B', 'C'])))}")

    _verify()
    print("[OK] exercise_day_30.py verification passed")
