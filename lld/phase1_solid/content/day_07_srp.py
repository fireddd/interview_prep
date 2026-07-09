"""
=============================================================================
MODULE 1.1: Single Responsibility Principle (SRP)
=============================================================================

DEFINITION: A class should have only ONE reason to change.
            "Reason to change" = one actor/stakeholder whose requirements
            could cause the class to be modified.

WHY DO WE NEED THIS?
When one class owns several responsibilities, every stakeholder who touches ANY
of them is forced through the same file — and that's where the pain starts:
  - A change for one actor breaks another's feature. Tweak the email wording for
    marketing and you risk the persistence or auth code living in the same class,
    so now you must re-test all of it. Unrelated concerns share a blast radius.
  - The class becomes untestable in isolation. To test pricing you drag in the
    database, the email server, and the inventory system, because they're welded
    together.
  - It's a merge-conflict magnet. Four teams editing one "god class" collide.
Split by responsibility and each reason to change lives in its own class: a
marketing change touches only NotificationService, a DBA change only the
repository. Smaller blast radius, isolated tests, fewer collisions — which is
exactly what the before/after below demonstrates.

=============================================================================
1. WHAT IS A "REASON TO CHANGE"?
=============================================================================

Think of it as: WHO would ask for a change?

Bad example — UserManager handles 4 things:
  - Authentication logic   → security team changes this
  - Email sending          → marketing team changes this
  - Database persistence   → DBA changes this
  - Reporting              → analytics team changes this

4 different stakeholders = 4 reasons to change = SRP VIOLATION.

Good: Split into UserAuthService, EmailService, UserRepository, ReportService


=============================================================================
2. PYTHON TWIST — Modules as Organization Units
=============================================================================

In Java, a class is your main organization unit.
In Python, a MODULE (file) can also be a unit of organization.

Sometimes a module with well-named functions is cleaner than a class:
"""


# Instead of class MathUtils with static methods:
# class MathUtils:
#     @staticmethod
#     def add(a, b): return a + b

# Just use a module (math_utils.py):
# def add(a, b): return a + b

# Callers: from math_utils import add


"""
=============================================================================
3. RECOGNIZING SRP VIOLATIONS
=============================================================================

CODE SMELLS that indicate SRP violation:
  ❌ Class name has "And" or "Manager" or "Handler" (too broad)
  ❌ Class has methods that don't use the same instance variables
  ❌ Changes to one feature require modifying this class
  ❌ You can't describe the class purpose in one sentence without "and"
  ❌ Class imports from many unrelated modules
  ❌ Class is very long (>200 lines is a warning sign)


=============================================================================
4. BEFORE (VIOLATION) vs AFTER (CLEAN)
=============================================================================
"""


# ❌ BAD — This class has 4 responsibilities
class OrderManagerBad:
    def __init__(self):
        self._orders = []

    def create_order(self, items, customer):
        order = {"items": items, "customer": customer, "total": 0}
        order["total"] = self._calculate_total(items)
        order["tax"] = self._calculate_tax(order["total"])
        self._orders.append(order)
        self._save_to_database(order)
        self._send_confirmation_email(customer, order)
        self._update_inventory(items)
        return order

    def _calculate_total(self, items):
        return sum(i["price"] * i["qty"] for i in items)

    def _calculate_tax(self, total):
        return total * 0.08

    def _save_to_database(self, order):
        print(f"Saving order to database")

    def _send_confirmation_email(self, customer, order):
        print(f"Emailing {customer['email']}")

    def _update_inventory(self, items):
        for item in items:
            print(f"Reducing stock for {item['name']}")


# ✅ GOOD — Each class has ONE responsibility

class PricingService:
    """Responsibility: Calculate prices and taxes."""
    def calculate_total(self, items):
        return sum(i["price"] * i["qty"] for i in items)

    def calculate_tax(self, total, rate=0.08):
        return total * rate


class OrderRepository:
    """Responsibility: Persist orders."""
    def __init__(self):
        self._orders = []

    def save(self, order):
        self._orders.append(order)

    def find_all(self):
        return self._orders


class NotificationService:
    """Responsibility: Send notifications."""
    def send_order_confirmation(self, email, order):
        print(f"Emailing {email}: Order confirmed")


class InventoryService:
    """Responsibility: Manage stock levels."""
    def reduce_stock(self, items):
        for item in items:
            print(f"Reducing stock for {item['name']} by {item['qty']}")


class OrderService:
    """Responsibility: Coordinate the order workflow.
    Uses other services — doesn't DO their work itself."""
    def __init__(self, pricing, repository, notifications, inventory):
        self._pricing = pricing
        self._repo = repository
        self._notifications = notifications
        self._inventory = inventory

    def create_order(self, items, customer):
        total = self._pricing.calculate_total(items)
        tax = self._pricing.calculate_tax(total)
        order = {"items": items, "customer": customer, "total": total, "tax": tax}
        self._repo.save(order)
        self._notifications.send_order_confirmation(customer["email"], order)
        self._inventory.reduce_stock(items)
        return order


"""
=============================================================================
5. HOW SMALL IS TOO SMALL?
=============================================================================

Don't go overboard. SRP doesn't mean "one method per class."

  ❌ Too granular: AdditionService, SubtractionService, MultiplicationService
  ✅ Right level:  Calculator (all arithmetic is ONE responsibility)

Ask: "Would DIFFERENT stakeholders change these methods independently?"
If they'd all change together, they're ONE responsibility.


=============================================================================
6. SRP AND PYTHON CONVENTIONS
=============================================================================

PYTHONIC SRP:
  - One module = one cohesive area of functionality
  - Keep classes under 200 lines
  - If a class has 10+ methods, consider splitting
  - Use modules/packages for high-level organization
  - Use classes for objects with state + behavior together

TYPICAL PYTHON PROJECT STRUCTURE:
  app/
    models/          → data classes, entities
    repositories/    → data access
    services/        → business logic
    notifications/   → email, SMS, push
    api/             → HTTP endpoints

Each layer has ONE type of responsibility.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. "One reason to change" = one stakeholder who could request changes
2. If you use "and" describing a class, it probably violates SRP
3. In Python, modules are ALSO units of organization (not just classes)
4. Don't over-split — group things that change together
5. SRP makes code easier to test, modify, and understand
"""

if __name__ == "__main__":
    pricing = PricingService()
    repo = OrderRepository()
    notif = NotificationService()
    inv = InventoryService()
    service = OrderService(pricing, repo, notif, inv)

    items = [
        {"name": "Laptop", "price": 999.99, "qty": 1},
        {"name": "Mouse", "price": 29.99, "qty": 2},
    ]
    customer = {"name": "Alice", "email": "alice@example.com"}
    order = service.create_order(items, customer)
    print(f"\nOrder total: ${order['total']:.2f}, tax: ${order['tax']:.2f}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robert C. Martin -- "The Single Responsibility Principle" (original
#   article, PDF): a class should have one reason to change
#   https://web.archive.org/web/20260622102345/http://objectmentor.com/resources/articles/srp.pdf
# - Uncle Bob (Clean Coder blog) -- SRP restated: responsibility as an
#   axis of change tied to actors/stakeholders
#   https://blog.cleancoder.com/uncle-bob/2014/05/08/SingleReponsibilityPrinciple.html
# - Wikipedia -- Single-responsibility principle: summary and critiques
#   https://en.wikipedia.org/wiki/Single-responsibility_principle
# =============================================================================
