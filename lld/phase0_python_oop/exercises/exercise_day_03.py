"""
Module 0.3: Python-Specific OOP Features
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does @property allow you to do?
# A) Make an attribute read-only
# B) Access a method like an attribute (without parentheses) 
# C) Both A and B
# D) Neither

# Q2: What does @dataclass automatically generate?
# A) __init__ and __repr__
# B) __init__, __repr__, and __eq__
# C) Only __init__
# D) __init__, __repr__, __eq__, and __hash__

# Q3: How do you create an abstract method in Python?
# A) Using the `abstract` keyword
# B) Using @abstractmethod from abc module
# C) Raising NotImplementedError
# D) Both B and C work, but B is the proper way

# Q4: What is a Protocol (typing.Protocol)?
# A) A network protocol implementation
# B) Structural subtyping — matches if methods exist, no inheritance needed
# C) Same as ABC
# D) An interface that must be explicitly implemented

# Q5: In Python's MRO (Method Resolution Order), which algorithm is used?
# A) Depth-first search
# B) Breadth-first search
# C) C3 linearization
# D) Random order

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: C — @property enables attribute-like access and can be read-only
# Q2: B — @dataclass generates __init__, __repr__, and __eq__ by default
# Q3: D — Both work, but @abstractmethod is the proper ABC approach
# Q4: B — Protocols enable structural subtyping (like Go interfaces)
# Q5: C — Python uses C3 linearization for MRO


# ============================================================================
# EXERCISE 1: Properties — Pythonic Getters/Setters
# ============================================================================
# Task: Create a Temperature class that:
#   - Stores temperature internally in Celsius
#   - Has celsius property (get/set)
#   - Has fahrenheit property (get/set, converts automatically)
#   - Has kelvin property (get only)
#   - Validates that temperature cannot go below absolute zero (-273.15°C)

# --- YOUR CODE HERE ---
class Temperature:
    def __init__(self, temperature, unit):
        self.temperature = temperature
        self.unit = unit

    @property
    def celsius(self):
        self.unit = "C"
        return self.temperature

    @celsius.setter
    def set_celsius(self, value):
        self.temperature = value

    @celsius.getter
    def get_celsius(self):
        return self.temperature




# ============================================================================
# SOLUTION 1
# ============================================================================

class Temperature:
    def __init__(self, celsius=0.0):
        self.celsius = celsius

    @property
    def celsius(self):
        return self._celsius

    @celsius.setter
    def celsius(self, value):
        if value < -273.15:
            raise ValueError("Temperature cannot be below absolute zero (-273.15°C)")
        self._celsius = float(value)

    @property
    def fahrenheit(self):
        return self._celsius * 9 / 5 + 32

    @fahrenheit.setter
    def fahrenheit(self, value):
        self.celsius = (value - 32) * 5 / 9

    @property
    def kelvin(self):
        return self._celsius + 273.15

    def __repr__(self):
        return f"Temperature({self._celsius}°C)"


# ============================================================================
# EXERCISE 2: Dataclasses
# ============================================================================
# Task: Create a Product dataclass that:
#   - Has name (str), price (float), quantity (int, default=0)
#   - Has a computed property total_value = price * quantity
#   - Is orderable by price (use order=True or implement manually)
#   - Has a post_init validation: price must be >= 0

# --- YOUR CODE HERE ---
from dataclasses import dataclass, field

@dataclass(order=True)
class Product:
    sort_index: float = field(init=False, repr=False)
    name = str
    price = float
    quantity: int


from dataclasses import dataclass, field

@dataclass(order=True)
class Product:
	sort_index: float = field(init=False, repr=False)  # used only for ordering (by price)
	name: str
	price: float
	quantity: int = 0

	def __post_init__(self):
		if self.price < 0:
			raise ValueError("price can't be -ve")
		self.sort_index = self.price  # ordering uses price only, not name

	@property
	def value(self):
		return self.price * self.quantity
	
p = Product("a",2,4)
print(p.value) 
# ============================================================================
# SOLUTION 2
# ============================================================================
from dataclasses import dataclass, field


@dataclass(order=True)
class Product:
    sort_index: float = field(init=False, repr=False)
    name: str
    price: float
    quantity: int = 0

    def __post_init__(self):
        if self.price < 0:
            raise ValueError("Price cannot be negative")
        self.sort_index = self.price

    @property
    def total_value(self):
        return self.price * self.quantity


# ============================================================================
# EXERCISE 3: ABC (Abstract Base Classes)
# ============================================================================
# Task: Create an abstract PaymentProcessor with:
#   - Abstract methods: authorize(amount), capture(payment_id), refund(payment_id)
#   - Concrete method: process(amount) that calls authorize then capture
#   - Implement StripeProcessor and PayPalProcessor
#   - Each prints what it's doing

# --- YOUR CODE HERE ---
from abc import ABC, abstractmethod

class PaymentProcessor(ABC):
	@abstractmethod
	def authorize(self, amount):
		pass

	@abstractmethod
	def capture(self, payment_id):
		pass


	def process(self, amount):
		payment_id = self.authorize(amount)
		captured = self.capture(payment_id)

class Stripe(PaymentProcessor):

	def authorize(self, amount):
		print("stripe auth")

	def capture(self, payment_id):
		print("stripe capture")

class Paypal(PaymentProcessor):

	def authorize(self, amount):
		print("Paypal auth")

	def capture(self, payment_id):
		print("Paypal capture")

s1 = Stripe()
s1.process(100)
p1 = Paypal()
p1.process(12)

# ============================================================================
# SOLUTION 3
# ============================================================================
from abc import ABC, abstractmethod


class PaymentProcessor(ABC):
    @abstractmethod
    def authorize(self, amount):
        pass

    @abstractmethod
    def capture(self, payment_id):
        pass

    @abstractmethod
    def refund(self, payment_id):
        pass

    def process(self, amount):
        payment_id = self.authorize(amount)
        self.capture(payment_id)
        return payment_id


class StripeProcessor(PaymentProcessor):
    def authorize(self, amount):
        print(f"[Stripe] Authorizing ${amount:.2f}")
        return f"stripe_pay_{id(self)}"

    def capture(self, payment_id):
        print(f"[Stripe] Capturing {payment_id}")

    def refund(self, payment_id):
        print(f"[Stripe] Refunding {payment_id}")


class PayPalProcessor(PaymentProcessor):
    def authorize(self, amount):
        print(f"[PayPal] Authorizing ${amount:.2f}")
        return f"paypal_pay_{id(self)}"

    def capture(self, payment_id):
        print(f"[PayPal] Capturing {payment_id}")

    def refund(self, payment_id):
        print(f"[PayPal] Refunding {payment_id}")


# ============================================================================
# EXERCISE 4: Protocols (Structural Subtyping)
# ============================================================================
# Task: Create a Drawable Protocol that requires a draw() method.
#   - Create Circle and TextBox that implement draw() WITHOUT inheriting
#   - Create a render(items: list[Drawable]) function
#   - Show that it works via duck typing

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 4
# ============================================================================
from typing import Protocol, runtime_checkable


@runtime_checkable
class Drawable(Protocol):
    def draw(self) -> str:
        ...


class DrawableCircle:
    def __init__(self, radius):
        self._radius = radius

    def draw(self) -> str:
        return f"Drawing circle with radius {self._radius}"


class TextBox:
    def __init__(self, text):
        self._text = text

    def draw(self) -> str:
        return f"Drawing textbox: '{self._text}'"


def render(items: list[Drawable]):
    for item in items:
        print(item.draw())


# ============================================================================
# EXERCISE 5: Multiple Inheritance & MRO
# ============================================================================
# Task: Create a diamond inheritance scenario:
#   - Base class: Animal with speak()
#   - Flyer(Animal) with fly()
#   - Swimmer(Animal) with swim()
#   - Duck(Flyer, Swimmer) — inherits from both
#   - Print the MRO to understand resolution order
#   - Use super() properly in __init__

# --- YOUR CODE HERE ---

from abc import ABC, abstractmethod
class Animal(ABC):
    def __init__(self, name, **kwargs):
        self.name = name

    @abstractmethod
    def speak(self):
        pass
class Flyer(Animal):
    def __init__(self, name, wing_span, **kwargs):
        super().__init__(name, **kwargs)
        self.wing_span = wing_span
    def speak(self):
        print("flyer")
    def fly(self):
        print("flyer")
class Swimmer(Animal):
    def __init__(self, name, speed, **kwargs):
        super().__init__(name, **kwargs)
        self.speed = speed
    def speak(self):
        print("Swimmer")

    def swim(self):
        print("Swimmer")
from abc import ABC, abstractmethod
class Animal(ABC):
	def __init__(self, name, **kwargs):
		self.name = name
	@abstractmethod
	def speak(self):
		pass

class Flyer(Animal):
	def __init__(self, name, wing_span=1.0, **kwargs):
		super().__init__(name, **kwargs)
		self.wing_span = wing_span
	def speak(self):
		print("flyer")
	def fly(self):
		print("flyer")

class Swimmer(Animal):
	def __init__(self, name, speed, **kwargs):
		super().__init__(name, **kwargs)
		self.speed = speed
	def speak(self):
		print("Swimmer")
	def swim(self):
		print("Swimmer")

class Duck(Flyer, Swimmer):
	def __init__(self, name, wing_span, speed):
		super().__init__(name, wing_span=wing_span, speed=speed)
	def speak(self):
		print("Duck")

d = Duck("abc", 1.0, 2.4)
print([c.__name__ for c in Duck.__mro__])
d.speak()


# ============================================================================
# SOLUTION 5
# ============================================================================

class Animal:
    def __init__(self, name):
        self._name = name

    def speak(self):
        return f"{self._name} makes a sound"


class Flyer(Animal):
    def __init__(self, name, wing_span=1.0):
        super().__init__(name)
        self._wing_span = wing_span

    def fly(self):
        return f"{self._name} flies with wingspan {self._wing_span}m"


class Swimmer(Animal):
    def __init__(self, name, swim_speed=5.0):
        super().__init__(name)
        self._swim_speed = swim_speed

    def swim(self):
        return f"{self._name} swims at {self._swim_speed} km/h"


class DuckBird(Flyer, Swimmer):
    def __init__(self, name):
        super().__init__(name, wing_span=0.8)

    def speak(self):
        return f"{self._name} says Quack!"


def _verify():
    import math as _math
    # Exercise 1: Temperature properties + absolute-zero validation
    t = Temperature(100)
    assert t.fahrenheit == 212.0
    assert t.kelvin == 373.15
    t.fahrenheit = 32
    assert _math.isclose(t.celsius, 0.0, abs_tol=1e-9)
    try:
        Temperature(-300)
        raise AssertionError("below absolute zero must raise ValueError")
    except ValueError:
        pass
    # Exercise 2: Product dataclass — computed value + price ordering + validation
    p1 = Product("Laptop", 999.99, 5)
    p2 = Product("Mouse", 29.99, 20)
    assert _math.isclose(p1.total_value, 4999.95)
    assert p1 > p2                                   # ordered by price via sort_index
    try:
        Product("Bad", -1.0)
        raise AssertionError("negative price must raise ValueError")
    except ValueError:
        pass
    # Exercise 3: PaymentProcessor template method returns the auth id, abstract enforced
    pid = StripeProcessor().process(10)
    assert pid.startswith("stripe_pay_")
    try:
        PaymentProcessor()
        raise AssertionError("abstract PaymentProcessor must not instantiate")
    except TypeError:
        pass
    # Exercise 4: Protocol structural subtyping (runtime_checkable)
    assert DrawableCircle(1).draw() == "Drawing circle with radius 1"
    assert isinstance(DrawableCircle(1), Drawable)
    assert isinstance(TextBox("x"), Drawable)
    assert not isinstance(object(), Drawable)
    # Exercise 5: MRO / cooperative super()
    d = DuckBird("Donald")
    assert [c.__name__ for c in DuckBird.__mro__] == [
        "DuckBird", "Flyer", "Swimmer", "Animal", "object"]
    assert d.speak() == "Donald says Quack!"
    assert "flies" in d.fly() and "swims" in d.swim()


if __name__ == "__main__":
    print("=== Exercise 1: Temperature Properties ===")
    t = Temperature(100)
    print(f"{t.celsius}°C = {t.fahrenheit}°F = {t.kelvin}K")
    t.fahrenheit = 32
    print(f"32°F = {t.celsius}°C")

    print("\n=== Exercise 2: Dataclasses ===")
    p1 = Product("Laptop", 999.99, 5)
    p2 = Product("Mouse", 29.99, 20)
    print(f"{p1}, total value: ${p1.total_value:.2f}")
    print(f"Laptop > Mouse by price? {p1 > p2}")

    print("\n=== Exercise 3: Payment Processors ===")
    for processor in [StripeProcessor(), PayPalProcessor()]:
        pid = processor.process(99.99)
        processor.refund(pid)
        print()

    print("=== Exercise 4: Protocols ===")
    items = [DrawableCircle(5), TextBox("Hello")]
    render(items)
    print(f"Is DrawableCircle Drawable? {isinstance(DrawableCircle(1), Drawable)}")

    print("\n=== Exercise 5: MRO ===")
    d = DuckBird("Donald")
    print(d.speak())
    print(d.fly())
    print(f"MRO: {[c.__name__ for c in DuckBird.__mro__]}")

    _verify()
    print("[OK] exercise_day_03.py verification passed")
