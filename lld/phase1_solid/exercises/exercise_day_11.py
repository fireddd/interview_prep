"""
Module 1.5: Dependency Inversion Principle (DIP)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does DIP state?
# A) Low-level modules should depend on high-level modules
# B) High-level modules should not depend on low-level modules; both should depend on abstractions
# C) All dependencies should be inverted
# D) Never use imports

# Q2: Which is a DIP violation?
# A) A class that receives its dependencies through __init__
# B) A class that directly instantiates a MySQLDatabase inside its methods
# C) A class that depends on a Protocol
# D) A class that depends on an ABC

# Q3: What is Dependency Injection?
# A) A pattern where dependencies are provided externally rather than created internally
# B) Injecting code at runtime
# C) Using global variables for dependencies
# D) A Python module feature

# Q4: In Python, DIP is often achieved through:
# A) Only abstract base classes
# B) Duck typing, Protocols, or constructor injection
# C) Only metaclasses
# D) Only decorators

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Both high and low level should depend on abstractions
# Q2: B — Direct instantiation of concrete class creates tight coupling
# Q3: A — Dependencies are provided from outside
# Q4: B — Duck typing, Protocols, and constructor injection are common DIP approaches


# ============================================================================
# EXERCISE 1: Decouple ReportGenerator from Database
# ============================================================================
# Task: ReportGeneratorBad directly depends on MySQLDatabase.
#   Refactor so it depends on an abstraction (Protocol or ABC).
#   Make it work with MySQL, PostgreSQL, or any future DB.

class MySQLDatabaseBad:
    def query(self, sql):
        return [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]


class ReportGeneratorBad:
    def __init__(self):
        self._db = MySQLDatabaseBad()  # Tight coupling!

    def generate(self):
        data = self._db.query("SELECT * FROM users")
        return f"Report: {len(data)} records found"


# --- YOUR FIX HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from typing import Protocol


class DataSource(Protocol):
    def query(self, sql: str) -> list[dict]:
        ...


class MySQLDatabase:
    def query(self, sql: str) -> list[dict]:
        print(f"[MySQL] Executing: {sql}")
        return [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]


class PostgreSQLDatabase:
    def query(self, sql: str) -> list[dict]:
        print(f"[PostgreSQL] Executing: {sql}")
        return [{"id": 1, "name": "Charlie"}, {"id": 2, "name": "Diana"}]


class InMemoryDatabase:
    def __init__(self, data=None):
        self._data = data or []

    def query(self, sql: str) -> list[dict]:
        print(f"[InMemory] Executing: {sql}")
        return self._data


class ReportGenerator:
    def __init__(self, data_source: DataSource):
        self._data_source = data_source

    def generate(self, query: str = "SELECT * FROM users"):
        data = self._data_source.query(query)
        return f"Report: {len(data)} records found"


# ============================================================================
# EXERCISE 2: Notification System with DIP
# ============================================================================
# Task: Create a UserRegistrationService that:
#   - Takes a UserStore (abstraction) for persistence
#   - Takes a Notifier (abstraction) for sending notifications
#   - Both are injected, not created internally
#   - Create at least 2 implementations for each abstraction

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class UserStore(Protocol):
    def save_user(self, user: dict) -> None:
        ...

    def find_user(self, username: str) -> dict | None:
        ...


class Notifier(Protocol):
    def notify(self, recipient: str, message: str) -> None:
        ...


class InMemoryUserStore:
    def __init__(self):
        self._users = {}

    def save_user(self, user: dict) -> None:
        self._users[user["username"]] = user
        print(f"[InMemory] Saved user {user['username']}")

    def find_user(self, username: str) -> dict | None:
        return self._users.get(username)


class FileUserStore:
    def __init__(self, filename="users.txt"):
        self._filename = filename
        self._users = {}

    def save_user(self, user: dict) -> None:
        self._users[user["username"]] = user
        print(f"[File] Saved user {user['username']} to {self._filename}")

    def find_user(self, username: str) -> dict | None:
        return self._users.get(username)


class EmailNotifier:
    def notify(self, recipient: str, message: str) -> None:
        print(f"[Email] To {recipient}: {message}")


class SMSNotifier:
    def notify(self, recipient: str, message: str) -> None:
        print(f"[SMS] To {recipient}: {message}")


class CompositeNotifier:
    def __init__(self, notifiers: list[Notifier]):
        self._notifiers = notifiers

    def notify(self, recipient: str, message: str) -> None:
        for notifier in self._notifiers:
            notifier.notify(recipient, message)


class UserRegistrationService:
    def __init__(self, store: UserStore, notifier: Notifier):
        self._store = store
        self._notifier = notifier

    def register(self, username: str, email: str):
        if self._store.find_user(username):
            raise ValueError(f"User {username} already exists")

        user = {"username": username, "email": email}
        self._store.save_user(user)
        self._notifier.notify(email, f"Welcome {username}! Registration successful.")
        return user


# ============================================================================
# EXERCISE 3: Logger DIP
# ============================================================================
# Task: Create a PaymentService that depends on a Logger abstraction.
#   - ConsoleLogger, FileLogger
#   - PaymentService receives logger via __init__

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class Logger(Protocol):
    def log(self, message: str) -> None:
        ...


class ConsoleLogger:
    def log(self, message: str) -> None:
        print(f"[CONSOLE] {message}")


class FileLogger:
    def __init__(self, filename="app.log"):
        self._filename = filename

    def log(self, message: str) -> None:
        print(f"[FILE:{self._filename}] {message}")


class PaymentService:
    def __init__(self, logger: Logger):
        self._logger = logger

    def process_payment(self, amount: float, method: str):
        self._logger.log(f"Processing ${amount:.2f} via {method}")
        self._logger.log(f"Payment of ${amount:.2f} completed")
        return True


def _verify():
    import io
    import contextlib
    # Exercise 1: ReportGenerator depends on the DataSource abstraction, not a concrete DB
    with contextlib.redirect_stdout(io.StringIO()):
        assert ReportGenerator(InMemoryDatabase([{"id": 1}, {"id": 2}])).generate() \
            == "Report: 2 records found"
        assert ReportGenerator(MySQLDatabase()).generate() == "Report: 2 records found"

    # Any duck-typed source works without inheritance (structural DIP)
    class FakeSource:
        def query(self, sql):
            return [{"x": 1}, {"x": 2}, {"x": 3}]
    assert ReportGenerator(FakeSource()).generate() == "Report: 3 records found"

    # Exercise 2: injected store + notifier; duplicate registration rejected
    store = InMemoryUserStore()
    notifier = CompositeNotifier([EmailNotifier(), SMSNotifier()])
    service = UserRegistrationService(store, notifier)
    with contextlib.redirect_stdout(io.StringIO()):
        user = service.register("alice", "alice@example.com")
    assert user == {"username": "alice", "email": "alice@example.com"}
    assert store.find_user("alice") == user
    try:
        service.register("alice", "again@example.com")
        raise AssertionError("duplicate registration must raise ValueError")
    except ValueError:
        pass

    # CompositeNotifier fans out to every injected notifier
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        notifier.notify("x@example.com", "hello")
    out = buf.getvalue()
    assert "[Email]" in out and "[SMS]" in out

    # Exercise 3: PaymentService logs via the injected Logger and returns True
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert PaymentService(ConsoleLogger()).process_payment(99.99, "card") is True
    assert "Processing $99.99 via card" in buf.getvalue()


if __name__ == "__main__":
    print("=== Exercise 1: ReportGenerator with DIP ===")
    for db in [MySQLDatabase(), PostgreSQLDatabase(), InMemoryDatabase([{"id": 1}])]:
        gen = ReportGenerator(db)
        print(gen.generate())

    print("\n=== Exercise 2: User Registration with DIP ===")
    store = InMemoryUserStore()
    notifier = CompositeNotifier([EmailNotifier(), SMSNotifier()])
    service = UserRegistrationService(store, notifier)
    service.register("alice", "alice@example.com")
    service.register("bob", "bob@example.com")

    print("\n=== Exercise 3: PaymentService with DIP ===")
    for logger in [ConsoleLogger(), FileLogger("payments.log")]:
        svc = PaymentService(logger)
        svc.process_payment(99.99, "credit_card")
        print()

    _verify()
    print("[OK] exercise_day_11.py verification passed")
