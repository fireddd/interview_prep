# Discount Engine

> Composable promotions, one deterministic evaluation order, a hard cap, and a discount that
> follows the item back on a refund.

**Archetype:** Rule / Pricing Engine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/discount-engine)

## Problem


You own the component that turns a cart into a price. Merchandising configures promotions through
an admin tool and expects them live within minutes: 15% off coffee, buy two get one free on
bakery, a spend-and-save ladder, a five-dollar coupon code that marketing emailed to forty
thousand people. Your engine takes the cart and the promotion catalogue and produces a number,
plus enough of a trail that a support agent can explain the number to the customer who is asking
why their coupon "did not work."

Three things make this harder than it sounds. The first is combination. Promotions were written by
different people at different times and nobody thought about what happens when all four fire at
once, so the engine — not the rules — has to own the policy for stacking, exclusivity, and "one
coupon per order." The second is the cap. Discounts compose multiplicatively and a plausible
catalogue can take an order to zero; the story where a supermarket sold televisions for eleven
pounds is a stacking bug, not a pricing decision. The third, and the one candidates almost always
miss, is that the discount does not stop mattering when the order is placed. Two weeks later the
customer returns one croissant out of six, and someone has to decide what that croissant cost. If
the order-level discount was never pushed down to the lines, the answer is a guess, and the
guesses do not sum back to what was charged.

That last requirement drives the data model. Every award has to carry a per-line split, every
split has to be exact integer cents, and the sum of the splits has to equal the discount to the
cent — which means largest-remainder apportionment, not division. Money is an integer number of
minor units everywhere; the only place a rate meets an amount is one rounding function.

## Requirements


### Functional

1. Price a cart of line items against a catalogue of promotions, returning a total plus a per-line
   breakdown of gross, discount and net.
2. Support at least four rule shapes behind one interface: percentage off a selected set of items,
   a flat amount off, a spend-threshold ladder, and buy-X-get-Y-free.
3. Gate promotions on a coupon code and on an active time window, and report why a promotion that
   did not fire did not fire.
4. Enforce a stacking policy: promotions may be marked exclusive, and at most one promotion per
   named group (for example `coupon`) may apply.
5. Evaluate in a total, deterministic order so the same cart and catalogue always produce the same
   price regardless of registration order or replica.
6. Cap the total discount at a configured ratio of subtotal or absolute amount, scaling the award
   that crosses the line rather than dropping it.
7. Apportion every award back to the lines it came from, so a per-unit refund is exact and
   refunding the whole order returns exactly what was charged.
8. Allow the catalogue to be edited while carts are being priced, without a cart ever seeing half
   an edit.

### Non-functional

Pricing is on the checkout path, so a quote is a pure in-memory computation over a snapshot with
no I/O and no lock held during the arithmetic. Money is exact: integer minor units, `Decimal`
rates, one documented rounding mode, and no float anywhere near a price. The result must be
reproducible — given the same cart, the same catalogue and the same clock reading, the engine
returns the identical breakdown, because a price that depends on dictionary ordering is a price
you cannot reconcile against the warehouse. Every decision the engine makes, including every
decision *not* to apply something, is recorded on the quote; explainability is a functional
requirement wearing a non-functional hat.

### Out of scope

Tax. Discount-then-tax ordering is real and interesting, and it lives in `invoice-billing`, which
consumes an already-discounted net. Shipping and delivery promotions, which need an address and a
carrier quote. Inventory reservation, fraud limits on coupon reuse, and per-customer redemption
counts, which need a durable store rather than an in-memory registry. Currency conversion — a cart
is single-currency and mixing currencies is rejected at construction. Loyalty points, gift cards
and store credit, which are tenders rather than discounts and belong after the total is computed.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every amount crossing this boundary is a `Money` in integer minor units of a single currency. No
float enters, no float leaves, and a cart mixing currencies is rejected at construction rather than
converted.

### `register(promotion) -> DiscountEngine`
Returns the engine so registrations chain.
- **Raises** `DuplicatePromotionError` on a reused id, leaving the registry unchanged. Ids are the
  tie-break in the evaluation order, so silently overwriting one would silently reorder pricing.
- **Guarantees** a promotion registered while carts are being priced is visible to every quote
  started afterwards, and invisible to every quote already in flight. There is no in-between.

### `retire(promotion_id) -> None`
Idempotent — retiring an unknown or already-retired id is a no-op, not an error, because the
2 a.m. caller pulling a broken promotion should not have to check first.

### `quote(cart) -> Quote`
The one method that matters, and a **pure function of the cart, the snapshot and the clock reading**.
- **Guarantees a total order of evaluation**: `(-priority, id)`. Not registration order, not
  dictionary order. Two replicas holding the same catalogue return the same price for the same
  cart — a price that depends on insertion order is a price you cannot reconcile.
- **Guarantees stacking policy is the engine's decision, not a rule's.** Exclusive promotions and
  one-per-group constraints (`coupon`) are enforced centrally, so no rule needs to know another
  rule exists.
- **Guarantees the total discount never exceeds the cap.** The award that crosses the line is
  **scaled proportionally, not dropped**, so the discount lands exactly on the allowance and the
  price stays continuous in the cart — adding one item never makes the customer's discount jump
  downward. The consequence a caller must accept: a scaled award's amount no longer corresponds to
  its advertised rate, so a receipt must print the amount, never the percentage.
- **Guarantees no line's discount can exceed its own gross**, so no line goes negative regardless
  of how many promotions select it.
- **Guarantees every promotion that did *not* fire appears in `skipped` with a reason a support
  agent can read aloud** — outside its window, coupon not presented, no qualifying items, or beaten
  by the stacking policy. Explainability is part of the contract, not a debugging aid.
- **Guarantees the per-line splits sum exactly to `discount_total`** — largest-remainder
  apportionment, so no cent is invented or lost at any level.
- **Guarantees stacked percentages apply sequentially against the remaining balance**: two 10%
  promotions take 19% of the original, not 20%. A caller expecting additive behaviour is expecting
  a different stacking policy, not a bug fix.
- **Raises** nothing on a cart that simply qualifies for nothing — a zero discount is a normal
  answer with a full skip trail.
- **Snapshot semantics.** The returned `Quote`, not the engine, is the artefact an order should be
  created from. Re-quoting the same cart five minutes later may legitimately price differently
  because a window closed. Never re-derive at capture.
- **Does not enforce coupon redemption limits.** Two threads presenting the same single-use code
  both get it. Uniqueness needs a durable atomic counter and is out of this boundary — a caller
  relying on single-use must enforce it elsewhere.
- **Does not validate the cart it is handed.** Unit prices are trusted as given; nothing checks
  they came from a catalogue rather than a manipulated client payload.

### `Quote.refund_for(sku, units) -> Money`
Why the per-line apportionment exists at all.
- **Guarantees the whole-order invariant**: refunding every unit of every line returns exactly what
  was charged, to the cent. Not approximately — exactly.
- **Guarantees** a returned unit refunds its *discounted* share, so returning one croissant out of
  six neither gives away the promotion nor short-changes the customer.
- **Raises** `RefundError` for an SKU not in the quote, or a unit count outside `0..quantity`.
  These are distinct from each other in message, and both leave the quote untouched — a `Quote` is
  frozen and refunding does not consume anything. **Tracking how many units have already been
  refunded is the caller's job**; the quote will happily answer the same question twice.

### Read-only views
`promotions` (the active set in evaluation order — a **copy**, so mutating it cannot corrupt the
registry), and on a `Quote`: `subtotal`, `discount_total`, `total`, `awards`, `skipped`,
`allowance`, `lines`, `line_for(sku)`. Every one is frozen. `line_for` raises `RefundError` for an
unknown SKU rather than returning `None`, because a missing line at refund time is a bug, not a
condition.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
