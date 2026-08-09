# Extensions — ATM

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

All three must preserve the base's ordering rule — reserve, debit, dispense, commit — and its
compensation on every failure path. Money is `Money(minor: int)` throughout; a float here is an
automatic fail.

## Extension 1 — Cassette reserve floors *(SDE-1)*

**Ask.** Operators want a floor under a cassette: never let the 200s drop below four notes,
because they are the only thing that can pay a 600 once the 100 cassette is dry. A machine that
empties its small-note cassette on one 6,000 withdrawal spends the rest of the day refusing
everyone who wants an odd amount.

**Requirements.**
1. A per-denomination floor is respected when planning a dispense.
2. Reserved notes are still countable in `total` — they exist, they are just not spendable here.
3. When the floor makes an amount unpayable, the machine refuses exactly as it does today.

**Contract delta.** None. `CashVault`, `ATM` and `withdraw` are untouched.

**Why this tier.** `DispenseStrategy.plan` already takes the inventory as an argument, so a floor
is a strategy that wraps another and hands the planner a reduced inventory.

Solution: [`extension_1_cassette_floors.py`](extension_1_cassette_floors.py)

## Extension 2 — Daily withdrawal limits *(Senior)*

**Ask.** Every card carries a daily cash limit.

**Requirements.**
1. Refuse a withdrawal that would exceed the card's remaining daily allowance.
2. A jam must not consume allowance — the customer did not get the cash.
3. Exceeding the limit must not be reported as `InsufficientFundsError`.
4. The day boundary is the bank's, not UTC midnight.

**Contract delta.** `withdraw` may raise `DailyLimitError`, which carries the remaining allowance.

**Why this tier.** Three things make it more than a counter. The counter has to move with the
*money*, not the request, so it rolls back on exactly the paths that credit the account back —
otherwise it becomes a second ledger that disagrees with the first. A distinct error type matters
because reusing `InsufficientFundsError` turns the limit into a **balance oracle**: a stolen card
could probe which side of the limit an account sits on. And the rollover is the bank's business
day, so the window is injected rather than derived from `clock() // 86400`.

Solution: [`extension_2_daily_limits.py`](extension_2_daily_limits.py)

## Extension 3 — Stand-in processing *(Staff)*

**Ask.** The leased line to the switch goes down for forty minutes. The machine is in a petrol
station, not a branch. Keep serving customers.

**Requirements.**
1. Serve cards the machine has already authenticated online this session or earlier.
2. Bound how much any one card can draw while offline.
3. Report live exposure, and a ceiling an operator can reason about *before* the outage.
4. Apply every deferred debit exactly once on reconnect.

**The tension.** The base debits before it dispenses so that a crash never leaves free money —
which is what makes "never hands out cash the account cannot cover" true. `BankService` is a
remote call, so when the switch is unreachable there are two honest options and no third: refuse
everyone and be useless, or authorise against information you no longer have and lose the
guarantee outright. Not weaken it — lose it, because you cannot know the balance.

Take option 2, and the real work is choosing what to promise instead: **bounded loss**, **bounded
institutional exposure**, and **exactly-once replay**.

The base then forces a sharper conclusion than expected. `InMemoryBank.debit` refuses to overdraw,
so the shortfall cannot be booked as a negative balance — the bank's API has no way to represent
it. Replay splits in two: advances the account can cover become real debits, and the rest become
an explicit **unrecovered** ledger. That is not a workaround. It is what stand-in actually
produces — a collections problem — and a design that quietly forced the balance negative would be
inventing an account state the bank does not have.

Solution: [`extension_3_stand_in.py`](extension_3_stand_in.py)

---

### A robustness gap in the base, found while writing extension 3

`ATM.withdraw` compensates only `CannotDispenseError`, `InsufficientFundsError` and
`HardwareError`. Any *other* exception raised by a `BankService` escapes with the machine left in
`DISPENSING` and the reservation still held — the state machine has no path back. Extension 3
works around it by declining as `InsufficientFundsError` (which is semantically right: the bank
declined), and says so in its docstring. The real fix is a bare `except` that releases the
reservation and returns to `AUTHENTICATED` before re-raising.
