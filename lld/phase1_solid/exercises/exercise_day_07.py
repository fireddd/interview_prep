"""
Module 1.1: Single Responsibility Principle (SRP)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does SRP state?
# A) A class should only have one method
# B) A class should have only one reason to change
# C) A class should only be instantiated once
# D) A class should only inherit from one parent

# Q2: Which of the following violates SRP?
# A) A UserRepository that handles CRUD operations for users
# B) A UserManager that handles authentication, email sending, and database persistence
# C) A Logger that writes log messages to a file
# D) An EmailService that sends emails

# Q3: In Python, what can sometimes replace a class to satisfy SRP?
# A) A decorator
# B) A module with functions
# C) A metaclass
# D) A generator

# Q4: What is a "reason to change" in SRP context?
# A) A bug fix
# B) A change requested by a specific stakeholder or business requirement
# C) A Python version upgrade
# D) A code review comment

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — One class, one reason to change
# Q2: B — It handles auth, email, AND persistence (3 responsibilities)
# Q3: B — Python modules with functions can group related functionality
# Q4: B — A reason to change comes from a specific actor/stakeholder


# ============================================================================
# EXERCISE 1: Identify & Refactor SRP Violation
# ============================================================================
# Task: The UserManager below violates SRP. Refactor it into separate classes.
#   - UserManager currently handles: user creation, password hashing,
#     email sending, and database persistence
#   - Split into: UserService, PasswordHasher, EmailService, UserRepository

# VIOLATION CODE (DO NOT USE IN PRODUCTION):
class UserManagerBad:
    def __init__(self):
        self._users = {}

    def create_user(self, username, password, email):
        hashed = self._hash_password(password)
        self._users[username] = {"password": hashed, "email": email}
        self._save_to_db(username)
        self._send_welcome_email(email)

    def _hash_password(self, password):
        import hashlib
        return hashlib.sha256(password.encode()).hexdigest()

    def _save_to_db(self, username):
        print(f"Saving {username} to database")

    def _send_welcome_email(self, email):
        print(f"Sending welcome email to {email}")

    def authenticate(self, username, password):
        if username not in self._users:
            return False
        hashed = self._hash_password(password)
        return self._users[username]["password"] == hashed

    def generate_report(self):
        return f"Total users: {len(self._users)}"


# --- YOUR REFACTORED CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
import hashlib


class PasswordHasher:
    def hash(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def verify(self, password, hashed):
        return self.hash(password) == hashed


class UserRepository:
    def __init__(self):
        self._users = {}

    def save(self, username, user_data):
        self._users[username] = user_data
        print(f"Saving {username} to database")

    def find(self, username):
        return self._users.get(username)

    def count(self):
        return len(self._users)


class EmailService:
    def send_welcome(self, email):
        print(f"Sending welcome email to {email}")


class UserReportGenerator:
    def __init__(self, repository):
        self._repository = repository

    def generate(self):
        return f"Total users: {self._repository.count()}"


class UserService:
    def __init__(self, repository, hasher, email_service):
        self._repository = repository
        self._hasher = hasher
        self._email_service = email_service

    def create_user(self, username, password, email):
        hashed = self._hasher.hash(password)
        self._repository.save(username, {"password": hashed, "email": email})
        self._email_service.send_welcome(email)

    def authenticate(self, username, password):
        user = self._repository.find(username)
        if not user:
            return False
        return self._hasher.verify(password, user["password"])


# ============================================================================
# EXERCISE 2: Module-level SRP
# ============================================================================
# Task: The following class does too much. Identify which parts could be
#   plain functions in a module instead of class methods.
#   Refactor OrderProcessor into smaller, focused pieces.

class OrderProcessorBad:
    def __init__(self):
        self._orders = []

    def process_order(self, items, customer_email):
        total = self._calculate_total(items)
        tax = self._calculate_tax(total)
        self._apply_discount(total)
        self._charge_payment(total + tax)
        self._send_confirmation(customer_email)
        self._update_inventory(items)
        self._generate_invoice(items, total, tax)

    def _calculate_total(self, items):
        return sum(i["price"] * i["qty"] for i in items)

    def _calculate_tax(self, total):
        return total * 0.08

    def _apply_discount(self, total):
        return total * 0.95

    def _charge_payment(self, amount):
        print(f"Charging ${amount:.2f}")

    def _send_confirmation(self, email):
        print(f"Sending confirmation to {email}")

    def _update_inventory(self, items):
        for item in items:
            print(f"Reducing stock for {item['name']} by {item['qty']}")

    def _generate_invoice(self, items, total, tax):
        print(f"Invoice: {len(items)} items, total=${total:.2f}, tax=${tax:.2f}")


# --- YOUR REFACTORED CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class PricingService:
    def calculate_total(self, items):
        return sum(i["price"] * i["qty"] for i in items)

    def calculate_tax(self, total, rate=0.08):
        return total * rate

    def apply_discount(self, total, discount=0.05):
        return total * (1 - discount)


class PaymentService:
    def charge(self, amount):
        print(f"Charging ${amount:.2f}")
        return True


class NotificationService:
    def send_confirmation(self, email, order_details):
        print(f"Sending confirmation to {email}: {order_details}")


class InventoryService:
    def update_stock(self, items):
        for item in items:
            print(f"Reducing stock for {item['name']} by {item['qty']}")


class InvoiceService:
    def generate(self, items, total, tax):
        print(f"Invoice: {len(items)} items, total=${total:.2f}, tax=${tax:.2f}")


class OrderProcessor:
    def __init__(self, pricing, payment, notification, inventory, invoice):
        self._pricing = pricing
        self._payment = payment
        self._notification = notification
        self._inventory = inventory
        self._invoice = invoice

    def process(self, items, customer_email):
        total = self._pricing.calculate_total(items)
        tax = self._pricing.calculate_tax(total)
        discounted = self._pricing.apply_discount(total)

        self._payment.charge(discounted + tax)
        self._inventory.update_stock(items)
        self._invoice.generate(items, discounted, tax)
        self._notification.send_confirmation(customer_email, f"${discounted + tax:.2f}")


def _verify():
    import io
    import contextlib
    import math as _math
    # Exercise 1: each collaborator owns one responsibility, wired via injection
    hasher = PasswordHasher()
    h = hasher.hash("secret123")
    assert h == hasher.hash("secret123")            # deterministic
    assert hasher.verify("secret123", h) is True
    assert hasher.verify("wrong", h) is False

    repo = UserRepository()
    svc = UserService(repo, hasher, EmailService())
    with contextlib.redirect_stdout(io.StringIO()):
        svc.create_user("alice", "secret123", "alice@example.com")
    assert svc.authenticate("alice", "secret123") is True
    assert svc.authenticate("alice", "wrong") is False
    assert svc.authenticate("ghost", "x") is False   # unknown user
    assert repo.count() == 1
    assert repo.find("alice")["email"] == "alice@example.com"
    assert UserReportGenerator(repo).generate() == "Total users: 1"

    # Exercise 2: OrderProcessor delegates; pricing math is correct
    pricing = PricingService()
    items = [{"name": "L", "price": 100.0, "qty": 1}, {"name": "M", "price": 10.0, "qty": 2}]
    total = pricing.calculate_total(items)
    assert total == 120.0
    assert _math.isclose(pricing.calculate_tax(total), 9.6)       # 8%
    assert _math.isclose(pricing.apply_discount(total), 114.0)    # 5% off
    proc = OrderProcessor(pricing, PaymentService(), NotificationService(),
                          InventoryService(), InvoiceService())
    with contextlib.redirect_stdout(io.StringIO()):
        proc.process(items, "c@example.com")         # runs end-to-end without error


if __name__ == "__main__":
    print("=== Exercise 1: Refactored UserService ===")
    repo = UserRepository()
    hasher = PasswordHasher()
    email_svc = EmailService()
    user_svc = UserService(repo, hasher, email_svc)

    user_svc.create_user("alice", "secret123", "alice@example.com")
    print(f"Auth success: {user_svc.authenticate('alice', 'secret123')}")
    print(f"Auth fail: {user_svc.authenticate('alice', 'wrong')}")

    report_gen = UserReportGenerator(repo)
    print(report_gen.generate())

    print("\n=== Exercise 2: Refactored OrderProcessor ===")
    processor = OrderProcessor(
        PricingService(), PaymentService(), NotificationService(),
        InventoryService(), InvoiceService()
    )
    items = [
        {"name": "Laptop", "price": 999.99, "qty": 1},
        {"name": "Mouse", "price": 29.99, "qty": 2},
    ]
    processor.process(items, "customer@example.com")

    _verify()
    print("[OK] exercise_day_07.py verification passed")
