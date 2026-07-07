"""
Phase 6, Module 6.2: SOLID Verification Checklist
Interactive exercises to verify SOLID principles in your code.

For each code snippet, identify which SOLID principles are violated
and suggest fixes.
"""

# ============================================================================
# EXERCISE 1: Identify ALL SOLID Violations
# ============================================================================
# How many SOLID principles does this class violate? Fix them all.

class UserManagerViolation:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        self.users = {}
        self.db_connection = "mysql://localhost:3306/users"

    def create_user(self, name, email, password):
        import hashlib
        hashed = hashlib.sha256(password.encode()).hexdigest()
        self.users[email] = {"name": name, "email": email, "password": hashed}
        print(f"INSERT INTO users VALUES ('{name}', '{email}', '{hashed}')")
        self._send_email(email, "Welcome!", f"Hi {name}, welcome!")
        self._log(f"User created: {email}")

    def delete_user(self, email):
        del self.users[email]
        print(f"DELETE FROM users WHERE email = '{email}'")
        self._log(f"User deleted: {email}")

    def authenticate(self, email, password):
        import hashlib
        hashed = hashlib.sha256(password.encode()).hexdigest()
        user = self.users.get(email)
        return user and user["password"] == hashed

    def _send_email(self, to, subject, body):
        print(f"Sending email to {to}: {subject}")

    def _log(self, message):
        print(f"[LOG] {message}")

    def generate_report(self):
        return f"Total users: {len(self.users)}"

    def export_to_csv(self):
        lines = ["name,email"]
        for user in self.users.values():
            lines.append(f"{user['name']},{user['email']}")
        return "\n".join(lines)


# VIOLATIONS FOUND:
# 1. SRP: Handles users, email, logging, reports, export — 5+ responsibilities
# 2. OCP: Adding new export format requires modifying this class
# 3. DIP: Directly depends on MySQL connection string, hashlib, email sending
# 4. ISP: (if used as interface) forces all consumers to depend on everything
# 5. Singleton makes testing difficult


# ============================================================================
# SOLUTION 1: Refactored
# ============================================================================
from abc import ABC, abstractmethod
from typing import Protocol
from dataclasses import dataclass
import hashlib


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, hashed: str) -> bool: ...


class SHA256Hasher:
    def hash(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def verify(self, password, hashed):
        return self.hash(password) == hashed


class UserRepository(Protocol):
    def save(self, user: dict) -> None: ...
    def delete(self, email: str) -> None: ...
    def find(self, email: str) -> dict | None: ...
    def count(self) -> int: ...
    def all(self) -> list[dict]: ...


class InMemoryUserRepository:
    def __init__(self):
        self._users = {}

    def save(self, user):
        self._users[user["email"]] = user

    def delete(self, email):
        self._users.pop(email, None)

    def find(self, email):
        return self._users.get(email)

    def count(self):
        return len(self._users)

    def all(self):
        return list(self._users.values())


class Notifier(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class EmailNotifier:
    def send(self, to, subject, body):
        print(f"[Email] To {to}: {subject}")


class Logger(Protocol):
    def log(self, message: str) -> None: ...


class ConsoleLogger:
    def log(self, message):
        print(f"[LOG] {message}")


class UserService:
    def __init__(self, repo: UserRepository, hasher: PasswordHasher,
                 notifier: Notifier, logger: Logger):
        self._repo = repo
        self._hasher = hasher
        self._notifier = notifier
        self._logger = logger

    def create_user(self, name, email, password):
        hashed = self._hasher.hash(password)
        user = {"name": name, "email": email, "password": hashed}
        self._repo.save(user)
        self._notifier.send(email, "Welcome!", f"Hi {name}, welcome!")
        self._logger.log(f"User created: {email}")

    def delete_user(self, email):
        self._repo.delete(email)
        self._logger.log(f"User deleted: {email}")

    def authenticate(self, email, password):
        user = self._repo.find(email)
        if not user:
            return False
        return self._hasher.verify(password, user["password"])


class Exporter(Protocol):
    def export(self, data: list[dict]) -> str: ...


class CSVExporter:
    def export(self, data):
        lines = ["name,email"]
        for user in data:
            lines.append(f"{user['name']},{user['email']}")
        return "\n".join(lines)


class JSONExporter:
    def export(self, data):
        import json
        return json.dumps(data, indent=2)


class UserReportService:
    def __init__(self, repo: UserRepository):
        self._repo = repo

    def summary(self):
        return f"Total users: {self._repo.count()}"

    def export(self, exporter: Exporter):
        return exporter.export(self._repo.all())


# ============================================================================
# EXERCISE 2: SOLID Verification Checklist
# ============================================================================
# Run through this checklist for YOUR Phase 5 projects:

SOLID_CHECKLIST = """
SOLID VERIFICATION CHECKLIST
=============================

For each class in your project, verify:

SRP (Single Responsibility):
  [ ] Does this class have exactly one reason to change?
  [ ] Can I describe its purpose in one sentence without "and"?
  [ ] Would different stakeholders request changes to different parts?

OCP (Open/Closed):
  [ ] Can I add new behavior without modifying existing code?
  [ ] Am I using if/elif chains for type checking? (code smell)
  [ ] Is there a strategy/plugin/registry pattern I could use instead?

LSP (Liskov Substitution):
  [ ] Can every subclass be used where the parent is expected?
  [ ] Does any subclass throw NotImplementedError on inherited methods?
  [ ] Does any subclass ignore or no-op a parent method?

ISP (Interface Segregation):
  [ ] Do all implementors need ALL methods of the interface?
  [ ] Are there any pass or raise NotImplementedError in implementations?
  [ ] Could I split this interface into smaller, focused ones?

DIP (Dependency Inversion):
  [ ] Does this class create its own dependencies internally?
  [ ] Are dependencies injected through __init__?
  [ ] Does this depend on abstractions (Protocol/ABC) or concrete classes?
"""


def _verify():
    """Self-verifying asserts of the refactored (SOLID) reference solution."""
    # DIP: UserService is composed entirely from injected collaborators
    repo = InMemoryUserRepository()
    service = UserService(repo, SHA256Hasher(), EmailNotifier(), ConsoleLogger())
    service.create_user("Alice", "alice@x.com", "secret")
    assert repo.count() == 1
    # authentication works against the injected repo + hasher
    assert service.authenticate("alice@x.com", "secret") is True
    assert service.authenticate("alice@x.com", "wrong") is False
    assert service.authenticate("ghost@x.com", "secret") is False
    # password is stored hashed, never in plaintext
    assert repo.find("alice@x.com")["password"] != "secret"
    service.delete_user("alice@x.com")
    assert repo.count() == 0

    # SHA256Hasher round-trips through verify
    h = SHA256Hasher()
    assert h.verify("pw", h.hash("pw")) is True
    assert h.verify("pw", h.hash("other")) is False

    # OCP/ISP: report service accepts interchangeable exporters
    repo2 = InMemoryUserRepository()
    repo2.save({"name": "Bob", "email": "bob@x.com", "password": "z"})
    report = UserReportService(repo2)
    assert report.summary() == "Total users: 1"
    csv_out = report.export(CSVExporter())
    json_out = report.export(JSONExporter())
    assert csv_out.startswith("name,email") and "Bob" in csv_out
    import json as _json
    assert _json.loads(json_out)[0]["name"] == "Bob"
    assert csv_out != json_out  # swapping strategy changes output


if __name__ == "__main__":
    print("=== SOLID-Compliant User System ===\n")
    repo = InMemoryUserRepository()
    service = UserService(repo, SHA256Hasher(), EmailNotifier(), ConsoleLogger())

    service.create_user("Alice", "alice@example.com", "secret123")
    service.create_user("Bob", "bob@example.com", "password456")

    print(f"\nAuth Alice: {service.authenticate('alice@example.com', 'secret123')}")
    print(f"Auth wrong: {service.authenticate('alice@example.com', 'wrong')}")

    report = UserReportService(repo)
    print(f"\n{report.summary()}")
    print(f"\nCSV Export:\n{report.export(CSVExporter())}")
    print(f"\nJSON Export:\n{report.export(JSONExporter())}")

    print(SOLID_CHECKLIST)

    _verify()
    print("[OK] exercise_day_48.py verification passed")
