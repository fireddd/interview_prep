"""
Phase 6, Module 6.1: Unit Testing Patterns
Exercises & Solutions using pytest patterns

Run: pytest module_6_1_unit_testing.py -v
"""

import pytest
from dataclasses import dataclass
from abc import ABC, abstractmethod
from unittest.mock import Mock, MagicMock, patch


# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What is a test fixture?
# A) A broken test
# B) Reusable setup/teardown logic for tests
# C) A test that always passes
# D) A mock object

# Q2: What does @pytest.mark.parametrize do?
# A) Parallelizes tests
# B) Runs the same test with different inputs
# C) Marks a test as slow
# D) Creates test fixtures

# Q3: What is the difference between Mock and MagicMock?
# A) They're identical
# B) MagicMock includes default implementations of magic methods
# C) Mock is newer
# D) MagicMock is slower

# Q4: When should you use mocking?
# A) Always
# B) When testing code that depends on external services, databases, or APIs
# C) Never
# D) Only in integration tests

# Answers: Q1-B, Q2-B, Q3-B, Q4-B


# ============================================================================
# CODE UNDER TEST
# ============================================================================

class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, amount: float, card_token: str) -> dict:
        pass


class EmailService(ABC):
    @abstractmethod
    def send(self, to: str, subject: str, body: str) -> bool:
        pass


@dataclass
class Order:
    order_id: str
    customer_email: str
    amount: float
    status: str = "pending"


class OrderService:
    def __init__(self, payment_gateway: PaymentGateway, email_service: EmailService):
        self._payment = payment_gateway
        self._email = email_service

    def process_order(self, order: Order, card_token: str) -> Order:
        if order.amount <= 0:
            raise ValueError("Order amount must be positive")

        result = self._payment.charge(order.amount, card_token)
        if result.get("status") != "success":
            order.status = "failed"
            return order

        order.status = "completed"
        self._email.send(
            order.customer_email,
            f"Order {order.order_id} Confirmed",
            f"Your order of ${order.amount:.2f} has been processed.",
        )
        return order


# ============================================================================
# EXERCISE 1: Basic Tests with Fixtures
# ============================================================================

@pytest.fixture
def mock_payment():
    gateway = Mock(spec=PaymentGateway)
    gateway.charge.return_value = {"status": "success", "transaction_id": "txn_123"}
    return gateway


@pytest.fixture
def mock_email():
    return Mock(spec=EmailService)


@pytest.fixture
def order_service(mock_payment, mock_email):
    return OrderService(mock_payment, mock_email)


@pytest.fixture
def sample_order():
    return Order("ORD-001", "test@example.com", 99.99)


class TestOrderService:
    def test_successful_order(self, order_service, sample_order, mock_payment, mock_email):
        result = order_service.process_order(sample_order, "card_tok_123")

        assert result.status == "completed"
        mock_payment.charge.assert_called_once_with(99.99, "card_tok_123")
        mock_email.send.assert_called_once()

    def test_failed_payment(self, order_service, sample_order, mock_payment, mock_email):
        mock_payment.charge.return_value = {"status": "declined"}

        result = order_service.process_order(sample_order, "card_tok_123")

        assert result.status == "failed"
        mock_email.send.assert_not_called()

    def test_invalid_amount(self, order_service):
        order = Order("ORD-002", "test@example.com", -10)
        with pytest.raises(ValueError, match="positive"):
            order_service.process_order(order, "card_tok_123")

    @pytest.mark.parametrize("amount,expected_status", [
        (100.0, "completed"),
        (0.01, "completed"),
        (999999.99, "completed"),
    ])
    def test_various_amounts(self, order_service, amount, expected_status):
        order = Order("ORD-003", "test@example.com", amount)
        result = order_service.process_order(order, "card_tok_123")
        assert result.status == expected_status


# ============================================================================
# EXERCISE 2: Testing the Observer Pattern
# ============================================================================

class EventManager:
    def __init__(self):
        self._listeners = {}

    def subscribe(self, event, listener):
        self._listeners.setdefault(event, []).append(listener)

    def emit(self, event, data=None):
        for listener in self._listeners.get(event, []):
            listener(event, data)


class TestEventManager:
    def test_subscribe_and_emit(self):
        em = EventManager()
        callback = Mock()

        em.subscribe("test_event", callback)
        em.emit("test_event", {"key": "value"})

        callback.assert_called_once_with("test_event", {"key": "value"})

    def test_multiple_subscribers(self):
        em = EventManager()
        cb1, cb2 = Mock(), Mock()

        em.subscribe("event", cb1)
        em.subscribe("event", cb2)
        em.emit("event", "data")

        cb1.assert_called_once()
        cb2.assert_called_once()

    def test_no_subscribers(self):
        em = EventManager()
        em.emit("unknown_event", "data")

    def test_different_events(self):
        em = EventManager()
        cb1, cb2 = Mock(), Mock()

        em.subscribe("event_a", cb1)
        em.subscribe("event_b", cb2)
        em.emit("event_a", "data_a")

        cb1.assert_called_once()
        cb2.assert_not_called()


# ============================================================================
# EXERCISE 3: Testing the Strategy Pattern
# ============================================================================

class Calculator:
    def __init__(self, strategy=None):
        self._strategy = strategy or (lambda items: sum(i["price"] for i in items))

    def calculate(self, items):
        return self._strategy(items)


class TestCalculatorStrategy:
    @pytest.fixture
    def items(self):
        return [
            {"name": "A", "price": 10.0},
            {"name": "B", "price": 20.0},
            {"name": "C", "price": 30.0},
        ]

    def test_default_strategy(self, items):
        calc = Calculator()
        assert calc.calculate(items) == 60.0

    def test_custom_strategy(self, items):
        discount = lambda items: sum(i["price"] for i in items) * 0.9
        calc = Calculator(discount)
        assert calc.calculate(items) == pytest.approx(54.0)

    def test_mock_strategy(self, items):
        mock_strategy = Mock(return_value=42.0)
        calc = Calculator(mock_strategy)

        result = calc.calculate(items)

        assert result == 42.0
        mock_strategy.assert_called_once_with(items)

    @pytest.mark.parametrize("prices,expected", [
        ([], 0),
        ([{"name": "A", "price": 100}], 100),
        ([{"name": "A", "price": 0}], 0),
    ])
    def test_edge_cases(self, prices, expected):
        calc = Calculator()
        assert calc.calculate(prices) == expected


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
