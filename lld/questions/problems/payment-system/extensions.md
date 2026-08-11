# Extensions — Payment System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Stored-value wallet as a third PSP *(SDE-1)*

**Ask.** Finance has signed a stored-value wallet provider. Shoppers who pay with a wallet token
should authorise, capture and refund exactly like card shoppers do. The wallet's SDK is nothing
like the two we already integrate: it takes amounts as decimal strings (`"49.99"`), returns a
response object with a word for the outcome, and distinguishes "no money in the wallet" from
"our backend is busy, try again".

**Requirements.**
1. A `WalletGateway` adapter over the vendor SDK, registered against the `tok_wallet` prefix.
2. `INSUFFICIENT_FUNDS` and `WALLET_FROZEN` are terminal declines; `BACKEND_BUSY` is retryable and
   must go through the existing `RetryPolicy` backoff.
3. Conversion between `Money` minor units and the vendor's decimal strings is exact in both
   directions. No `float`, not even transiently — `float("49.99") * 100` is 4998.999... and that
   is a reconciliation ticket.
4. Card traffic must be unaffected: the same service instance still routes `tok_visa_*` to Acme.

**Contract delta.** None. Callers cannot tell which PSP served them except by reading
`payment.gateway_name`. `GatewayDeclinedError` and `GatewayUnavailableError` keep their meanings.

**Why this tier.** `PaymentGateway` + `GatewayRouter` is the seam the README advertises — "adding a
fourth PSP is a new file rather than a new `if` in your core". If you find yourself editing
`PaymentService`, you have not used it.

Solution: [`extension_1_wallet_gateway.py`](extension_1_wallet_gateway.py)

## Extension 2 — Partial captures per shipment *(Senior)*

**Ask.** A marketplace order ships in three parcels across a week. Each parcel captures its own
slice of the single authorisation at the moment it ships. When a customer returns one parcel, that
refund has to be drawn against the capture that actually took the money — the PSP will not accept a
refund against a handle it never issued.

**Requirements.**
1. `capture` may be called repeatedly against one authorisation until the authorised total is
   exhausted; with no amount it captures the *remaining* balance.
2. Each capture keeps its own provider reference and its own refunded total. Refunds allocate FIFO
   across capture records and call the provider once per record touched.
3. The sum of captures equals the authorised amount exactly; the sum of refunds equals the sum of
   captures exactly. No residue in either direction.
4. Two concurrent captures that would jointly over-capture: exactly one succeeds, and the loser
   must not reach the provider at all. Prove it with a capture pinned open inside the gateway.

**Contract delta.** `capture` becomes repeatable, and `amount=None` now means "the rest" rather
than "the whole authorisation". The over-capture check moves from *after* the provider call to
*before* it, which strengthens the atomicity promise the contract already makes for over-refunds.
New read `captures(payment_id)`. `PaymentStatus` gains no member — a partially captured payment
reports `CAPTURED`, and callers compare `captured` against `amount`.

**Why this tier.** It forces you to notice that `PaymentService.capture` validates the total
*after* the round trip, and that the single-capture status check is the only thing hiding the race.
Fixing it means reserving the slice under the service lock while keeping the provider call outside
it — the exact tension the problem is built around.

Solution: [`extension_2_partial_captures.py`](extension_2_partial_captures.py)

## Extension 3 — Multi-currency settlement that nets to zero *(Staff)*

**Ask.** The merchant sells in USD and GBP and is paid out in EUR. Finance reconciles against our
records, so we must report what hit the EUR account for every payment — and a fully refunded order
must leave the EUR account exactly where it started, not a cent off.

**Requirements.**
1. Payments keep being denominated and settled in the currency the shopper paid in; the EUR view is
   derived, not a replacement.
2. Rates are exact rationals, never floats, and rounding to whole minor units is half-even.
3. For any payment, the settled capture total minus the settled refund total is **exactly zero**
   once fully refunded, across any number of partial refunds.
4. State, in the contract, what a single settled line is and is not worth — and bound the error.
5. Decide who absorbs a rate move between capture and refund, and say so out loud.
6. Webhook delivery is at-least-once, so a replayed event must not double-count.

**Contract delta.** The presentment-currency contract is unchanged and still exact. A *new*
settlement view is added with a deliberately weaker per-line guarantee — each settled line may
differ from an independent conversion of that line by at most 1 minor unit — and an exact aggregate
guarantee: the lines sum to the conversion of the total, and a fully refunded payment settles to
zero. The FX rate is locked at authorisation and stored on the payment.

**The tension.** The contract says there is "no rounding step anywhere" and that a full refund
"returns exactly what was taken — there is no residual cent either way". Converting 30.00 USD at
0.8333 gives 24.999 EUR, and EUR has two decimals; rounding each refund line independently strands
one cent on *every* order, systematically, in the merchant's favour. You cannot keep both
"every line is the honest conversion of that line" and "the lines net to zero". The resolution
keeps the presentment contract untouched and makes settlement a derived ledger where each line is
`convert(running_total) - already_settled`, so the lines telescope into a single rounding and the
final refund absorbs the residue. The per-line error is then bounded at 1 minor unit and the
aggregate is exact — and that trade is written into the contract rather than left for finance to
discover. The rate lock is the second half of the answer: at a floating rate no rounding scheme can
net to zero, so the merchant carries the FX movement.

Solution: [`extension_3_multi_currency.py`](extension_3_multi_currency.py)
