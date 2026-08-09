# Vending Machine

> Four states as four classes, a coin float that has to be able to pay you back, and not one
> `if state ==` anywhere in the machine.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/vending-machine)

## Problem

A customer walks up to a machine, drops in coins one at a time, presses a slot code, and expects a
product and the correct change to fall out. If they change their mind they press coin-return and
get their money back. If the slot is empty, if they have not put in enough, or if the machine has
no way to pay the change, they need to be told which of those it is — because each one has a
different remedy and a machine that says "unavailable" to all three is a machine that has just
eaten a dollar.

This is the textbook State problem, and it is textbook for a good reason: the machine's legal
operations depend entirely on where it is. Inserting a coin means something different when there is
already 75c on the machine than when there is nothing. Pressing coin-return in the middle of a drop
must not produce both a refund and a product. Every empty slot means the machine has to stop taking
money at all rather than accept coins it cannot spend. The naive implementation is one class with a
status enum and a nest of conditionals in every method, and it is wrong within two features, because
the conditions live in four places and nobody updates all four.

The second thing that makes this interesting is that change-making is a real algorithm, not an
accounting detail. The machine holds a finite float of coins, and "can I pay 30 cents back" depends
on which coins are actually in the box. Greedy — largest coin first — is what almost everyone
writes, and it fails for perfectly ordinary floats: with one quarter and three dimes it takes the
quarter, needs a nickel, has none, and refuses a sale it could have made with three dimes. That is a
correctness bug that costs money, and it belongs behind an interface so the machine never has an
opinion about which algorithm is in use.

## Requirements

### Functional

1. Accept nickels, dimes, quarters and dollars one coin at a time, accumulating credit.
2. Vend a product from a slot code when credit covers the price and the change is payable.
3. Return change, computed from the coins actually in the float, minimising the number of coins.
4. Refuse a purchase with a specific error for each cause: unknown slot, sold out, insufficient
   funds, unpayable change — and retain the customer's credit in every case.
5. Refund on demand, returning the same coins that were inserted.
6. Move to an out-of-service state when every slot is empty, and refuse coins in that state rather
   than swallowing them.
7. Support operator actions: restock a slot up to its capacity, load the float, empty the till.
8. Notify listeners on every state transition, so the display and the audit log are decoupled from
   the machine.

### Non-functional

Every public entry point takes the machine's `RLock`, because a technician restocking while a
customer is mid-purchase mutates the same inventory. All money is integer cents; no floats
anywhere near a currency amount. State objects are stateless and shared, so a transition is a
pointer assignment. Change-making runs in the time a customer is still letting go of the button, so
the exact algorithm's cost is irrelevant next to its correctness.

### Out of scope

Card and mobile payments, which would enter as a `PaymentMethod` strategy alongside coins rather
than change the state machine. Bill acceptance and bill validation. Temperature control, telemetry
and remote restock orders. Persistence across a power cut — a real machine checkpoints its credit
to NVRAM, and the analogue here is noted in the failure modes rather than built. Multi-item carts.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `MachineState` | The State interface: one method per customer action, every one defaulting to refusal. |
| `IdleState` | Waiting for money; accepts coins, refuses selection. |
| `MoneyInsertedState` | Holds credit; accumulates coins and validates a selection in four ordered checks. |
| `DispensingState` | The committed window between sale and product; refuses every customer action. |
| `OutOfStockState` | Every slot empty; refuses coins, returns to Idle on restock. |
| `VendingMachine` | The context: holds credit, selection, tray and lock, and delegates everything. |
| `Coin` | Denominations in cents, as an `IntEnum` so money arithmetic and sorting are free. |
| `CoinBank` | The float: what coins are held, and whether a given amount is payable. |
| `ChangeStrategy` | Strategy interface for computing a payout from an amount and the coins on hand. |
| `GreedyChangeStrategy` | Largest coin first; fast and sometimes wrong. |
| `ExactChangeStrategy` | Bounded coin-change by DP; minimal coins and complete. |
| `Product` | SKU, name and price, with price validation in `__post_init__`. |
| `Slot` | A physical column: product, quantity and capacity. |
| `Inventory` | Slot codes to slots, plus the machine-wide "is everything empty" question. |
| `Purchase` | What lands in the tray: the product and the coins returned with it. |
| `SaleRecord` | One line of the audit trail. |
| `MachineListener` | Observer interface for transitions and messages. |
| `Display` | The LED strip; keeps only the last line. |
| `TransitionLog` | Records every transition with the event that caused it. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`VendingMachine` is the only object you construct. `Coin`, `Product`, `Purchase` and the coin-count
mappings cross the boundary as values. Which state the machine is currently in is observable as a
name, but the machine's internal transition mechanism is not part of this contract.

### `insert_coin(coin: Coin) -> None` / `insert(*coins) -> None`
- **Guarantees** the coin is credited and is simultaneously available to be paid back — both as
  part of your refund and as float for somebody's change.
- **Raises** `IllegalOperationError` when the machine is dispensing, and — importantly — when every
  slot is empty. Coins are **refused at the slot, not swallowed**: money the machine cannot let you
  spend is money it stole.
- `insert(*coins)` is `insert_coin` in a loop, not a transaction. A refusal partway through leaves
  the earlier coins credited.

### `select(code: str) -> Purchase`
One call, two transitions — the customer experiences it as one action, but the committed window
between "sale agreed" and "product in the tray" is a real state the machine can be found in.

- **Guarantees** four checks run **in this order**, and each has its own exception, because each has
  a different remedy for the customer: `UnknownSlotError` (wrong code), `SoldOutError` (pick
  something else), `InsufficientFundsError` (put more in — it carries the price and your balance),
  `ExactChangeError` (the float cannot pay you back). Collapsing these into one "unavailable" is a
  machine that has just eaten a dollar.
- **Guarantees your credit survives every one of those refusals.** Nothing is consumed, nothing is
  dispensed, and the machine stays ready for a different selection or a refund.
- **Guarantees change payability is checked *before* the product moves.** A machine that dispenses
  and then discovers it cannot pay is the worst outcome available, and it is what checking on the
  way out produces.
- **Guarantees** that if the float is drained between the check and the payout — an operator
  emptying the till mid-sale — the machine aborts to a **full refund** rather than half-vending.
- **Guarantees** the payout is computed from the coins **actually in the float**, not from
  denominations in the abstract. Whether that computation is optimal depends on the change strategy
  installed, and a strategy that refuses payable change is a lost sale, not a crash.

### `refund() -> CoinCount`
Coin return. Returns the coins handed back, or an empty mapping if there was no credit.

- **Guarantees you get back the exact coins you inserted**, not an equivalent value assembled from
  the float. That is what the hardware does, and it is what stops a customer changing their mind
  from draining the machine's small denominations — which is the thing that later blocks sales.
- **Raises** `IllegalOperationError` mid-dispense. Pressing coin-return during the drop must never
  produce both a refund **and** a product.
- Safe to call with zero credit: it is a no-op that returns `{}`.

### `restock(code, count) -> None`
Operator action. **Guarantees** a machine that had gone out of service becomes available again as
soon as any slot has stock, without a separate reset call. **Raises** `UnknownSlotError`, or
`InventoryError` if the count would exceed the column's physical capacity.

### `load_float(coins) -> None` / `collect_cash() -> int`
`load_float` adds change-making capacity. `collect_cash` empties the till **completely** and
returns the total — including the coins that were funding change. **Guarantees nothing about the
machine's ability to trade afterwards**: a fully stocked machine with an empty float sells nothing
and reports `ExactChangeError` on every sale. That is surfaced rather than hidden, and a real
machine would raise an alert and display "exact change only".

### Read-only views
`state_name`, `balance`, `selection`, `tray`, `coin_return`, `sales`. All snapshots taken under the
machine's lock. Never read `balance` and then decide whether to select — `select` performs that
comparison atomically, and it is the only place it is correct to perform it.

### Listeners
A registered listener is told about every transition and every message. **Guarantees** a listener
can never influence the outcome — it is a view or an audit record, not a participant. Note the
honest cost: callbacks run **inside the machine's lock**, so a slow listener stalls the machine.
Fine for a display; wrong for anything doing network telemetry, which should be queued.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a mode string and an if/elif per method

The machine holds `mode = "idle" | "money" | "empty"`, and `insert_coin`, `select` and `refund`
each branch on it. Everything a vending machine does is visible in three methods.

**What breaks.** The transitions exist nowhere as data, only as the union of branches somebody
remembered to write — so the bugs are the combinations nobody wrote. Pressing coin-return during
the drop hits a branch that was written for the idle case and hands back the money *and* the
product. Every new mode means revisiting every method.

### V2 — states as objects that return the next state

`MachineState` declares one method per customer action, all defaulting to refusal, and each returns
the state to install. `VendingMachine` contains no conditional on state at all. States are
stateless singletons, so a transition is a pointer assignment, and `DispensingState` turns the
committed window between sale and product into somewhere the machine can actually be found.

**What breaks.** The money. Change is computed greedily against an imaginary infinite float, so the
machine promises 30c, takes the quarter it has, and then cannot make 5c from dimes — after the sale
is already committed.

### V3 — a real float, consulted before committing

`CoinBank` knows which coins are physically present and `ChangeStrategy` plans a payout from them.
`ExactChangeStrategy` is bounded coin-change by DP that carries the whole payout in each cell
rather than a back-pointer, so the plan is feasible by construction. Crucially `plan_change` runs
inside `select`, *before* the sale is committed — and the customer's own coins are already in the
float, so they count.

**What breaks.** Every refusal still says the same thing. An unknown slot, an empty slot, being 45c
short and an unpayable 30c have four different remedies, and one "cannot vend" tells the customer
none of them. Nor is there an order: checking funds before stock invites someone to feed coins into
a machine for a product that is gone.

### V4 — four ordered checks, and a dispense that can abort

Shipped. `MoneyInsertedState.select` validates unknown slot, then sold out, then insufficient
funds, then payable change — each a distinct exception, and the credit is retained in all four
cases, because a machine that eats money on a refusal is the failure everyone remembers.
`DispensingState.dispense` re-plans the change and, if the float moved underneath it, refunds and
returns to `IDLE` rather than half-vending. `refund` returns the *same coins* that went in, not an
equivalent value. `OutOfStockState` refuses coins instead of swallowing them.

**What it costs.** One `RLock` on every entry point serialises a machine that has one customer —
cheap, and needed only because a technician restocks while a purchase is in flight. Shared
stateless states mean a state must never hold per-machine data, which is a rule, not something
enforced. `collect_cash` empties the float to zero and the design permits it: that is exactly how a
machine ends up demanding exact change, and the demo shows the consequence rather than forbidding
the action. Nothing survives a power cut — credit lives in RAM while the coins are already in the
float.

## Design patterns

**State** is the whole design. Each of the four states is a class implementing `MachineState`, and
the base class implements every operation as a refusal. A concrete state therefore overrides
exactly the operations that are legal in it, which means the set of overrides *is* the transition
table — there is no separate table to keep in sync, and no way to accidentally permit an operation
by forgetting a branch. Each handler returns the next state rather than mutating the machine's
state field, so transitions are values flowing back to one place (`VendingMachine._transition`)
that records them and notifies listeners. `VendingMachine` contains no conditional on the current
state at all; that absence is the thing to point at in an interview.

The state instances are **flyweights**: they carry no data, so one shared instance of each is
created at module level and every machine points at the same four objects. This is what keeps
transitions free and what forces all mutable data — balance, inserted coins, selection — onto the
context where it belongs.

**Strategy** is `ChangeStrategy`, and it is the axis that genuinely varies. `CoinBank` holds one
and can swap it at runtime, which the demo exercises: a machine that has just refused a sale under
the greedy strategy completes the same sale after the exact strategy is installed, with no other
change. Keeping the algorithm out of `CoinBank` also keeps `CoinBank` testable as pure bookkeeping.

**Observer** is `MachineListener` with `Display` and `TransitionLog`. The display is a view; the log
is an audit record; neither is allowed to influence the machine, and the machine does not know
either exists. This is also how the demo can assert on the state path without the machine exposing
its history.

## Key decisions and trade-offs

I chose classes over an enum plus a dispatch table for the states. The enum version is shorter and
it is what I would write for a two-state toggle, but here each state has four legal operations out
of six and the differences are behavioural, not just data — `MoneyInsertedState.select` runs a
four-step validation that no other state has any use for. The payoff is that adding a fifth state
(say, `Maintenance`) is a new file with three overrides and zero edits to existing code; the cost is
four classes for something a junior will insist is one `switch`. I would flip to an enum if the
states differed only in which transitions were legal and shared all their behaviour.

I chose to check whether the change is payable *before* committing the sale, and to do it in
`MoneyInsertedState.select` rather than in `DispensingState.dispense`. That means the customer's
coins are already in the float when the check runs, which is correct — those coins are genuinely
available to be handed back. The alternative, checking after the product has moved, produces a
machine that dispenses and then cannot pay, which is the worst outcome available. `dispense` still
re-plans the change and aborts to a refund if the float moved underneath it, because between the
two calls an operator could have emptied the till.

I chose to refund the exact coins that were inserted rather than an equivalent value from the
float. This is what the hardware does — the coins are still in the escrow chute — and it matters
economically: refunding by value drains the float of small denominations every time somebody
changes their mind, and the float running out of small coins is the thing that stops sales.

I chose to make `DispensingState` a real state rather than a private moment inside `select`. It
lasts microseconds and no customer ever sees it, which is exactly the argument for modelling it:
the window between "sale committed" and "product in the tray" is where a power cut loses money, and
a state you can be *found in* is a state you can recover from. It also gives the coin-return button
somewhere unambiguous to be refused.

I chose to ship the greedy change strategy even though it is wrong, and to have the demo prove it
loses a sale. A repo of correct implementations teaches less than one that shows the plausible
wrong answer failing on a concrete float. The DP carries the whole payout dict per cell rather than
a back-pointer, which costs four dict entries per amount and eliminates a subtle reconstruction bug
where a back-pointer path spends coins the float no longer has.

## Concurrency and failure modes

The shared mutable state is the credit, the selection, the inventory and the float. All of it is
guarded by a single `RLock` on the machine, taken at every public entry point and re-entrant
because `_transition` invokes `on_enter`, which may drive a further transition. One lock is right
here: a physical machine serves one customer at a time, so there is no contention to optimise away,
and the concurrency that does exist is a technician's restock racing a customer's purchase.

The race that would exist without the lock is the classic one: two threads both read `balance == 75`
and both dispense a 70c product from a slot with one item left. `Inventory.take` re-checks
emptiness, so the worst case is an exception rather than a phantom vend, but the credit would be
consumed twice. Holding the lock across select-and-dispense makes the whole purchase atomic.

What still breaks. Credit lives in memory, so a power cut between insertion and vend loses the
customer's money — a real machine writes the escrow balance to non-volatile storage on every coin,
and the analogue here would be a listener persisting `_inserted`. The `Dispensing` state is
recoverable in principle but nothing restores it on restart; a machine that boots mid-dispense
comes back Idle with the product already gone. Listener callbacks run inside the lock, so a slow
listener stalls the machine — acceptable for a display, wrong for anything doing network telemetry,
which should be queued. And the float can be drained to the point where the machine is technically
stocked but can sell nothing, which the design surfaces as `ExactChangeError` rather than hiding;
a production machine would raise an alert and show "exact change only" on the display.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A customer pays a dollar for a 70c item and the float holds one quarter and
> three dimes. Greedy change-making takes the quarter, then needs a nickel, has none, and refuses a
> sale that three dimes would have paid perfectly. Now the second half: whenever you decide the
> change is unpayable, it has to be *before* the product moves — a machine that dispenses and then
> discovers it cannot pay is worse than one that refused.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Coins accumulate, a selection vends the product and returns change, and the flow works end to
  end.
- Money is integer cents and coins are an enum — no floats anywhere near a currency amount.

### Senior — expected
- Each state is its own object with the illegal operations refused by default, so the set of
  overrides *is* the transition table and there is no `if state ==` in the machine at all.
- Unknown slot, sold out, insufficient funds and unpayable change are four distinct errors, and
  the customer's credit survives all four.
- Change-making is a strategy over the coins actually held, swappable at runtime, and `CoinBank`
  stays pure bookkeeping with no opinion about the algorithm.
- An empty machine refuses coins rather than swallowing them, and comes back into service on
  restock without a separate reset.

### Staff — differentiators
- Argues for modelling the dispensing window as a real state — it lasts microseconds and no
  customer sees it, which is exactly why it needs to exist: it is where a power cut loses money,
  and a state you can be found in is a state you can recover from.
- Refunds the same physical coins rather than an equivalent value, and can say why: refunding by
  value drains the small denominations and the missing small coins are what later block sales.
- Names credit-in-memory as the unhandled failure — a power cut between insertion and vend eats
  the customer's money — and points at the escrow balance needing non-volatile storage.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling the states as an enum and then writing the same four-way conditional in every method.
It compiles, it passes the first test, and the fifth state is where it collapses, because by then
the conditions live in six methods and one of them is missing a case.

Writing greedy change-making and never noticing. Greedy is optimal for the canonical US
denominations *when supply is unlimited*; a vending machine's supply is emphatically not unlimited,
and that is the entire difference. Candidates who say "greedy works for US coins" have memorised a
result whose precondition does not hold here.

Swallowing the coins when a purchase is refused. Every refusal path in this implementation leaves
the credit exactly where it was and the machine in `MoneyInserted`, so the customer can pick
something else or press coin-return. It is very easy to write `self._balance = 0` in a failure
branch by symmetry with the success branch.

Letting the out-of-service machine accept money. Taking coins you cannot honour is theft with extra
steps, and it is the natural consequence of implementing `insert_coin` once on the base class
instead of once per state.

Collapsing all the refusals into one exception type. "Cannot vend" tells the customer nothing;
sold-out means pick another slot, insufficient funds means add a coin, exact-change means go away.
Different remedies deserve different types, and the caller can still catch `VendingError` if it
does not care.

Forgetting that a selection needs re-validating at dispense time. The gap between checking and
acting is where the operator empties the till.

## Follow-up questions

1. **How would you add card payments?** Introduce a `PaymentMethod` abstraction with `authorise`,
   `capture` and `void`, and let `MoneyInsertedState` hold a payment source rather than a coin
   balance. The state machine is unchanged; what changes is that "refund" becomes "void an
   authorisation" and the exact-change problem disappears entirely for card sales.

2. **What happens on a power cut with money on the machine?** Today it is lost. The fix is to make
   the credit durable: a listener that writes `(balance, inserted coins, state)` on every
   transition, and a boot sequence that either refunds or restores the escrow. That is also why
   `Dispensing` is a named state — it is the one you must be able to resume from.

3. **How do you handle a machine where the change algorithm should prefer to keep small coins?**
   That is a third `ChangeStrategy`: minimise coins paid out subject to preserving nickels, or
   maximise the number of large coins returned. The interface does not change; the DP objective
   does. This is the clearest argument for the strategy seam.

4. **How would you support multi-item purchases?** Add a `Cart` accumulated in `MoneyInsertedState`
   and dispense in a loop. The interesting new failure is partial dispense — item one drops, item
   two jams — which needs the same compensation thinking as a saga: refund the undelivered items.

5. **Two customers, one machine, one item left.** The lock makes the purchase atomic, so exactly
   one wins and the other gets `SoldOutError` with their credit intact. If the machine were a
   service with concurrent sessions, the credit would have to move into a per-session object and the
   inventory decrement would need to be a compare-and-swap.

6. **How do you test the state machine exhaustively?** Enumerate (state, operation) pairs and assert
   that each either transitions somewhere legal or raises `IllegalOperationError`. Because the base
   class refuses by default, that test is a matrix over four states and five operations, and it
   catches any state that forgets to override something it should support.

7. **Why is `Coin` an `IntEnum` rather than a dataclass with a value field?** Because sorting by
   denomination, multiplying by counts and summing totals are the three things the code does most,
   and `IntEnum` makes all three free without giving up the closed set. The risk — a coin silently
   used as an integer somewhere it should not be — is contained because money never leaves this
   module's arithmetic.

8. **How would you model a machine with more than one price tier per slot, like a happy hour?**
   Price becomes a function of the product and a clock rather than a field, which is a `PricingRule`
   strategy on `Product` lookup. Note this changes nothing about the states — a sign the state
   decomposition is on the right axis.

## Complexity

Insert, refund and restock are `O(1)` in the number of coin denominations. A selection costs one
slot lookup plus one change plan. `GreedyChangeStrategy.make_change` is `O(D)` for `D`
denominations. `ExactChangeStrategy.make_change` is `O(A * N * D)` in the worst case, where `A` is
the change amount in cents and `N` is the number of physical coins of a denomination — concretely,
30 cents from a float of a few dozen coins is a few thousand operations, and the dict copy per
improved cell adds a factor of `D`. Space is `O(A * D)` for the plan table, transient, plus `O(S)`
for `S` slots and `O(D)` for the float. The audit log grows linearly with sales and is the only
unbounded structure.

## Run it

```bash
python3 problems/vending-machine/solution.py
```

The demo buys a product and gets change, then walks every refusal the machine has: selecting with
no money, underpaying, choosing an empty slot, and hitting a float that cannot pay change. It shows
greedy change-making losing a sale that the DP strategy completes on the same coins, drains the
machine to `OutOfStock` and confirms it stops accepting coins, then restocks it back to `Idle`.
