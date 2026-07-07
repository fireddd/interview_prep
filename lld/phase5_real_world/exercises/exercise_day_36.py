"""
Phase 5, Problem 2: Library Management System
Key Patterns: Observer, Iterator, Facade

Design a library system that:
- Manages books, members, and loans
- Notifies members when a reserved book becomes available (Observer)
- Supports searching/iterating through catalog (Iterator)
- Provides a simple interface for complex operations (Facade)
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: Which pattern notifies a member when their reserved book is returned?
# A) Strategy   B) Observer   C) Command   D) State

# Q2: Which pattern lets you iterate through the catalog with filters?
# A) Visitor    B) Composite  C) Iterator  D) Proxy

# Q3: Which pattern simplifies checkout/return/reserve into single calls?
# A) Facade     B) Adapter    C) Bridge    D) Flyweight

# Answers: Q1-B, Q2-C, Q3-A


# ============================================================================
# SOLUTION
# ============================================================================
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Protocol
from collections import defaultdict


class BookStatus(Enum):
    AVAILABLE = "available"
    BORROWED = "borrowed"
    RESERVED = "reserved"


@dataclass
class Book:
    isbn: str
    title: str
    author: str
    status: BookStatus = BookStatus.AVAILABLE
    due_date: datetime | None = None


@dataclass
class Member:
    member_id: str
    name: str
    email: str
    borrowed_books: list = field(default_factory=list)
    notifications: list = field(default_factory=list)

    def notify(self, message):
        self.notifications.append(message)
        print(f"  [Notify] {self.name}: {message}")


class LibraryEventManager:
    def __init__(self):
        self._subscribers = defaultdict(list)

    def subscribe(self, event, member):
        self._subscribers[event].append(member)

    def unsubscribe(self, event, member):
        self._subscribers[event].remove(member)

    def emit(self, event, data):
        for member in self._subscribers.get(event, []):
            member.notify(f"[{event}] {data}")


class BookCatalog:
    def __init__(self):
        self._books = {}

    def add_book(self, book):
        self._books[book.isbn] = book

    def find_by_isbn(self, isbn):
        return self._books.get(isbn)

    def search_by_title(self, query):
        query = query.lower()
        return [b for b in self._books.values() if query in b.title.lower()]

    def search_by_author(self, query):
        query = query.lower()
        return [b for b in self._books.values() if query in b.author.lower()]

    def available_books(self):
        return [b for b in self._books.values() if b.status == BookStatus.AVAILABLE]

    def __iter__(self):
        return iter(self._books.values())

    def __len__(self):
        return len(self._books)


class LibraryFacade:
    def __init__(self):
        self._catalog = BookCatalog()
        self._members = {}
        self._events = LibraryEventManager()
        self._reservations = defaultdict(list)

    def add_book(self, isbn, title, author):
        book = Book(isbn, title, author)
        self._catalog.add_book(book)
        return book

    def register_member(self, member_id, name, email):
        member = Member(member_id, name, email)
        self._members[member_id] = member
        return member

    def checkout(self, member_id, isbn, days=14):
        member = self._members.get(member_id)
        book = self._catalog.find_by_isbn(isbn)
        if not member or not book:
            raise ValueError("Invalid member or book")
        if book.status != BookStatus.AVAILABLE:
            raise ValueError(f"'{book.title}' is not available")

        book.status = BookStatus.BORROWED
        book.due_date = datetime.now() + timedelta(days=days)
        member.borrowed_books.append(isbn)
        print(f"  [Checkout] {member.name} borrowed '{book.title}' (due: {book.due_date.date()})")

    def return_book(self, member_id, isbn):
        member = self._members.get(member_id)
        book = self._catalog.find_by_isbn(isbn)
        if not member or not book:
            raise ValueError("Invalid member or book")

        book.status = BookStatus.AVAILABLE
        book.due_date = None
        member.borrowed_books.remove(isbn)
        print(f"  [Return] {member.name} returned '{book.title}'")

        event_key = f"available:{isbn}"
        self._events.emit(event_key, f"'{book.title}' is now available!")
        self._events._subscribers.pop(event_key, None)

    def reserve(self, member_id, isbn):
        member = self._members.get(member_id)
        book = self._catalog.find_by_isbn(isbn)
        if not member or not book:
            raise ValueError("Invalid member or book")

        event_key = f"available:{isbn}"
        self._events.subscribe(event_key, member)
        print(f"  [Reserve] {member.name} reserved '{book.title}'")

    def search(self, query):
        return self._catalog.search_by_title(query) + self._catalog.search_by_author(query)

    def list_available(self):
        return self._catalog.available_books()


def _verify():
    """Self-verifying asserts of library behavior vs spec."""
    lib = LibraryFacade()
    lib.add_book("i1", "Clean Code", "Robert Martin")
    lib.add_book("i2", "Refactoring", "Martin Fowler")
    alice = lib.register_member("A", "Alice", "a@x.com")
    bob = lib.register_member("B", "Bob", "b@x.com")

    # Catalog Iterator + len.
    assert len(lib._catalog) == 2
    assert len(list(lib._catalog)) == 2

    # Search by title and author (Iterator/filter).
    assert [b.isbn for b in lib.search("clean")] == ["i1"]
    assert {b.isbn for b in lib.search("Martin")} == {"i1", "i2"}  # author + title match

    # Checkout transitions status and records the borrow.
    assert lib._catalog.find_by_isbn("i1").status == BookStatus.AVAILABLE
    lib.checkout("A", "i1")
    assert lib._catalog.find_by_isbn("i1").status == BookStatus.BORROWED
    assert "i1" in alice.borrowed_books
    assert lib._catalog.find_by_isbn("i1").due_date is not None
    # Available list excludes the borrowed book.
    assert "i1" not in [b.isbn for b in lib.list_available()]

    # Cannot checkout an already-borrowed book.
    try:
        lib.checkout("B", "i1")
        raise AssertionError("expected ValueError on double checkout")
    except ValueError:
        pass

    # Observer: Bob reserves i1, then Alice returns it -> Bob is notified.
    lib.reserve("B", "i1")
    assert len(bob.notifications) == 0
    lib.return_book("A", "i1")
    assert len(bob.notifications) == 1, bob.notifications
    assert "available" in bob.notifications[0].lower()
    assert lib._catalog.find_by_isbn("i1").status == BookStatus.AVAILABLE
    assert "i1" not in alice.borrowed_books

    # Reservation event is one-shot: a second return does not re-notify.
    lib.checkout("A", "i1")
    lib.return_book("A", "i1")
    assert len(bob.notifications) == 1, bob.notifications


if __name__ == "__main__":
    print("=== Library Management System ===\n")
    library = LibraryFacade()

    library.add_book("978-1", "Clean Code", "Robert Martin")
    library.add_book("978-2", "Design Patterns", "Gang of Four")
    library.add_book("978-3", "Refactoring", "Martin Fowler")
    library.add_book("978-4", "The Pragmatic Programmer", "David Thomas")

    alice = library.register_member("M1", "Alice", "alice@email.com")
    bob = library.register_member("M2", "Bob", "bob@email.com")

    print("\nCheckout books:")
    library.checkout("M1", "978-1")
    library.checkout("M2", "978-2")

    print("\nBob reserves Clean Code (currently borrowed by Alice):")
    library.reserve("M2", "978-1")

    print("\nAlice returns Clean Code:")
    library.return_book("M1", "978-1")

    print(f"\nSearch 'Martin': {[b.title for b in library.search('Martin')]}")
    print(f"Available: {[b.title for b in library.list_available()]}")

    _verify()
    print("[OK] exercise_day_36.py verification passed")
