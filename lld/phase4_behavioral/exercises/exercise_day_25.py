"""
Module 4.2: Observer Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Observer pattern do?
# A) Creates objects
# B) Defines a one-to-many dependency where state changes notify all dependents
# C) Encapsulates algorithms
# D) Wraps objects

# Q2: What are the two main roles?
# A) Creator and Product
# B) Subject (Observable) and Observer
# C) Sender and Receiver
# D) Producer and Consumer

# Q3: In Python, how can you trigger notifications on attribute change?
# A) Using @staticmethod
# B) Using @property setters or __setattr__
# C) Using metaclasses only
# D) It's not possible

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Observer is a one-to-many notification pattern
# Q2: B — Subject and Observer
# Q3: B — Property setters or __setattr__ can trigger notifications


# ============================================================================
# EXERCISE 1: E-commerce Event System
# ============================================================================
# Task: Build an event system for an e-commerce app:
#   - EventManager with subscribe(event, listener) and emit(event, data)
#   - Events: "order_placed", "order_shipped", "order_delivered"
#   - Listeners: InventoryService, EmailService, AnalyticsService
#   - Each listener reacts differently to each event

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from collections import defaultdict
from typing import Protocol


class EventListener(Protocol):
    def handle(self, event: str, data: dict) -> None:
        ...


class EventManager:
    def __init__(self):
        self._listeners = defaultdict(list)

    def subscribe(self, event, listener):
        self._listeners[event].append(listener)

    def unsubscribe(self, event, listener):
        self._listeners[event].remove(listener)

    def emit(self, event, data=None):
        for listener in self._listeners.get(event, []):
            listener.handle(event, data or {})


class InventoryService:
    def handle(self, event, data):
        if event == "order_placed":
            print(f"[Inventory] Reserving stock for order #{data.get('order_id')}")
        elif event == "order_shipped":
            print(f"[Inventory] Reducing stock for order #{data.get('order_id')}")


class EmailService:
    def handle(self, event, data):
        templates = {
            "order_placed": "Your order has been confirmed!",
            "order_shipped": "Your order is on its way!",
            "order_delivered": "Your order has been delivered!",
        }
        msg = templates.get(event, "")
        print(f"[Email] To {data.get('email', 'N/A')}: {msg}")


class AnalyticsService:
    def __init__(self):
        self.events = []

    def handle(self, event, data):
        self.events.append({"event": event, **data})
        print(f"[Analytics] Tracked: {event} (total: {len(self.events)})")


# ============================================================================
# EXERCISE 2: Stock Price Observer
# ============================================================================
# Task: Create a StockMarket observable:
#   - set_price(symbol, price) updates and notifies observers
#   - Observers: PriceDisplay, PriceAlert (alert if price > threshold)
#   - Use @property for reactive notification

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class StockMarket:
    def __init__(self):
        self._prices = {}
        self._observers = []

    def add_observer(self, observer):
        self._observers.append(observer)

    def remove_observer(self, observer):
        self._observers.remove(observer)

    def set_price(self, symbol, price):
        old_price = self._prices.get(symbol)
        self._prices[symbol] = price
        for observer in self._observers:
            observer.on_price_change(symbol, price, old_price)

    def get_price(self, symbol):
        return self._prices.get(symbol)


class PriceDisplay:
    def on_price_change(self, symbol, new_price, old_price):
        change = ""
        if old_price:
            diff = new_price - old_price
            pct = (diff / old_price) * 100
            arrow = "📈" if diff > 0 else "📉"
            change = f" {arrow} ({pct:+.1f}%)"
        print(f"[Display] {symbol}: ${new_price:.2f}{change}")


class PriceAlert:
    def __init__(self, symbol, threshold):
        self._symbol = symbol
        self._threshold = threshold
        self._triggered = False

    def on_price_change(self, symbol, new_price, old_price):
        if symbol != self._symbol:
            return
        if new_price > self._threshold and not self._triggered:
            print(f"[Alert] {symbol} exceeded ${self._threshold:.2f}! Current: ${new_price:.2f}")
            self._triggered = True
        elif new_price <= self._threshold:
            self._triggered = False


def _verify():
    # Observer: emit notifies every subscriber of that event
    mgr = EventManager()
    analytics = AnalyticsService()
    inv = InventoryService()
    mgr.subscribe("order_placed", analytics)
    mgr.subscribe("order_placed", inv)
    mgr.subscribe("order_shipped", analytics)
    mgr.emit("order_placed", {"order_id": "X"})
    mgr.emit("order_shipped", {"order_id": "X"})
    assert len(analytics.events) == 2, analytics.events
    assert analytics.events[0]["event"] == "order_placed"
    assert analytics.events[1]["event"] == "order_shipped"

    # unsubscribe removes a listener -> no further notifications
    mgr.unsubscribe("order_placed", analytics)
    mgr.emit("order_placed", {"order_id": "Y"})
    assert len(analytics.events) == 2  # unchanged

    # StockMarket observer: threshold alert fires once, resets below threshold
    market = StockMarket()
    alert = PriceAlert("AAPL", 200.0)
    market.add_observer(alert)
    market.set_price("AAPL", 150.0)
    market.set_price("AAPL", 195.0)
    assert alert._triggered is False
    market.set_price("AAPL", 205.0)
    assert alert._triggered is True   # crossed above threshold
    market.set_price("AAPL", 210.0)
    assert alert._triggered is True   # stays latched, no re-alert
    market.set_price("AAPL", 190.0)
    assert alert._triggered is False  # reset when back below threshold
    assert market.get_price("AAPL") == 190.0

    # observer only reacts to its own symbol
    alert2 = PriceAlert("MSFT", 100.0)
    market.add_observer(alert2)
    market.set_price("AAPL", 500.0)
    assert alert2._triggered is False


if __name__ == "__main__":
    print("=== Exercise 1: E-commerce Events ===")
    events = EventManager()
    inventory = InventoryService()
    email = EmailService()
    analytics = AnalyticsService()

    events.subscribe("order_placed", inventory)
    events.subscribe("order_placed", email)
    events.subscribe("order_placed", analytics)
    events.subscribe("order_shipped", inventory)
    events.subscribe("order_shipped", email)
    events.subscribe("order_shipped", analytics)
    events.subscribe("order_delivered", email)
    events.subscribe("order_delivered", analytics)

    order_data = {"order_id": "ORD-001", "email": "alice@example.com"}
    for event in ["order_placed", "order_shipped", "order_delivered"]:
        print(f"\n--- Emitting: {event} ---")
        events.emit(event, order_data)

    print("\n=== Exercise 2: Stock Market Observer ===")
    market = StockMarket()
    display = PriceDisplay()
    alert = PriceAlert("AAPL", 200.0)

    market.add_observer(display)
    market.add_observer(alert)

    for price in [150.0, 180.0, 195.0, 205.0, 210.0, 190.0]:
        market.set_price("AAPL", price)

    _verify()
    print("[OK] exercise_day_25.py verification passed")
