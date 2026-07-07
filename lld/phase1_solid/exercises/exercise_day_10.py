"""
Module 1.4: Interface Segregation Principle (ISP)
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does ISP state?
# A) Interfaces should have as many methods as possible
# B) Clients should not be forced to depend on methods they don't use
# C) All interfaces should be implemented by every class
# D) Only one interface per class

# Q2: In Python, what serves the role of an interface?
# A) Only ABCs
# B) Only Protocols
# C) ABCs, Protocols, and duck typing
# D) There are no interfaces in Python

# Q3: Which is a sign of ISP violation?
# A) A class that fully implements all methods of its interface
# B) A class that implements some methods as pass/raise NotImplementedError
# C) A class with many small interfaces
# D) A protocol with one method

# Q4: How do you split a fat interface in Python?
# A) Multiple inheritance of small ABCs or Protocols
# B) Using if/else checks
# C) Making all methods optional
# D) Using global functions

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Clients shouldn't depend on methods they don't use
# Q2: C — Python has ABCs, Protocols, and duck typing for interfaces
# Q3: B — Implementing methods as no-ops indicates a fat interface
# Q4: A — Split into small, focused ABCs or Protocols


# ============================================================================
# EXERCISE 1: Split a Fat Interface
# ============================================================================
# Task: The IWorker interface below is too fat. A Robot doesn't eat,
#   and a HumanWorker doesn't need recharging.
#   Split it into focused interfaces.

from abc import ABC, abstractmethod
from typing import Protocol, runtime_checkable


class IWorkerBad(ABC):
    @abstractmethod
    def work(self):
        pass

    @abstractmethod
    def eat(self):
        pass

    @abstractmethod
    def sleep(self):
        pass

    @abstractmethod
    def recharge(self):
        pass


class HumanWorkerBad(IWorkerBad):
    def work(self):
        return "Human working"

    def eat(self):
        return "Human eating"

    def sleep(self):
        return "Human sleeping"

    def recharge(self):
        pass  # Humans don't recharge — ISP violation!


class RobotWorkerBad(IWorkerBad):
    def work(self):
        return "Robot working"

    def eat(self):
        pass  # Robots don't eat — ISP violation!

    def sleep(self):
        pass  # Robots don't sleep — ISP violation!

    def recharge(self):
        return "Robot recharging"


# --- YOUR FIX HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

@runtime_checkable
class Workable(Protocol):
    def work(self) -> str:
        ...


@runtime_checkable
class Feedable(Protocol):
    def eat(self) -> str:
        ...


@runtime_checkable
class Sleepable(Protocol):
    def sleep(self) -> str:
        ...


@runtime_checkable
class Rechargeable(Protocol):
    def recharge(self) -> str:
        ...


class HumanWorker:
    def __init__(self, name):
        self._name = name

    def work(self) -> str:
        return f"{self._name} is working"

    def eat(self) -> str:
        return f"{self._name} is eating lunch"

    def sleep(self) -> str:
        return f"{self._name} is sleeping"


class RobotWorker:
    def __init__(self, model):
        self._model = model

    def work(self) -> str:
        return f"Robot {self._model} is working"

    def recharge(self) -> str:
        return f"Robot {self._model} is recharging"


def assign_work(worker: Workable):
    print(worker.work())


def feed_worker(worker: Feedable):
    print(worker.eat())


# ============================================================================
# EXERCISE 2: Printer Interface Segregation
# ============================================================================
# Task: A MultiFunctionDevice (print, scan, fax) shouldn't force
#   a SimplePrinter to implement scan and fax.
#   Create segregated interfaces.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Printable(ABC):
    @abstractmethod
    def print_document(self, doc):
        pass


class Scannable(ABC):
    @abstractmethod
    def scan_document(self):
        pass


class Faxable(ABC):
    @abstractmethod
    def fax_document(self, doc, number):
        pass


class SimplePrinter(Printable):
    def print_document(self, doc):
        return f"Printing: {doc}"


class MultiFunctionPrinter(Printable, Scannable, Faxable):
    def print_document(self, doc):
        return f"MFP Printing: {doc}"

    def scan_document(self):
        return "MFP Scanning..."

    def fax_document(self, doc, number):
        return f"MFP Faxing '{doc}' to {number}"


class ScannerOnly(Scannable):
    def scan_document(self):
        return "Standalone scanner scanning..."


# ============================================================================
# EXERCISE 3: Repository ISP
# ============================================================================
# Task: A ReadOnlyRepository shouldn't have write methods.
#   Split into ReadRepository and WriteRepository.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class ReadRepository(Protocol):
    def find_by_id(self, entity_id: str) -> dict:
        ...

    def find_all(self) -> list[dict]:
        ...


class WriteRepository(Protocol):
    def save(self, entity: dict) -> None:
        ...

    def delete(self, entity_id: str) -> None:
        ...


class UserReadWriteRepository:
    def __init__(self):
        self._store = {}

    def find_by_id(self, entity_id: str) -> dict:
        return self._store.get(entity_id, {})

    def find_all(self) -> list[dict]:
        return list(self._store.values())

    def save(self, entity: dict) -> None:
        self._store[entity["id"]] = entity
        print(f"Saved entity {entity['id']}")

    def delete(self, entity_id: str) -> None:
        self._store.pop(entity_id, None)
        print(f"Deleted entity {entity_id}")


class CachedReadOnlyRepository:
    def __init__(self, source: ReadRepository):
        self._source = source
        self._cache = {}

    def find_by_id(self, entity_id: str) -> dict:
        if entity_id not in self._cache:
            self._cache[entity_id] = self._source.find_by_id(entity_id)
        return self._cache[entity_id]

    def find_all(self) -> list[dict]:
        return self._source.find_all()


def _verify():
    import io
    import contextlib
    # Exercise 1: segregated Protocols — a client only matches the roles it implements
    human = HumanWorker("Alice")
    robot = RobotWorker("RX-78")
    assert human.work() == "Alice is working"
    assert robot.recharge() == "Robot RX-78 is recharging"
    # HumanWorker implements work/eat/sleep but NOT recharge -> not Rechargeable
    assert isinstance(human, Workable)
    assert isinstance(human, Feedable)
    assert isinstance(human, Sleepable)
    assert not isinstance(human, Rechargeable)
    # RobotWorker implements work/recharge but NOT eat/sleep
    assert isinstance(robot, Workable)
    assert isinstance(robot, Rechargeable)
    assert not isinstance(robot, Feedable)
    assert not isinstance(robot, Sleepable)
    with contextlib.redirect_stdout(io.StringIO()):
        assign_work(human)
        assign_work(robot)
        feed_worker(human)
    # Exercise 2: printer interfaces — SimplePrinter isn't forced to scan/fax
    simple = SimplePrinter()
    mfp = MultiFunctionPrinter()
    assert isinstance(simple, Printable)
    assert not isinstance(simple, Scannable)
    assert not isinstance(simple, Faxable)
    assert isinstance(mfp, Printable) and isinstance(mfp, Scannable) and isinstance(mfp, Faxable)
    assert isinstance(ScannerOnly(), Scannable) and not isinstance(ScannerOnly(), Printable)
    assert simple.print_document("d") == "Printing: d"
    assert mfp.fax_document("c", "555") == "MFP Faxing 'c' to 555"
    # Exercise 3: read/write repositories usable independently
    repo = UserReadWriteRepository()
    with contextlib.redirect_stdout(io.StringIO()):
        repo.save({"id": "1", "name": "Alice"})
    assert repo.find_by_id("1") == {"id": "1", "name": "Alice"}
    assert repo.find_by_id("missing") == {}
    cached = CachedReadOnlyRepository(repo)
    assert cached.find_by_id("1") == {"id": "1", "name": "Alice"}
    assert "1" in cached._cache                        # second read is served from cache
    assert cached.find_all() == [{"id": "1", "name": "Alice"}]


if __name__ == "__main__":
    print("=== Exercise 1: Worker ISP ===")
    human = HumanWorker("Alice")
    robot = RobotWorker("RX-78")

    assign_work(human)
    assign_work(robot)
    feed_worker(human)

    print(f"Human is Workable? {isinstance(human, Workable)}")
    print(f"Human is Rechargeable? {isinstance(human, Rechargeable)}")
    print(f"Robot is Rechargeable? {isinstance(robot, Rechargeable)}")

    print("\n=== Exercise 2: Printer ISP ===")
    simple = SimplePrinter()
    mfp = MultiFunctionPrinter()
    print(simple.print_document("report.pdf"))
    print(mfp.print_document("report.pdf"))
    print(mfp.scan_document())
    print(mfp.fax_document("contract.pdf", "555-1234"))

    print("\n=== Exercise 3: Repository ISP ===")
    repo = UserReadWriteRepository()
    repo.save({"id": "1", "name": "Alice"})
    repo.save({"id": "2", "name": "Bob"})
    cached = CachedReadOnlyRepository(repo)
    print(f"Find by ID: {cached.find_by_id('1')}")
    print(f"Find all: {cached.find_all()}")

    _verify()
    print("[OK] exercise_day_10.py verification passed")
