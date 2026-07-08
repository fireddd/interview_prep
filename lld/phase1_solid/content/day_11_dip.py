"""
=============================================================================
MODULE 1.5: Dependency Inversion Principle (DIP)
=============================================================================

DEFINITION:
  A. High-level modules should not depend on low-level modules.
     Both should depend on abstractions.
  B. Abstractions should not depend on details.
     Details should depend on abstractions.

Translation: Don't hardcode your dependencies. Depend on INTERFACES,
             and inject the concrete implementations from outside.

=============================================================================
1. THE PROBLEM — Tight Coupling
=============================================================================
"""


# ❌ VIOLATION — ReportGenerator is tightly coupled to MySQLDatabase
class MySQLDatabaseBad:
    def query(self, sql):
        return [{"id": 1, "name": "Alice"}]


class ReportGeneratorBad:
    def __init__(self):
        self._db = MySQLDatabaseBad()     # ❌ creates its OWN dependency!

    def generate(self):
        data = self._db.query("SELECT * FROM users")
        return f"Report: {len(data)} records"


"""
PROBLEMS:
  ❌ Can't test without a MySQL database
  ❌ Can't switch to PostgreSQL without modifying ReportGenerator
  ❌ ReportGenerator KNOWS about MySQL (a low-level detail)
  ❌ Changes to database layer ripple up to business logic


=============================================================================
2. THE SOLUTION — Depend on Abstractions, Inject Implementations
=============================================================================
"""

from typing import Protocol


class DataSource(Protocol):
    """Abstraction — both high and low level depend on THIS."""
    def query(self, sql: str) -> list[dict]: ...


class MySQLDatabase:
    """Low-level detail — implements the abstraction."""
    def query(self, sql: str) -> list[dict]:
        print(f"[MySQL] {sql}")
        return [{"id": 1, "name": "Alice"}]


class PostgreSQLDatabase:
    def query(self, sql: str) -> list[dict]:
        print(f"[PostgreSQL] {sql}")
        return [{"id": 1, "name": "Bob"}]


class InMemoryDatabase:
    """Perfect for testing — no real database needed."""
    def __init__(self, data=None):
        self._data = data or []

    def query(self, sql: str) -> list[dict]:
        return self._data


class ReportGenerator:
    """High-level module — depends on abstraction, NOT on MySQL."""
    def __init__(self, data_source: DataSource):  # ✅ Injected!
        self._data_source = data_source

    def generate(self):
        data = self._data_source.query("SELECT * FROM users")
        return f"Report: {len(data)} records"


"""
NOW:
  - ReportGenerator doesn't know about MySQL, PostgreSQL, or anything concrete
  - To test: inject InMemoryDatabase
  - To switch DB: inject a different implementation
  - ZERO changes to ReportGenerator!


=============================================================================
3. DEPENDENCY INJECTION (DI) — How to Wire It Up
=============================================================================

DI is the MECHANISM to achieve DIP. Three approaches:

  1. Constructor Injection  (most common, recommended)
  2. Method Injection       (for per-call dependencies)
  3. Property Injection     (rare, avoid if possible)
"""


# 1. CONSTRUCTOR INJECTION (✅ preferred)
class OrderService:
    def __init__(self, payment_gateway, notifier, repository):
        self._payment = payment_gateway
        self._notifier = notifier
        self._repo = repository

    def process(self, order):
        self._payment.charge(order["amount"])
        self._repo.save(order)
        self._notifier.send(order["email"], "Order confirmed")


# 2. METHOD INJECTION (for one-off dependencies)
class ReportExporter:
    def export(self, data, formatter):
        """formatter is injected per call — different format each time."""
        return formatter.format(data)


# 3. PROPERTY INJECTION (❌ avoid — object is in invalid state until set)
class ServiceBad:
    def __init__(self):
        self.logger = None      # ❌ None until someone sets it

    def do_work(self):
        self.logger.log("Working")   # ❌ crashes if logger not set


"""
=============================================================================
4. PYTHON-SPECIFIC DIP APPROACHES
=============================================================================

Python makes DIP easier than Java because of duck typing:
"""


# APPROACH 1: Duck Typing (no explicit interface needed)
class FileLogger:
    def log(self, msg): print(f"[File] {msg}")


class ConsoleLogger:
    def log(self, msg): print(f"[Console] {msg}")


class PaymentService:
    def __init__(self, logger):      # accepts ANYTHING with .log()
        self._logger = logger

    def charge(self, amount):
        self._logger.log(f"Charging ${amount}")


# PaymentService(FileLogger())     → works
# PaymentService(ConsoleLogger())  → works
# PaymentService(lambda msg: ...)  → even a lambda with the wrong sig works at init!


# APPROACH 2: Protocol (duck typing + type safety)
class Logger(Protocol):
    def log(self, message: str) -> None: ...


class TypedPaymentService:
    def __init__(self, logger: Logger):   # type checker validates
        self._logger = logger

    def charge(self, amount):
        self._logger.log(f"Charging ${amount}")


# APPROACH 3: Simple Factory Function
def create_order_service(env="production"):
    """Factory wires up the right dependencies based on environment."""
    if env == "production":
        return OrderService(
            payment_gateway=StripeGateway(),
            notifier=EmailNotifier(),
            repository=PostgresRepository(),
        )
    else:
        return OrderService(
            payment_gateway=FakeGateway(),
            notifier=FakeNotifier(),
            repository=InMemoryRepository(),
        )


# (Stub classes for the example above)
class StripeGateway:
    def charge(self, amount): print(f"[Stripe] ${amount}")


class FakeGateway:
    def charge(self, amount): pass


class EmailNotifier:
    def send(self, to, msg): print(f"[Email] {to}: {msg}")


class FakeNotifier:
    def send(self, to, msg): pass


class PostgresRepository:
    def save(self, data): print(f"[Postgres] Saved")


class InMemoryRepository:
    def save(self, data): pass


"""
=============================================================================
5. THE DEPENDENCY DIRECTION
=============================================================================

WRONG (traditional):
  High-level → depends on → Low-level
  OrderService → depends on → MySQLDatabase

RIGHT (inverted):
  High-level → depends on → Abstraction ← implements ← Low-level
  OrderService → DataSource ← MySQLDatabase

The ABSTRACTION lives with the high-level module, not the low-level one.
This is what "inversion" means — the direction of dependency is reversed.


=============================================================================
6. TESTING BENEFITS
=============================================================================

DIP makes unit testing trivial:
"""


def test_report_generator():
    """Test business logic without a real database."""
    fake_db = InMemoryDatabase([{"id": 1}, {"id": 2}, {"id": 3}])
    gen = ReportGenerator(fake_db)
    result = gen.generate()
    assert result == "Report: 3 records"


"""
WITHOUT DIP: Need MySQL running, seeded with data, network access.
WITH DIP:    Inject a fake, test in milliseconds, no infrastructure.


=============================================================================
7. DETECTING DIP VIOLATIONS
=============================================================================

RED FLAGS:
  ❌ Class creates its own dependencies with SomeClass() in __init__
  ❌ Import of concrete class used directly (not via abstraction)
  ❌ Hard to write unit tests (need real DB, API, file system)
  ❌ Changing a low-level module forces changes in high-level modules
  ❌ The word "new" / direct instantiation inside business logic

GREEN FLAGS:
  ✅ Dependencies passed through __init__ (constructor injection)
  ✅ High-level code depends on Protocol/ABC, not concrete classes
  ✅ Easy to write tests with fakes/mocks
  ✅ Can swap implementations without changing business logic


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Don't instantiate dependencies inside classes — inject them
2. Depend on abstractions (Protocol/ABC), not concrete implementations
3. Constructor injection is the cleanest approach in Python
4. Duck typing gives you basic DIP for free; Protocol adds type safety
5. The #1 benefit: testability — inject fakes instead of real services
6. The abstraction belongs to the HIGH-LEVEL module, not the low-level one
"""

if __name__ == "__main__":
    print("=== DIP in action ===")
    for db in [MySQLDatabase(), PostgreSQLDatabase()]:
        gen = ReportGenerator(db)
        print(f"  {gen.generate()}")

    print("\n=== Testing with fake ===")
    test_report_generator()
    print("  All tests passed!")

    print("\n=== Factory wiring ===")
    prod_svc = create_order_service("production")
    prod_svc.process({"amount": 99.99, "email": "alice@example.com"})

    print("\n  Test environment (silent):")
    test_svc = create_order_service("test")
    test_svc.process({"amount": 99.99, "email": "test@example.com"})
    print("  (no output = fakes working)")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robert C. Martin -- "The Dependency Inversion Principle" (original
#   article, PDF): depend on abstractions, not concretions
#   https://web.archive.org/web/20110714224327/http://www.objectmentor.com/resources/articles/dip.pdf
# - Wikipedia -- Dependency inversion principle: inverting source-code
#   dependencies vs dependency injection
#   https://en.wikipedia.org/wiki/Dependency_inversion_principle
# - Robert C. Martin -- "Design Principles and Design Patterns" (PDF):
#   DIP as the keystone that ties SOLID together
#   https://web.archive.org/web/20150906155800/http://www.objectmentor.com/resources/articles/Principles_and_Patterns.pdf
# =============================================================================
