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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount as integer minor units plus currency; refuses cross-currency arithmetic. |
| `SplitStrategy` | Abstract rule for dividing one expense; validates that shares sum to the total. |
| `EqualSplit` | Equal shares, with leftover cents allocated deterministically. |
| `ExactSplit` | Caller-supplied per-person amounts, refused unless they tie out. |
| `PercentageSplit` | Basis-point shares that must sum to 10000. |
| `ShareSplit` | Relative integer weights, for rent-by-room-size cases. |
| `EntryKind` | Distinguishes an expense from a settlement in the log. |
| `Expense` | Immutable record of who paid what and who owed what, validated on construction. |
| `Transfer` | One line of a settlement plan: payer, payee, amount. |
| `BalanceGraph` | Directed debts keyed by unordered pair, netting each pair; exposes pairwise and net views. |
| `DebtSimplifier` | Abstract settlement planner over a balance graph. |
| `PairwiseSettlement` | Baseline planner: pay back every edge as it stands. |
| `GreedyNetSimplifier` | Nets everyone, then heap-matches largest debtor to largest creditor. |
| `Group` | Members, append-only expense log, and the graph derived from it. |

The module-level `allocate` function implements the largest-remainder method and is shared by
three of the four strategies; `apply_plan` folds a settlement plan over net balances so the demo
can assert the plan actually clears everyone.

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a float balance per member

`balances[payer] += amount`, then `balances[p] -= amount / len(participants)` for each participant.
A dict and two lines, and the trip is tracked.

**What breaks.** Alice pays 100.00 for a dinner shared three ways: `100.0 / 3` is
`33.333333333333336`, a debt no combination of cent-denominated payments can clear. Run the trip's
four expenses through and the balances sum to `2.84e-14` rather than `0` — the one invariant a
shared-expense app exists to hold. Round each share to 33.33 instead and they total 99.99: a cent
has left the group. Neither is a display artifact.

### V2 — integer cents and a rule for the leftover

`allocate` gives each participant `amount.minor * weight // total`, then hands the remaining cents
— at most `len(weights) - 1` — to the largest fractional remainders, ties broken by name. The
dinner becomes `[3333, 3333, 3334]`, exactly 100.00, landing on the same person on every machine
and every rerun.

**What breaks.** Only equal division exists. The cab is 20/20/10/10, the hotel is percentages, the
villa is 3:2:2:1, and one bill has two payers. Branching inside `add_expense` gives each case its
own leftover-cent logic, and they will not agree.

### V3 — splits as strategies over one allocator

`EqualSplit`, `ExactSplit`, `PercentageSplit` (basis points, so 33.33% is `3333`) and `ShareSplit`
all funnel into `allocate`, and `validate` refuses any that does not sum to the amount exactly.
`Expense` is frozen and checks `paid == owed == amount`; a settlement is a new mirror entry in the
log, never an edit to the expense it clears.

**What breaks.** `BalanceGraph` nets each *pair*, which is not enough. A four-person trip owes
along six edges, so a member who owes one person and is owed by another makes two transfers where
one would do.

### V4 — the settlement plan is a policy

`GreedyNetSimplifier` collapses everyone to a single net figure, then repeatedly matches the
largest debtor against the largest creditor. Each match zeroes someone, bounding the plan at `n-1`
transfers, and `apply_plan` folds it back to prove every member lands on exactly `0`.

**What it costs.** Provenance. "Alice pays Dave" for a dinner Dave never attended is confusing
enough that `PairwiseSettlement` stays as an alternative rather than being deleted. The greedy plan
is also not provably minimal — minimising transfers is subset-sum hard — only optimal when no
proper subset of members nets to zero, which is every real group and not a theorem.

## Design patterns

**Strategy** appears on both axes of variation, which is why this problem is a good interview
question. `SplitStrategy` covers how one expense divides, and `DebtSimplifier` covers how the
whole graph collapses. Neither `Group` nor `BalanceGraph` contains a branch on split type or
simplification algorithm, so "add a split by item with tax apportioned" and "use an optimal
subset-sum simplifier" are each one new class.

**Template method** is the small piece inside `SplitStrategy`: the abstract `divide` is
implemented per subclass, but every subclass routes its result through the concrete `validate`,
which enforces the sum-to-total invariant. Subclasses cannot forget the invariant because the base
class owns it.

**Value object** covers `Money`, `Expense` and `Transfer`, all frozen and slotted. `Expense`
validates in `__post_init__` that both the paid side and the owed side equal the total, so a
malformed expense cannot be constructed, let alone stored.

**Repository / aggregate** is `Group`: it owns the member set, the log and the graph, and it is
the only object that mutates them, under one lock. `BalanceGraph` stays a pure data structure with
no knowledge of expenses, which is what lets `DebtSimplifier` implementations be written and
tested against it directly.

## Key decisions and trade-offs

I chose integer minor units with an explicit largest-remainder allocator over `Decimal` with a
rounding mode. The problem is not precision — `Decimal` would be precise — it is that rounding
each share independently does not guarantee the shares sum to the total no matter which rounding
mode you pick. `allocate` computes floor shares and then hands the remaining cents to the largest
fractional parts, ties broken by name, which makes the sum exact by construction and the result
stable across runs. I would revisit only if the product needed sub-cent internal accounting, and
even then I would keep the allocate-then-distribute shape.

I chose to store the graph per unordered pair with a signed value, rather than as two directed
edges. Netting is then automatic: when Bob pays Alice back, the edge moves toward zero and gets
deleted when it reaches it, so a settled group is literally an empty dict and `balances() == {}`
is a meaningful assertion. The trade-off is that I lose per-expense provenance on the edge — I
cannot say "of the 38.33 you owe Alice, 20 is dinner". I keep the append-only expense log
precisely so that provenance can be reconstructed when the UI needs it, rather than paying for it
on every write.

I chose greedy net-and-match over an exact minimum-transfer solver. Finding the true minimum means
finding a maximum partition of members into subsets that each net to zero, which is NP-hard; the
greedy version is O(n log n), zeroes at least one person per transfer so it is bounded by n-1, and
is provably optimal whenever no proper subset nets to zero — the overwhelmingly common case for a
group of four to twenty people. I would add an exact solver behind the same `DebtSimplifier`
interface only if someone showed me real groups where the greedy plan was materially worse, and I
would cap it by group size because the exact algorithm is exponential.

I chose to make simplification a read-time operation rather than something that rewrites the
graph. The edges stay as the expenses created them, and the plan is computed on demand, which
means a member who wants to see "I owe Alice for dinner" still can. Splitwise itself makes the
opposite choice with its "simplify debts" toggle, and the reason it is a toggle is that people
find it disturbing to be told to pay someone they never transacted with. That is a product
decision, and this design keeps both options open because the graph is untouched.

I chose to attribute a multi-payer expense across payers proportionally, using the same
`allocate` function as the splits. The alternative — pick one payer arbitrarily and let the
others become creditors of that payer — creates edges that correspond to nothing that happened.
Proportional attribution is defensible to a user and reuses code that is already exact.

## Concurrency and failure modes

The shared mutable state is the expense log plus the graph, and they must move together: a reader
that saw a graph edge with no corresponding log entry would be looking at a debt with no
explanation. `Group` takes an `RLock` around the whole of `add_expense` and `settle`, so the
append and the graph update are atomic with respect to readers, and `balances`, `who_owes_whom`
and `settlement_plan` take the same lock so they never observe an expense half-applied.

The subtler race is between planning and settling. Two members can each fetch a settlement plan,
and while one of them is paying, the other adds an expense — at which point the first plan is
stale and settling it overshoots. The code does not prevent this, and it is the right thing to
flag in an interview: the fix is either to version the graph and reject a settlement that
references a stale version, or to accept it and let the overshoot show up as a new debt in the
opposite direction, which is what a real product does because a recorded settlement is a statement
of fact about money that already moved.

What else breaks. `_check_members` runs inside the lock, but a member removed between the check
and a later expense would leave orphan edges — this design never removes members, which is a
narrowing worth stating out loud. Currency is validated per edge but the group has exactly one, so
a genuinely multi-currency trip cannot be modelled without extending `BalanceGraph` to key on
currency as well. And the log grows without bound; a long-lived group wants archival with a
carried-forward opening balance, which is the same snapshot idea a ledger needs.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Splitting 100 across 3 people. The residue cent must go somewhere deterministic, and the sum of all balances must remain exactly zero forever.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Users, groups, expenses and splits are modelled; a split knows its own type.
- Balances are derived from expenses, not maintained as a free-floating number.

### Senior — expected
- Money is integer minor units or Decimal — never float. A float balance sheet is an automatic fail on this problem.
- Equal, exact and percentage splits are strategies validated against the total.
- Rounding residue is allocated by a stated, deterministic rule.
- Simplification produces a valid transfer set that preserves every net balance.

### Staff — differentiators
- States and tests the zero-sum invariant explicitly — the single strongest signal here.
- Knows minimal-cardinality settlement is NP-hard, uses a greedy heuristic, and says so rather than claiming optimality.
- Raises what happens when an expense is edited or deleted after partial settlement.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Splitting with floats. `100.00 / 3` is the canonical example: three shares of 33.333333333333336
that sum to 100.00000000000001, and a group balance that never quite nets to zero.

Splitting with integers and forgetting the remainder. This is the more common version of the same
bug and it is quieter: three shares of 3333 cents, one cent lost per split, and a slow drift that
only shows up in aggregate.

Rounding each share independently. `round(33.333)` three times still does not sum to 100.00; the
sum must be enforced globally by distributing the remainder, not locally by rounding better.

Storing only net balances and throwing the edges away. It makes simplification trivial but the
product unexplainable — nobody can see why they owe what they owe, and a disputed expense cannot
be reversed.

Treating debt simplification as if it were easy and claiming the greedy answer is minimal. It is
bounded by n-1 and usually optimal, but saying "this is the minimum number of transactions"
without qualification is the kind of overclaim an interviewer will poke at.

Forgetting that the payer is usually also a participant. If Alice pays 100 for dinner and eats a
third of it, the graph must not contain an edge from Alice to Alice; `BalanceGraph.add_debt`
drops self-edges for exactly this reason.

## Follow-up questions

1. **How would you support multi-currency groups?** Key the graph on `(pair, currency)` so debts
   in different currencies never merge, and settle per currency. Converting requires a rate
   captured at expense time and stored on the expense, plus a decision about who bears rate drift.
2. **How do you delete or edit an expense?** Do not mutate it. Append a reversing entry that
   subtracts the original's postings from the graph, then append the corrected expense — the same
   compensating-entry move a ledger uses, so history stays explicable.
3. **Can you get the true minimum number of transfers?** Yes, by finding the maximum number of
   disjoint subsets that each net to zero and solving within each, but that is NP-hard. It fits
   behind `DebtSimplifier` unchanged; cap it by group size and fall back to greedy above the cap.
4. **How do you split an itemised restaurant bill with tax and tip?** Split the items by
   consumption, then apportion tax and tip in proportion to each person's item subtotal using the
   same `allocate` call. It becomes a fifth `SplitStrategy` and nothing else changes.
5. **What if a member leaves the group with a non-zero balance?** Freeze their edges and require a
   settlement before removal, or transfer their net position to a remaining member with an
   explicit entry. Silently dropping them makes the group stop netting to zero.
6. **How would you show a member's personal timeline across all groups?** Keep the per-group logs
   as the source of truth and build a per-user index of expense ids. Cross-group simplification is
   deliberately not offered, because a debt in one group is not fungible with another.
7. **How does this scale to a group with a hundred thousand expenses?** The graph is O(members
   squared) regardless of expense count, so reads stay cheap. Periodically snapshot the graph and
   archive the log behind it, exactly as a ledger snapshots balances.
8. **How do you make expense creation idempotent from a flaky mobile client?** Carry a
   client-generated expense id and make the append a no-op if that id is already in the log. The
   graph update must be inside the same critical section as the deduplication check.

## Complexity

`allocate` is O(k log k) in participants, dominated by the sort that orders remainders; every
split strategy is therefore O(k log k), with `ExactSplit` at O(k). `Group.add_expense` is
O(k · p) for k participants and p payers, since each participant's share is allocated across the
payers. `BalanceGraph.add_debt` is O(1); `pairwise` is O(E log E) in edges because of the sort and
`net` is O(E). `GreedyNetSimplifier.plan` is O(n log n) for n members with a non-zero balance —
each loop iteration removes at least one person from a heap permanently, so there are at most n-1
iterations. Space is O(E) expenses plus O(n squared) worst-case graph edges, though in practice
the graph is far sparser than that because most expenses involve the same few people.

## Run it

```bash
python3 problems/splitwise/solution.py
```

The demo splits an awkward 100.00 three ways and shows the extra cent landing deterministically,
runs the exact, percentage and share strategies including a two-payer expense, prints the pairwise
graph alongside the net positions, contrasts settling all six edges with the three-transfer greedy
plan, verifies that applying either plan zeroes every member, settles the whole group down to an
empty graph, and finally shows percentages that miss 100, shares that are a cent short, and a
non-member all being refused.
