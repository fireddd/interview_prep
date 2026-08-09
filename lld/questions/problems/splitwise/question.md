# Splitwise

> Design the shared-expense tracker: split a bill four different ways, keep a graph of who owes
> whom, and collapse it into the fewest payments that settle everyone.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/splitwise)

## Problem


Four people go on a trip. One pays for dinner, another for the cab, a third puts the hotel on her
card, and the villa is split across two cards because one of them hit a limit. Each of those bills
divides differently: dinner equally among the three who ate, the cab by exact amounts because two
people got out early, the hotel by percentage, the villa by room size. At the end of the week
somebody has to work out who pays whom, and the answer everyone wants is not "here are the twelve
debts you accumulated" but "Bob, send Carol 182.22 and you are done."

Two things make this more interesting than it first looks. The first is that splitting is not one
operation but a family of them, and they all have to obey the same invariant: the parts must sum
to exactly the whole. Split 100.00 equally three ways and integer division gives you 33.33 three
times, which is 99.99 — one cent has evaporated. Do that a few hundred times in a real product and
the group balance no longer nets to zero, which is the visible symptom of a system nobody trusts.

The second is the settlement itself. The natural data structure is a graph of directed debts, and
it grows an edge per participant per expense. But debts compose: if Alice owes Bob and Bob owes
Carol, Alice can pay Carol directly and both edges vanish. Reducing the graph to the fewest
transfers that leave everyone's net position unchanged is the actual algorithmic content of this
problem, and the interviewer will want to know both how you do it and how close to optimal you
get.

## Requirements


### Functional

1. Create a group of members and record expenses against it, in a single currency.
2. Support four split strategies — equal, exact amounts, percentages, and relative shares — each
   of which must produce shares summing to exactly the expense total.
3. Support an expense paid by more than one person, attributing each participant's share across
   the payers in proportion to what they paid.
4. Maintain a pairwise balance graph in which a mutual debt nets automatically.
5. Report both views: the edge-by-edge "who owes whom" and the per-member net position.
6. Produce a settlement plan through a pluggable simplifier, with a greedy implementation that
   uses at most n-1 transfers for n members.
7. Record a settlement when money actually changes hands, updating the graph.
8. Reject invalid input: percentages that do not sum to 100, exact shares that miss the total,
   members who are not in the group, self-settlement.

### Non-functional

Money is exact: integer minor units throughout, with a documented, deterministic rule for
distributing leftover cents so that two runs on two machines produce the same shares. The expense
log is append-only, so any balance can be re-derived from it. Group mutation is thread safe,
because expenses arrive concurrently from every member's phone. The clock is injected, so tests
are deterministic. The settlement plan must be verifiable: applying it to the net balances must
leave every member at zero.

### Out of scope

Multi-currency groups and FX (each group is one currency by construction), authentication and
friend graphs, notifications and reminders, receipt scanning and OCR, actually moving money
(settlements are recorded, not executed), simplification across groups, and persistence.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Amounts cross this boundary as `Money(minor: int, currency: str)`. A `float` raises `TypeError` at
construction rather than being rounded, and mixing currencies raises `CurrencyMismatchError`. Two
arithmetic guarantees hold over everything below:

- **The parts equal the whole.** Every split produces shares summing to exactly the expense total.
  No cent is created or lost, whatever the strategy.
- **The residue is deterministic.** Leftover minor units from an uneven division go to the largest
  fractional remainders, ties broken by member name. Splitting 100.00 three ways gives the same
  member the extra cent on every run and on every machine — so a caller may safely compare two
  computations of the same expense for equality.

Consequently `sum(balances().values())` is exactly `0` after every call. That is checkable, not
aspirational.

### `add_member(who) -> None`
Idempotent — adding an existing member is a no-op, not an error. There is no removal: a member who
has appeared in an expense is load-bearing for the log.

### `add_expense(description, amount, paid_by, participants, strategy) -> Expense`
- **Caller must** ensure every payer and every participant is already a member, and that `amount`
  is positive. `paid_by` is either one name (that person fronted the whole bill) or a map of
  name to amount for a split cheque, in which case those amounts must sum to `amount`.
- **Guarantees** the returned `Expense` is immutable and validated on both sides — what was paid
  and what is owed each equal the total — so a malformed expense cannot be stored and later
  discovered.
- **Guarantees** for a multi-payer bill, each participant's share is attributed back across the
  payers **in proportion to what each one put in**, using the same deterministic allocator. A
  participant does not simply owe the first payer.
- **Atomicity:** validation, log append and graph update happen under one lock. A rejected expense
  leaves the log and the balance graph untouched, so there is no half-recorded bill.
- **Raises** `UnknownMemberError` (naming the unknown members), `InvalidSplitError` for a
  non-positive amount or shares that do not tie out — percentages that miss 100%, exact amounts
  that miss the total, a participant list the strategy's own inputs do not cover — and
  `CurrencyMismatchError` for an amount outside the group's currency.

### `settle(payer, payee, amount) -> Expense`
Records that cash **already changed hands**. This system does not move money.
- **Guarantees** the settlement is appended to the same log as expenses and applied to the graph
  as the mirror of a debt, so `history()` is a complete, ordered record of everything that ever
  affected a balance.
- **Not idempotent, and not validated against the debt.** Calling it twice records two settlements
  and pushes the pair's balance past zero into the opposite direction. Nothing here refuses an
  over-payment; if the product needs that, it is a check the caller adds.
- **Raises** `SelfSettlementError` — deliberately distinct from `UnknownMemberError`, because
  paying yourself is a client bug rather than a missing member — and `InvalidSplitError` for a
  non-positive amount. Waiving validation *against the debt* is not the same as accepting a
  negative payment, which would run the debt backwards.

### `settlement_plan(simplifier) -> list[Transfer]`
- **Guarantees** applying the returned transfers to the current net balances leaves every member
  at exactly zero. The plan is verifiable, and the demo verifies it.
- **Guarantees** the greedy planner emits at most `n-1` transfers for `n` members with non-zero
  net positions.
- **Does not guarantee the minimum.** Finding the fewest possible transfers means finding
  zero-sum subsets, which is NP-hard; greedy is a bound, not an optimum. Say so rather than
  claiming otherwise.
- **Snapshot:** the plan is computed against the balances at the instant of the call. An expense
  added afterwards invalidates it, so never hold a plan across a write and never check-then-act on
  it — re-plan instead.

### Read-only views

`balances()` gives each member's net position, `who_owes_whom()` gives the netted pairwise edges
(a mutual debt between two people is already collapsed to one edge, so the two views agree), and
`history()` returns the append-only log of expenses and settlements in insertion order. All three
are point-in-time snapshots of a mutable group, returned as fresh containers — mutating what you
get back changes nothing.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
