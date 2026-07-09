"""
=============================================================================
MODULE 6.1: Unit Testing Patterns with pytest
=============================================================================

GOAL: Learn how to test design-pattern-based code effectively using
      pytest and unittest.mock.

=============================================================================
1. PYTEST BASICS
=============================================================================

pytest discovers tests automatically:
  - Files named test_*.py or *_test.py
  - Functions named test_*
  - Classes named Test*

No boilerplate — just write functions with assert:
"""


# --- Code under test ---

class Calculator:
    def add(self, a, b):
        return a + b

    def divide(self, a, b):
        if b == 0:
            raise ValueError("Cannot divide by zero")
        return a / b


# --- Tests ---

def test_add():
    calc = Calculator()
    assert calc.add(2, 3) == 5


def test_add_negative():
    calc = Calculator()
    assert calc.add(-1, -2) == -3


def test_divide():
    calc = Calculator()
    assert calc.divide(10, 2) == 5.0


def test_divide_by_zero():
    import pytest
    calc = Calculator()
    with pytest.raises(ValueError, match="Cannot divide by zero"):
        calc.divide(10, 0)


"""
=============================================================================
2. FIXTURES — Setup/Teardown Done Right
=============================================================================

Fixtures replace setUp/tearDown with dependency injection.

WHY DO WE NEED THIS?
Classic setUp/tearDown runs before EVERY test in a class whether that test
needs the setup or not, and everything lands in shared self.* attributes, so
tests silently depend on state they never asked for. Fixtures invert this: a
test declares exactly the resources it wants as parameters, and pytest builds
only those, freshly, per test. You get isolated tests with no hidden coupling,
setup that's reused across files instead of copy-pasted, and teardown that runs
automatically after the yield.
"""

import pytest


@pytest.fixture
def calculator():
    """Fixture: creates a Calculator for each test."""
    return Calculator()


@pytest.fixture
def sample_users():
    """Fixture: provides test data."""
    return [
        {"name": "Alice", "age": 30},
        {"name": "Bob", "age": 25},
    ]


def test_with_fixture(calculator):
    """Fixtures are injected by name as function parameters."""
    assert calculator.add(1, 1) == 2


"""
Fixture scopes:
  @pytest.fixture(scope="function")  → new for each test (default)
  @pytest.fixture(scope="class")     → one per test class
  @pytest.fixture(scope="module")    → one per module
  @pytest.fixture(scope="session")   → one per entire test run


=============================================================================
3. PARAMETRIZE — Test Many Cases Concisely
=============================================================================

WHY DO WE NEED THIS?
Without it you copy-paste the same test body once per input row — a dozen
near-identical functions that all rot together when the logic changes, and every
new edge case is another paste. @parametrize keeps ONE test body and feeds it a
table of (input, expected) rows; pytest runs each row as its own named test, so
a failure points at the exact case instead of one lumped assert. Adding a case
becomes adding a line to the list.
"""


@pytest.mark.parametrize("a, b, expected", [
    (1, 1, 2),
    (0, 0, 0),
    (-1, 1, 0),
    (100, 200, 300),
])
def test_add_parametrized(calculator, a, b, expected):
    assert calculator.add(a, b) == expected


@pytest.mark.parametrize("a, b, expected", [
    (10, 2, 5.0),
    (9, 3, 3.0),
    (7, 2, 3.5),
])
def test_divide_parametrized(calculator, a, b, expected):
    assert calculator.divide(a, b) == expected


"""
=============================================================================
4. MOCKING — unittest.mock
=============================================================================

Mock: replace real dependencies with fake ones for testing.

WHY DO WE NEED THIS?
The unit under test usually depends on things you don't want to run for real:
a payment API that charges money, a network call that's slow and flaky, a clock,
a database. Hitting them for real makes tests slow, nondeterministic, and reliant
on the outside world being up. A test double stands in for the collaborator so
you can drive the unit in isolation — control what the dependency returns, force
error paths on demand, and assert HOW your code called it, all in-process.

Types of test doubles:
  Stub  → returns pre-configured responses
  Mock  → records calls, asserts they happened
  Spy   → wraps real object, records calls
  Fake  → working implementation (e.g., in-memory DB)
"""

from unittest.mock import Mock, MagicMock, patch, call


# --- System under test ---

class NotificationService:
    def send(self, to: str, message: str) -> bool:
        # In reality, this calls an API
        raise NotImplementedError("Real implementation")


class OrderService:
    def __init__(self, notification_svc: NotificationService):
        self._notifier = notification_svc

    def place_order(self, email: str, item: str) -> dict:
        order = {"item": item, "status": "placed"}
        self._notifier.send(email, f"Order placed: {item}")
        return order


# --- Testing with Mocks ---

def test_place_order_sends_notification():
    """Mock the NotificationService to verify it's called correctly."""
    mock_notifier = Mock(spec=NotificationService)
    mock_notifier.send.return_value = True

    service = OrderService(mock_notifier)
    result = service.place_order("alice@test.com", "Laptop")

    assert result["status"] == "placed"
    mock_notifier.send.assert_called_once_with(
        "alice@test.com", "Order placed: Laptop"
    )


def test_place_order_notification_fails():
    """Test behavior when notification fails."""
    mock_notifier = Mock(spec=NotificationService)
    mock_notifier.send.side_effect = ConnectionError("Service down")

    service = OrderService(mock_notifier)
    with pytest.raises(ConnectionError):
        service.place_order("alice@test.com", "Laptop")


"""
=============================================================================
5. patch() — Mocking Imports and Globals
=============================================================================

patch replaces an object at a specific location for the duration of a test.

WHY DO WE NEED THIS?
Constructor injection lets you hand in a mock — but only when the dependency is
actually injected. Plenty of code creates its collaborators internally (WeatherApp
does WeatherService() in __init__) or reaches for a module-level function or global
you never got to pass in. There's no seam to swap through. patch reaches into the
namespace where the name is looked up, substitutes it for the duration of the test,
and restores it afterward — giving you a mock even when the design left you no hook.
"""


class WeatherService:
    def get_temperature(self, city: str) -> float:
        import requests
        resp = requests.get(f"https://api.weather.com/{city}")
        return resp.json()["temp"]


class WeatherApp:
    def __init__(self):
        self._service = WeatherService()

    def is_cold(self, city: str) -> bool:
        temp = self._service.get_temperature(city)
        return temp < 10.0


# Test using patch:
def test_is_cold():
    with patch.object(WeatherService, "get_temperature", return_value=5.0):
        app = WeatherApp()
        assert app.is_cold("NYC") is True

    with patch.object(WeatherService, "get_temperature", return_value=25.0):
        app = WeatherApp()
        assert app.is_cold("NYC") is False


"""
=============================================================================
6. TESTING PATTERNS (Design Pattern Specific)
=============================================================================

TESTING STRATEGY PATTERN:
"""

from abc import ABC, abstractmethod


class SortStrategy(ABC):
    @abstractmethod
    def sort(self, data: list) -> list:
        pass


class BubbleSort(SortStrategy):
    def sort(self, data):
        result = data.copy()
        for i in range(len(result)):
            for j in range(len(result) - 1):
                if result[j] > result[j + 1]:
                    result[j], result[j + 1] = result[j + 1], result[j]
        return result


class Sorter:
    def __init__(self, strategy: SortStrategy):
        self._strategy = strategy

    def sort(self, data):
        return self._strategy.sort(data)


def test_strategy_pattern():
    """Test by injecting concrete strategies."""
    sorter = Sorter(BubbleSort())
    assert sorter.sort([3, 1, 2]) == [1, 2, 3]

    mock_strategy = Mock(spec=SortStrategy)
    mock_strategy.sort.return_value = [1, 2, 3]
    sorter = Sorter(mock_strategy)
    result = sorter.sort([3, 1, 2])
    assert result == [1, 2, 3]
    mock_strategy.sort.assert_called_once_with([3, 1, 2])


"""
TESTING OBSERVER PATTERN:
"""


class EventEmitter:
    def __init__(self):
        self._listeners = []

    def on(self, callback):
        self._listeners.append(callback)

    def emit(self, data):
        for cb in self._listeners:
            cb(data)


def test_observer_pattern():
    """Use Mock as a spy to verify callbacks."""
    emitter = EventEmitter()
    spy = Mock()

    emitter.on(spy)
    emitter.emit("hello")
    emitter.emit("world")

    assert spy.call_count == 2
    spy.assert_any_call("hello")
    spy.assert_any_call("world")


"""
=============================================================================
7. TEST DOUBLES SUMMARY
=============================================================================

| Double | Purpose                        | Python tool                |
|--------|--------------------------------|----------------------------|
| Stub   | Return pre-configured values   | Mock(return_value=...)     |
| Mock   | Verify calls happened          | Mock() + assert_called_*   |
| Spy    | Record calls on real object    | wraps=real_object          |
| Fake   | Working alternative impl       | In-memory DB, dict store   |
| Patch  | Replace module-level objects   | @patch / patch.object      |

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. pytest: simple assert-based tests, fixtures, parametrize
2. Mock: verify interactions (was this called? with what args?)
3. Stub: provide canned responses (return_value, side_effect)
4. patch: replace imports/globals for isolated testing
5. Test each pattern's CONTRACTS, not implementation details
6. DIP makes testing easy — inject mocks through constructors
"""

if __name__ == "__main__":
    # Run with: pytest content/phase6_testing/module_6_1_unit_testing.py -v
    print("Run tests with: pytest <this_file> -v")
    print("\nRunning basic demos...")

    calc = Calculator()
    assert calc.add(2, 3) == 5
    print("  ✅ Calculator.add works")

    mock = Mock()
    mock(1, 2, key="val")
    mock.assert_called_once_with(1, 2, key="val")
    print("  ✅ Mock call assertion works")

    emitter = EventEmitter()
    spy = Mock()
    emitter.on(spy)
    emitter.emit("test")
    spy.assert_called_with("test")
    print("  ✅ Observer spy works")

    print("\n  All manual checks passed!")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs -- unittest.mock: Mock, patch, autospec, and asserting
#   calls on test doubles
#   https://docs.python.org/3/library/unittest.mock.html
# - Python docs -- unittest: TestCase, assertions, setUp/tearDown
#   fixtures
#   https://docs.python.org/3/library/unittest.html
# - Martin Fowler -- "Mocks Aren't Stubs": the test-double taxonomy
#   (mock/stub/fake/spy) and state-vs-behavior verification
#   https://martinfowler.com/articles/mocksArentStubs.html
# =============================================================================
