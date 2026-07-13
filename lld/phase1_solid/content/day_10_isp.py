"""
=============================================================================
MODULE 1.4: Interface Segregation Principle (ISP)
=============================================================================

DEFINITION: Clients should not be forced to depend on methods they don't use.
            Prefer many small, focused interfaces over one large interface.

=============================================================================
1. THE PROBLEM — Fat Interfaces
=============================================================================

A "fat interface" forces implementors to provide methods they don't need:
"""

from abc import ABC, abstractmethod


# ❌ FAT INTERFACE — forces ALL workers to implement ALL methods
class IWorkerBad(ABC):
    @abstractmethod
    def work(self): pass

    @abstractmethod
    def eat(self): pass

    @abstractmethod
    def sleep(self): pass

    @abstractmethod
    def recharge(self): pass

    @abstractmethod
    def oil_joints(self): pass


class HumanBad(IWorkerBad):
    def work(self): return "Working"
    def eat(self): return "Eating"
    def sleep(self): return "Sleeping"
    def recharge(self): pass     # ❌ No-op — humans don't recharge
    def oil_joints(self): pass   # ❌ No-op — humans don't need oiling


class RobotBad(IWorkerBad):
    def work(self): return "Working"
    def eat(self): pass          # ❌ No-op — robots don't eat
    def sleep(self): pass        # ❌ No-op — robots don't sleep
    def recharge(self): return "Recharging"
    def oil_joints(self): return "Oiling"


"""
PROBLEMS WITH FAT INTERFACES:
  ❌ Classes are forced to implement meaningless methods (pass / no-op)
  ❌ Callers don't know which methods actually do something
  ❌ Changes to unused methods require touching unrelated classes
  ❌ Harder to test — more methods to mock


=============================================================================
2. THE SOLUTION — Split Into Focused Interfaces
=============================================================================

APPROACH 1: Multiple ABCs (explicit)
"""


class Workable(ABC):
    @abstractmethod
    def work(self) -> str: pass


class Feedable(ABC):
    @abstractmethod
    def eat(self) -> str: pass


class Sleepable(ABC):
    @abstractmethod
    def sleep(self) -> str: pass


class Rechargeable(ABC):
    @abstractmethod
    def recharge(self) -> str: pass


class Maintainable(ABC):
    @abstractmethod
    def oil_joints(self) -> str: pass


class HumanWorker(Workable, Feedable, Sleepable):
    """Only implements what humans actually do."""
    def work(self): return "Human working"
    def eat(self): return "Human eating"
    def sleep(self): return "Human sleeping"


class RobotWorker(Workable, Rechargeable, Maintainable):
    """Only implements what robots actually do."""
    def work(self): return "Robot working"
    def recharge(self): return "Robot recharging"
    def oil_joints(self): return "Robot oiling"


"""
APPROACH 2: Protocols (structural, more Pythonic)
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class CanWork(Protocol):
    def work(self) -> str: ...


@runtime_checkable
class CanEat(Protocol):
    def eat(self) -> str: ...


@runtime_checkable
class CanRecharge(Protocol):
    def recharge(self) -> str: ...


# Functions accept ONLY what they need:
def assign_work(worker: CanWork):
    """Only requires work() — doesn't care about eat, sleep, etc."""
    print(worker.work())


def feed(entity: CanEat):
    """Only requires eat() — doesn't care about work, recharge, etc."""
    print(entity.eat())


"""
Now:
  assign_work(HumanWorker())  → works (has work())
  assign_work(RobotWorker())  → works (has work())
  feed(HumanWorker())         → works (has eat())
  feed(RobotWorker())         → type error (no eat()) ← caught early!


=============================================================================
3. ISP IN PYTHON — Duck Typing Naturally Helps
=============================================================================

Python's duck typing means you often get ISP for free:

  - Functions only call the methods they need
  - No interface declaration required
  - Type hints with Protocol make it explicit

But you still need ISP thinking when:
  - Designing ABCs for a framework/library
  - Creating service interfaces that others implement
  - Defining repository or gateway interfaces


=============================================================================
4. REAL-WORLD EXAMPLES
=============================================================================

EXAMPLE: Repository interfaces
"""


class ReadRepository(Protocol):
    """Read-only operations."""
    def find_by_id(self, entity_id: str) -> dict: ...
    def find_all(self) -> list[dict]: ...


class WriteRepository(Protocol):
    """Write operations."""
    def save(self, entity: dict) -> None: ...
    def delete(self, entity_id: str) -> None: ...


class FullRepository(ReadRepository, WriteRepository, Protocol):
    """Both read and write — for services that need everything."""
    ...


"""
WHY `FullRepository` MUST RE-INHERIT `Protocol` (the easy-to-miss part)

You'd think inheriting from two Protocols (`ReadRepository`, `WriteRepository`)
would keep the result a Protocol automatically. It does NOT. `Protocol` is a
special base with a rule: a class is only treated as a protocol if `Protocol`
appears DIRECTLY in its own bases list. Inheriting from protocol subclasses is
not enough — the "protocol-ness" is not transitive.

  class FullRepository(ReadRepository, WriteRepository):          # ← no Protocol
      ...
  # This is now a CONCRETE class (an ordinary ABC-like class) whose methods
  # happen to have empty bodies. You can no longer use it for structural typing:
  # `isinstance(obj, FullRepository)` won't do structural matching, and a plain
  # duck-typed object that has all four methods won't be accepted as one.

  class FullRepository(ReadRepository, WriteRepository, Protocol):  # ← correct
      ...
  # Listing `Protocol` again re-asserts "this is still a protocol," so it keeps
  # merging the two method sets STRUCTURALLY: anything with find_by_id/find_all/
  # save/delete matches, no explicit inheritance required. This is exactly how
  # you compose small protocols into a bigger one under ISP.
"""


"""
DUCK TYPING GIVES ISP "FOR FREE" — a runnable demonstration

The claim from Section 3 ("you often get ISP for free") is easy to assert and
easy to doubt. Here it is DEMONSTRATED. `print_report` is typed against only the
NARROW `ReadRepository` protocol — the two methods it actually calls. The object
we pass, `ChattyRepo`, has FOUR methods (read AND write). ISP is satisfied
automatically: the function literally cannot touch save()/delete(), because its
parameter type only exposes the read surface. The client depends on the minimum
it needs, and nothing forced us to declare that — duck typing did it.
"""


def print_report(repo: ReadRepository) -> str:
    # Only find_all() is reachable through the ReadRepository type. The extra
    # write methods on the real object are invisible here — that IS ISP.
    return f"rows: {len(repo.find_all())}"


class ChattyRepo:
    """A concrete repo with BOTH read and write methods (no inheritance!)."""
    def __init__(self):
        self._rows = [{"id": "1"}, {"id": "2"}]

    def find_by_id(self, entity_id): return {"id": entity_id}
    def find_all(self): return self._rows
    def save(self, entity): self._rows.append(entity)
    def delete(self, entity_id): self._rows = [r for r in self._rows if r["id"] != entity_id]


# print_report(ChattyRepo())  → "rows: 2"
# Passes structurally: ChattyRepo has find_all(), so it satisfies ReadRepository.
# The client never sees save()/delete() — the narrow type segregated them away.


# Read-only service only depends on ReadRepository:
class ReportService:
    def __init__(self, repo: ReadRepository):
        self._repo = repo

    def generate(self):
        return f"Total: {len(self._repo.find_all())}"


# Admin service needs both:
class AdminService:
    def __init__(self, repo: FullRepository):
        self._repo = repo

    def delete_user(self, user_id):
        self._repo.delete(user_id)


"""
EXAMPLE: Printer interfaces
"""


class Printable(ABC):
    @abstractmethod
    def print_doc(self, doc: str) -> None: pass


class Scannable(ABC):
    @abstractmethod
    def scan(self) -> str: pass


class Faxable(ABC):
    @abstractmethod
    def fax(self, doc: str, number: str) -> None: pass


class BasicPrinter(Printable):
    """Only prints — doesn't need scan or fax."""
    def print_doc(self, doc):
        print(f"Printing: {doc}")


class AllInOnePrinter(Printable, Scannable, Faxable):
    """Full MFP — implements everything."""
    def print_doc(self, doc): print(f"MFP printing: {doc}")
    def scan(self): return "Scanned document"
    def fax(self, doc, number): print(f"Faxing to {number}")


"""
=============================================================================
5. ISP vs SRP — What's the Difference?
=============================================================================

They're related but different perspectives:

  SRP: "This class should have one reason to change"
       → Focused on the CLASS implementation

  ISP: "Clients should only depend on methods they use"
       → Focused on the INTERFACE consumers see

You can have a class that satisfies SRP but violates ISP:
  - A UserRepository class with CRUD methods (one responsibility)
  - But a read-only client is forced to see save() and delete()
  - ISP says: split into ReadRepo and WriteRepo interfaces

=============================================================================
6. DETECTING ISP VIOLATIONS
=============================================================================

RED FLAGS:
  ❌ Classes implement methods as pass / raise NotImplementedError
  ❌ Large interfaces where most implementors only use a subset
  ❌ Mock objects in tests need to stub many unused methods
  ❌ "God interfaces" with 10+ methods
  ❌ Parameters typed as a large interface when only 1-2 methods are used

FIX STRATEGIES:
  ✅ Split into role-based interfaces (Readable, Writable, Deletable)
  ✅ Use Protocol for structural typing
  ✅ Functions should declare the minimal interface they need
  ✅ Use composition of small interfaces


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Fat interfaces force implementors to provide meaningless methods
2. Split into small, role-based interfaces (3-5 methods max)
3. Python's Protocol is ideal for ISP — structural, no inheritance needed
4. Functions should accept the MINIMUM interface they require
5. ISP is about the CLIENT's perspective, SRP is about the CLASS's perspective
"""

if __name__ == "__main__":
    human = HumanWorker()
    robot = RobotWorker()

    print("=== ISP-Compliant Workers ===")
    assign_work(human)
    assign_work(robot)
    feed(human)

    print(f"\nHuman CanWork? {isinstance(human, CanWork)}")
    print(f"Human CanRecharge? {isinstance(human, CanRecharge)}")
    print(f"Robot CanWork? {isinstance(robot, CanWork)}")
    print(f"Robot CanRecharge? {isinstance(robot, CanRecharge)}")

    print("\n=== Duck typing gives ISP for free ===")
    # print_report only sees the narrow ReadRepository surface, even though
    # ChattyRepo also has save()/delete().
    print(f"  {print_report(ChattyRepo())}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robert C. Martin -- "The Interface Segregation Principle" (original
#   article, PDF): no client should depend on methods it never uses
#   https://web.archive.org/web/20151128004108/http://www.objectmentor.com/resources/articles/isp.pdf
# - Wikipedia -- Interface segregation principle: fat interfaces and
#   role interfaces
#   https://en.wikipedia.org/wiki/Interface_segregation_principle
# - Robert C. Martin -- "Design Principles and Design Patterns" (PDF):
#   ISP in the context of the full SOLID set
#   https://web.archive.org/web/20150906155800/http://www.objectmentor.com/resources/articles/Principles_and_Patterns.pdf
# =============================================================================
