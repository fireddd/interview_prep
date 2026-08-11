"""Library Management — titles, physical copies, loans with due dates, fines and holds.

Central abstraction: `Library`, which mediates between a `Catalog` of titles-and-copies and a
`Loan` lifecycle. The scarce resource is a `Copy`, and the interesting behaviour is what happens
when there are none: a `HoldQueue` per title, served FIFO when a copy comes back.

Patterns: Strategy (LoanPolicy and FinePolicy vary by membership tier), Observer (notifications
on hold-ready), State machine (CopyStatus / LoanStatus). One lock guards copy allocation.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

DAY = 86400.0

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LibraryError(Exception):
    """Base class for every library failure."""


class UnknownCopyError(LibraryError):
    """No copy with that barcode."""


class TitleNotFoundError(LibraryError):
    """Raised when an ISBN is not in the catalog."""


class NoCopyAvailableError(LibraryError):
    """Raised when every copy of a title is on loan."""


class BorrowLimitError(LibraryError):
    """Raised when a member is already holding their maximum number of loans."""


class MemberBlockedError(LibraryError):
    """Raised when unpaid fines exceed the allowed ceiling."""


class LoanStateError(LibraryError):
    """Raised on an illegal loan transition, e.g. returning a loan twice."""


class HoldError(LibraryError):
    """Raised when a hold is placed or claimed illegitimately."""


# ---------------------------------------------------------------------------
# Enums and value objects
# ---------------------------------------------------------------------------


class CopyStatus(Enum):
    AVAILABLE = "available"
    ON_LOAN = "on_loan"
    HELD = "held"        # reserved for a specific member who is next in the hold queue
    LOST = "lost"


class LoanStatus(Enum):
    ACTIVE = "active"
    RETURNED = "returned"


class Tier(Enum):
    STANDARD = "standard"
    RESEARCHER = "researcher"


@dataclass(frozen=True, slots=True)
class Title:
    isbn: str
    name: str
    author: str


@dataclass(slots=True)
class Copy:
    """One physical book on one shelf. This, not the Title, is what gets lent."""

    barcode: str
    isbn: str
    status: CopyStatus = CopyStatus.AVAILABLE
    held_for: str | None = None


@dataclass(slots=True)
class Member:
    member_id: str
    name: str
    tier: Tier = Tier.STANDARD
    fines_due: float = 0.0
    active_loans: set[str] = field(default_factory=set)


@dataclass(slots=True)
class Loan:
    loan_id: str
    barcode: str
    isbn: str
    member_id: str
    borrowed_at: float
    due_at: float
    returned_at: float | None = None
    renewals: int = 0
    fine_charged: float = 0.0
    status: LoanStatus = LoanStatus.ACTIVE

    def is_overdue(self, now: float) -> bool:
        return self.status is LoanStatus.ACTIVE and now > self.due_at

    def days_late(self, at: float) -> int:
        return max(0, int((at - self.due_at) // DAY))


@dataclass(frozen=True, slots=True)
class Hold:
    isbn: str
    member_id: str
    placed_at: float


# ---------------------------------------------------------------------------
# Policies (Strategy) — the two axes that genuinely vary by membership tier
# ---------------------------------------------------------------------------


class LoanPolicy(ABC):
    """How many books, for how long, and how often may they be renewed."""

    @property
    @abstractmethod
    def max_loans(self) -> int: ...

    @property
    @abstractmethod
    def loan_days(self) -> int: ...

    @property
    @abstractmethod
    def max_renewals(self) -> int: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class StandardLoanPolicy(LoanPolicy):
    max_loans = 3
    loan_days = 14
    max_renewals = 1


class ResearcherLoanPolicy(LoanPolicy):
    """Longer loans, more of them — because a thesis does not fit in a fortnight."""

    max_loans = 10
    loan_days = 60
    max_renewals = 3


class FinePolicy(ABC):
    """What an overdue day costs, and when a member is blocked from borrowing."""

    @abstractmethod
    def fine_for(self, days_late: int) -> float: ...

    @property
    @abstractmethod
    def block_threshold(self) -> float: ...


class FlatDailyFinePolicy(FinePolicy):
    def __init__(self, per_day: float = 5.0, cap: float = 200.0, block_threshold: float = 100.0) -> None:
        self.per_day = per_day
        self.cap = cap
        self._block = block_threshold

    def fine_for(self, days_late: int) -> float:
        return min(self.cap, self.per_day * days_late)

    @property
    def block_threshold(self) -> float:
        return self._block


class EscalatingFinePolicy(FinePolicy):
    """Cheap for a few days, painful after a grace period. Same interface, different incentive."""

    def __init__(self, grace_days: int = 3, base: float = 2.0, escalated: float = 20.0) -> None:
        self.grace_days = grace_days
        self.base = base
        self.escalated = escalated

    def fine_for(self, days_late: int) -> float:
        if days_late <= self.grace_days:
            return self.base * days_late
        return self.base * self.grace_days + self.escalated * (days_late - self.grace_days)

    @property
    def block_threshold(self) -> float:
        return 150.0


# ---------------------------------------------------------------------------
# Notifications (Observer)
# ---------------------------------------------------------------------------


class Notifier(ABC):
    """Told when a hold becomes claimable or a loan falls overdue. Never blocks the library."""

    @abstractmethod
    def notify(self, member_id: str, message: str) -> None: ...


class InboxNotifier(Notifier):
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def notify(self, member_id: str, message: str) -> None:
        self.messages.append((member_id, message))

    def for_member(self, member_id: str) -> list[str]:
        return [m for who, m in self.messages if who == member_id]


class CountingNotifier(Notifier):
    """Second implementation, to prove the fan-out: metrics rather than messages."""

    def __init__(self) -> None:
        self.count = 0

    def notify(self, member_id: str, message: str) -> None:
        self.count += 1


# ---------------------------------------------------------------------------
# Catalog and hold queue
# ---------------------------------------------------------------------------


class Catalog:
    """Titles and their physical copies. Knows nothing about members or loans."""

    def __init__(self) -> None:
        self._titles: dict[str, Title] = {}
        self._copies: dict[str, Copy] = {}
        self._by_isbn: dict[str, list[str]] = {}

    def add_title(self, title: Title) -> Title:
        self._titles[title.isbn] = title
        self._by_isbn.setdefault(title.isbn, [])
        return title

    def add_copy(self, isbn: str, barcode: str) -> Copy:
        if isbn not in self._titles:
            raise TitleNotFoundError(f"no title with isbn {isbn!r}")
        copy = self._copies[barcode] = Copy(barcode, isbn)
        self._by_isbn[isbn].append(barcode)
        return copy

    def title(self, isbn: str) -> Title:
        try:
            return self._titles[isbn]
        except KeyError:
            raise TitleNotFoundError(f"no title with isbn {isbn!r}") from None

    def copy(self, barcode: str) -> Copy:
        try:
            return self._copies[barcode]
        except KeyError as exc:
            raise UnknownCopyError(barcode) from exc

    def copies_of(self, isbn: str) -> list[Copy]:
        return [self._copies[b] for b in self._by_isbn.get(isbn, ())]

    def search(self, term: str) -> list[Title]:
        needle = term.lower()
        return [t for t in self._titles.values() if needle in t.name.lower() or needle in t.author.lower()]

    def available_count(self, isbn: str) -> int:
        return sum(1 for c in self.copies_of(isbn) if c.status is CopyStatus.AVAILABLE)


class HoldQueue:
    """FIFO waiting list per title. Fairness is the only requirement, so a deque is enough."""

    def __init__(self) -> None:
        self._queues: dict[str, deque[Hold]] = {}

    def place(self, hold: Hold) -> int:
        queue = self._queues.setdefault(hold.isbn, deque())
        if any(h.member_id == hold.member_id for h in queue):
            raise HoldError(f"{hold.member_id} already holds a place in the queue for {hold.isbn}")
        queue.append(hold)
        return len(queue)

    def pop_next(self, isbn: str) -> Hold | None:
        queue = self._queues.get(isbn)
        return queue.popleft() if queue else None

    def cancel(self, isbn: str, member_id: str) -> bool:
        queue = self._queues.get(isbn)
        if not queue:
            return False
        for hold in list(queue):
            if hold.member_id == member_id:
                queue.remove(hold)
                return True
        return False

    def position(self, isbn: str, member_id: str) -> int | None:
        queue = self._queues.get(isbn, deque())
        for index, hold in enumerate(queue, start=1):
            if hold.member_id == member_id:
                return index
        return None

    def depth(self, isbn: str) -> int:
        return len(self._queues.get(isbn, ()))


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------

_POLICY_BY_TIER: dict[Tier, LoanPolicy] = {
    Tier.STANDARD: StandardLoanPolicy(),
    Tier.RESEARCHER: ResearcherLoanPolicy(),
}


class Library:
    """Owns the loan lifecycle and copy allocation.

    Thread safety: `_lock` is held across every check-then-act on a copy. The contended resource
    is the last available copy of a popular title; without the lock two members both see it as
    AVAILABLE and both get a loan for the same barcode. Fine calculation and hold placement run
    under the same lock because they read copy and loan state that borrow/return mutate.
    """

    def __init__(
        self,
        catalog: Catalog,
        fine_policy: FinePolicy | None = None,
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self.catalog = catalog
        self.holds = HoldQueue()
        self._fines: FinePolicy = fine_policy or FlatDailyFinePolicy()
        self._clock = clock
        self._members: dict[str, Member] = {}
        self._loans: dict[str, Loan] = {}
        self._notifiers: list[Notifier] = []
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    # -- registration ------------------------------------------------------
    def register(self, member: Member) -> Member:
        with self._lock:
            self._members[member.member_id] = member
            return member

    def subscribe(self, notifier: Notifier) -> None:
        self._notifiers.append(notifier)

    def _announce(self, member_id: str, message: str) -> None:
        for notifier in self._notifiers:
            notifier.notify(member_id, message)

    def policy_for(self, member: Member) -> LoanPolicy:
        return _POLICY_BY_TIER[member.tier]

    # -- borrowing ---------------------------------------------------------
    def borrow(self, member_id: str, isbn: str) -> Loan:
        """Allocate a copy and open a loan. Refuses on limits, fines, or no free copy."""
        now = self._clock()
        with self._lock:
            member = self._require_member(member_id)
            policy = self.policy_for(member)
            if member.fines_due >= self._fines.block_threshold:
                raise MemberBlockedError(
                    f"{member_id} owes {member.fines_due:.2f}, at or above the "
                    f"{self._fines.block_threshold:.2f} block threshold"
                )
            if len(member.active_loans) >= policy.max_loans:
                raise BorrowLimitError(
                    f"{member_id} already holds {len(member.active_loans)} loans "
                    f"(limit {policy.max_loans} for {member.tier.value})"
                )
            copy = self._claim_copy(isbn, member_id)
            loan = Loan(
                loan_id=f"LN-{next(self._ids):04d}",
                barcode=copy.barcode,
                isbn=isbn,
                member_id=member_id,
                borrowed_at=now,
                due_at=now + policy.loan_days * DAY,
            )
            copy.status = CopyStatus.ON_LOAN
            copy.held_for = None
            self._loans[loan.loan_id] = loan
            member.active_loans.add(loan.loan_id)
            return loan

    def _claim_copy(self, isbn: str, member_id: str) -> Copy:
        """A copy held for this member outranks a free one; a copy held for someone else is off limits."""
        copies = self.catalog.copies_of(isbn)
        if not copies:
            raise TitleNotFoundError(f"no copies catalogued for {isbn!r}")
        for copy in copies:
            if copy.status is CopyStatus.HELD and copy.held_for == member_id:
                self.holds.cancel(isbn, member_id)
                return copy
        if self.holds.depth(isbn) and self.holds.position(isbn, member_id) is None:
            raise NoCopyAvailableError(f"{isbn}: {self.holds.depth(isbn)} member(s) are queued ahead of you")
        for copy in copies:
            if copy.status is CopyStatus.AVAILABLE:
                return copy
        reserved = sum(1 for c in copies if c.status is CopyStatus.HELD)
        detail = f" ({reserved} reserved for other members)" if reserved else ""
        raise NoCopyAvailableError(f"{isbn}: none of the {len(copies)} copies is on the shelf{detail}")

    def renew(self, loan_id: str) -> Loan:
        """Extend a loan, unless somebody is waiting or the renewal budget is spent."""
        with self._lock:
            loan = self._require_loan(loan_id, LoanStatus.ACTIVE, "renew")
            member = self._require_member(loan.member_id)
            policy = self.policy_for(member)
            if loan.renewals >= policy.max_renewals:
                raise LoanStateError(f"{loan_id} has used all {policy.max_renewals} renewals")
            if self.holds.depth(loan.isbn):
                raise LoanStateError(f"cannot renew {loan_id}: {self.holds.depth(loan.isbn)} member(s) waiting")
            loan.renewals += 1
            loan.due_at += policy.loan_days * DAY
            return loan

    # -- returning ---------------------------------------------------------
    def return_copy(self, loan_id: str) -> tuple[Loan, float]:
        """Close the loan, charge any fine, and hand the copy to the next member in the queue."""
        now = self._clock()
        with self._lock:
            loan = self._require_loan(loan_id, LoanStatus.ACTIVE, "return")
            member = self._require_member(loan.member_id)
            fine = self._fines.fine_for(loan.days_late(now)) if loan.is_overdue(now) else 0.0
            loan.returned_at = now
            loan.status = LoanStatus.RETURNED
            loan.fine_charged = fine
            member.fines_due += fine
            member.active_loans.discard(loan_id)

            copy = self.catalog.copy(loan.barcode)
            copy.status = CopyStatus.AVAILABLE
            self._promote_next_hold(copy)
            if fine:
                self._announce(member.member_id, f"fine of {fine:.2f} for {loan.days_late(now)} day(s) late")
            return loan, fine

    def _promote_next_hold(self, copy: Copy) -> None:
        """A returned copy belongs to the queue before it belongs to the shelf."""
        hold = self.holds.pop_next(copy.isbn)
        if hold is None:
            return
        copy.status = CopyStatus.HELD
        copy.held_for = hold.member_id
        title = self.catalog.title(copy.isbn)
        self._announce(hold.member_id, f"'{title.name}' is ready for pickup (copy {copy.barcode})")

    def pay_fine(self, member_id: str, amount: float) -> float:
        with self._lock:
            member = self._require_member(member_id)
            member.fines_due = max(0.0, member.fines_due - amount)
            return member.fines_due

    # -- holds -------------------------------------------------------------
    def place_hold(self, member_id: str, isbn: str) -> int:
        """Queue for a title. Only legitimate when nothing is on the shelf right now."""
        with self._lock:
            self._require_member(member_id)
            self.catalog.title(isbn)
            if self.catalog.available_count(isbn) > 0:
                raise HoldError(f"{isbn} has copies available; borrow it instead of queueing")
            return self.holds.place(Hold(isbn, member_id, self._clock()))

    # -- queries -----------------------------------------------------------
    def overdue_loans(self) -> list[Loan]:
        now = self._clock()
        with self._lock:
            return [l for l in self._loans.values() if l.is_overdue(now)]

    def send_overdue_notices(self) -> int:
        with self._lock:
            overdue = self.overdue_loans()
            for loan in overdue:
                self._announce(loan.member_id, f"loan {loan.loan_id} is {loan.days_late(self._clock())} day(s) overdue")
            return len(overdue)

    def member(self, member_id: str) -> Member:
        with self._lock:
            return self._require_member(member_id)

    def loan(self, loan_id: str) -> Loan:
        with self._lock:
            return self._loans[loan_id]

    # -- internals ---------------------------------------------------------
    def _require_member(self, member_id: str) -> Member:
        member = self._members.get(member_id)
        if member is None:
            raise LibraryError(f"no member {member_id!r}")
        return member

    def _require_loan(self, loan_id: str, expected: LoanStatus, action: str) -> Loan:
        loan = self._loans.get(loan_id)
        if loan is None:
            raise LoanStateError(f"no loan {loan_id!r}")
        if loan.status is not expected:
            raise LoanStateError(f"cannot {action} {loan_id}: status is {loan.status.value}")
        return loan


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Days are the natural unit here, so the clock speaks days and stores seconds."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance_days(self, days: float) -> None:
        self.now += days * DAY


def demo() -> None:
    clock = FakeClock()
    catalog = Catalog()
    catalog.add_title(Title("978-0", "Designing Data-Intensive Applications", "Kleppmann"))
    catalog.add_title(Title("978-1", "The Pragmatic Programmer", "Hunt"))
    for barcode in ("DDIA-A", "DDIA-B"):
        catalog.add_copy("978-0", barcode)
    catalog.add_copy("978-1", "PRAG-A")

    library = Library(catalog, fine_policy=FlatDailyFinePolicy(per_day=5.0), clock=clock)
    inbox, counter = InboxNotifier(), CountingNotifier()
    library.subscribe(inbox)
    library.subscribe(counter)

    asha = library.register(Member("M-1", "Asha"))
    ravi = library.register(Member("M-2", "Ravi"))
    nina = library.register(Member("M-3", "Nina", tier=Tier.RESEARCHER))
    print(f"catalogued {len(catalog.search('a'))} titles, 3 copies; 3 members registered")

    # --- happy path --------------------------------------------------------
    loan_a = library.borrow("M-1", "978-0")
    assert loan_a.due_at == 14 * DAY, "standard tier gets 14 days"
    print(f"{loan_a.loan_id}: Asha borrowed {loan_a.barcode}, due day {loan_a.due_at / DAY:.0f}")

    loan_n = library.borrow("M-3", "978-0")
    assert loan_n.due_at == 60 * DAY, "researcher tier gets 60 days"
    print(f"{loan_n.loan_id}: Nina (researcher) borrowed {loan_n.barcode}, due day {loan_n.due_at / DAY:.0f}")
    assert catalog.available_count("978-0") == 0, "both DDIA copies are out"

    # --- edge case 1: no copies left, so Ravi queues -----------------------
    try:
        library.borrow("M-2", "978-0")
        raise AssertionError("borrowing an unavailable title should fail")
    except NoCopyAvailableError as exc:
        print(f"no copy for Ravi: {exc}")
    position = library.place_hold("M-2", "978-0")
    assert position == 1, position
    print(f"Ravi placed a hold, position {position} in the queue")

    # --- edge case 2: a hold blocks renewal --------------------------------
    try:
        library.renew(loan_a.loan_id)
        raise AssertionError("renewal should be blocked while someone waits")
    except LoanStateError as exc:
        print(f"renewal refused: {exc}")

    # --- overdue return: fine charged, hold promoted ------------------------
    clock.advance_days(18)
    assert library.send_overdue_notices() == 1, "only Asha's loan is late"
    returned, fine = library.return_copy(loan_a.loan_id)
    assert returned.days_late(clock()) == 4 and fine == 20.0, (returned.days_late(clock()), fine)
    print(f"Asha returned 4 days late; fine {fine:.2f}, balance now {library.member('M-1').fines_due:.2f}")

    held = catalog.copy(loan_a.barcode)
    assert held.status is CopyStatus.HELD and held.held_for == "M-2", held
    assert "ready for pickup" in inbox.for_member("M-2")[0], inbox.for_member("M-2")
    print(f"returned copy went to the queue, not the shelf: {held.barcode} held for {held.held_for}")

    # --- edge case 3: the held copy is off limits to everyone else ---------
    try:
        library.borrow("M-1", "978-0")
        raise AssertionError("Asha must not jump Ravi's reserved copy")
    except NoCopyAvailableError as exc:
        print(f"queue jumping blocked: {exc}")

    claimed = library.borrow("M-2", "978-0")
    assert claimed.barcode == held.barcode, "Ravi gets exactly the copy held for him"
    assert library.holds.depth("978-0") == 0, "queue drained"
    print(f"{claimed.loan_id}: Ravi claimed his held copy {claimed.barcode}")

    # --- edge case 4: borrow limit -----------------------------------------
    for isbn, barcode in (("978-1", "PRAG-B"), ("978-1", "PRAG-C")):
        catalog.add_copy(isbn, barcode)
    library.borrow("M-2", "978-1")
    library.borrow("M-2", "978-1")
    try:
        library.borrow("M-2", "978-1")
        raise AssertionError("fourth loan should breach the standard limit")
    except BorrowLimitError as exc:
        print(f"borrow limit enforced: {exc}")

    # --- edge case 5: unpaid fines block borrowing --------------------------
    library.member("M-1").fines_due = 120.0
    try:
        library.borrow("M-1", "978-1")
        raise AssertionError("a blocked member must not borrow")
    except MemberBlockedError as exc:
        print(f"blocked on fines: {exc}")
    remaining = library.pay_fine("M-1", 100.0)
    assert remaining == 20.0, remaining
    reborrow = library.borrow("M-1", "978-1")
    print(f"Asha paid 100.00, balance {remaining:.2f}, borrowed again as {reborrow.loan_id}")

    # --- edge case 6: double return is an illegal transition ---------------
    try:
        library.return_copy(loan_a.loan_id)
        raise AssertionError("returning twice should fail")
    except LoanStateError as exc:
        print(f"illegal transition blocked: {exc}")

    # --- the fine policy is a seam: same lateness, different bill ----------
    escalating = EscalatingFinePolicy()
    assert escalating.fine_for(4) == 26.0 and FlatDailyFinePolicy().fine_for(4) == 20.0
    print(f"swap FinePolicy: 4 days late costs 20.00 flat vs {escalating.fine_for(4):.2f} escalating")
    print(f"notifier fan-out reached {counter.count} messages across 2 subscribers")

    print("all library invariants hold")


if __name__ == "__main__":
    demo()
