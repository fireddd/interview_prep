"""
Module 3.4: Decorator Pattern (GoF, NOT Python @decorator)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the GoF Decorator pattern do?
# A) Marks functions with @syntax
# B) Adds responsibilities to objects dynamically by wrapping them
# C) Creates objects
# D) Removes functionality

# Q2: How does GoF Decorator differ from Python's @decorator?
# A) They're identical
# B) GoF uses class wrapping with same interface; Python's @ wraps functions
# C) Python's @ is more powerful
# D) GoF is deprecated

# Q3: What makes decorators stackable?
# A) Using multiple @symbols
# B) Each decorator wraps the previous, maintaining the same interface
# C) Inheritance
# D) Global state

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — GoF Decorator adds responsibilities by wrapping
# Q2: B — Different mechanisms: class wrapping vs function wrapping
# Q3: B — Same interface allows stacking wrappers


# ============================================================================
# EXERCISE 1: Data Source with Encryption & Compression
# ============================================================================
# Task: Implement the classic Decorator example:
#   - DataSource interface: read() and write(data)
#   - FileDataSource (concrete)
#   - EncryptionDecorator wraps DataSource, encrypts/decrypts data
#   - CompressionDecorator wraps DataSource, compresses/decompresses
#   - Stack them: Compression(Encryption(FileDataSource()))

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
import base64
import zlib


class DataSource(ABC):
    @abstractmethod
    def write(self, data):
        pass

    @abstractmethod
    def read(self):
        pass


class InMemoryDataSource(DataSource):
    def __init__(self):
        self._data = ""

    def write(self, data):
        self._data = data
        print(f"[Store] Writing {len(data)} chars")

    def read(self):
        print(f"[Store] Reading {len(self._data)} chars")
        return self._data


class DataSourceDecorator(DataSource):
    def __init__(self, source):
        self._source = source

    def write(self, data):
        self._source.write(data)

    def read(self):
        return self._source.read()


class EncryptionDecorator(DataSourceDecorator):
    def write(self, data):
        encrypted = base64.b64encode(data.encode()).decode()
        print(f"[Encrypt] {len(data)} -> {len(encrypted)} chars")
        super().write(encrypted)

    def read(self):
        data = super().read()
        decrypted = base64.b64decode(data.encode()).decode()
        print(f"[Decrypt] {len(data)} -> {len(decrypted)} chars")
        return decrypted


class CompressionDecorator(DataSourceDecorator):
    def write(self, data):
        compressed = base64.b64encode(zlib.compress(data.encode())).decode()
        print(f"[Compress] {len(data)} -> {len(compressed)} chars")
        super().write(compressed)

    def read(self):
        data = super().read()
        decompressed = zlib.decompress(base64.b64decode(data.encode())).decode()
        print(f"[Decompress] {len(data)} -> {len(decompressed)} chars")
        return decompressed


# ============================================================================
# EXERCISE 2: Same Problem with Python @decorator
# ============================================================================
# Task: Implement encryption and compression as Python function decorators
#   - @encrypt wraps a write function
#   - @compress wraps a write function
#   - Show how Python decorators achieve similar goals differently

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
import functools


def encrypt(func):
    @functools.wraps(func)
    def wrapper(data):
        encrypted = base64.b64encode(data.encode()).decode()
        print(f"[py-encrypt] {len(data)} -> {len(encrypted)} chars")
        return func(encrypted)
    return wrapper


def compress(func):
    @functools.wraps(func)
    def wrapper(data):
        compressed = base64.b64encode(zlib.compress(data.encode())).decode()
        print(f"[py-compress] {len(data)} -> {len(compressed)} chars")
        return func(compressed)
    return wrapper


@compress
@encrypt
def store_data(data):
    print(f"[py-store] Storing {len(data)} chars")
    return data


# ============================================================================
# EXERCISE 3: Coffee Shop Decorator
# ============================================================================
# Task: Classic coffee shop example:
#   - BaseCoffee with cost() and description()
#   - MilkDecorator, SugarDecorator, WhipCreamDecorator
#   - Stack them for different combos

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class Coffee(ABC):
    @abstractmethod
    def cost(self):
        pass

    @abstractmethod
    def description(self):
        pass


class BaseCoffee(Coffee):
    def cost(self):
        return 2.00

    def description(self):
        return "Plain coffee"


class CoffeeDecorator(Coffee):
    def __init__(self, coffee):
        self._coffee = coffee

    def cost(self):
        return self._coffee.cost()

    def description(self):
        return self._coffee.description()


class MilkDecorator(CoffeeDecorator):
    def cost(self):
        return super().cost() + 0.50

    def description(self):
        return super().description() + " + milk"


class SugarDecorator(CoffeeDecorator):
    def cost(self):
        return super().cost() + 0.25

    def description(self):
        return super().description() + " + sugar"


class WhipCreamDecorator(CoffeeDecorator):
    def cost(self):
        return super().cost() + 0.75

    def description(self):
        return super().description() + " + whip cream"


def _verify():
    # Exercise 1: stacked decorators preserve data through a write/read round-trip
    src = CompressionDecorator(EncryptionDecorator(InMemoryDataSource()))
    payload = "Round-trip payload " * 5
    src.write(payload)
    assert src.read() == payload
    # a single decorator also composes correctly and round-trips
    enc = EncryptionDecorator(InMemoryDataSource())
    enc.write("secret")
    assert enc.read() == "secret"

    # Exercise 3: decorators compose cost and description additively, and stack
    assert BaseCoffee().cost() == 2.00
    assert MilkDecorator(BaseCoffee()).cost() == 2.50
    full = WhipCreamDecorator(SugarDecorator(MilkDecorator(BaseCoffee())))
    assert abs(full.cost() - (2.00 + 0.50 + 0.25 + 0.75)) < 1e-9
    assert full.description() == "Plain coffee + milk + sugar + whip cream"


if __name__ == "__main__":
    print("=== Exercise 1: GoF Decorator — Data Source ===")
    source = CompressionDecorator(EncryptionDecorator(InMemoryDataSource()))
    test_data = "Hello, World! " * 10
    print("Writing:")
    source.write(test_data)
    print("\nReading:")
    result = source.read()
    print(f"Match: {result == test_data}")

    print("\n=== Exercise 2: Python @decorator ===")
    stored = store_data("Hello from Python decorators!")

    print("\n=== Exercise 3: Coffee Shop ===")
    orders = [
        BaseCoffee(),
        MilkDecorator(BaseCoffee()),
        SugarDecorator(MilkDecorator(BaseCoffee())),
        WhipCreamDecorator(SugarDecorator(MilkDecorator(BaseCoffee()))),
    ]
    for coffee in orders:
        print(f"  {coffee.description()}: ${coffee.cost():.2f}")

    _verify()
    print("\n[OK] exercise_day_20.py verification passed")
