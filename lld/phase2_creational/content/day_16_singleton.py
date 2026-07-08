"""
=============================================================================
MODULE 2.5: Singleton Pattern
=============================================================================

INTENT: Ensure a class has only ONE instance, and provide a global point
        of access to it.

WHEN TO USE:
  - Exactly one instance is needed (config, connection pool, logger)
  - Global access is needed but you want controlled creation
  - Shared state across the application

⚠️ WARNING: Singleton is the most OVERUSED pattern. Often it's a code smell.

=============================================================================
1. PYTHON'S SIMPLEST "SINGLETON" — Module-Level Instance
=============================================================================

A Python module is imported ONCE and cached. A module-level instance is
effectively a singleton:
"""

# config.py (in a real project, this would be a separate file)
# settings = {"debug": True, "db_url": "postgres://localhost/mydb"}

# elsewhere.py
# from config import settings    ← always the same dict object

"""
This is the MOST PYTHONIC approach. No class needed.


=============================================================================
2. SINGLETON USING __new__
=============================================================================
"""


class SingletonNew:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, value=None):
        if not hasattr(self, "_initialized"):
            self.value = value
            self._initialized = True

# s1 = SingletonNew("first")
# s2 = SingletonNew("second")
# s1 is s2  → True
# s1.value  → "first" (second __init__ skipped by _initialized guard)

"""
⚠️ NOTE: __init__ is called EVERY TIME, even though __new__ returns
the same instance. The _initialized guard prevents re-initialization.


=============================================================================
3. SINGLETON USING METACLASS
=============================================================================
"""


class SingletonMeta(type):
    _instances = {}

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


class DatabaseConnection(metaclass=SingletonMeta):
    def __init__(self, url="localhost"):
        self.url = url
        self.connected = False

    def connect(self):
        self.connected = True
        return f"Connected to {self.url}"


# db1 = DatabaseConnection("server1")
# db2 = DatabaseConnection("server2")
# db1 is db2 → True
# Metaclass approach: __init__ is only called ONCE (cleaner!)


"""
=============================================================================
4. SINGLETON USING DECORATOR
=============================================================================
"""


def singleton(cls):
    instances = {}

    def get_instance(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]

    return get_instance


@singleton
class AppConfig:
    def __init__(self, env="production"):
        self.env = env
        self.settings = {}

    def set(self, key, value):
        self.settings[key] = value

    def get(self, key, default=None):
        return self.settings.get(key, default)


"""
=============================================================================
5. THREAD-SAFE SINGLETON
=============================================================================

The above implementations are NOT thread-safe. In multi-threaded code:
"""

import threading

class ThreadSafeSingleton:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:            # first check (no lock)
            with cls._lock:                   # acquire lock
                if cls._instance is None:     # second check (with lock)
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, value=None):
        if not hasattr(self, "_initialized"):
            self.value = value
            self._initialized = True

def thread_safe_singleton(cls):
    """Decorator: make any class a thread-safe singleton (double-checked locking)."""
    _instance = None
    _lock = threading.Lock()
    _original_init = cls.__init__

    def __new__(cls_inner, *args, **kwargs):
        nonlocal _instance
        if _instance is None:
            with _lock:
                if _instance is None:
                    _instance = object.__new__(cls_inner)
        return _instance

    def __init__(self, *args, **kwargs):
        if not getattr(self, "_singleton_initialized", False):
            _original_init(self, *args, **kwargs)
            self._singleton_initialized = True

    cls.__new__ = staticmethod(__new__)
    cls.__init__ = __init__
    return cls


# --- HOW THE DECORATOR WORKS (line-by-line) ---
#
# 1) When you write @thread_safe_singleton above a class, Python does:
#      MyClass = thread_safe_singleton(MyClass)
#    So the decorator receives the class (cls) and must return something that
#    will be bound to MyClass — we return the same class after mutating it.
#
# 2) _instance = None, _lock = threading.Lock()
#    These live in the decorator's closure (one per decorated class). Every
#    time you call MyClass(), we use this same _instance and _lock. So all
#    "instances" are really the one object stored in _instance.
#
# 3) _original_init = cls.__init__
#    We keep a reference to the user's __init__ so we can call it exactly once.
#
# 4) __new__(cls_inner, *args, **kwargs)
#    In Python, object creation is: first __new__ runs (it creates the object),
#    then __init__ runs (it initializes it). We replace the class's __new__
#    so we control creation:
#      - First check (no lock): if _instance is not None, return it immediately.
#        This is the "fast path" so that after the first creation we don't
#        touch the lock.
#      - With lock: only one thread can create. Inside the lock we check again
#        (_instance is None) because another thread might have just created it
#        while we were waiting for the lock (double-checked locking).
#      - object.__new__(cls_inner) allocates the single instance. We assign it
#        to _instance and return it. cls_inner is the class being instantiated
#        (the decorated class), so the object has the right type.
#
# 5) nonlocal _instance
#    So that inside __new__ we can assign to the _instance in the closure,
#    not create a new local variable.
#
# 6) __init__(self, *args, **kwargs)
#    We replace the class's __init__ so it runs the user's __init__ only once.
#    We use a flag on the instance: _singleton_initialized. The first time we
#    call _original_init(self, *args, **kwargs) and set the flag. Later calls
#    (same single instance) see the flag and skip init, so constructor args
#    from later "calls" don't overwrite the first initialization.
#
# 7) cls.__new__ = staticmethod(__new__), cls.__init__ = __init__
#    We attach our __new__ and __init__ to the class. __new__ must be a
#    staticmethod because Python passes the class as the first argument and
#    doesn't automatically bind it. We return cls so the name (e.g. MyClass)
#    still refers to the same class, now with singleton behavior.
#
# Usage:
# @thread_safe_singleton
# class MyService:
#     def __init__(self, url="http://localhost"):
#         self.url = url
# a, b = MyService("https://api.com"), MyService()
# assert a is b and a.url == "https://api.com"  # first call wins for init args


"""
-----------------------------------------------------------------------------
CONFIG FILE SINGLETON — one shared config loaded from a file
-----------------------------------------------------------------------------
"""

import json
from pathlib import Path


@thread_safe_singleton
class FileConfig:
    """Singleton that loads a config file once. First call wins for the path."""

    def __init__(self, config_path: str = "config.json"):
        self._path = Path(config_path)
        self._data = {}
        if self._path.exists():
            with open(self._path, encoding="utf-8") as f:
                self._data = json.load(f)
        else:
            self._data = {}

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key: str):
        return self._data[key]

    def __contains__(self, key: str):
        return key in self._data


# Usage (anywhere in your app):
#   config = FileConfig("config.json")       # first call: loads file
#   config2 = FileConfig("other.json")       # same instance, path ignored
#   assert config is config2
#   db_url = config.get("database_url")
#   debug = config.get("debug", False)


"""
Double-checked locking:
  1. First check without lock → fast path when already created
  2. Acquire lock → thread safety
  3. Second check with lock → prevent race condition


=============================================================================
6. BORG PATTERN — Shared State Singleton
=============================================================================

Instead of ensuring one INSTANCE, ensure one STATE:
All instances share the same __dict__.
"""


class Borg:
    _shared_state = {}

    def __init__(self):
        self.__dict__ = self._shared_state


class BorgConfig(Borg):
    def __init__(self, **kwargs):
        super().__init__()
        self.__dict__.update(kwargs)

    def __repr__(self):
        return f"BorgConfig({self._shared_state})"


# c1 = BorgConfig(debug=True)
# c2 = BorgConfig(db="postgres")
# c1 is c2     → False (different instances!)
# c1.debug     → True
# c1.db        → "postgres" (shared state!)
# c2.debug     → True (shared state!)


"""
=============================================================================
7. WHY SINGLETON IS CONTROVERSIAL
=============================================================================

PROBLEMS:
  ❌ Hidden dependencies (who uses the singleton? unclear)
  ❌ Global mutable state → hard to reason about
  ❌ Tight coupling → hard to test (can't mock easily)
  ❌ Violates SRP (manages its lifecycle + its real responsibility)
  ❌ Thread safety complexity
  ❌ Makes code harder to parallelize

BETTER ALTERNATIVES:
  ✅ Module-level instance (Python's natural singleton)
  ✅ Dependency Injection (pass the single instance to whoever needs it)
  ✅ Factory that manages instance lifecycle

WHEN SINGLETON IS JUSTIFIED:
  ✅ Connection pools, thread pools (expensive resources)
  ✅ Application configuration (loaded once)
  ✅ Logging (single entry point)


=============================================================================
8. SINGLETON COMPARISON TABLE
=============================================================================

| Approach       | Thread-safe | __init__ behavior | Complexity |
|----------------|-------------|-------------------|------------|
| Module instance| Yes (GIL)   | N/A               | Simplest   |
| __new__        | No          | Called every time  | Simple     |
| Metaclass      | No          | Called once        | Medium     |
| Decorator      | No          | Called once        | Simple     |
| Thread-safe    | Yes         | Guarded           | Complex    |
| Borg           | No          | Always runs       | Medium     |

RECOMMENDATION for Python:
  1st choice: Module-level instance
  2nd choice: @singleton decorator
  3rd choice: Metaclass (if you need inheritance)


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Simplest Python singleton: module-level variable
2. __new__ approach: beware that __init__ runs every time
3. Metaclass approach: cleanest OOP singleton
4. Always consider thread safety in concurrent code
5. Prefer Dependency Injection over Singleton where possible
6. Borg shares state across instances (same state, different objects)
7. Question whether you truly NEED a singleton — usually DI is better
"""

if __name__ == "__main__":
    print("=== __new__ Singleton ===")
    s1 = SingletonNew("first")
    s2 = SingletonNew("second")
    print(f"  s1 is s2: {s1 is s2}, value: {s1.value}")

    print("\n=== Metaclass Singleton ===")
    db1 = DatabaseConnection("server1")
    db2 = DatabaseConnection("server2")
    print(f"  db1 is db2: {db1 is db2}, url: {db1.url}")
    print(f"  {db1.connect()}")

    print("\n=== Decorator Singleton ===")
    c1 = AppConfig("dev")
    c1.set("debug", True)
    c2 = AppConfig("prod")
    print(f"  c1 is c2: {c1 is c2}, env: {c1.env}, debug: {c1.get('debug')}")

    print("\n=== Thread-Safe Singleton ===")
    t1 = ThreadSafeSingleton("safe")
    t2 = ThreadSafeSingleton("safe2")

    @thread_safe_singleton
    class ApiClient:
        def __init__(self, base_url="http://localhost"):
            self.base_url = base_url

    a1 = ApiClient("https://api.example.com")
    a2 = ApiClient()
    print(f"  ApiClient: a1 is a2 = {a1 is a2}, base_url = {a1.base_url}")
    print(f"  t1 is t2: {t1 is t2}, value: {t1.value}")

    print("\n=== Config file singleton ===")
    cfg1 = FileConfig("config.json")
    cfg2 = FileConfig("other.json")
    print(f"  cfg1 is cfg2: {cfg1 is cfg2}")
    print(f"  config.get('debug', False): {cfg1.get('debug', False)}")

    print("\n=== Borg Pattern ===")
    b1 = BorgConfig(debug=True, db="postgres")
    b2 = BorgConfig(cache_size=512)
    print(f"  b1 is b2: {b1 is b2}")
    print(f"  b1: {b1}")
    print(f"  b2: {b2}")
    print(f"  b1.cache_size: {b1.cache_size}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Singleton: single instance, global access, and
#   why it is often an anti-pattern
#   https://refactoring.guru/design-patterns/singleton
# - Refactoring.Guru -- Singleton in Python, including a thread-safe
#   variant
#   https://refactoring.guru/design-patterns/singleton/python/example
# - GoF, "Design Patterns" -- Singleton (Creational)
# =============================================================================
