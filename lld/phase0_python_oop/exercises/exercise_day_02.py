"""
Module 0.2: Dunder (Magic) Methods
Exercises & Solutions
"""
from operator import and_


# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What is the difference between __str__ and __repr__?
# A) __str__ is for developers, __repr__ is for users
# B) __str__ is for users, __repr__ is for developers/debugging
# C) They are identical
# D) __repr__ cannot be overridden

# Q2: If you define __eq__, what else should you typically define?
# A) __ne__
# B) __hash__
# C) __lt__
# D) __str__

# Q3: What does __call__ allow you to do?
# A) Call a class like a function to create instances
# B) Call an instance like a function
# C) Call a method without parentheses
# D) Override the constructor

# Q4: What does __enter__ and __exit__ enable?
# A) Iteration
# B) Context manager (with statement) support
# C) Comparison
# D) Garbage collection

# Q5: Which dunder method makes `len(obj)` work?
# A) __size__
# B) __length__
# C) __len__
# D) __count__

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — __str__ is user-friendly, __repr__ is unambiguous for developers
# Q2: B — If objects are equal they must have the same hash for dict/set usage
# Q3: B — __call__ makes instances callable like functions
# Q4: B — __enter__/__exit__ enable the `with` statement
# Q5: C — __len__ is called by len()


# ============================================================================
# EXERCISE 1: Money Class with Rich Comparisons
# ============================================================================
# Task: Create a Money class that:
#   - Stores amount and currency
#   - Supports == comparison (same amount AND currency)
#   - Supports <, <=, >, >= (only between same currencies)
#   - Is hashable (can be used as dict key)
#   - Has __str__ (e.g., "$50.00") and __repr__ (e.g., "Money(50.0, 'USD')")
#   - Supports + and - between same currencies
#   - Raises ValueError when comparing different currencies

# --- YOUR CODE HERE ---
from functools import total_ordering
@total_ordering
class Money:
    def __init__(self, amount, currency):
        self.amount = amount
        self.currency = currency

    def __eq__(self, other):
        if not isinstance(other, Money):
            raise NotImplemented
        return (self.amount == other.amount and self.currency == other.currency)
    def __hash__(self):
        return hash((self.currency, self.amount))
    def __lt__(self, other):
        if not isinstance(other, Money):
            raise NotImplemented
        if other.currency != self.currency:
            raise ValueError
        return self.amount < other.amount

# ============================================================================
# SOLUTION 1
# ============================================================================
from functools import total_ordering


@total_ordering
class Money:
    SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}

    def __init__(self, amount, currency="USD"):
        self._amount = float(amount)
        self._currency = currency.upper()

    @property
    def amount(self):
        return self._amount

    @property
    def currency(self):
        return self._currency

    def _check_currency(self, other):
        if not isinstance(other, Money):
            return NotImplemented
        if self._currency != other._currency:
            raise ValueError(f"Cannot operate on {self._currency} and {other._currency}")

    def __eq__(self, other):
        if not isinstance(other, Money):
            return NotImplemented
        return self._amount == other._amount and self._currency == other._currency

    def __lt__(self, other):
        self._check_currency(other)
        return self._amount < other._amount

    def __hash__(self):
        return hash((self._amount, self._currency))

    def __add__(self, other):
        self._check_currency(other)
        return Money(self._amount + other._amount, self._currency)

    def __sub__(self, other):
        self._check_currency(other)
        return Money(self._amount - other._amount, self._currency)

    def __str__(self):
        symbol = self.SYMBOLS.get(self._currency, self._currency)
        return f"{symbol}{self._amount:.2f}"

    def __repr__(self):
        return f"Money({self._amount}, '{self._currency}')"


# ============================================================================
# EXERCISE 2: Custom Collection with __getitem__, __len__, __iter__
# ============================================================================
# Task: Create a Playlist class that:
#   - Stores a list of song names
#   - Supports len(playlist) to get count
#   - Supports playlist[0] indexing
#   - Supports iteration: for song in playlist
#   - Supports `in` operator: "song" in playlist
#   - Has a nice __repr__

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Playlist:
    def __init__(self, name, songs=None):
        self._name = name
        self._songs = list(songs) if songs else []

    def add(self, song):
        self._songs.append(song)

    def __len__(self):
        return len(self._songs)

    def __getitem__(self, index):
        return self._songs[index]

    def __iter__(self):
        return iter(self._songs)

    def __contains__(self, song):
        return song in self._songs

    def __repr__(self):
        return f"Playlist('{self._name}', {self._songs})"


# ============================================================================
# EXERCISE 3: Context Manager with __enter__ and __exit__
# ============================================================================
# Task: Create a Timer context manager that:
#   - Records the start time on __enter__
#   - Prints elapsed time on __exit__
#   - Stores the elapsed time as an attribute
#   - Handles exceptions gracefully (prints error but doesn't suppress it)

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================
import datetime
import time
class TimerContext:
	def __init__(self, label="block"):
		self.label = label
		self.time = None
		self.delta = None
		self.elapsed = 0.0  # elapsed seconds, available after the with-block

	def __enter__(self):
		self.time = datetime.datetime.now()
		return self

	def __exit__(self, exc_type, exc_val, exc_tb):
		curr = datetime.datetime.now()
		delta = curr-self.time
		self.delta = delta
		self.elapsed = delta.total_seconds()
		print(f"[{self.label}] delta {delta}")
		if exc_type:
			print(exc_val)
		return False


# Alias: `Timer` reads more naturally at call sites.
Timer = TimerContext

try:
	with TimerContext() as tc:
		print(1 / 0)  # __exit__ still runs (and sees the exception) before it propagates
except ZeroDivisionError:
	print("caught ZeroDivisionError outside the context manager")

# ============================================================================
# EXERCISE 4: Callable Objects with __call__
# ============================================================================
# Task: Create a Counter class that:
#   - Tracks how many times it's been called
#   - Returns the current count when called
#   - Supports reset()

# --- YOUR CODE HERE ---

class Counter:
    def __init__(self):
        self.count = 0
    def __call__(self):
        self.count = self.count + 1
        return self.count
    def reset(self):
        self.count = 0


# ============================================================================
# SOLUTION 4
# ============================================================================

class Counter:
    def __init__(self):
        self._count = 0

    def __call__(self):
        self._count += 1
        return self._count

    def reset(self):
        self._count = 0

    def __repr__(self):
        return f"Counter(count={self._count})"


def _verify():
    # Exercise 1: Money rich comparisons / arithmetic / hashing
    assert Money(50, "USD") + Money(30, "USD") == Money(80, "USD")
    assert Money(50, "USD") - Money(30, "USD") == Money(20, "USD")
    assert Money(50, "USD") > Money(30, "USD")
    assert Money(30, "USD") <= Money(30, "USD")
    assert Money(50, "USD") == Money(50, "USD")
    assert Money(50, "USD") != Money(50, "EUR")          # same amount, diff currency
    assert str(Money(50, "USD")) == "$50.00"
    assert repr(Money(50, "USD")) == "Money(50.0, 'USD')"
    assert len({Money(50, "USD"), Money(50, "USD"), Money(30, "USD")}) == 2  # hashable dedup
    for op in ("__lt__", "__add__", "__sub__"):
        try:
            getattr(Money(1, "USD"), op)(Money(1, "EUR"))
            raise AssertionError(f"{op} across currencies should raise ValueError")
        except ValueError:
            pass
    # Exercise 2: Playlist collection dunders
    pl = Playlist("t", ["a", "b"])
    pl.add("c")
    assert len(pl) == 3
    assert pl[0] == "a"
    assert "b" in pl and "z" not in pl
    assert list(pl) == ["a", "b", "c"]
    # Exercise 3: Timer context manager records elapsed and does NOT suppress exceptions
    with Timer("v") as t:
        pass
    assert t.elapsed >= 0.0
    raised = False
    try:
        with Timer("v"):
            raise RuntimeError("boom")
    except RuntimeError:
        raised = True
    assert raised, "Timer must not suppress exceptions"
    # Exercise 4: Counter callable
    counter = Counter()
    assert counter() == 1 and counter() == 2
    counter.reset()
    assert counter() == 1


if __name__ == "__main__":
    print("=== Exercise 1: Money ===")
    m1 = Money(50, "USD")
    m2 = Money(30, "USD")
    print(f"{m1} + {m2} = {m1 + m2}")
    print(f"{m1} > {m2}: {m1 > m2}")
    print(f"repr: {repr(m1)}")
    money_set = {m1, m2, Money(50, "USD")}
    print(f"Unique in set: {len(money_set)}")

    print("\n=== Exercise 2: Playlist ===")
    pl = Playlist("Road Trip", ["Hotel California", "Bohemian Rhapsody"])
    pl.add("Stairway to Heaven")
    print(f"Songs: {len(pl)}")
    print(f"First: {pl[0]}")
    print(f"Has Bohemian Rhapsody? {'Bohemian Rhapsody' in pl}")
    for song in pl:
        print(f"  ♪ {song}")

    print("\n=== Exercise 3: Timer ===")
    with Timer("Sleep test") as t:
        time.sleep(0.1)
    print(f"Elapsed stored: {t.elapsed:.4f}s")

    print("\n=== Exercise 4: Counter ===")
    counter = Counter()
    print(counter())
    print(counter())
    print(counter())
    counter.reset()
    print(f"After reset: {counter()}")

    _verify()
    print("[OK] exercise_day_02.py verification passed")
