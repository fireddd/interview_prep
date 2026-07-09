"""
=============================================================================
MODULE 3.7: Proxy Pattern
=============================================================================

INTENT: Provide a surrogate or placeholder for another object to control
        access to it.

ANALOGY: A credit card is a proxy for a bank account. Same interface
         (pay), but with access control, logging, and lazy loading.

WHEN TO USE:
  - Lazy initialization (virtual proxy): defer expensive creation
  - Access control (protection proxy): check permissions
  - Logging (logging proxy): log all access
  - Caching (caching proxy): cache expensive results
  - Remote (remote proxy): represent remote objects locally

=============================================================================
1. TYPES OF PROXIES
=============================================================================

WHY DO WE NEED THIS?
Look at RealDatabase below: constructing it opens a connection, which is slow.
Around that one class you eventually want four things — don't connect until
someone actually queries; reject callers who lack permission; log every query;
cache repeated ones. The question is where that code goes.

Put it inside RealDatabase and the class that was supposed to talk to a
database is now also doing connection lifecycle, authorization, logging, and
cache invalidation. It has four reasons to change, you cannot test the query
path without a permission system, and you cannot get the plain uncached
version back when you need it. Push it out to the callers instead and every
call site repeats the same `if self._db is None` dance, with one of them
inevitably forgetting the permission check.

A Proxy is a third object that implements the SAME interface as the thing it
wraps. Because LazyDatabaseProxy is a Database, callers are handed one and
cannot tell the difference — that substitutability is the whole trick, and
it's LSP doing the work. RealDatabase stays a class that only queries. Each
concern becomes a proxy you can add, remove, test, or stack independently.

PROXY vs DECORATOR — they have identical structure, and the distinction is a
favourite interview question. Both wrap an object behind its own interface.
The difference is intent and lifecycle. A Decorator ADDS behaviour a caller
opted into, and is designed to stack (you choose to wrap a stream in
compression, then encryption). A Proxy CONTROLS ACCESS to one specific
subject, usually transparently, and typically owns that subject's creation —
LazyDatabaseProxy decides *whether the RealDatabase gets built at all*. A
decorator is handed the thing it decorates; a proxy often manufactures it.
"""
'''
from abc import ABC, abstractmethod
class Database(ABC):
    @abstractmethod
    def query(self, user, query):
        pass

class RealtimeDb(ABC):
    def __init__(self, url):
        self.url = url
        print("connected to db")

    def query(self, user, query):
        return "result + user "+ user + " query " + query

class DatabaseProxy(Database):

    def __init__(self, url):
        self.url = url
        self.db = None

    def query(self, user, query):
        if(self.db is None):
            self.db = RealtimeDb(self.url)
        return self.db.query(user, query)


db = DatabaseProxy("abc")
print(db.query("abc", "xyz"))
'''
from abc import ABC, abstractmethod
import time


class Database(ABC):
    """Subject — the interface both real and proxy implement."""
    @abstractmethod
    def query(self, sql: str) -> list[dict]: pass


class RealDatabase(Database):
    """Real Subject — expensive to create."""
    def __init__(self, url: str):
        self._url = url
        print(f"  [RealDB] Connecting to {url}... (expensive!)")
        time.sleep(0.01)

    def query(self, sql: str) -> list[dict]:
        return [{"result": f"data for: {sql}"}]


"""
=============================================================================
2. VIRTUAL PROXY (Lazy Initialization)
=============================================================================

Defers creation of the real object until it's actually needed.
"""


class LazyDatabaseProxy(Database):
    """Creates RealDatabase only when first query is made."""
    def __init__(self, url: str):
        self._url = url
        self._db = None    # not created yet

    def query(self, sql: str) -> list[dict]:
        if self._db is None:
            self._db = RealDatabase(self._url)  # created on first use
        return self._db.query(sql)


"""
=============================================================================
3. PROTECTION PROXY (Access Control)
=============================================================================
"""


class ProtectedDatabaseProxy(Database):
    """Checks permissions before allowing operations."""
    def __init__(self, db: Database, user_role: str):
        self._db = db
        self._role = user_role

    def query(self, sql: str) -> list[dict]:
        if sql.strip().upper().startswith(("DROP", "DELETE", "TRUNCATE")):
            if self._role != "admin":
                raise PermissionError(
                    f"User role '{self._role}' cannot execute destructive queries"
                )
        return self._db.query(sql)


"""
=============================================================================
4. LOGGING PROXY
=============================================================================
"""


class LoggingDatabaseProxy(Database):
    """Logs all database operations."""
    def __init__(self, db: Database):
        self._db = db
        self.query_log: list[dict] = []

    def query(self, sql: str) -> list[dict]:
        start = time.perf_counter()
        result = self._db.query(sql)
        elapsed = time.perf_counter() - start
        entry = {"sql": sql, "time": elapsed, "rows": len(result)}
        self.query_log.append(entry)
        print(f"  [LOG] {sql} → {len(result)} rows in {elapsed:.4f}s")
        return result


"""
=============================================================================
5. CACHING PROXY
=============================================================================
"""


class CachingDatabaseProxy(Database):
    """Caches query results to avoid repeated expensive queries."""
    def __init__(self, db: Database, ttl: float = 60.0):
        self._db = db
        self._cache: dict[str, tuple[float, list]] = {}
        self._ttl = ttl

    def query(self, sql: str) -> list[dict]:
        now = time.time()
        if sql in self._cache:
            cached_time, result = self._cache[sql]
            if now - cached_time < self._ttl:
                print(f"  [CACHE HIT] {sql}")
                return result
        result = self._db.query(sql)
        self._cache[sql] = (now, result)
        print(f"  [CACHE MISS] {sql}")
        return result

    def clear_cache(self):
        self._cache.clear()


"""
=============================================================================
6. STACKING PROXIES
=============================================================================

Proxies can be stacked — each adds one concern:
  logging → caching → protection → real_db

Each proxy wraps the next, maintaining the same interface.
"""


def create_database(url: str, user_role: str = "viewer") -> Database:
    real_db = RealDatabase(url)
    protected = ProtectedDatabaseProxy(real_db, user_role)
    cached = CachingDatabaseProxy(protected)
    logged = LoggingDatabaseProxy(cached)
    return logged


"""
=============================================================================
7. PYTHON-SPECIFIC: __getattr__ Proxy
=============================================================================

Use __getattr__ to create a generic proxy that delegates everything:
"""


class GenericProxy:
    """Automatically delegates all attribute access to the wrapped object."""
    def __init__(self, target):
        self._target = target

    def __getattr__(self, name):
        attr = getattr(self._target, name)
        if callable(attr):
            def wrapper(*args, **kwargs):
                print(f"  [Proxy] Calling {name}({args})")
                return attr(*args, **kwargs)
            return wrapper
        return attr


"""
=============================================================================
8. PROXY vs DECORATOR vs ADAPTER
=============================================================================

| Pattern   | Same Interface? | Intent                           |
|-----------|----------------|----------------------------------|
| Proxy     | Yes            | CONTROL access                   |
| Decorator | Yes            | ADD behavior                     |
| Adapter   | No             | TRANSLATE interface              |

All three wrap objects, but:
  - Proxy controls WHEN/IF you access the real object
  - Decorator adds new capabilities to the object
  - Adapter changes the interface entirely


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Proxy provides the SAME interface as the real object
2. Types: Virtual (lazy), Protection (access control), Logging, Caching
3. Proxies can be stacked for multiple concerns
4. Python's __getattr__ enables generic/transparent proxies
5. Proxy controls access; Decorator adds behavior; Adapter translates
6. Common real-world: ORM lazy loading, API rate limiting, permission checks
"""

if __name__ == "__main__":
    print("=== Virtual Proxy (Lazy Init) ===")
    lazy = LazyDatabaseProxy("postgres://localhost")
    print("  Proxy created (no DB connection yet)")
    print(f"  First query: {lazy.query('SELECT 1')}")
    print(f"  Second query: {lazy.query('SELECT 2')}")

    print("\n=== Protection Proxy ===")
    real = RealDatabase("postgres://localhost")
    viewer = ProtectedDatabaseProxy(real, "viewer")
    admin = ProtectedDatabaseProxy(real, "admin")
    print(f"  Viewer SELECT: {viewer.query('SELECT * FROM users')}")
    try:
        viewer.query("DROP TABLE users")
    except PermissionError as e:
        print(f"  Viewer DROP: PermissionError: {e}")
    print(f"  Admin DROP: {admin.query('DROP TABLE users')}")

    print("\n=== Caching Proxy ===")
    cached = CachingDatabaseProxy(real)
    cached.query("SELECT * FROM products")
    cached.query("SELECT * FROM products")
    cached.query("SELECT * FROM orders")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Proxy: a stand-in that controls access (virtual,
#   protection, and remote proxies)
#   https://refactoring.guru/design-patterns/proxy
# - SourceMaking -- Proxy: the surrogate structure and its variants
#   https://sourcemaking.com/design_patterns/proxy
# - GoF, "Design Patterns" -- Proxy (Structural)
# =============================================================================
