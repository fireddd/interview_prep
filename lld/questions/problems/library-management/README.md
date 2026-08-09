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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Title` | Immutable bibliographic record keyed by ISBN. |
| `Copy` | One physical book: barcode, its title, its status, and who it is reserved for. |
| `CopyStatus` | Closed set of copy states: available, on loan, held, lost. |
| `Member` | A borrower: tier, outstanding fines, and the set of active loan ids. |
| `Tier` | Closed set of membership tiers. |
| `Loan` | One borrowing: barcode, dates, renewals, fine charged, and status. |
| `LoanStatus` | Closed set of loan states: active, returned. |
| `Hold` | A member's place in the queue for a title. |
| `LoanPolicy` | Strategy interface: how many loans, for how long, how many renewals. |
| `StandardLoanPolicy` | Three books, fourteen days, one renewal. |
| `ResearcherLoanPolicy` | Ten books, sixty days, three renewals. |
| `FinePolicy` | Strategy interface: cost per overdue day and the borrowing block threshold. |
| `FlatDailyFinePolicy` | Fixed rate per day with a cap. |
| `EscalatingFinePolicy` | Cheap during a grace period, steep afterwards. |
| `Notifier` | Observer interface for member-facing messages. |
| `InboxNotifier` | Collects messages per member. |
| `CountingNotifier` | Counts messages, proving the fan-out is real. |
| `Catalog` | Titles, copies, the ISBN-to-barcodes index, and search. Knows nothing about members. |
| `HoldQueue` | FIFO waiting list per title with place, pop, cancel and position. |
| `Library` | Owns the loan lifecycle, copy allocation, fines, holds, and the allocation lock. |
| `LibraryError` | Base exception; `TitleNotFoundError`, `NoCopyAvailableError`, `BorrowLimitError`, `MemberBlockedError`, `LoanStateError` and `HoldError` specialise it. |
| `FakeClock` | Injected clock double that advances in days. |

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

## Design evolution

### V1 — a title with an available count

`Title` holds `available: int`. Borrow decrements, return increments, the due date is today plus
fourteen days. It catalogues and it lends.

**What breaks.** A number cannot be reserved for a named person. Priya waits three weeks for the
only copy; it comes back, `available` ticks to 1, and the next person at the desk takes it. The
scanner reads a barcode, not an ISBN, so "which physical object is out" has no answer either.

### V2 — copies as objects, and a queue a return feeds

`Copy` carries a barcode and a `CopyStatus`. `HoldQueue` is FIFO per title, and a returned copy with
anyone waiting does not become available — it becomes `HELD` with `held_for` naming the member,
claimed on their next `borrow`.

**What breaks.** Every rule is hardcoded. Fourteen days, three loans and a flat daily fine live
inside `borrow` and `return_copy`, and a researcher tier wanting sixty days turns both into
`if tier == ...`. The hold-ready and overdue messages are welded into the same methods, which is
what makes lending logic untestable.

### V3 — policies injected, notification announced

`LoanPolicy` decides limits, duration and renewals from the member's tier; `FinePolicy` decides the
daily rate and the block threshold. `Notifier` is a subscriber list the lending code announces to
and never queries.

**What breaks.** The sequencing. Two members borrow the last copy: both read `AVAILABLE`, both write
`ON_LOAN`, one barcode two loans. A `return_copy` that marks the copy available *before* promoting
the hold leaves a window in which a walk-up borrower takes the queue's copy. And a double return
charges the fine twice.

### V4 — one lock over the lending verbs, transitions guarded

An `RLock` covers `borrow`, `return_copy`, `renew` and `place_hold` end to end, so the fine check,
the limit check, `_claim_copy` and the status write are one critical section — as are marking a copy
returned and promoting the next hold. Renewal is refused whenever anyone is waiting: a queue the
holder can outrun is not a queue.

**What it costs.** Notifiers run synchronously inside the lock: a slow one extends every lending
operation, and one that raises aborts a return after the loan is closed but before the hold is
promoted. A held copy has no pickup deadline, so a no-show removes it from circulation permanently —
`Hold.placed_at` is the hook for the sweeper this design does not build.

## Design patterns

**Strategy** appears twice, on the two axes that genuinely vary. `LoanPolicy` is selected by
membership tier and decides limits, duration and renewals; `ResearcherLoanPolicy` differs from
`StandardLoanPolicy` in nothing but data, which is honest — the reason it is a class rather than a
row in a config table is that a real library eventually adds a policy that is not just numbers,
such as "no renewals during exam season." `FinePolicy` is the second axis and its two
implementations genuinely differ in behaviour: flat-per-day versus a grace period followed by
escalation. The demo asserts both produce different bills for identical lateness.

**Observer** appears as `Notifier`. `Library` holds a list of subscribers and announces
hold-ready and overdue events; `InboxNotifier` and `CountingNotifier` both receive them and
neither is known to the lending logic. Notification is the classic thing that gets welded into
business methods and then makes them impossible to test, and it is also the thing most likely to
be slow, so keeping it behind an interface is what allows it to become asynchronous later.

**State machine** governs both `Copy` and `Loan`. `CopyStatus` has four values and the
available-to-held transition is the one that carries the design's weight: a returned copy with a
waiting queue never becomes available, it becomes held for a named member. `LoanStatus` is
guarded by `_require_loan`, which checks the expected status and raises `LoanStateError` naming
the actual one, so a double return fails at the desk rather than corrupting a fine balance.

**Separation of catalog from lending** is not a named pattern but is the decomposition that
matters most. `Catalog` holds titles, copies and search; it has no idea members exist. `Library`
holds loans, fines and holds, and asks the catalog for copies. That boundary is what lets search
scale independently and keeps the lending lock from covering read-only bibliographic queries.

## Key decisions and trade-offs

I chose to model `Copy` as a first-class entity rather than keeping a count on `Title`, because
every operation at the circulation desk is about a specific physical object — the scanner reads a
barcode, not an ISBN. The cost is more objects and an extra indirection on every borrow. It pays
for itself immediately: reserving a copy for a specific member, the central mechanic of the hold
queue, is impossible to express against a counter. I would only collapse to a count for a purely
digital catalog where copies are fungible by definition.

I chose to make a returned copy go to the head of the hold queue rather than back on the shelf,
and to represent that with a distinct `HELD` status carrying `held_for`. The alternative — leaving
it available and hoping the queued member gets there first — is what "first come first served"
degenerates into, and it makes the queue decorative. The trade-off is that a held copy is idle
until claimed, so the library loses circulation days; a production system caps that with a pickup
deadline after which the hold expires and the copy moves to the next member. That sweeper is the
same shape as the abandoned-cart sweeper in the inventory problem, and its absence here is the
main thing I would add next.

I chose to refuse renewal whenever anybody is waiting, rather than allowing it up to the renewal
limit. It is the rule that makes holds meaningful — a queue that the current holder can indefinitely
outrun is not a queue. The cost is that a single opportunistic hold on a popular title penalises a
borrower who would otherwise have kept it legitimately, which real libraries mitigate by requiring
the hold to be older than some threshold before it blocks renewal.

I chose to charge fines at return time from the injected clock rather than accruing them
continuously. Accrual would require a scheduled job touching every active loan and would make a
member's balance a function of when you last ran it. Computing at return means the balance is
exact, derived, and reproducible — but it also means an overdue member's displayed debt is
understated until they actually return the book, which is why `overdue_loans` exists as a separate
read-only query for the librarian's screen.

I chose a coarse `RLock` on `Library` covering borrow, return, renew and hold placement, rather
than per-title locks. All four operations read and write copy status, loan records and member
state together, and the critical sections are short. Per-title locking would help a large branch
under load, and the reason to reach for it would be measured contention, not aesthetics.

## Concurrency and failure modes

The contended resource is a `Copy`, and the classic race is two members borrowing the last one:
both read `CopyStatus.AVAILABLE`, both write `ON_LOAN`, and the library has issued two loans for a
single barcode. `borrow` therefore holds the lock across the entire check-then-act sequence — the
fine check, the limit check, `_claim_copy` and the status write are one critical section. The same
argument applies to `return_copy`, where marking the copy available and promoting the next hold
must be atomic; a gap between them is precisely the window in which a walk-up borrower steals a
copy that belongs to the queue.

Hold placement is guarded for a subtler reason. `place_hold` first asserts no copies are available,
then enqueues. Without the lock, a return could land between those two steps, making the hold
pointless while the copy sits on the shelf. Renewal is guarded because it reads the hold queue
depth, which `return_copy` mutates.

What still breaks. A held copy has no pickup deadline, so a member who queues and never collects
takes that copy out of circulation permanently; the compensating sweeper is the obvious missing
piece and the design has the hook for it in `Hold.placed_at`. Notification runs synchronously
inside the lock, so a slow notifier extends every lending operation and a raising one aborts a
return midway, after the loan has been closed but possibly before the hold is promoted — the fix
is to collect messages under the lock and dispatch after releasing it. Nothing is durable, so a
crash loses loans and fines outright; in a real system the loan record is the durable artifact and
copy status is derived from it. Clock skew barely matters because the clock is monotonic and
injected, but a clock that jumps backwards would make `days_late` return zero and silently forgive
fines, which is an argument for computing lateness from stored timestamps rather than deltas.
Finally, fines are floats: acceptable for a demo, wrong for anything that touches an accounting
system, and the `Money` value object from the online-shopping problem is the fix.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The only copy of a popular title comes back while three members are queued for it. If the return marks it `AVAILABLE` — even for the microsecond before the queue is consulted — the next walk-up borrower takes it and the queue is decorative. Every happy-path demo passes, because nobody writes the test that queues a member *behind* a borrower and then has a stranger try to borrow.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Members borrow and return, due dates are computed, and overdue books produce a fine.
- A title and a physical copy are separate objects with a status enum, not one `Book` carrying an integer count.

### Senior — expected
- A returned copy with a queue behind it goes to a **named member**, not to the shelf, and that transition is atomic with closing the loan.
- Renewal is refused while anyone is waiting, and that rule outranks the per-tier renewal budget rather than being combined with it.
- Loan limits, loan length and fine rates live behind per-tier policy objects, so a new membership tier is one class and no edit to `borrow`.
- Copy allocation is one critical section — the availability check and the status write never straddle a lock release.

### Staff — differentiators
- Notices unprompted that a held copy with no pickup deadline is removed from circulation forever, and identifies it as the same abandoned-reservation leak as an e-commerce cart.
- Says why blocking on unpaid fines must apply to `borrow` only: block returns or payments too and the member is in a state they cannot escape.
- Names the float-money problem before being asked, and separates the catalog from lending so search can be swapped for a real index without touching the lending lock.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling a book as one object with an availability count. It works until the first question about
a specific physical copy, and every subsequent feature — holds, damage, transfers — has to fight
the model.

Putting the returned copy straight back on the shelf. The hold queue then exists but never gets
served, and the bug is invisible unless the test actually queues a member behind a borrower.

Letting the current borrower renew past a waiting queue. This is the single most common gap on
this problem and the one that most obviously breaks fairness.

Computing fines with a rolling background job. It sounds more real and it makes a member's balance
depend on job scheduling. Derive the fine from timestamps at the moment it is charged.

Checking availability and then allocating in two separate lock scopes. Same time-of-check to
time-of-use bug as every other allocation problem, and it is the thing the interviewer is
listening for.

Hard-coding fourteen days and three books. The tier variation is stated in the problem, so
inlining the numbers means the extensibility question is already answered badly before it is
asked.

Forgetting that a blocked member should still be able to return books and pay fines. Blocking
belongs on `borrow` alone; putting it anywhere else creates a trap the member cannot escape.

## Follow-up questions

1. **What happens if a held copy is never collected?** Add a pickup deadline to `Hold`, and a
   sweeper that expires stale holds and promotes the next member. Without it, a hold permanently
   removes a copy from circulation — the same abandoned-reservation leak as an e-commerce cart.
2. **How would you support multiple branches?** `Copy` gains a branch, `Catalog` indexes by
   (ISBN, branch), and borrowing becomes an allocation problem across branches with a transfer
   request when the local shelf is empty. That is the point at which allocation deserves its own
   strategy interface.
3. **How do you handle a lost or damaged copy?** `CopyStatus.LOST` already exists; the transition
   from `ON_LOAN` to `LOST` closes the loan with a replacement charge instead of a daily fine,
   which is a third `FinePolicy` concern rather than a new mechanism.
4. **Should a member be able to hold a title that has copies on the shelf?** Currently no, and
   `place_hold` raises. Real libraries allow it so a member can reserve for later pickup, which
   means available copies must also be claimable by the queue and the shelf becomes a cache rather
   than a source of truth.
5. **How would you scale search?** Move it out of `Catalog.search`, which is a linear scan, into
   an inverted index — see the search-index problem. The clean separation between catalog and
   lending is what makes that substitution cheap.
6. **How do you enforce fairness when many members hold the same popular title?** The FIFO deque
   already does, but real systems add priority — reserve a fraction of copies for walk-ups so the
   queue does not starve them, and cap how many holds one member may have.
7. **How would you notify asynchronously?** Have `_announce` append to a queue drained by a worker
   thread, so a slow email provider cannot extend the lending lock. The `Notifier` interface does
   not change, which is the point of having it.
8. **How would you make fines exact?** Replace floats with integer minor units behind a `Money`
   value object, and round once at the point the fine is charged rather than accumulating rounding
   per day.
9. **What if the loan policy needs to depend on the title, not just the member?** Reference titles
   and new releases usually have shorter loans. `policy_for` becomes a function of member and
   title, which the current signature already almost supports — the resolution logic moves into a
   small resolver rather than the `_POLICY_BY_TIER` dictionary.

## Complexity

Let `C` be the number of copies of a title, `T` the number of titles, `L` the number of loans, and
`Q` the depth of a hold queue.

`borrow` is O(C) — `_claim_copy` scans the copies of one title looking first for a copy held for
this member and then for an available one — plus O(Q) for the queue-position check. Since `C` is
small (a library holds a handful of copies per title) this is effectively constant; keeping a
per-title list of available barcodes would make it O(1) at the cost of another index to keep
consistent. `return_copy` is O(1) plus O(1) for `popleft` on the deque.

`place_hold` is O(Q) because it rejects duplicate holds by scanning the queue, and `cancel` and
`position` are likewise O(Q). A member-to-hold index would reduce all three to O(1); with queue
depths in the tens it is not worth the extra structure.

`Catalog.search` is O(T) — a linear scan over titles, which is exactly the operation the
search-index problem replaces with an inverted index. `available_count` is O(C).
`overdue_loans` and `send_overdue_notices` are O(L) over all loans ever made; indexing active loans
by due date in a heap would make the overdue sweep proportional to the number actually overdue.

Space is O(T + total copies) for the catalog, O(L) for loans, O(members) for member records, and
O(total queued holds) for the hold queues.

## Run it

```bash
python3 problems/library-management/solution.py
```

The demo catalogues two titles and three copies, lends to a standard member and a researcher to
show the tier policy producing fourteen-day and sixty-day due dates from the same call, then runs
the whole hold mechanic: a third member is refused, queues, blocks the borrower's renewal, and
receives the copy on return as a reserved hold that a fourth party is then prevented from taking.
Along the way it advances a fake clock eighteen days to charge an overdue fine, and exercises the
borrow limit, the fine block and its payment, and a double return rejected by the loan state
machine. It closes by pricing the same lateness under both fine policies to show the strategy seam.
