# Extensions — Vending Machine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Keep a working reserve of small coins *(SDE-1)*

**Ask.** Operators complain that the machine reports "exact change only" while it is visibly full
of coins. The cause is the payout objective: minimising the *number* of coins handed back spends
the scarce denominations first. Paying 30c as a quarter plus a nickel is two coins and burns the
only nickel; three dimes pays the same 30c and leaves the nickel for the next customer who is owed
5c. Make the machine hoard scarce coins — without ever refusing a sale it could have made.

**Requirements.**
1. A configurable reserve, per denomination, that ordinary payouts are computed as if the machine
   did not hold.
2. If and only if no payout exists against the visible float, retry against the full float. A
   reserve that blocks a payable sale has traded one lost sale for another.
3. Every payout must still be affordable from the coins actually held.
4. It must be swappable at runtime, on a machine that has already refused a sale.
5. No change to `CoinBank`, `MoneyInsertedState.select` or `DispensingState.dispense`.

**Contract delta.** None. `select` still raises `ExactChangeError` exactly when the float cannot
pay, `plan_change` still returns coins the float really holds, and refunds never consult a strategy
at all — they return the inserted coins. What changes is *which* payable plan is chosen, which the
contract has always delegated to the installed strategy.

**Why this tier.** `ChangeStrategy` is the seam and `CoinBank.swap_strategy` is already public, so
the whole feature is a decorator over an existing interface. If you found yourself editing the core,
you were not using the seam.

Solution: [`extension_1_coin_reserve.py`](extension_1_coin_reserve.py)

## Extension 2 — Abandoned-credit escrow with a timeout *(Senior)*

**Ask.** A customer feeds in a dollar, gets distracted, and walks away. The machine sits in
`MoneyInserted` holding money belonging to somebody who is no longer there — and because coins are
credited into the float on insertion, that money makes the *next* customer's change look payable
when it is not really the machine's to spend. Return abandoned credit after a period of inactivity,
the way real machines do.

**Requirements.**
1. An inactivity deadline: credit untouched for N seconds is returned automatically, as the same
   coins that went in.
2. The sweep must be atomic against a returning customer. "Is it stale?" and "refund it" is one
   decision, not two calls.
3. An absolute session cap as well as the idle timer, because an inactivity timer that resets on
   every coin can be held open forever by one coin every N-1 seconds.
4. Never start a payout the float cannot finish. `CoinBank.withdraw` debits denomination by
   denomination and raises partway, so an operator who empties the till mid-escrow can leave the
   machine having spent a coin it never returned while still owing the full balance. An
   uncoverable escrow is a debt to retry, not an error to swallow.
5. Deterministic: inject a clock. The base solution has none, which is itself the point.

**Contract delta.** The machine's contract is untouched — the wrapper's is *stricter*, and that
asymmetry is the lesson. It promises that credit inserted through it is spent, refunded on request,
or swept no later than the deadline **provided the float still holds the coins**; otherwise the
balance is retained and reported as an outstanding debt until a reload lets the sweep complete. It
also demands something the machine does not: every interaction must go through the wrapper. A
caller holding a reference to the raw machine gets no timeout, and the wrapper cannot detect it.

**Why this tier.** `VendingMachine` locks on every public call, so each call is atomic — and that
buys the sweeper nothing, because the sweeper makes two of them. Per-call atomicity does not
compose into per-operation atomicity, and on a cash-handling device that distinction has teeth.

Solution: [`extension_2_escrow_timeout.py`](extension_2_escrow_timeout.py)

## Extension 3 — The can that may or may not have fallen *(Staff)*

**Ask.** The dispense motor completes its rotation and the can hangs on the lip of the shelf. By
then the coins are in the float, `inventory.take` has decremented the slot, and the `SaleRecord` is
written. A drop sensor gives three answers, not two: it saw the product fall, it saw the motor
stall, or **it saw nothing** — which is either a stuck can or a sugar-fouled sensor that missed a
real delivery. Decide what the machine promises when the physical outcome is genuinely unknowable,
and say which guarantee you are giving up.

**Requirements.**
1. Model the sensor as three outcomes and inject it. Distinguish a confident jam from an unknown
   one, and treat them differently — a confident jam is fully reversible.
2. For the unknown case, pick one of hold-the-credit / auto-refund / disputed-sale, and defend it.
3. Stock is no longer a number. Expose it as an interval and make every sell decision against one
   of the two bounds, deliberately chosen.
4. A reconciliation step a technician can run against a physical count, which closes the interval
   and turns the bounded loss into an exact one. Be honest about what it cannot determine.
5. The refund itself can be unpayable — the float may hold the customer's own dollar and still be
   unable to give them 75c of it. Say what the promise degrades to.
6. Bound the damage and assert the bound.

**Contract delta.** Three deliberate breaks.
- `select()` returned a `Purchase` or raised; it now returns a `VendOutcome`, because "did not
  deliver, money returned, no exception" fits neither. A `select_strict()` adapter preserves the
  old signature at the cost of hiding a disputed sale from the caller — never from the audit.
- Refunds are no longer "the same physical coins back". `_complete_sale` has already cleared the
  inserted-coin record by the time the sensor reports, so a post-hoc refund is an equal-value
  payout planned from the float, and it can fail. When it does, the promise degrades to a `Claim`
  that settles on the next reload. The guarantee is "never out of pocket", not "made whole
  instantly".
- `machine.sales` becomes an *attempt* log. Delivered revenue comes from the wrapper's ledger;
  anyone summing `machine.sales` is now over-counting.

**The tension.** The machine promises both *no money without goods* (I1) and *no goods without
money* (I2), plus the quiet third one that `slot.quantity` is the truth about the column (I3). When
the drop is unknown, I1 and I2 cannot both be kept, because keeping either requires a fact the
software does not have — hold the credit and you may charge someone who got nothing; auto-refund
and you may give a can away. Retrying the motor converts one unknown into two.

The resolution: **keep I1 exactly, weaken I2, and make the weakening bounded and observable.** The
customer is always refunded. The unit is *not* returned to the count, so `slot.quantity` becomes
the pessimistic bound and a `phantom` counter carries the doubt — the machine will refuse to sell a
can that is quite possibly sitting there, which is the same bias again. I2 is then violated by at
most the cost of goods of the open disputes, and only in the branch where the customer already had
the product. `reconcile()` collapses the interval at the next service visit; the totals it reports
are exact, but the pairing of *which* dispute was a free can and which was a stuck one is
unknowable, and the code says so rather than pretending.

The reason to bend I2 rather than I1 is that the two errors are not symmetric. A customer with no
can and no money is a phone call, a chargeback that costs more to process than the snack, and a
machine nobody uses twice. A customer with a free can costs one wholesale unit — capped, countable,
and visible on the next reconciliation. Prefer the error you can measure.

Solution: [`extension_3_dispense_jam.py`](extension_3_dispense_jam.py)
