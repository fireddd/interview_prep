"""
Module 0.4: First-Class Functions & Closures
Exercises & Solutions
"""
import datetime
# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does "first-class function" mean in Python?
# A) Functions that are defined first in the file
# B) Functions can be passed as arguments, returned, and assigned to variables
# C) Functions that have priority in execution
# D) Functions defined in the main class

# Q2: What is a closure?
# A) A function that closes a file
# B) A nested function that captures variables from its enclosing scope
# C) A function that cannot be called
# D) A function that runs only once

# Q3: What does functools.partial do?
# A) Runs a function partially
# B) Creates a new function with some arguments pre-filled
# C) Splits a function into parts
# D) Executes only part of a function

# Q4: What is the output?
#   def make_adder(n):
#       def adder(x):
#           return x + n
#       return adder
#   add5 = make_adder(5)
#   print(add5(3))
#
# A) 5
# B) 3
# C) 8
# D) Error

# Q5: What does a Python decorator fundamentally do?
# A) Adds colors to function output
# B) Wraps a function with another function, modifying its behavior
# C) Decorates the class hierarchy
# D) Marks a function as deprecated

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Functions are objects that can be passed around
# Q2: B — Closures capture and remember the enclosing scope
# Q3: B — partial freezes some arguments of a function
# Q4: C — Closure captures n=5, so adder(3) returns 3+5=8
# Q5: B — Decorators wrap functions to extend behavior


# ============================================================================
# EXERCISE 1: Strategy Pattern — Class-based vs Function-based
# ============================================================================
# Task: Implement a discount calculator two ways:
#   Way 1: Class-based (Java-style Strategy)
#     - DiscountStrategy ABC with calculate(price) method
#     - NoDiscount, PercentageDiscount(percent), FixedDiscount(amount)
#   Way 2: Function-based (Pythonic)
#     - Dict mapping strategy names to functions
#     - Each function takes price and returns discounted price

# --- YOUR CODE HERE ---

from abc import ABC, abstractmethod
from turtledemo.penrose import start
from warnings import catch_warnings


class DiscountStrategy(ABC):
	def calculate(self, price):
		pass

class FlatDiscountStrategy(DiscountStrategy):
	def __init__(self, discount):
		self.discount = discount

	def calculate(self, price):
		return price - self.discount

class PercentageDiscountStrategy(DiscountStrategy):
	def __init__(self, discount):
		self.discount = discount

	def calculate(self, price):
		return (1-self.discount)*price

pc = PercentageDiscountStrategy(0.5)
print(pc.calculate(100))
fc = FlatDiscountStrategy(10)
print(fc.calculate(100))

# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
from functools import partial, cache


class DiscountStrategy(ABC):
    @abstractmethod
    def calculate(self, price):
        pass


class NoDiscount(DiscountStrategy):
    def calculate(self, price):
        return price


class PercentageDiscount(DiscountStrategy):
    def __init__(self, percent):
        self._percent = percent

    def calculate(self, price):
        return price * (1 - self._percent / 100)


class FixedDiscount(DiscountStrategy):
    def __init__(self, amount):
        self._amount = amount

    def calculate(self, price):
        return max(0, price - self._amount)


def no_discount(price):
    return price


def percentage_discount(price, percent):
    return price * (1 - percent / 100)


def fixed_discount(price, amount):
    return max(0, price - amount)

DISCOUNT_STRATEGIES = {
    "none": no_discount,
    "percent_10": partial(percentage_discount, percent=10),
    "percent_20": partial(percentage_discount, percent=20),
    "fixed_50": partial(fixed_discount, amount=50),
}


# ============================================================================
# EXERCISE 2: Closures — Function Factory
# ============================================================================
# Task: Create a make_validator(min_val, max_val) closure that:
#   - Returns a function that checks if a value is within [min_val, max_val]
#   - The returned function should also store a .calls attribute counting invocations

# --- YOUR CODE HERE ---
def make_validator(min_val, max_val):

	def verify(value):
		verify.calls = verify.calls + 1
		return min_val <= value <= max_val

	verify.calls = 0
	return verify


def validator(tmin, tmax):
    def verify(value):
        verify.calls = verify.calls + 1
        return value >= tmin and value <= tmax
    verify.calls = 0
    return verify
# ============================================================================
# SOLUTION 2
# ============================================================================

# --- Way A: closure (state lives as an attribute ON the function object) ---
# `validate.calls = 0` (below the def) is where the counter is DEFINED — once
# per make_validator() call. It needs no `nonlocal`: we mutate an ATTRIBUTE of
# the function object, not a variable binding in the enclosing scope.
def make_validator(min_val, max_val):
    def validate(value):
        validate.calls += 1
        return min_val <= value <= max_val
    validate.calls = 0
    return validate


# --- Way B: callable class (same behavior; state is explicit instance attrs) ---
# A closure carrying state is a "poor man's object" — so the class just makes it
# explicit. __init__ replaces the factory; self.calls replaces validate.calls;
# __call__ makes the instance callable exactly like the returned closure.
# Prefer this when the state should be discoverable (v.calls, v.min_val), when
# you may add methods later (reset(), hit_rate()), or when you'd subclass it.
class Validator:
    def __init__(self, min_val, max_val):
        self.min_val = min_val
        self.max_val = max_val
        self.calls = 0

    def __call__(self, value):
        self.calls += 1
        return self.min_val <= value <= self.max_val


# ============================================================================
# EXERCISE 3: Decorators — Build Your Own
# ============================================================================
# Task: Create three decorators:
#   1. @timer — prints how long the function took
#   2. @retry(max_attempts=3) — retries function on exception
#   3. @memoize — caches results based on arguments
def timer(func):
    def wrapper(*args, **kwargs):
        start = datetime.datetime.now()
        result = func(*args, **kwargs)
        end = datetime.datetime.now()
        print("time", end-start)
        return result
    return wrapper

def retry(max_attempts=5):
    def decorator(func):
        def wrapper(*args, **kwargs):
            for i in range(max_attempts):
                try:
                    result = func(*args, **kwargs)
                    return result
                except:
                    time.sleep(1)
        return wrapper
    return decorator

def memoize(func):
    cache = {}
    def wrapper(*args, **kwargs):
        if not args in cache:
            result = func(*args, **kwargs)
            cache[args] = result
            return result
        return cache[args]
    wrapper.cache = cache
    return wrapper
# --- YOUR CODE HERE ---

	# ============================================================================
	# EXERCISE 3: Decorators — Build Your Own
	# ============================================================================
	# Task: Create three decorators:
	#   1. @timer — prints how long the function took
	#   2. @retry(max_attempts=3) — retries function on exception
	#   3. @memoize — caches results based on arguments

import time
import functools

def timer(func):
	@functools.wraps(func)
	def wrapper(*args, **kwargs):
		start = time.perf_counter()
		result = func(*args, **kwargs)
		delta = time.perf_counter() - start
		print("time taken"+ str(delta))
		return result

	return wrapper

@timer
def solve():
	va =  1 + 2
	print(va)

solve()

def retry(max_retry=3):
	def decorator(func):
		@functools.wraps(func)
		def wrapper(*args, **kwargs):
			last_exception = None
			for i in range(max_retry):
				try:
					return func(*args, **kwargs)
				except Exception as e:
					last_exception = e
					print("Exception caught")
			raise last_exception
		return wrapper
	return decorator

attempt_count = 0

@retry(max_retry=3)
def flaky_function():
    global attempt_count
    attempt_count += 1
    if attempt_count < 3:
        raise ConnectionError("Server down")
    return "Success!"

print(f"Result: {flaky_function()}")


# ============================================================================
# SOLUTION 3
# ============================================================================
import time
import functools


def timer(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        print(f"{func.__name__} took {elapsed:.4f}s")
        return result
    return wrapper


def retry(max_attempts=3):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    print(f"Attempt {attempt}/{max_attempts} failed: {e}")
            raise last_exception
        return wrapper
    return decorator

'''
def memoize(func):
    cache = {}
    def wrapper(*args, **kwargs):
        if not args in cache:
            result = func(*args, **kwargs)
            cache[args] = result
            return result
        return cache[args]
    wrapper.cache = cache
    return wrapper
'''
def memoize(func):
    cache = {}

    @functools.wraps(func)
    def wrapper(*args):
        if args not in cache:
            cache[args] = func(*args)
        return cache[args]
    wrapper.cache = cache
    return wrapper


# ============================================================================
# EXERCISE 4: Higher-Order Functions
# ============================================================================
# Task: Create a pipeline function that:
#   - Takes a list of single-argument functions
#   - Returns a new function that applies them in sequence
#   - pipeline(f, g, h)(x) == h(g(f(x)))

# --- YOUR CODE HERE ---

def pipeline(functions):
    def wrapper(value):
        result = value
        for func in functions:
            result = func(result)
        return result
    return wrapper

# ============================================================================
# SOLUTION 4
# ============================================================================

def pipeline(*functions):
    def execute(value):
        result = value
        for func in functions:
            result = func(result)
        return result
    return execute


def _verify():
    import math as _math
    # Exercise 1: Strategy — class-based and function-based give the same numbers
    assert NoDiscount().calculate(200) == 200
    assert _math.isclose(PercentageDiscount(20).calculate(200), 160.0)
    assert FixedDiscount(50).calculate(200) == 150
    assert FixedDiscount(500).calculate(200) == 0          # clamped at 0, not negative
    assert DISCOUNT_STRATEGIES["none"](200) == 200
    assert _math.isclose(DISCOUNT_STRATEGIES["percent_10"](200), 180.0)
    assert _math.isclose(DISCOUNT_STRATEGIES["percent_20"](200), 160.0)
    assert DISCOUNT_STRATEGIES["fixed_50"](200) == 150
    # Exercise 2: closure validator + .calls counter
    v = make_validator(0, 150)
    assert v(25) is True
    assert v(200) is False
    assert v(-1) is False
    assert v.calls == 3
    # Exercise 2 (class form): identical behavior via a callable class
    cv = Validator(0, 150)
    assert cv(25) is True
    assert cv(200) is False
    assert cv(-1) is False
    assert cv.calls == 3
    # Exercise 3: decorators
    @memoize
    def fib(n):
        return n if n < 2 else fib(n - 1) + fib(n - 2)
    assert fib(10) == 55
    assert (10,) in fib.cache                                # results are cached

    calls = {"n": 0}
    @retry(max_attempts=3)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("down")
        return "ok"
    assert flaky() == "ok" and calls["n"] == 3              # retried until success

    @retry(max_attempts=2)
    def always_fail():
        raise ValueError("nope")
    try:
        always_fail()
        raise AssertionError("retry must re-raise after exhausting attempts")
    except ValueError:
        pass

    @timer
    def named():
        return 42
    assert named() == 42 and named.__name__ == "named"      # functools.wraps preserved
    # Exercise 4: pipeline applies left-to-right: ((5*2)+10)**2 == 400
    transform = pipeline(lambda x: x * 2, lambda x: x + 10, lambda x: x ** 2)
    assert transform(5) == 400


if __name__ == "__main__":
    print("=== Exercise 1: Strategy Pattern ===")
    price = 200

    print("Class-based:")
    for strategy in [NoDiscount(), PercentageDiscount(20), FixedDiscount(50)]:
        print(f"  {strategy.__class__.__name__}: ${strategy.calculate(price):.2f}")

    print("Function-based:")
    for name, fn in DISCOUNT_STRATEGIES.items():
        print(f"  {name}: ${fn(price):.2f}")

    print("\n=== Exercise 2: Closures ===")
    age_validator = make_validator(0, 150)
    print(f"Is 25 valid? {age_validator(25)}")
    print(f"Is 200 valid? {age_validator(200)}")
    print(f"Validator called {age_validator.calls} times")

    print("\n=== Exercise 3: Decorators ===")

    @timer
    def slow_add(a, b):
        time.sleep(0.05)
        return a + b

    print(f"Result: {slow_add(1, 2)}")

    attempt_count = 0

    @retry(max_attempts=3)
    def flaky_function():
        global attempt_count
        attempt_count += 1
        if attempt_count < 3:
            raise ConnectionError("Server down")
        return "Success!"

    print(f"Result: {flaky_function()}")

    @memoize
    def fibonacci(n):
        if n < 2:
            return n
        return fibonacci(n - 1) + fibonacci(n - 2)

    print(f"fib(10) = {fibonacci(10)}")
    print(f"Cache: {fibonacci.cache}")

    print("\n=== Exercise 4: Pipeline ===")
    transform = pipeline(
        lambda x: x * 2,
        lambda x: x + 10,
        lambda x: x ** 2,
    )
    print(f"pipeline(5) = ((5*2)+10)^2 = {transform(5)}")

    _verify()
    print("[OK] exercise_day_04.py verification passed")
