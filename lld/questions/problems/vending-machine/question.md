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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
