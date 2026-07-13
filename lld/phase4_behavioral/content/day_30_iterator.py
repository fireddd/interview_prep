"""
=============================================================================
MODULE 4.7: Iterator Pattern
=============================================================================

INTENT: Provide a way to access elements of an aggregate object sequentially
        without exposing its underlying representation.

PYTHON INSIGHT: Python has the Iterator pattern BUILT IN via the iteration
                protocol (__iter__, __next__) and generators (yield).
                You rarely need to implement the GoF pattern explicitly.

=============================================================================
1. PYTHON'S ITERATION PROTOCOL
=============================================================================

An object is iterable if it has __iter__() returning an iterator.
An iterator has __next__() that returns the next value or raises StopIteration.
"""


class CountUp:
    """Custom iterable: counts from start to end."""
    def __init__(self, start, end):
        self._start = start
        self._end = end

    def __iter__(self):
        """Return an iterator object."""
        return CountUpIterator(self._start, self._end)


class CountUpIterator:
    """The iterator: tracks current position."""
    def __init__(self, current, end):
        self._current = current
        self._end = end

    def __iter__(self):
        return self

    def __next__(self):
        if self._current > self._end:
            raise StopIteration
        value = self._current
        self._current += 1
        return value


# for n in CountUp(1, 5): print(n)  → 1, 2, 3, 4, 5


"""
=============================================================================
1b. ITERABLE vs ITERATOR — THE DISTINCTION THAT TRIPS EVERYONE
=============================================================================

THE INTERVIEW TRAP: "what's the difference between an iterable and an
iterator?" People blur them because a `for` loop hides the machinery. But the
two classes above are DELIBERATELY the two halves, and telling them apart
explains a bug you WILL hit: "why did my loop run empty the second time?"

WHAT THE PROTOCOL ACTUALLY SAYS —

  ITERABLE  = "I can PRODUCE an iterator on demand." It implements `__iter__`,
              and each call returns a FRESH iterator. It does NOT have
              `__next__`. It is the COLLECTION — a reusable source.

  ITERATOR  = "I am the one-time cursor walking a sequence." It implements
              `__next__` (hand me the next value or raise StopIteration) AND,
              by convention, `__iter__` that returns SELF. It holds the
              POSITION (`self._current`). Advancing it MUTATES it.

Map that onto our two classes and the design becomes obvious:

  CountUp          → ITERABLE. `__iter__` builds and returns a BRAND-NEW
                     CountUpIterator every call. It stores no cursor, only the
                     bounds. So it is RE-LOOPABLE: two `for` loops over the same
                     CountUp(1, 5) each get their own fresh cursor from 1.

  CountUpIterator  → ITERATOR. Has `__next__`, holds `self._current`, and its
                     `__iter__` returns `self` (NOT a fresh object). Looping it
                     ADVANCES the one shared cursor. Once `_current > _end`, it
                     is EXHAUSTED and stays that way — it never resets.

-----------------------------------------------------------------------------
ONE-SHOT EXHAUSTION — why the second loop yields nothing
-----------------------------------------------------------------------------

HOW A `for` LOOP WORKS: `for x in obj:` first calls `iter(obj)` ONCE to get an
iterator, then calls `next()` on THAT iterator until StopIteration. The crux is
what `iter(obj)` returns:

  - Loop a LIST (an iterable): `iter([...])` mints a FRESH list_iterator each
    time, so every `for` restarts at the front. Lists re-iterate forever.

  - Loop an ITERATOR directly (a generator, or CountUpIterator): `iter(it)`
    returns `it` ITSELF — the SAME already-advanced cursor. There is no rewind.
    So a SECOND `for` starts from wherever the first one left it: at the end.
    It calls `next()`, immediately gets StopIteration, and the loop body never
    runs. The iterator isn't "empty" — it is SPENT.

  it = CountUpIterator(1, 3)
  list(it)   # → [1, 2, 3]   (drains the cursor to the end)
  list(it)   # → []          (SAME cursor, already exhausted — NOT [1, 2, 3])

  gen = count_up(1, 3)       # the generator in section 2 below
  list(gen)  # → [1, 2, 3]
  list(gen)  # → []          (generators are iterators → one-shot, same trap)

  countup = CountUp(1, 3)    # the ITERABLE
  list(countup)  # → [1, 2, 3]
  list(countup)  # → [1, 2, 3]  ✓ fresh iterator each time — re-loopable

MENTAL MODEL: an iterable is a BOOK; an iterator is a BOOKMARK. You can open
the book (get a bookmark) as many times as you like, but a bookmark only moves
forward and once it reaches the last page it stays there. A generator hands you
a bookmark, never the book — which is exactly why `sum(gen)` then `max(gen)`
silently gives max() of nothing. If you need to walk it twice, materialise it
(`data = list(gen)`) or build an ITERABLE that yields a fresh iterator per loop.

WHY MAKE `CountUp` SEPARATE FROM ITS ITERATOR AT ALL, then? Precisely so it is
re-loopable and safe to hand to code that loops it more than once. Collapsing
them (making CountUp its own iterator by giving it `__next__` and returning
`self`) would make CountUp itself one-shot — the very trap above.


=============================================================================
2. GENERATORS — Python's Built-In Iterator Pattern
=============================================================================

A generator function uses `yield` and automatically implements
__iter__ and __next__. No separate iterator class needed!
"""


def count_up(start, end):
    """Generator replaces BOTH CountUp and CountUpIterator above."""
    current = start
    while current <= end:
        yield current
        current += 1


# for n in count_up(1, 5): print(n)  → same result, 90% less code


def fibonacci(limit=None):
    """Infinite generator (with optional limit)."""
    a, b = 0, 1
    count = 0
    while limit is None or count < limit:
        yield a
        a, b = b, a + b
        count += 1


def chunks(data, size):
    """Yield successive chunks from data."""
    for i in range(0, len(data), size):
        yield data[i:i + size]


"""
=============================================================================
3. MAKING A CLASS ITERABLE
=============================================================================

Use __iter__ as a generator method (simplest approach):
"""


class BinaryTree:
    def __init__(self, value, left=None, right=None):
        self.value = value
        self.left = left
        self.right = right

    def __iter__(self):
        """In-order traversal as a generator."""
        if self.left:
            yield from self.left
        yield self.value
        if self.right:
            yield from self.right

    def preorder(self):
        """Pre-order traversal."""
        yield self.value
        if self.left:
            yield from self.left.preorder()
        if self.right:
            yield from self.right.preorder()


class LinkedList:
    class Node:
        def __init__(self, value, next_node=None):
            self.value = value
            self.next = next_node

    def __init__(self):
        self._head = None

    def prepend(self, value):
        self._head = self.Node(value, self._head)
        return self

    def __iter__(self):
        current = self._head
        while current:
            yield current.value
            current = current.next


"""
=============================================================================
4. GENERATOR EXPRESSIONS — Inline Iterators
=============================================================================
"""

numbers = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

squares_list = [x**2 for x in numbers]       # list: all in memory
squares_gen = (x**2 for x in numbers)        # generator: lazy

# Memory efficient for large datasets:
# sum(x**2 for x in range(1_000_000))  → computed lazily

# Chaining generators:
evens = (x for x in numbers if x % 2 == 0)
doubled_evens = (x * 2 for x in evens)
# list(doubled_evens)  → [4, 8, 12, 16, 20]


"""
=============================================================================
5. ITERTOOLS — Python's Standard Library Iterators
=============================================================================

import itertools provides powerful iterator tools:
"""

import itertools

# itertools.count(10, 2)     → 10, 12, 14, 16, ... (infinite)
# itertools.cycle([1,2,3])   → 1, 2, 3, 1, 2, 3, ... (infinite)
# itertools.repeat("hello", 3) → "hello", "hello", "hello"

# itertools.chain([1,2], [3,4]) → 1, 2, 3, 4
# itertools.islice(count(), 5)  → 0, 1, 2, 3, 4  (slice infinite)
# itertools.zip_longest([1,2], [3,4,5]) → (1,3), (2,4), (None,5)

# itertools.combinations([1,2,3], 2) → (1,2), (1,3), (2,3)
# itertools.permutations([1,2,3], 2) → (1,2), (1,3), (2,1), (2,3), ...
# itertools.product([1,2], [3,4])    → (1,3), (1,4), (2,3), (2,4)


"""
=============================================================================
6. REAL-WORLD: Paginated API Results
=============================================================================
"""


class PaginatedAPI:
    """Simulates an API that returns data in pages."""
    def __init__(self, total_items=25, page_size=10):
        self._data = [f"item_{i}" for i in range(total_items)]
        self._page_size = page_size

    def fetch_page(self, page: int) -> dict:
        start = page * self._page_size
        end = start + self._page_size
        items = self._data[start:end]
        return {
            "items": items,
            "has_more": end < len(self._data),
            "page": page,
        }


def iterate_all_pages(api: PaginatedAPI):
    """Generator that iterates through ALL pages transparently."""
    page = 0
    while True:
        response = api.fetch_page(page)
        yield from response["items"]
        if not response["has_more"]:
            break
        page += 1


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Python has iterators BUILT IN — __iter__ + __next__ protocol
2. Generators (yield) replace explicit iterator classes
3. yield from delegates to sub-iterators (great for trees)
4. Generator expressions: (x for x in data) = lazy evaluation
5. itertools provides powerful standard library iterators
6. Real-world: paginated APIs, file processing, tree traversal
7. You almost NEVER need the GoF Iterator class in Python
"""

if __name__ == "__main__":
    print("=== Custom Iterator ===")
    print(f"  CountUp 1-5: {list(CountUp(1, 5))}")

    print("\n=== Generator ===")
    print(f"  count_up: {list(count_up(1, 5))}")
    print(f"  fib(8): {list(fibonacci(8))}")
    print(f"  chunks: {list(chunks([1,2,3,4,5,6,7], 3))}")

    print("\n=== Binary Tree ===")
    tree = BinaryTree(4,
        BinaryTree(2, BinaryTree(1), BinaryTree(3)),
        BinaryTree(6, BinaryTree(5), BinaryTree(7)),
    )
    print(f"  In-order: {list(tree)}")
    print(f"  Pre-order: {list(tree.preorder())}")

    print("\n=== Linked List ===")
    ll = LinkedList()
    ll.prepend(3).prepend(2).prepend(1)
    print(f"  LinkedList: {list(ll)}")

    print("\n=== Paginated API ===")
    api = PaginatedAPI(total_items=25, page_size=10)
    all_items = list(iterate_all_pages(api))
    print(f"  Total items: {len(all_items)}")
    print(f"  First 5: {all_items[:5]}")
    print(f"  Last 5: {all_items[-5:]}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Iterator: traverse a collection without
#   exposing its underlying representation
#   https://refactoring.guru/design-patterns/iterator
# - Python docs -- Iterators: the __iter__/__next__ protocol and how
#   for-loops consume it
#   https://docs.python.org/3/tutorial/classes.html#iterators
# - Python docs -- Iterator Types: the standard iterator interface
#   https://docs.python.org/3/library/stdtypes.html#iterator-types
# =============================================================================
