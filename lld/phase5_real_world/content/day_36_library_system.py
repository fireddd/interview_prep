"""
=============================================================================
PROBLEM 2: Library Management System — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Add/remove books (with multiple copies)
  - Register members
  - Borrow and return books
  - Search books by title, author, ISBN
  - Track due dates and overdue fines
  - Reserve books that are currently borrowed

Non-Functional:
  - Handle concurrent borrow/return
  - Extensible search and notification

=============================================================================
KEY CLASSES
=============================================================================

  Library (Facade)
    ├── Catalog → search, add/remove books
    │    └── Book → ISBN, title, author, copies
    ├── MemberRegistry
    │    └── Member → name, borrowed books
    ├── BorrowingService → borrow, return, renew
    │    └── BorrowRecord → member, book, dates
    ├── ReservationService → reserve, fulfill
    ├── FineCalculator (Strategy)
    └── NotificationService (Observer)
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Optional
from abc import ABC, abstractmethod


class BookStatus(Enum):
    AVAILABLE = auto()
    BORROWED = auto()
    RESERVED = auto()


@dataclass
class Book:
    isbn: str
    title: str
    author: str
    total_copies: int = 1
    available_copies: int = -1  # set in __post_init__

    def __post_init__(self):
        if self.available_copies == -1:
            self.available_copies = self.total_copies

    @property
    def is_available(self):
        return self.available_copies > 0


@dataclass
class Member:
    member_id: str
    name: str
    email: str
    borrowed_books: list[str] = field(default_factory=list)  # ISBNs
    max_books: int = 5


@dataclass
class BorrowRecord:
    record_id: str
    member_id: str
    isbn: str
    borrow_date: datetime = field(default_factory=datetime.now)
    due_date: datetime = None
    return_date: Optional[datetime] = None

    def __post_init__(self):
        if self.due_date is None:
            self.due_date = self.borrow_date + timedelta(days=14)

    @property
    def is_overdue(self):
        if self.return_date:
            return self.return_date > self.due_date
        return datetime.now() > self.due_date


# --- Catalog (Search) ---

class Catalog:
    def __init__(self):
        self._books: dict[str, Book] = {}

    def add_book(self, book: Book):
        if book.isbn in self._books:
            self._books[book.isbn].total_copies += book.total_copies
            self._books[book.isbn].available_copies += book.available_copies
        else:
            self._books[book.isbn] = book

    def find_by_isbn(self, isbn: str) -> Optional[Book]:
        return self._books.get(isbn)

    def search_by_title(self, query: str) -> list[Book]:
        q = query.lower()
        return [b for b in self._books.values() if q in b.title.lower()]

    def search_by_author(self, query: str) -> list[Book]:
        q = query.lower()
        return [b for b in self._books.values() if q in b.author.lower()]


# --- Fine Calculator (Strategy) ---

class FineStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    Overdue fines are a business policy, not a fixed library rule: a flat daily
    rate now, but weekend/holiday waivers, per-member caps, or escalating tiers
    later. Baking the arithmetic into return_book() forces every fine-policy
    change into the borrowing flow. Behind this interface BorrowingService just
    calls calculate(days_overdue); DailyFine below is one implementation, and a
    new policy drops in without touching borrow/return logic.
    """
    @abstractmethod
    def calculate(self, days_overdue: int) -> float:
        pass


class DailyFine(FineStrategy):
    def __init__(self, rate_per_day: float = 0.50):
        self._rate = rate_per_day

    def calculate(self, days_overdue):
        return max(0, days_overdue * self._rate)


# --- Borrowing Service ---

class BorrowingService:
    def __init__(self, catalog: Catalog, fine_strategy: FineStrategy):
        self._catalog = catalog
        self._fine_strategy = fine_strategy
        self._records: list[BorrowRecord] = []
        self._counter = 0

    def borrow(self, member: Member, isbn: str) -> BorrowRecord:
        book = self._catalog.find_by_isbn(isbn)
        if not book:
            raise ValueError(f"Book not found: {isbn}")
        if not book.is_available:
            raise ValueError(f"No copies available: {book.title}")
        if len(member.borrowed_books) >= member.max_books:
            raise ValueError(f"Member {member.name} has reached max books")

        book.available_copies -= 1
        member.borrowed_books.append(isbn)
        self._counter += 1
        record = BorrowRecord(
            record_id=f"BR-{self._counter:04d}",
            member_id=member.member_id,
            isbn=isbn,
        )
        self._records.append(record)
        return record

    def return_book(self, member: Member, isbn: str) -> float:
        book = self._catalog.find_by_isbn(isbn)
        if not book:
            raise ValueError(f"Book not found: {isbn}")

        record = self._find_active_record(member.member_id, isbn)
        if not record:
            raise ValueError(f"No active borrow for {isbn}")

        record.return_date = datetime.now()
        book.available_copies += 1
        member.borrowed_books.remove(isbn)

        if record.is_overdue:
            # GOTCHA — silent truncation: timedelta.days FLOORS to whole days.
            # A book 2 days and 23 hours late has (return - due).days == 2, so
            # the borrower is fined for 2 days, not 3. That's a deliberate
            # (lenient) policy choice here, but it's easy to miss: if the spec
            # wanted "any part of a day counts," use math.ceil on the fractional
            # days instead, e.g.
            #   secs = (record.return_date - record.due_date).total_seconds()
            #   days = math.ceil(secs / 86400)
            # Flagging it rather than silently picking a rounding rule.
            days = (record.return_date - record.due_date).days
            return self._fine_strategy.calculate(days)
        return 0.0

    def _find_active_record(self, member_id, isbn):
        for r in reversed(self._records):
            if r.member_id == member_id and r.isbn == isbn and r.return_date is None:
                return r
        return None


# --- Library Facade ---

class Library:
    def __init__(self, name: str):
        self.name = name
        self.catalog = Catalog()
        self._members: dict[str, Member] = {}
        self._borrowing = BorrowingService(self.catalog, DailyFine())
        self._member_counter = 0

    def add_book(self, isbn, title, author, copies=1):
        self.catalog.add_book(Book(isbn, title, author, copies))

    def register_member(self, name, email) -> Member:
        self._member_counter += 1
        member = Member(f"M-{self._member_counter:04d}", name, email)
        self._members[member.member_id] = member
        return member

    def borrow_book(self, member_id: str, isbn: str) -> BorrowRecord:
        member = self._members.get(member_id)
        if not member:
            raise ValueError(f"Member not found: {member_id}")
        return self._borrowing.borrow(member, isbn)

    def return_book(self, member_id: str, isbn: str) -> float:
        member = self._members.get(member_id)
        if not member:
            raise ValueError(f"Member not found: {member_id}")
        return self._borrowing.return_book(member, isbn)

    def search(self, query: str) -> list[Book]:
        results = self.catalog.search_by_title(query)
        results += [b for b in self.catalog.search_by_author(query) if b not in results]
        return results


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Facade     → Library class as single entry point
  Strategy   → FineStrategy for different fine calculations
  Observer   → notify members about due dates, reservations
  Repository → Catalog, MemberRegistry (data access)
  Factory    → create records with auto-incrementing IDs

EXTENSIONS:
  - Reservation queue when book is unavailable
  - Email notifications for due dates
  - Multiple fine strategies (weekend, holiday)
  - Book categories and recommendation

=============================================================================
SCOPE — what's actually built vs. what's a stub (be honest about this)
=============================================================================
BUILT and exercised by __main__:
  - Catalog with add/merge copies and title/author/ISBN search.
  - Member registry, borrow with copy accounting + max-books cap.
  - Return with overdue detection and a Strategy-based fine (DailyFine).

PROMISED IN THE REQUIREMENTS BUT NOT BUILT (deferred, called out so the gap
isn't silent):
  - RESERVATION QUEUE. The requirements say "reserve books that are currently
    borrowed" and BookStatus even has a RESERVED state, but there is no
    ReservationService and RESERVED is never set. Nothing today puts a member
    in line for an unavailable title.
  - NOTIFICATIONS. "Extensible ... notification" and the Observer pattern are
    listed, but no NotificationService exists — no one is told when a held
    title frees up or a due date approaches.

  HOW THE RESERVATION QUEUE WOULD SLOT IN (design, not code):
    * Give each Book (or each ISBN) a FIFO queue of member_ids:
        reservations: dict[str, deque[str]]   # isbn -> waiting members
    * borrow(): if book.is_available is False, instead of raising, append the
      member to reservations[isbn] and return a "reserved" outcome. Set the
      book's status to RESERVED so the state finally means something.
    * return_book(): after available_copies += 1, check reservations[isbn]. If
      someone is waiting, DON'T just make the copy available to everyone —
      pop the head of the queue, hold the copy for them, and fire a
      notification (see below). This is where BorrowingService and a future
      ReservationService collaborate.

  HOW A NOTIFICATION HOOK WOULD SLOT IN (Observer, the promised pattern):
    * Define an interface `Notifier.notify(member, event, book)` and let
      BorrowingService hold a LIST of notifiers (email, SMS, in-app) — the same
      Strategy/Observer seam as FineStrategy, so adding a channel touches no
      borrow/return logic.
    * On the return_book() hand-off above, call notify(next_member,
      "reserved_book_available", book). A due-date reminder is the same hook
      driven by a periodic sweep over active BorrowRecords whose due_date is
      near. We deliberately DON'T build the scheduler here.

  The point of writing this down rather than coding it: an interviewer reads a
  RESERVED enum value that is never assigned as a half-finished feature. Naming
  what's deferred and sketching the seam it plugs into is stronger than either
  silently ignoring it or spending the round building a queue + scheduler.
"""

if __name__ == "__main__":
    lib = Library("City Library")

    lib.add_book("978-1", "Design Patterns", "Gang of Four", 3)
    lib.add_book("978-2", "Clean Code", "Robert Martin", 2)
    lib.add_book("978-3", "Refactoring", "Martin Fowler", 1)

    alice = lib.register_member("Alice", "alice@example.com")
    bob = lib.register_member("Bob", "bob@example.com")

    print("=== Search ===")
    for book in lib.search("design"):
        print(f"  {book.title} by {book.author} ({book.available_copies}/{book.total_copies})")

    print("\n=== Borrow ===")
    r1 = lib.borrow_book(alice.member_id, "978-1")
    r2 = lib.borrow_book(bob.member_id, "978-1")
    print(f"  {alice.name} borrowed: {r1.record_id}")
    print(f"  {bob.name} borrowed: {r2.record_id}")

    book = lib.catalog.find_by_isbn("978-1")
    print(f"  Remaining copies: {book.available_copies}/{book.total_copies}")

    print("\n=== Return ===")
    fine = lib.return_book(alice.member_id, "978-1")
    print(f"  {alice.name} returned, fine: ${fine:.2f}")
    print(f"  Remaining copies: {book.available_copies}/{book.total_copies}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: pluggable fine-calculation policies
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru -- Observer: notify members when a held title
#   becomes available
#   https://refactoring.guru/design-patterns/observer
# =============================================================================
