# Digital Wallet

> Design a wallet whose balances are never stored, only derived, from an append-only journal of
> balanced double-entry postings.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/digital-wallet)

## Problem

Users load money into a wallet, send it to each other, and spend it at merchants. The obvious
design is an `accounts` table with a `balance` column that you increment and decrement. That
design is wrong, and the interviewer is waiting to see whether you know why. A mutable balance
column has no memory: when the number is off by 3.47 nobody can say which of the last ten thousand
operations did it, a half-applied transfer leaves money that existed on neither side, and a
duplicate request is indistinguishable from a legitimate second payment.

The alternative — the one every real ledger uses — is double entry. Every movement of money is a
journal entry made of at least two postings whose debits and credits sum to exactly zero, and a
balance is the fold of an account's postings rather than a field you assign. This buys three
things at once. Correctness becomes checkable: the sum of every posting in the system must be
zero, so a bug that loses money fails a global assertion rather than quietly draining an account.
History becomes free: the journal is the audit log, and the statement is just a filter on it. And
corrections stop being destructive: you reverse an entry by posting its mirror, so the original
mistake and its fix are both visible forever.

On top of that skeleton the wallet needs the two operations that make it feel like a wallet rather
than a spreadsheet. Holds: when a user starts a purchase you must take the money out of their
spendable balance before you know the final amount, without either giving it to the merchant or
letting the user spend it twice. And reversals: chargebacks and mistaken transfers have to be
undoable without ever editing what already happened.

## Requirements

### Functional

1. Open accounts of a given type (asset, liability, equity, revenue, expense) and currency, where
   type determines which side increases the balance.
2. Post journal entries of two or more postings; reject any entry whose debits do not equal its
   credits, or that mixes currencies.
3. Derive an account balance from its postings, and prove the cached value equals a full replay.
4. Reject an entry that would drive a non-overdraftable account negative, writing nothing at all.
5. Deposit external funds, transfer between wallets, and charge a fee on transfers.
6. Place a hold that moves funds from a user's available account to their held account, then
   either capture it to a recipient or release it back — each exactly once.
7. Reverse a posted entry by appending its mirror, linked to the original, and refuse to reverse
   the same entry twice.
8. Produce a per-account statement and a global trial balance that must always be zero.

### Non-functional

Money is exact: integer minor units end to end, with a documented rounding rule where a percentage
is involved. Entries are atomic — an entry that fails validation leaves the journal and the
balance cache untouched. Balance reads are O(1) against a cache that is derivable from the journal
at any time, so a corrupted cache is a recoverable condition rather than data loss. All ledger
mutation is thread safe; a concurrent reader never observes a half-applied entry. The clock is
injected, so the demo is deterministic.

### Out of scope

Persistence, sharding and the storage engine; KYC, limits and compliance holds; foreign exchange
and multi-currency entries (each entry is single-currency by construction); interest accrual;
external settlement with banks and card networks beyond a single funding account; and the API
layer, authentication and idempotency keys, which belong to the payment orchestrator in front of
this ledger.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount as integer minor units plus currency; refuses cross-currency arithmetic. |
| `Direction` | Debit or credit — the sign carrier for a posting. |
| `AccountType` | Asset, liability, equity, revenue, expense; determines the normal side. |
| `Account` | Immutable account metadata, including whether it may go negative. Holds no balance. |
| `Posting` | One leg: account, direction, positive amount; knows its debit-positive signed value. |
| `JournalEntry` | Immutable balanced set of postings; validates the zero-sum rule at construction. |
| `Ledger` | Append-only journal, atomic posting, reversal, balance cache and replay. |
| `FeeSchedule` | Abstract fee policy applied to transfers. |
| `NoFee` | Fee policy that charges nothing. |
| `FlatFee` | Fixed fee per transfer. |
| `PercentageFee` | Basis-point fee with a floor, rounded half-up in integer arithmetic. |
| `HoldStatus` | Active, captured or released. |
| `Hold` | A reservation: owner, amount, status, and the entries that created and closed it. |
| `WalletService` | Wallet vocabulary — deposit, transfer, hold, capture, release — over the ledger. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two guarantees hold over every method below and are the reason this design exists.

**Exact arithmetic.** Amounts are `Money(minor: int, currency: str)`. There is no `float` anywhere
in the value chain, and the one place a fraction arises — the basis-point fee — resolves as
`(amount * bps + 5000) // 10000`, round half up, in integers. That rule is part of the contract,
not an implementation detail: a caller can predict the fee on any amount exactly, and repeating
the same transfer produces the identical fee every time.

**Zero sum.** Every entry that lands is balanced; `trial_balance()` is exactly `0` after every
successful call and after every rejected one. Money is never created or destroyed by any operation
here — it only moves between accounts.

### `open_wallet(user) -> None`
Creates the user's available and held accounts as **liabilities**. Both are non-overdraftable.
- **Caller must** open a wallet before it can receive funds. `capture_hold` to an unopened
  recipient fails; it does not lazily create one.

### `deposit(user, amount: Money) -> JournalEntry`
External cash arriving. **Guarantees** the platform's funding asset and the user's available
balance grow by the identical amount, in one entry.

### `transfer(sender, recipient, amount: Money) -> JournalEntry`
- **Caller must** understand that `amount` is what the **recipient** receives. The sender is
  debited `amount + fee`. Read the returned entry's postings if you need the fee.
- **Guarantees** all-or-nothing. If the sender cannot cover `amount + fee`, `InsufficientFundsError`
  is raised and the journal length is **unchanged** — there is no half-applied entry with a debit
  and no credit, ever.
- **Raises** `InsufficientFundsError`, `CurrencyMismatchError`, `UnknownAccountError`.

### `place_hold(user, amount: Money) -> Hold`
- **Guarantees** the user's *total* liability is unchanged; the money moves from available to held.
  `balance(user) + on_hold(user)` is invariant across this call.
- **Raises** `InsufficientFundsError` if available cannot cover it — nothing is written.

### `capture_hold(hold_id, recipient) -> JournalEntry` / `release_hold(hold_id) -> JournalEntry`
The pair that decides whose money it is.
- **Guarantees** a hold closes **exactly once**. Under a concurrent capture and release of the same
  hold, one wins and the other raises; the funds end up wholly with the recipient or wholly back
  with the owner, never split and never both. These are **not** idempotent: a second call on a
  closed hold raises rather than returning the original entry.
- **Guarantees** capture moves the full held amount. There is no partial capture in this contract.
- **Raises** `HoldStateError` — unknown hold and already-closed hold are the same error, carrying
  the current status in its message.

### `post(description, postings, *, reverses=None) -> JournalEntry`
The raw journal, for movements the wallet vocabulary does not cover.
- **Caller must** supply postings that sum to zero in a single currency. An unbalanced set raises
  `UnbalancedEntryError` **at construction** — an unbalanced entry is not a thing that can exist
  and later be checked.
- **Guarantees** validate-then-commit under one lock: every invariant for every touched account is
  checked before any mutation, so a rejected entry has no rollback path because it never started.

### `reverse(entry_id, description=None) -> JournalEntry`
- **Guarantees** the correction is an **appended mirror**, never an edit or a delete. The original
  entry remains in the journal forever and the reversal links back to it.
- **Guarantees** each entry can be reversed at most once. **Raises** `LedgerError` on the second
  attempt.

### Read-only views

`balance(user)` and `on_hold(user)` are O(1) reads off the cache and are **point-in-time snapshots**
— by the time you compare one against a threshold another thread may have spent it, so never
check-then-act; let `transfer` or `place_hold` do the rejecting. `entries()` and `statement(account)`
are journal reads in insertion order. `replay_balance(account)` folds the whole journal and is the
audit primitive: it must equal `balance` for every account, and a mismatch means the cache drifted,
not that money was lost. `trial_balance()` returns `0` or the ledger is broken.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a float balance per user

`balances: dict[str, float]`, and `transfer` is `balances[sender] -= amount` then
`balances[recipient] += amount`. Deposit adds, withdraw subtracts.

**What breaks.** Alice deposits 100.00 and sends 33.33 three times. Her balance is
`0.010000000000005116` — it renders as `0.01`, compares unequal to `0.01`, and the residue grows
with every operation. Fees are worse: 2.5% of 8.10 is 0.2025 in decimal and `0.20249999…` in
binary, so which cent the platform earns depends on what printed it. Money becomes an exact integer
count of minor units, and the constructor refuses a float.

### V2 — integer minor units, balance still a field

Amounts are `Money(minor, currency)`, mixing currencies raises, and `PercentageFee` rounds half-up
in integer arithmetic: `(minor * bps + 5000) // 10000`. Every individual number is exact.

**What breaks.** Exactness is not conservation. A transfer is three separate writes — debit the
sender amount plus fee, credit the recipient, credit fee revenue — and nothing checks they sum to
zero. Drop one and money is created; fail between two and it evaporates. When support asks why
Alice is at 59.00, the field is the only record and it cannot say.

### V3 — the journal is the truth

Every fact becomes a `JournalEntry` of `Posting`s, refused unless debits minus credits is exactly
zero. Accounts hold no balance field: `replay_balance` folds the journal and `trial_balance()` sums
every account to `0`, so the cached number is an optimisation you can re-derive rather than the
thing you trust. A rejected transfer writes nothing at all.

**What breaks.** Corrections. A chargeback on the 40.00 transfer cannot edit `je_2` — the statement
the customer already received would silently change, taking the fee leg with it. And a card
authorisation needs funds Alice cannot spend that are not yet Bob's either.

### V4 — reversals and holds, both as entries

A reversal posts the mirror legs with `reverses` set and refuses a second one; the original stands
forever. A hold is a transfer from `wallet:alice:available` to `wallet:alice:held`, so total
liability is unchanged while spendable funds drop.

**What it costs.** The journal only grows, and every correction leaves both the mistake and its
undo on the statement — right for audit, wrong for a consumer app, which now needs a netting view.
`replay_balance` is O(entries), so trust is not free. And `Hold` carries a status the ledger cannot
derive: the one piece of state here the journal does not already contain.

## Design patterns

**Value object** is doing the most work here. `Money` and `Posting` are frozen and slotted, and
`JournalEntry` validates its own balance invariant in `__post_init__`. That is the crucial move:
an unbalanced entry is not a thing that can be constructed and then checked later, it is a thing
that cannot exist. Every downstream method can assume the invariant instead of re-testing it.

**Event sourcing**, in miniature. The journal is the append-only source of truth and
`Ledger._cache` is a materialised projection of it. `replay_balance` recomputes the same number by
folding the journal, and the demo asserts the two agree for every account. That assertion is the
practical difference between a ledger and a spreadsheet: the derived state is falsifiable.

**Strategy** is `FeeSchedule` with three implementations. Pricing is the thing that changes weekly
in a payments product, so it gets an interface; `WalletService.transfer` asks for a fee and posts
whatever it gets back, with no knowledge of whether it was flat, percentage or zero.

**Command / compensating action** is how reversal works. `JournalEntry.mirror_postings` flips
every leg, so undoing an entry is itself a normal entry that passes the same validation. Nothing
is ever mutated or deleted, which is what makes the audit trail trustworthy.

**Facade** is `WalletService`. Callers say "place a hold", not "debit `wallet:alice:available` and
credit `wallet:alice:held`". The ledger stays a general-purpose accounting engine and the wallet
semantics live in one thin layer above it.

## Key decisions and trade-offs

I chose integer minor units over `Decimal` because the wallet's atomic unit genuinely is the cent:
every input and output is a whole cent, so integers are both exact and cheaper, and `int` has no
context or rounding mode to get wrong. The one place a fraction appears is the percentage fee, and
I handled it explicitly — `(amount * bps + 5000) // 10000`, round half up, documented in the class
docstring — rather than letting a division silently truncate. I would move to `Decimal` if the
product added interest accrual or per-unit pricing where sub-cent intermediates are real; I would
never move to `float`, because a ledger whose trial balance drifts by 1e-9 is a ledger nobody can
reconcile.

I chose derived balances with a write-through cache over a stored balance column. The pure version
— fold the journal on every read — is O(entries) and unacceptable for a hot account; the pure
stored-balance version is O(1) but unauditable. The cache gives O(1) reads while `replay_balance`
keeps the derivation honest, and in production the same idea becomes periodic balance snapshots so
replay is bounded to "since the last snapshot" rather than "since the beginning of time". I would
flip to plain stored balances only for a system where nobody ever asks "why is this number what it
is", which is not a system that holds customer money.

I chose to model user wallets as liability accounts rather than asset accounts. The platform's
bank account is the asset; what the user holds is what the platform *owes* them, which is a
liability, and modelling it that way makes the trial balance meaningful — assets minus liabilities
tie out, and an accounting-literate reviewer can read the entries without translation. The cost is
that the sign convention surprises engineers who have not seen double entry, which is exactly why
`Account.to_money` exists: sign handling lives in one method rather than in every caller.

I chose validate-then-commit inside a single lock over optimistic application with rollback.
`post` computes the prospective balance for every touched account, checks every invariant, and
only then mutates the cache and appends. It is a few lines longer than mutate-and-undo-on-failure
but it has no partial-failure path at all, which matters because the rollback path is the one you
never test. Under real contention I would move the lock down to per-account striping ordered by
account id to avoid deadlock, and eventually to database row locks taken in a canonical order.

I chose to give holds their own ledger account rather than a `reserved` column on the wallet. A
hold is a movement of money between two buckets the user owns, so it is a normal balanced entry;
capture and release are then also normal entries, and the total liability to the user is visible
as the sum of two accounts. A `reserved` column would be a second source of truth that can
disagree with the journal, which is the bug class this whole design exists to prevent.

## Concurrency and failure modes

The contended resource is an account's balance, and the race is two concurrent transfers from the
same wallet each of which passes an overdraft check that the other invalidates. `Ledger.post`
takes an `RLock` around validate-and-commit, so the second transfer sees the first one's effect
and is refused. Balance reads take the same lock, which means no reader can observe a state in
which an entry's debits have landed but its credits have not — the intermediate state is
unobservable, which is what "atomic" means here.

`WalletService` holds its own lock around hold operations because a hold spans two mutations: the
ledger entry and the `Hold` status flip. Without it, two threads could both pass `_require_active`
and both capture the same hold, which is a genuine double spend. Taking the wallet lock before the
ledger lock and never the other way around is what keeps that from deadlocking.

What still breaks. The lock is process-local: two instances of this service against a shared
database will both pass the overdraft check, so production needs `SELECT ... FOR UPDATE` on the
account rows or an optimistic version column, plus retry. A crash between the ledger entry and the
hold status flip leaves an entry with no hold record, which is why in a real system both writes go
in one database transaction. Replay is O(all entries), so an account with millions of postings
makes the audit check unusable without snapshots. And a fee schedule that rounds up on every small
transfer accumulates a systematic bias in the platform's favour — legal in most jurisdictions,
but it should be a deliberate decision rather than an artefact of integer division.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A checkout hold that a timeout sweeper releases at the same instant the
> merchant captures it. The held money must land wholly on one side — the merchant's balance or
> back in the user's available balance — and the losing caller must be told the hold is already
> closed rather than posting a second entry that leaves the held account negative.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Deposits, transfers and balances work, with money as integer minor units throughout — a `float`
  balance is an automatic fail here, because a ledger that drifts by 1e-9 cannot be reconciled at
  all.
- Movements are `JournalEntry` objects made of `Posting` legs with an `AccountType` enum, not a
  `balance` column being incremented.

### Senior — expected

- Balances are **derived** from postings, not assigned; whatever cache exists is provably equal to
  a replay of the journal.
- The zero-sum rule is enforced in the entry's constructor, so an unbalanced entry cannot be
  constructed — it is not validated by a nightly job.
- A rejected transfer writes **nothing**: the overdraft check and the append are inside one
  critical section, so there is no partial-failure path to roll back.
- A hold is its own ledger account, not a `reserved` column, and closing it is a normal balanced
  entry that can happen only once.

### Staff — differentiators

- States the rounding rule for the percentage fee out loud as a product decision — half up, in
  integers — and notices that always rounding up accrues a systematic bias to the platform.
- Explains why user wallets are liabilities and the platform's bank account is the asset, and why
  that makes the trial balance mean something rather than being an arbitrary sign convention.
- Names what the in-process lock does not cover: two service instances against one database both
  pass the overdraft check, so the invariant has to move to a row lock or a version column.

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

Storing a single mutable `balance` field. It reads as simpler for about a week, until the first
reconciliation break, at which point there is no information anywhere in the system that can
explain it.

Writing single-sided entries — "debit alice 50" with no matching credit. Money then leaves the
system, the trial balance stops being zero, and the invariant that makes double entry worth doing
is gone. Enforce the zero sum in the constructor, not in a nightly job.

Modelling a hold as a boolean or a `reserved` amount on the wallet row. It creates a second source
of truth, and the state where `reserved` and the journal disagree is unrecoverable because there
is no way to tell which one is right.

Implementing a reversal as a delete or an update of the original entry. Auditors and disputes need
both the error and the correction; an edited journal is not evidence of anything.

Using floats, or using `Decimal` without setting a rounding mode and then being surprised by
`ROUND_HALF_EVEN` on the fee. The rounding rule is a product decision and it should appear in the
code as one.

Ignoring currency. Summing USD and EUR postings into one entry produces a number that balances
arithmetically and means nothing; the entry constructor should refuse mixed currencies outright.

## Follow-up questions

1. **How do you make a transfer idempotent?** Carry a client-supplied key on the entry with a
   unique constraint. The second `post` with the same key returns the original entry rather than
   writing a second one — the ledger stays append-only and the caller sees one effect.
2. **How would you support multi-currency transfers?** Keep every entry single-currency and model
   an FX transfer as two entries through a currency-exchange position account, with the rate
   recorded on the entry. Never sum across currencies inside one entry.
3. **How do you keep balance reads fast with a billion postings?** Snapshot each account's balance
   periodically with the id of the last entry it includes, then derive as "snapshot plus postings
   since". Replay stays available for audit but is bounded.
4. **What if a hold expires?** Give `Hold` an expiry time and run a sweeper that releases active
   holds past it. The release path already exists and is idempotent through `_require_active`, so
   this is additive.
5. **How do you handle a partial capture?** Capture the captured portion to the recipient and
   release the remainder to the user in the same entry — three postings, still balanced. The hold
   then closes as `captured` with the released leg visible in the journal.
6. **Where does this break across multiple service instances?** The in-process lock. Move the
   overdraft check to a database constraint or a `SELECT ... FOR UPDATE` on the account row, and
   make `post` a single transaction so validation and append cannot separate.
7. **How would you add a monthly statement with running balances?** `statement` already filters
   postings per account in journal order; accumulate the signed values as you walk it. It is O(n)
   in the account's postings and needs no new storage.
8. **How do you detect that the cache has drifted?** Run `replay_balance` against `balance` for
   every account on a schedule, and assert `trial_balance() == 0` after every write in staging. A
   drift is then an alert rather than a customer complaint.

## Complexity

`Ledger.post` is O(P) in the postings of the entry — validation and cache update both walk the
legs once — plus an O(1) append. `balance` is O(1). `replay_balance` and `statement` are O(E·P)
over the whole journal, which is the price of auditability and the reason production snapshots.
`trial_balance` is O(A) in accounts. All fee schedules are O(1). Space is O(E·P) for the journal,
which grows forever by design, plus O(A) for the cache and O(H) for holds. The journal is the only
unbounded structure, and it is the one you actually want to keep.

## Run it

```bash
python3 problems/digital-wallet/solution.py
```

The demo funds a wallet, makes a transfer that splits into three postings because of a 2.5 percent
fee, shows an overdraft rejected without writing anything, places a hold and captures it while
refusing a second capture, releases another hold, reverses the original transfer as an appended
mirror entry rather than a delete, refuses an entry that is off by one cent, and finally proves
every cached balance equals a full replay of the journal with a trial balance of exactly zero.
