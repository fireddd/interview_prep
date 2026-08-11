# Library Management

> Lend physical books: many copies per title, per-member limits, due dates, fines, and a fair
> queue for the ones everybody wants.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/library-management)

## Problem


Design the system a lending library runs on. Members search a catalog, borrow books, keep them for
a while, and return them — late, often. Librarians add titles and copies, chase overdue loans, and
collect fines. That much is CRUD. Three things turn it into a design problem.

The first is the distinction between a title and a copy. A library owns one edition of
*Designing Data-Intensive Applications* and four physical books on the shelf. Search operates on
titles; lending operates on copies with barcodes. Candidates who model a single `Book` with a
`count` field lose the ability to say which physical object a member has, which is the thing the
scanner at the desk actually reads, and they discover the problem at the moment someone asks about
damaged copies or inter-branch transfers.

The second is what happens when there are no copies. A member cannot borrow, so they queue. When a
copy comes back it does not go on the shelf — it goes to the person at the front of the queue, and
it must be untouchable by anyone else while they come to collect it. That single rule creates a
third copy state beyond available and on-loan, and it interacts with renewals: you cannot let the
current borrower keep extending a book somebody is waiting for.

The third is that the rules differ per member. A researcher gets sixty days and ten books; an
ordinary member gets fourteen days and three. Fines might be flat per day or escalate after a
grace period, and unpaid fines above a threshold block further borrowing. These are policies that
change by branch and by year, so they belong behind interfaces rather than inside the borrow
method.

## Requirements


### Functional

1. Catalogue titles by ISBN and register multiple physical copies of each with distinct barcodes;
   search titles by name or author.
2. Borrow an available copy, producing a loan with a due date derived from the member's tier
   policy.
3. Enforce a per-tier maximum number of concurrent loans.
4. Renew a loan up to a per-tier limit, and refuse renewal while anyone is waiting for the title.
5. Return a copy, closing the loan and charging a fine computed by the fine policy from the number
   of days late.
6. Block borrowing for members whose unpaid fines reach the policy threshold, and allow fines to
   be paid down.
7. Place a hold on a title with no available copies, maintaining a FIFO queue, and report queue
   position.
8. On return, promote the next hold: the copy becomes reserved for that member specifically and is
   unavailable to everyone else until claimed.
9. Notify members through pluggable channels when a hold becomes claimable or a loan falls
   overdue, and list all overdue loans.

### Non-functional

Copy allocation must be serialisable — the last available copy of a popular title is the contended
resource and it must never be lent twice. Every state change goes through a guarded transition so
returning a returned loan or renewing a closed one fails loudly. Time is injected rather than read
from the wall clock, so due dates, lateness and fines are exercised deterministically without
sleeping. Notification must never be able to block or fail a lending operation.

### Out of scope

Persistence and any database concerns. Multiple branches and inter-branch transfers, which would
turn copy allocation into a routing problem. Digital lending and simultaneous-use licences, whose
scarcity model is completely different. Payment processing beyond decrementing a balance. Damaged
and lost copy workflows, though `CopyStatus.LOST` exists as the obvious hook. Recommendations and
reading history.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `LibraryError` on a miss — `TitleNotFoundError` for an ISBN, `UnknownCopyError` for a barcode. A caller never sees a bare `KeyError`.

Every date, due date, lateness and fine is derived from the **injected clock**, never from the wall
clock. A caller controls time; the library never sleeps.

### `borrow(member_id, isbn) -> Loan`
The contended operation: the last copy of a popular title.
- **Guarantees** the loan names a **specific barcode**, not just an ISBN — the desk scanner reads a
  physical object, and the caller gets to know which one.
- **Guarantees** the due date is derived from the member's tier at the moment of borrowing, so the
  same call returns fourteen days for one member and sixty for another. Nothing about the caller
  changes.
- **Guarantees** a copy already held for *this* member is claimed in preference to a free one, and
  the member's queue entry is consumed in the same step — no separate "claim my hold" call, and no
  window where they are both queued and holding.
- **Guarantees** the eligibility checks, the copy claim and the status write are one atomic step.
  Two members cannot both be issued a loan for one barcode.
- **Raises**, all distinct and none of them interchangeable: `MemberBlockedError` (unpaid fines at
  or above the threshold), `BorrowLimitError` (already at the tier's concurrent-loan limit),
  `TitleNotFoundError` (nothing catalogued), `NoCopyAvailableError` (copies exist but none is
  claimable by *you* — the message distinguishes "queued ahead of you" from "reserved for other
  members"). On any of them, no loan exists and no copy changed status.

### `renew(loan_id) -> Loan`
- **Guarantees** renewal is refused while **anybody** is queued for the title, regardless of how much
  of the renewal budget is left. A queue the current holder can outrun indefinitely is not a queue,
  so this rule outranks the per-tier limit rather than combining with it.
- **Raises** `LoanStateError` for a spent renewal budget, a waiting queue, or a loan that is not
  active. The message names which.

### `return_copy(loan_id) -> tuple[Loan, float]`
Returns the closed loan and the fine charged, which is `0.0` when not late.
- **Guarantees** the fine is computed **once**, at return, from stored timestamps — so a member's
  balance is exact and reproducible rather than a function of when a job last ran.
- **Guarantees** closing the loan and promoting the next hold are one atomic step. A returned copy
  with a queue behind it becomes **reserved for a named member**, never available; there is no
  instant in which a walk-up borrower can take it.
- **Raises** `LoanStateError` on a second return, leaving the fine balance untouched. Charging a
  fine twice is the failure this guard exists for.
- **Not idempotent** and deliberately so — see above.

### `place_hold(member_id, isbn) -> int`
Returns the member's 1-based queue position.
- **Caller must** accept that a hold is only legitimate when **nothing is on the shelf right now**.
- **Raises** `HoldError` if any copy is available (borrow it instead) or if the member is already
  queued; `TitleNotFoundError` for an unknown ISBN.
- The emptiness check and the enqueue are atomic, so a return landing mid-call cannot leave a
  member queued behind a copy sitting on the shelf.

### `pay_fine(member_id, amount) -> float`
Returns the remaining balance, floored at zero — overpaying is not an error and does not create
credit. A blocked member can always pay and always return books; **blocking applies to `borrow`
alone**, so there is no state a member cannot get out of.

### `subscribe(notifier) -> None`
Registers a listener for hold-ready and overdue messages.
- **Guarantees** a subscriber can never veto a lending operation.
- **Does not guarantee** isolation: notifications are dispatched synchronously inside the lending
  lock, so a slow notifier slows every borrow and a raising one can abort a return part-way. That
  is a stated weakness of this boundary, not an accident.

### Read-only views
`overdue_loans()`, `send_overdue_notices() -> int`, `member(id)`, `loan(id)`, `policy_for(member)`,
and the catalog's `search(term)`, `title(isbn)`, `copies_of(isbn)`, `available_count(isbn)`.
- `overdue_loans` exists because a fine is only *charged* at return: until then the member's
  `fines_due` understates what they owe, and this query is the librarian's view of the difference.
- `member` and `loan` return the **live** records, not snapshots. Read them; mutating one bypasses
  every guard in the class.
- `available_count` is a snapshot and must not be used to decide whether to borrow — call `borrow`
  and handle `NoCopyAvailableError`.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
