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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
