# Extensions — Digital Wallet

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Banded fees, a cap, and a chosen rounding rule *(SDE-1)*

**Ask.** Pricing wants a flat 0.25 under 50.00, 1.5% up to 500.00, and 0.75% above that but never
more than 5.00. Separately, finance has asked which way we round a half-cent fee, and nobody can
currently answer without reading the source.

**Requirements.**
1. A `TieredFee` that picks a band by amount and delegates to a `FeeSchedule` for that band — bands
   are priced by the schedules that already exist, not by a new pile of arithmetic.
2. A `CappedFee` decorator that clamps whatever it wraps.
3. A half-even variant of the basis-point fee, in integers, alongside the shipped half-up one.
4. Show the difference the rounding rule makes: run identical traffic through both and compare the
   platform's fee revenue account. Assert exact figures, and assert `trial_balance()` is still zero
   under either rule.

**Contract delta.** None. Fees are still exact integers, still predictable from the amount alone,
still visible as a posting in the returned entry. The rounding rule was always part of the
contract; this makes it a constructor argument rather than a fact you have to go read.

**Why this tier.** `FeeSchedule` is the strategy seam and pricing is what changes weekly.
`WalletService.transfer` should not gain a single line.

Solution: [`extension_1_tiered_fees.py`](extension_1_tiered_fees.py)

## Extension 2 — Expiring holds and partial capture *(Senior)*

**Ask.** A fuel pump authorises 75.00 and the customer buys 41.37. A hotel holds a deposit for a
week and nobody ever charges it. The merchant must be able to capture less than the hold, and
unclaimed holds must return to the customer on their own.

**Requirements.**
1. `capture_hold(hold_id, recipient, amount)` captures part of a hold and returns the remainder to
   the owner **in the same entry** — three postings, still summing to zero. Two entries would leave
   an instant where the money belongs to nobody.
2. Holds carry an expiry; a sweeper releases the ones that have aged out.
3. Decide — and defend — whether capturing an expired-but-not-yet-swept hold succeeds. The same
   request must not have two answers depending on when a background job last ran.
4. A hold still closes exactly once. Prove it with capture, release and sweep racing on one hold:
   exactly one entry lands, the held account never goes negative, and no money splits.
5. Over-capture writes nothing and leaves the hold open.

**Contract delta.** `place_hold` gains `expires_at`; `capture_hold` gains `amount` and the
contract's "capture moves the full held amount. There is no partial capture" is withdrawn. Capture
of an expired hold raises `HoldExpiredError` regardless of sweeper progress — expiry is decided by
the clock, so the sweeper only changes the ledger, never the answer. `sweep_expired()` is new.
Everything else — exactly-once closing, the `balance + on_hold` invariant, zero trial balance —
holds and is asserted.

**Why this tier.** It adds a lifecycle with an expiry and a background actor that competes with a
foreground one for the same hold. The design question is ordering: who decides a hold is dead, the
clock or the sweeper, and what the caller is promised in the gap between them.

Solution: [`extension_2_partial_capture.py`](extension_2_partial_capture.py)

## Extension 3 — Cross-currency exchange *(Staff)*

**Ask.** Users hold USD and EUR in one wallet and swap between them at a quoted rate less a desk
spread. Entries stay single-currency, so an exchange is two entries joined by an FX position
account.

**Requirements.**
1. Rates are exact rationals; the spread is an explicit revenue posting, not something hidden in
   the rate.
2. Every currency's trial balance is exactly zero after every call, including a rejected one.
3. State what happens to the sub-minor-unit remainder of a conversion, and bound it.
4. Say what the original zero-sum guarantee still proves once there are two currencies — and what
   it has stopped proving. Give the caller a check that covers the gap.
5. The two entries of an exchange must not be separately observable.

**Contract delta.** `trial_balance_by_currency()` becomes the correctness check; the inherited
scalar `trial_balance()` is retained but is no longer evidence of anything. A new value invariant,
`revalue(reference_rates)`, prices the desk's position and must equal the accumulated rounding
residue in steady state. Conversion rounds down on the customer's leg, so the residue — strictly
less than one minor unit of the bought currency per exchange — stays in the position account rather
than being invented into existence.

**The tension.** The contract promises "`trial_balance()` is exactly `0`... money is never created
or destroyed", and with one currency that sentence carries the whole design. With two it fails
twice over. First, the scalar adds cents to cents that are not the same cents: it reads zero while
the books are long 100.00 USD and short 83.00 EUR. Second — and this is the part that costs money —
even a per-currency zero check cannot catch an exchange booked at a rate ten times too low. Every
entry balances, every currency nets to zero, and the customer has been robbed. Unit conservation
and value conservation are different invariants and double entry only gives you the first one.
The resolution keeps unit conservation as the structural guarantee, states plainly that it is no
longer sufficient, and adds revaluation of the desk's position as the separate value check. The
demo shows all three trial balances reading zero while the desk quietly sits on 75.00 EUR of a
customer's money.

Solution: [`extension_3_multi_currency.py`](extension_3_multi_currency.py)
