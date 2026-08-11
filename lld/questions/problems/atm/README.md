# ATM

> Design the cash machine: a session state machine, a note-selection algorithm that fails cleanly
> when the amount cannot be made, and a withdrawal that never leaves the account and the cassettes
> disagreeing.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/atm)

## Problem

An ATM looks like a CRUD app with a keypad and is not. Almost everything about it is a state
question: the machine is idle, or a card is in it, or the card is in it and the PIN has been
verified, or it is physically moving notes and must not accept another instruction. Every
operation is only legal from certain states, and the failure people remember — the machine that
ate the card, the machine that debited without paying out — is always a state or an atomicity
failure rather than a logic one.

The genuinely interesting algorithm is note selection. Asked for 600 rupees, a machine holding
500s and 200s cannot pay it as 500 plus a 100 it does not have; it has to work out that three
200s will do. Greedy — take the largest note that fits, repeat — is correct for an unlimited
canonical note system and wrong the moment a cassette runs dry, which is most of the time in the
second half of a busy day. So the algorithm is greedy first because it is fast and usually right,
with an exhaustive fallback when greedy strands itself, and a clean refusal when no combination of
the notes actually present adds up. Refusing well matters as much as succeeding: the customer must
be told before anything moves, not after a partial dispense.

Then there is atomicity across three parties that can each fail independently: the cassettes, the
core banking system across a network, and a mechanical note transport that jams. The interviewer's
real question is the ordering. Reserve the notes first, so an impossible amount is refused before
the account is touched. Debit before dispensing, because a crash after the notes are out must
never mean free money. And compensate on a jam, because the account was debited for cash the
customer never received.

## Requirements

### Functional

1. Enforce a session state machine: idle, card inserted, authenticated, dispensing, out of
   service, with only the legal transitions between them.
2. Accept a card, verify a PIN, and retain the card after three consecutive incorrect PINs.
3. Report the account balance once authenticated, and eject the card at any point in a session.
4. Compute a dispensing plan from the notes actually in the cassettes: greedy first, exhaustive
   search as a fallback, and a specific error when the amount cannot be made.
5. Support at least two note-selection policies (fewest notes for the customer, drain small notes
   first) behind one interface.
6. Withdraw atomically: reserve notes, debit the account, dispense, commit — releasing the
   reservation on any failure and crediting the account back if the dispenser jams.
7. Take the machine out of service on a hardware fault and require an explicit service action to
   return it.
8. Keep a per-transaction journal whose status records exactly how far each withdrawal got.
9. Allow a technician to refill a cassette.

### Non-functional

All amounts are integer minor units — a machine that computes cash in floats will eventually
compute a note count of 2.9999999 and dispense two notes. Inventory changes are two-phase and
never a bare decrement, so there is no window in which notes are neither in a cassette nor in a
reservation. Cassette mutation is thread safe, because a replenishment or a monitoring poll can
land while a customer is mid-transaction. A refused withdrawal must be a total no-op: no note
moved, no rupee debited, and the machine still usable. Note selection must be fast enough to feel
instant, which for four or five denominations it trivially is.

### Out of scope

Card and PIN cryptography (PINs are compared in plaintext here; a real machine sends an encrypted
PIN block to an HSM), EMV chip protocol and magnetic stripe handling, network protocol and
timeouts to the core banking system, deposits and cheque imaging, receipt printing, daily and
per-transaction withdrawal limits, currency other than the single one the machine is loaded with,
fraud detection and skimming countermeasures, and persistence across a power cut.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount in integer minor units; a 500 note is `Money(500_00)`. |
| `DispenseStrategy` | Abstract note selection: shared greedy pass, search fallback and refusal. |
| `LargestFirstDispenser` | Tries denominations high to low — fewest notes for the customer. |
| `SmallestFirstDispenser` | Tries denominations low to high — drains small-note cassettes. |
| `Cassette` | One denomination and how many notes of it are physically present. |
| `Reservation` | Notes removed from inventory but not yet handed over; the unit of vault atomicity. |
| `CashVault` | Two-phase note handling: plan, reserve, then commit or release; refill. |
| `Dispenser` | Abstract note transport. |
| `MechanicalDispenser` | The working transport; records what it paid out. |
| `JammingDispenser` | Fails on the nth call, so the compensation path is exercised. |
| `BankAccount` | Account id, PIN and balance in the core banking system. |
| `BankService` | Abstract core banking port: authenticate, balance, debit, credit. |
| `InMemoryBank` | A local implementation of that port, with its own lock. |
| `ATMState` | Idle, card inserted, authenticated, dispensing, out of service. |
| `Card` | Card number and the account it maps to. |
| `TxStatus` | How far a withdrawal got: started, reserved, debited, completed, compensated, refused. |
| `Transaction` | The journal record, including the note plan and the reason it stopped. |
| `ATM` | The session state machine; orchestrates vault, bank and dispenser. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Amounts are `Money(minor: int, currency)` and note counts are `int`. A `float` raises `TypeError`
at construction — this is the one problem where the consequence is physical: `remaining //
denomination` in floating point yields a note count of 2.9999999 and the machine hands out two
notes for a three-note plan. Every plan below satisfies `sum(denomination * count) == amount`
exactly, or it is not produced at all.

### `insert_card(card) -> None`
Legal only from `IDLE`. **Raises** `InvalidStateError` otherwise. Resets the PIN attempt counter.

### `enter_pin(pin) -> None`
- **Guarantees** at most three consecutive attempts. The third failure **retains the card** and
  ends the session in one step.
- **Raises** `AuthenticationError` on a wrong PIN, with the remaining attempts in the message. The
  message on the retaining attempt says so explicitly.
- **Sharp edge:** once the card is retained the machine is `IDLE`, so a fourth `enter_pin` raises
  `InvalidStateError`, not `AuthenticationError`. Those two are deliberately distinct — the first
  means "wrong credentials, try again", the second means "there is nothing to try against".
- The counter is **per machine**, not per card or per account. Three tries here does not mean three
  tries in total.

### `withdraw(amount) -> Transaction`
The only operation that touches three parties that can each fail independently, and the ordering is
the contract.
- **Caller must** be `AUTHENTICATED`. **Raises** `InvalidStateError` otherwise.
- **Guarantees** a refusal is a **total no-op**: no note moved, no money debited, the session still
  live and usable. This holds for both refusal paths — an amount the cassettes cannot make
  (`CannotDispenseError`) and an account that cannot cover it (`InsufficientFundsError`) — because
  the notes are reserved *before* the account is touched and released before the error propagates.
- **Guarantees** the account is debited **before** the notes move. A failure after the notes are out
  can therefore never be free money; the worst case is a customer out of pocket with a journal entry
  proving it.
- **Guarantees** on a jam (`HardwareError`) the reservation is released and the account is credited
  back, in that order, and the machine goes `OUT_OF_SERVICE` — it will refuse every subsequent
  operation until `service()` is called, because after a jam the physical note counts are no longer
  trustworthy and any further plan would be built on a lie.
- **Guarantees** a `Transaction` is appended to the journal **before** the first side effect and its
  `status` always names the last step that completed: `REFUSED`, `DEBITED`, `COMPENSATED`,
  `COMPLETED`. On the error paths the transaction is in the journal even though the call raised —
  read the journal, not just the return value.
- **Not idempotent.** Two calls are two withdrawals. There is no request key here; deduplication is
  the caller's problem.
- **Raises** `CannotDispenseError` (carrying the actual inventory in its message),
  `InsufficientFundsError`, `HardwareError`, `InvalidStateError`.

### `eject_card() -> Card` / `service() -> None`
`eject_card` is legal from `CARD_INSERTED` and `AUTHENTICATED` and ends the session. It is **not**
legal from `OUT_OF_SERVICE`: a jam leaves the card in the machine deliberately, and only a
technician's `service()` returns the machine to `IDLE`.

### `refill(denomination, count) -> None`
The technician's entry point, and it is safe to call **while a customer transaction is in flight** —
inventory operations are independently synchronised.

### Read-only views

`balance()` requires `AUTHENTICATED` and reads through to the bank, so it is a point-in-time value:
another channel can move the money between your read and your `withdraw`. Never check-then-act on
it — let `withdraw` do the refusing. `vault.inventory` returns a **copy** of the note counts, so a
caller cannot mutate the real cassettes, and `vault.total` sums them; both are snapshots of a vault
that a refill may change a microsecond later. `journal` is append-only and is the only complete
record of what happened, including the attempts that raised.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it.

### V1 — debit, then count notes greedily

`withdraw` checks the balance, debits the account, then walks denominations high to low taking as
many of each as the amount allows, decrementing each cassette as it goes.

**What breaks.** The demo machine holds 2×₹2000, 3×₹500, 6×₹200 and an *empty* ₹100 cassette. Ask
for ₹600: greedy takes a 500, then needs 100 and there is none, so the machine refuses cash it is
plainly holding — 3×₹200 is right there. And it refuses *after* the debit.

### V2 — plan before you touch the account

`DispenseStrategy.plan` tries greedy first, and on failure runs a depth-first search over note
counts memoised on `(denomination index, remaining)`. Planning happens before the debit, so a
machine that cannot make the amount refuses without moving money.

**What breaks.** `JammingDispenser` fails on the nth call. The cassettes were already decremented
and the account already debited, so the notes exist nowhere — not in the machine, not in the
customer's hand — and the ledger says they were paid.

### V3 — reserve, debit, dispense, commit

`CashVault.reserve` moves notes into a `Reservation`: out of inventory, not yet out of the
machine. `ATM.withdraw` unwinds in reverse at each step — release on `InsufficientFundsError`,
release *and* credit back on `HardwareError` — then drops to `OUT_OF_SERVICE` so the next customer
does not meet the same jam. `TxStatus` records exactly how far it got; `release` is idempotent.

**What it costs.** A third place a note can be, an `RLock` on the vault and another on the ATM,
and a journal that lives in memory — a power cut between debit and dispense loses the compensation
record entirely. Real machines write the journal to nonvolatile storage before each step. Name
that; do not build it unprompted.

## Design patterns

**State machine** is the backbone. `_LEGAL` maps each `ATMState` to the states reachable from it,
and `ATM._transition` is the only way the state changes. Every public operation begins with
`_require`, which names the states it is legal from. This is what makes "withdraw with no card"
and "withdraw while out of service" one-line failures with a readable message rather than an
`AttributeError` on a `None` card three frames down.

**Strategy plus template method** is `DispenseStrategy`. The variation is only the order
denominations are tried in, so subclasses implement exactly that — `order` — and the base class
owns the greedy pass, the memoised depth-first fallback, and the `CannotDispenseError`. Two
concrete policies exist and a third (spread evenly across cassettes to equalise wear) is a
four-line class. Putting the shared machinery in the base is what stops a new policy from
accidentally shipping without the fallback.

**Ports and adapters** is how the two things outside the software are modelled. `Dispenser` and
`BankService` are abstract; `JammingDispenser` exists precisely so the compensation path is
reachable from a test rather than from a screwdriver. Being able to inject a fault is a design
property, not a testing convenience.

**Two-phase commit**, in miniature, is `CashVault.reserve` followed by `commit` or `release`. It
is the reason a failure anywhere between reserving and dispensing cannot lose notes: the notes are
either in a cassette or in exactly one reservation, and `release` is idempotent so a double
rollback is harmless.

**Compensating transaction** is `ATM.withdraw`'s jam handler. There is no distributed transaction
available across a cash box and a bank, so the code applies the steps in an order where every
partial state is recoverable and undoes them in reverse: notes back to the cassettes, money back
to the account, machine out of service.

## Key decisions and trade-offs

I chose integer minor units over `Decimal` because an ATM's arithmetic is entirely note counts and
sums of note values — no rates, no percentages, no division that is not integer division. That
makes `int` not just sufficient but the most honest representation: the number of 500 notes is an
integer, and so is the total. `Decimal` would buy nothing here and would let a fractional note
count exist as a representable value. `float` would be actively dangerous, because
`remaining // denomination` on floats is how you get a plan that is one note short and a partial
dispense.

I chose greedy-then-search over greedy alone and over search alone. Greedy alone is the common
candidate answer and it is wrong: it fails on exactly the inputs a real machine sees, a cassette
that has run out. Pure search is correct but throws away the fact that greedy is right the
overwhelming majority of the time. The composite gets the common case in O(D) and the awkward case
in a memoised search that is pseudo-polynomial in the amount and linear in denominations —
irrelevant for the four or five denominations a machine holds. I would replace the search with a
straight dynamic program over amounts if the denomination count ever grew past ten, and I would
precompute a table if the machine's amount menu were fixed.

I chose reserve-then-debit-then-dispense, in that order, and I would defend it in that order. If
you debit first you can refuse an impossible amount only after taking the customer's money. If you
dispense before debiting, a crash between the two hands out free cash and there is no record it
happened. Reserving first makes "cannot make this amount" a cheap no-op; debiting before
dispensing makes the worst case a customer who is out of pocket and can be made whole from the
journal, which is a support ticket rather than a loss. The residual risk is a power cut between
the debit and the dispense, and the standard mitigation is a persisted journal that a reconciler
walks at startup — which is why `Transaction.status` is granular enough to say precisely which
step was the last one to complete.

I chose to take the machine out of service on a jam rather than continuing. A jam means the
physical state of the cassettes is no longer certain — notes may be in the transport, not the
cassette — so any subsequent plan could be built on a lie. Refusing to serve until a human has
looked is the conservative choice, and the alternative is a machine that quietly shorts the next
five customers.

I chose to model the vault's inventory as a plain count per denomination rather than as a list of
notes. The machine does not care which note it hands over, only how many of each value, and a
count makes both the planner and the reservation trivially comparable. If the domain grew note
serial tracking for forensics, `Cassette` would hold a deque of serials and `Reservation` would
carry the specific ones, which changes nothing above `CashVault`.

## Concurrency and failure modes

There is only one customer at a keypad, so the naive reading is that no locking is needed. That is
wrong for two reasons, and saying so is most of the credit on this question. First, the vault is
touched by more than the session: a replenishment technician calls `refill`, a monitoring agent
polls `total`, and both can land mid-transaction — so `CashVault` takes an `RLock` around every
inventory operation and returns a copied dict from `inventory` so a caller cannot mutate the real
counts. Second, `ATM` guards the session with its own `RLock` because the state machine plus the
card plus the attempt counter must move together; a monitoring thread reading `state` between the
transition to `DISPENSING` and the reservation would see a machine that is dispensing nothing.

The order of the two locks is always ATM then vault, never the reverse, which is what keeps them
from deadlocking. `InMemoryBank` has a third lock covering the balance, and it is taken while
holding the other two — again always in the same direction.

What still breaks. A power cut between `bank.debit` and `dispenser.dispense` leaves the customer
debited with no cash and, because the journal is in memory, no record; the fix is to persist the
transaction row before each step and reconcile on boot, which is exactly what the granular
`TxStatus` is designed to support. A network timeout on `debit` is indistinguishable from a
failure, so the compensating `credit` could double-credit if the debit actually landed — real
machines send a reversal keyed by the transaction id so the core system can deduplicate. The
`release` path assumes the notes are still in the machine, which a jam that has partially fed
notes into the output slot violates; that is why the machine goes out of service and a human
counts. And the PIN attempt counter lives on the machine rather than the card or the bank, so a
determined attacker gets three tries per ATM rather than three in total.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** 600 requested from a machine whose 100 cassette is empty but which holds 500s
> and 200s. Greedy takes the 500 and strands itself on a 100 that does not exist; the answer is
> three 200s. And whichever way it resolves, the customer must be told **before** the account is
> debited — never after a partial dispense.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Card, PIN, balance and withdraw work, and the session is an `ATMState` enum with a transition
  table rather than a pile of `has_card` / `is_authenticated` booleans.
- Amounts and note counts are integers — floats are an automatic fail here, because a note count of
  2.9999999 dispenses two notes for a three-note plan.

### Senior — expected

- Note selection is greedy **with a fallback**, and the candidate can name the input that breaks
  greedy alone rather than discovering it in the demo.
- A refusal moves nothing: notes are reserved before the account is touched, and the reservation is
  released on every failure path.
- The vault is two-phase — reserve, then commit or release — so a note is always either in a
  cassette or in exactly one reservation, never in neither.
- Debit precedes dispense, and the candidate says why in terms of which partial state is
  recoverable rather than "that's the usual order".

### Staff — differentiators

- Names the window that remains: a power cut between debit and dispense, and points at the granular
  transaction status as the thing a boot-time reconciler would walk.
- Observes that a timed-out debit is indistinguishable from a failed one, so the compensating
  credit can double-credit — and reaches for a reversal keyed by transaction id.
- Argues for going out of service on a jam rather than continuing, on the grounds that the cassette
  counts are no longer known, and notices that a per-machine PIN counter gives an attacker three
  tries *per ATM*.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Implementing greedy dispensing and stopping there. It passes every test written against a full
machine and fails against the machine you actually deploy.

Failing halfway through a dispense — decrementing cassettes one at a time as you go, so a shortfall
discovered on the third denomination leaves the first two already debited. Plan the whole thing,
then reserve it atomically.

Dispensing before debiting. It feels safer for the customer and it is a way to give away money.

Forgetting to compensate. Catching the hardware error and logging it leaves the account short; the
catch block has to put the notes back and credit the account.

Modelling state as booleans — `card_in`, `authenticated`, `busy`. The combinations that should be
impossible become representable, and then reachable.

Using floats for note values, or for the amount. `amount / denomination` in floating point is how
a plan ends up one note short.

Letting the PIN retry counter reset on card removal without also considering that the attacker
controls card removal. Three attempts has to mean three attempts against that card.

Treating "out of service" as optional. A machine that keeps trading after a jam is worse than one
that stops.

## Follow-up questions

1. **How do you survive a power cut mid-withdrawal?** Persist the `Transaction` before each step,
   so the status on disk always names the last completed step. On boot, walk the journal: anything
   `DEBITED` but not `COMPLETED` gets a reversal sent to the bank and its reservation released.
2. **How would you add a third note-selection policy?** Subclass `DispenseStrategy` and implement
   `order`. An even-spread policy that keeps cassettes draining at the same rate is the usual
   operator request, and it inherits the greedy pass, the fallback and the refusal for free.
3. **What if the amount could be made but only by emptying a cassette you want to preserve?** Give
   the strategy a per-denomination reserve floor and pass a reduced inventory to the planner. The
   refusal message stays honest because the planner only ever sees notes it is allowed to use.
4. **How do you handle a debit that times out rather than failing?** Treat it as unknown, not as a
   failure: do not dispense, mark the transaction `DEBITED` pessimistically, and send an
   idempotent reversal keyed by transaction id. The core system deduplicates.
5. **How would you enforce a daily withdrawal limit?** It belongs in the bank, not the ATM — the
   ATM is one of several channels. `BankService.debit` grows a limit check and a new error type;
   the ATM's only change is catching it and releasing the reservation, which is the same path
   insufficient funds already takes.
6. **How do you support deposits?** A deposit is the mirror: accept and count notes into an escrow,
   credit the account, then commit the escrow into the cassettes. The two-phase shape is identical,
   which is a good sign `CashVault` was cut in the right place.
7. **What changes for a multi-currency machine?** Cassettes are already keyed by denomination; key
   them by `(currency, denomination)` and plan per currency. `Money` already carries a currency,
   so the planner needs a filter rather than a redesign.
8. **How would you test the compensation path without a physical jam?** That is what
   `JammingDispenser` is: because the transport is an interface, the failure is injectable. The
   same trick gives you a bank that times out and a cassette that miscounts.

## Complexity

The greedy pass is O(D) in denominations. The fallback search is O(D · A) states with the memo,
where A is the amount in minor units divided by the note granularity, and each state does O(C)
work for C the maximum note count at a denomination — comfortably instant for a real machine's
four or five denominations. `reserve`, `commit` and `release` are O(D) in the denominations the
plan touches. Every state transition, PIN check and balance read is O(1). Space is O(D) for the
cassettes, O(R) for outstanding reservations — which is at most one in a single-session machine —
and O(T) for the journal, which is the only structure that grows and which a real machine rolls to
the host at end of day.

## Run it

```bash
python3 problems/atm/solution.py
```

The demo walks a session from card insert through two wrong PINs to authentication, dispenses
2700 where greedy works, then dispenses 600 where greedy strands itself on a 100 the machine does
not have and the fallback pays three 200s instead. It shows two amounts refused with not a single
note or rupee moved, an insufficient-funds debit putting its reservation straight back, and a
dispenser jam after the debit leaving the customer whole, the cassettes full and the machine out
of service. It then confirms the state machine refuses a withdrawal with no card and after a jam,
retains a card on the third bad PIN, and finally pays the same 1000 as two 500s or five 200s
depending only on which `DispenseStrategy` was injected.
