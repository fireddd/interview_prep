"""
Module 2.5: Singleton Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Singleton pattern ensure?
# A) A class has exactly two instances
# B) A class has at most one instance with a global access point
# C) A class cannot be instantiated
# D) A class is abstract

# Q2: In Python, what is the simplest way to achieve a singleton?
# A) Using __new__
# B) Using a metaclass
# C) Module-level instance (Python modules are singletons by default)
# D) Using a decorator

# Q3: Why is Singleton often considered an anti-pattern?
# A) It's too complex
# B) It introduces global state, makes testing difficult, and hides dependencies
# C) It doesn't work in Python
# D) It uses too much memory

# Q4: Which Python mechanism controls instance creation?
# A) __init__
# B) __new__
# C) __call__
# D) __create__

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — At most one instance with global access
# Q2: C — Module-level is simplest in Python
# Q3: B — Global state hurts testability and hides dependencies
# Q4: B — __new__ controls instance creation


# ============================================================================
# EXERCISE 1: Singleton using __new__
# ============================================================================
# Task: Create a DatabaseConnectionPool singleton using __new__
#   - Only one instance should ever exist
#   - Should have max_connections, get_connection(), release_connection()
#   - Verify with `is` operator

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

class ConnectionPoolNew:
    _instance = None

    def __new__(cls, max_connections=10):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._max = max_connections
            cls._instance._available = list(range(max_connections))
            cls._instance._in_use = []
        return cls._instance

    def get_connection(self):
        if not self._available:
            raise RuntimeError("No connections available")
        conn = self._available.pop()
        self._in_use.append(conn)
        return conn

    def release_connection(self, conn):
        if conn in self._in_use:
            self._in_use.remove(conn)
            self._available.append(conn)

    def __repr__(self):
        return f"ConnectionPool(available={len(self._available)}, in_use={len(self._in_use)})"


# ============================================================================
# EXERCISE 2: Singleton using Metaclass
# ============================================================================
# Task: Create a SingletonMeta metaclass and use it for a Config class
#   - Config stores key-value settings
#   - Only one Config instance exists
#   - Support get(key), set(key, value)

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class SingletonMeta(type):
    _instances = {}

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


class Config(metaclass=SingletonMeta):
    def __init__(self):
        self._settings = {}

    def get(self, key, default=None):
        return self._settings.get(key, default)

    def set(self, key, value):
        self._settings[key] = value

    def __repr__(self):
        return f"Config({self._settings})"


# ============================================================================
# EXERCISE 3: Singleton using Decorator
# ============================================================================
# Task: Create a @singleton decorator that makes any class a singleton

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

def singleton(cls):
    instances = {}

    def get_instance(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]
    return get_instance


@singleton
class Logger:
    def __init__(self, name="app"):
        self._name = name
        self._logs = []

    def log(self, message):
        entry = f"[{self._name}] {message}"
        self._logs.append(entry)
        print(entry)

    def get_logs(self):
        return self._logs


# ============================================================================
# EXERCISE 4: Module-level Singleton (Pythonic)
# ============================================================================
# Task: Show the simplest Pythonic singleton — module-level instance
#   - Just create a _cache dict and functions to interact with it
#   - No class needed!

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 4
# ============================================================================

_app_cache = {}


def cache_get(key, default=None):
    return _app_cache.get(key, default)


def cache_set(key, value):
    _app_cache[key] = value


def cache_clear():
    _app_cache.clear()


def cache_size():
    return len(_app_cache)


def _verify():
    """Self-verifying asserts of the reference solution's actual behavior."""
    # Exercise 1: __new__ singleton — same instance, first construction wins
    p1 = ConnectionPoolNew(5)
    p2 = ConnectionPoolNew(20)
    assert p1 is p2
    assert p1._max == 5  # the max=20 second call is ignored
    conn = p1.get_connection()
    avail_after_get = len(p1._available)
    assert conn in p1._in_use
    p1.release_connection(conn)
    assert len(p1._available) == avail_after_get + 1
    assert conn not in p1._in_use

    # Exercise 2: metaclass singleton — one instance, shared state
    cfg1 = Config()
    cfg1.set("k", 1)
    cfg2 = Config()
    assert cfg1 is cfg2
    assert cfg2.get("k") == 1
    assert cfg2.get("missing", "d") == "d"

    # Exercise 3: decorator singleton — one instance, first init wins
    l1 = Logger("a")
    l2 = Logger("b")
    assert l1 is l2
    assert l1._name == l2._name and l1._name != "b"  # first construction wins
    n = len(l1.get_logs())
    l2.log("msg")
    assert len(l1.get_logs()) == n + 1  # shared log list

    # Exercise 4: module-level singleton cache
    cache_clear()
    cache_set("x", 1)
    assert cache_size() == 1 and cache_get("x") == 1
    assert cache_get("nope", "def") == "def"
    cache_clear()
    assert cache_size() == 0


if __name__ == "__main__":
    print("=== Exercise 1: __new__ Singleton ===")
    pool1 = ConnectionPoolNew(5)
    pool2 = ConnectionPoolNew(20)
    print(f"Same instance? {pool1 is pool2}")
    print(f"Max connections: {pool1._max}")
    conn = pool1.get_connection()
    print(f"Got connection: {conn}")
    print(pool1)

    print("\n=== Exercise 2: Metaclass Singleton ===")
    c1 = Config()
    c1.set("debug", True)
    c1.set("db_url", "localhost:5432")
    c2 = Config()
    print(f"Same instance? {c1 is c2}")
    print(f"c2 sees c1's data: {c2.get('debug')}")
    print(c2)

    print("\n=== Exercise 3: Decorator Singleton ===")
    log1 = Logger("myapp")
    log1.log("Starting up")
    log2 = Logger("different_name")
    log2.log("Still the same logger")
    print(f"Same instance? {log1 is log2}")
    print(f"All logs: {log1.get_logs()}")

    print("\n=== Exercise 4: Module-level Singleton ===")
    cache_set("user:1", {"name": "Alice"})
    cache_set("user:2", {"name": "Bob"})
    print(f"Cache size: {cache_size()}")
    print(f"User 1: {cache_get('user:1')}")
    cache_clear()
    print(f"After clear: {cache_size()}")

    _verify()
    print("[OK] exercise_day_16.py verification passed")
