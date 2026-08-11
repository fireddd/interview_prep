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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
