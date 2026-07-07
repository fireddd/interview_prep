"""
Module 3.1: Adapter Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Adapter pattern do?
# A) Creates new objects
# B) Converts the interface of a class into another interface clients expect
# C) Adds new behavior to objects
# D) Controls access to objects

# Q2: What is the difference between object adapter and class adapter?
# A) Object adapter uses composition; class adapter uses inheritance
# B) They are the same
# C) Class adapter uses composition; object adapter uses inheritance
# D) Object adapter is always better

# Q3: In Python, why is the Adapter pattern often simpler than in Java?
# A) Python is faster
# B) Duck typing means you often just need matching method names
# C) Python has built-in adapters
# D) Python doesn't need adapters

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Adapter converts one interface to another
# Q2: A — Object adapter = composition, Class adapter = inheritance
# Q3: B — Duck typing simplifies interface matching


# ============================================================================
# EXERCISE 1: XML to JSON Adapter
# ============================================================================
# Task: You have a third-party XMLParser that returns XML strings.
#   Your system expects JSON dicts.
#   Create an adapter that makes XMLParser work with your JSON-based system.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
import json


class XMLParser:
    def parse(self, data):
        return f"<data><name>{data['name']}</name><age>{data['age']}</age></data>"

    def get_data(self, xml_string):
        name = xml_string.split("<name>")[1].split("</name>")[0]
        age = xml_string.split("<age>")[1].split("</age>")[0]
        return {"name": name, "age": int(age)}


class JSONInterface:
    def to_json(self, data):
        return json.dumps(data)

    def from_json(self, json_string):
        return json.loads(json_string)


class XMLToJSONAdapter:
    def __init__(self, xml_parser):
        self._xml_parser = xml_parser

    def to_json(self, data):
        xml_string = self._xml_parser.parse(data)
        parsed = self._xml_parser.get_data(xml_string)
        return json.dumps(parsed)

    def from_json(self, json_string):
        data = json.loads(json_string)
        return data


# ============================================================================
# EXERCISE 2: Payment Gateway Adapter
# ============================================================================
# Task: You have two payment providers with different interfaces:
#   - StripeAPI: charge(amount_cents, currency, card_token)
#   - PayPalAPI: make_payment(amount_dollars, currency_code, payer_email)
#   Create adapters so both work with a unified interface:
#   - process(amount: float, currency: str, customer_id: str) -> bool

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
from typing import Protocol


class PaymentGateway(Protocol):
    def process(self, amount: float, currency: str, customer_id: str) -> bool:
        ...


class StripeAPI:
    def charge(self, amount_cents, currency, card_token):
        print(f"[Stripe] Charging {amount_cents} cents ({currency}) to card {card_token}")
        return {"status": "success", "id": "ch_123"}


class PayPalAPI:
    def make_payment(self, amount_dollars, currency_code, payer_email):
        print(f"[PayPal] Payment of ${amount_dollars} {currency_code} from {payer_email}")
        return True


class StripeAdapter:
    def __init__(self, stripe_api):
        self._stripe = stripe_api

    def process(self, amount: float, currency: str, customer_id: str) -> bool:
        result = self._stripe.charge(int(amount * 100), currency, customer_id)
        return result.get("status") == "success"


class PayPalAdapter:
    def __init__(self, paypal_api):
        self._paypal = paypal_api

    def process(self, amount: float, currency: str, customer_id: str) -> bool:
        return self._paypal.make_payment(amount, currency, customer_id)


class PaymentProcessor:
    def __init__(self, gateway: PaymentGateway):
        self._gateway = gateway

    def pay(self, amount, currency, customer_id):
        return self._gateway.process(amount, currency, customer_id)


# ============================================================================
# EXERCISE 3: Legacy Logger Adapter
# ============================================================================
# Task: Adapt an old logger (write_log(level, msg, timestamp))
#   to a new interface (info(msg), error(msg), debug(msg))

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================
from datetime import datetime


class LegacyLogger:
    def write_log(self, level, message, timestamp):
        print(f"[{timestamp}] {level}: {message}")


class ModernLoggerAdapter:
    def __init__(self, legacy_logger):
        self._logger = legacy_logger

    def _now(self):
        return datetime.now().isoformat()

    def info(self, message):
        self._logger.write_log("INFO", message, self._now())

    def error(self, message):
        self._logger.write_log("ERROR", message, self._now())

    def debug(self, message):
        self._logger.write_log("DEBUG", message, self._now())


def _verify():
    # Exercise 1: adapter converts to JSON and round-trips through XML
    adp = XMLToJSONAdapter(XMLParser())
    out = adp.to_json({"name": "Bob", "age": 25})
    parsed = json.loads(out)
    assert parsed == {"name": "Bob", "age": 25}, parsed
    assert adp.from_json(out) == {"name": "Bob", "age": 25}
    # age survives the XML round-trip as an int
    assert isinstance(parsed["age"], int)

    # Exercise 2: both providers expose the unified process() interface
    stripe = PaymentProcessor(StripeAdapter(StripeAPI()))
    paypal = PaymentProcessor(PayPalAdapter(PayPalAPI()))
    assert stripe.pay(49.99, "USD", "card_tok") is True
    assert paypal.pay(49.99, "USD", "u@e.com") is True

    # Stripe adapter maps the unified interface onto the adaptee (dollars -> cents)
    class _SpyStripe:
        def __init__(self):
            self.args = None

        def charge(self, amount_cents, currency, card_token):
            self.args = (amount_cents, currency, card_token)
            return {"status": "success"}

    spy = _SpyStripe()
    assert StripeAdapter(spy).process(50.0, "EUR", "tok") is True
    assert spy.args == (5000, "EUR", "tok"), spy.args

    # Exercise 3: modern methods map to legacy write_log with correct levels
    class _SpyLogger:
        def __init__(self):
            self.calls = []

        def write_log(self, level, message, timestamp):
            self.calls.append((level, message))

    spy_log = _SpyLogger()
    ml = ModernLoggerAdapter(spy_log)
    ml.info("a")
    ml.error("b")
    ml.debug("c")
    assert spy_log.calls == [("INFO", "a"), ("ERROR", "b"), ("DEBUG", "c")], spy_log.calls


if __name__ == "__main__":
    print("=== Exercise 1: XML to JSON Adapter ===")
    xml_parser = XMLParser()
    adapter = XMLToJSONAdapter(xml_parser)
    json_out = adapter.to_json({"name": "Alice", "age": 30})
    print(f"JSON output: {json_out}")
    data_back = adapter.from_json(json_out)
    print(f"Parsed back: {data_back}")

    print("\n=== Exercise 2: Payment Gateway Adapter ===")
    stripe_processor = PaymentProcessor(StripeAdapter(StripeAPI()))
    paypal_processor = PaymentProcessor(PayPalAdapter(PayPalAPI()))

    print(stripe_processor.pay(49.99, "USD", "card_tok_123"))
    print(paypal_processor.pay(49.99, "USD", "user@email.com"))

    print("\n=== Exercise 3: Legacy Logger Adapter ===")
    logger = ModernLoggerAdapter(LegacyLogger())
    logger.info("Application started")
    logger.error("Connection failed")
    logger.debug("Variable x = 42")

    _verify()
    print("\n[OK] exercise_day_17.py verification passed")
