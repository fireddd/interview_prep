# Extensions — Online Shopping

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Money is integer minor
units and rounds once, at the point of application** — nothing downstream may reopen a rounded
number. And **the order total is the only number the pipeline actually commits to**; subtotal,
discounts, shipping and tax are the *story* of how it was reached, and that story stops being
invertible the moment the promotion cap fires.

## Extension 1 — A bundle promotion and weight-banded shipping *(SDE-1)*

**Ask.** Merchandising wants "lamp plus two mugs, ₹150 off", and logistics wants shipping priced
by parcel weight instead of by cart value or item count. Add both without touching the core.

**Requirements.**
1. `BundleRule` counts *complete* sets: three lamps and one mug form no bundle, and two lamps with
   five mugs form two, not five.
2. `WeightBandShipping` uses inclusive upper bounds, and charges a flat surcharge past the top
   band. Weight arrives as a caller-supplied `sku -> grams` table.
3. Neither class costs the core a line: no new field on the frozen `Product`, no edit to
   `PricingEngine`, no change to `CheckoutService`.

**Contract delta.** None. `PricingRule` and `ShippingCalculator` are the published seams, and the
demo checks the negative too: the same cart run through the stock `build_service` engine still
produces exactly the discounts it produced before.

**Why this tier.** This is the variation point working as advertised — "a new promotion is a new
class, never an edit" — and the interesting part is the two places the seam quietly constrains you.
`PricingRule.applies` and `.apply` are separate calls over the same context, so the bundle count
has to be computed twice unless you make it a helper; and `Product` is frozen, so weight cannot go
where a junior instinctively puts it. Both push you toward the answer the codebase already wants:
the rule owns its own arithmetic, and per-sku shipping data belongs to the shipping strategy.

Solution: [`extension_1_bundle_and_weight_shipping.py`](extension_1_bundle_and_weight_shipping.py)

## Extension 2 — Saved carts, and the price that changed while you were away *(Senior)*

**Ask.** Let customers save a cart and check out later. Prices move in between. Decide — and
enforce — what the customer is charged when the price they were *shown* is not the price the store
holds today.

**Requirements.**
1. A price **drop** is always passed to the customer. No window, no opt-in.
2. A price **rise** is honoured inside a time window and refused outside it, with a
   `PriceChangedError` raised before any stock or money moves.
3. The amount the store absorbs to honour a stale quote is a number the caller gets back, not a log
   line.
4. Repricing twice must not double-apply, and an item added *after* the quote was never promised a
   price at all.

**Contract delta.** Additive for existing callers — a plain `Cart` through `CheckoutService`
behaves identically. Opting into `SavedCartCheckout` accepts three new terms: checkout may now
raise `PriceChangedError`; `CartLine.unit_price` is rewritten in place before pricing, so every
downstream rule sees the *charged* price; and the reconciliation ledger comes back with the order.

**Why this tier.** The core copies `product.price` into the `CartLine` at add-time and never looks
again. That is not a bug for a cart that lives ninety seconds, and it is indefensible for one that
lives a weekend — so the fix is not a patch, it is a new authority. `PriceBook` becomes the live
truth and the catalog goes back to describing products.

The interaction that makes this Senior rather than SDE-1 is what repricing does to the promotions.
`BuyNGetOneFreeRule` gives away units at `line.unit_price`, so when the mug drops from ₹299 to
₹249, the free mug is worth ₹249 too. The discount followed the reprice without anyone arranging
it — which is correct, and is only correct because repricing runs strictly before pricing. Run it
after and the free unit is worth yesterday's money. The 50% promotion cap moves for the same
reason: it is a percentage of a subtotal that repricing just changed.

The other decision worth defending is *where* repricing runs. `PricingContext` is a slots dataclass
constructed inside `CheckoutService`, with no field for a quote and no room to add one without
editing the core. So this is not a `CheckoutStep`; it is a facade that reprices and then hands a
plain `Cart` to the untouched service. Same ordering guarantee, no core change — and the demo says
so explicitly rather than leaving the reader to wonder why the obvious shape was avoided.

Solution: [`extension_2_saved_carts_and_price_drift.py`](extension_2_saved_carts_and_price_drift.py)

## Extension 3 — Selling what you do not have *(Staff)*

**Ask.** The business wants to accept orders for stock that may not exist when payment settles:
pre-orders, dropship, a warehouse count that is six hours stale. Model overselling as a decision
with a budget, not as a failure — and keep the money exact while doing it.

**Requirements.**
1. Physical stock must never go negative. The shortfall is a promise, and it lives somewhere a
   promise can live.
2. Money is authorised at checkout and captured only against goods that actually shipped;
   abandoning a promise voids its share. Captured + voided must close on the authorised total to
   the paise.
3. Arriving stock honours the oldest promise first.
4. A sku with no budget must reproduce the core's refusal exactly.

**The tension.** The core makes three statements in one breath, and overselling pulls them apart.
`InventoryView.take` is all-or-nothing, so a completed `checkout` means *the goods exist*. The
gateway is charged inside that same call, so it also means *the money moved*. And `Order.status`
starts at `PLACED` with one legal way forward, `SHIPPED`, so it also means *this order is one
shipment*. Sell four mugs when two exist and all three statements are false at once: two units are
real and two are a promise, the money must not be taken for goods that may never ship, and the
order will leave the building in pieces — if the promised half leaves at all.

Widening the core to cope is the obvious move and it is the wrong one. Adding `PARTIALLY_SHIPPED`
to `OrderStatus` means every existing consumer of that enum now has a state it has never seen;
making `take` return a partial result changes a method whose whole value is that it cannot. The
core's narrowness is not an oversight, it is the thing that makes `checkout` easy to reason about.

So the resolution is to stop asking one object to hold three truths, and to name each one:

- The **order** is the financial truth — what was agreed, and for how much. Unchanged.
- The **reservation** is the physical truth — committed versus promised, per sku.
- The **shipment** is the settlement truth — what left, and therefore what may be charged.

`OversellInventory` satisfies the `available`/`restock`/`take` shape `CheckoutService` depends on
and returns successfully while short. That is a deliberate Liskov violation, and the file says so
at the seam where it happens: the base promises all-or-nothing, the substitute promises "everything
that exists, plus a budgeted promise". It is defensible only because `CheckoutService` has no
opinion worth preserving about the difference — the component that *does* care is the fulfilment
service, and it reads the reservation rather than the return value of `take`.
`AuthorizeCaptureGateway` performs the same trick on the money: the inner gateway still decides
approval, so a `LimitGateway` ceiling still blocks the order, but `Order.transaction_id` now
identifies a hold rather than a settlement. And `Order.status` becomes a projection — the
fulfilment owns the partial states and only pushes the order to `SHIPPED` once nothing is
outstanding, which is why an order can carry a real shipment and still, correctly, read `PLACED`.

The last piece is where this extension meets the README's hard case. Capturing per shipment means
knowing what one mug costs, and after three campaigns stack past the goods' value and the silent
`promotion cap` fires, that number does not exist — the clamp is a cart-level correction with no
per-line decomposition, and any attempt to invert it is fiction. So `apportion` does not invert it.
It takes the one number the pipeline genuinely committed to, the order total, and splits it across
units by largest remainder, weighted by unit price, with ties broken by position so the split is
deterministic. Shipping and tax ride along by value rather than by weight — that is a policy
choice, stated as one, and the only property that must hold is that the parts reconstruct the whole
exactly. Each unit's share is drawn from the pool once and never again, which is what makes
`captured + voided == authorised` an identity rather than a hope.

Solution: [`extension_3_oversell_and_fulfilment.py`](extension_3_oversell_and_fulfilment.py)
