# Online Shopping

> Model a storefront end to end — browse a catalog, build a cart, and run a checkout whose pricing
> rules change every week without the checkout code changing.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/online-shopping)

## Problem


Build the object model behind an e-commerce storefront. Customers browse a catalog, add products
to a cart, apply a coupon, and check out. The system prices the order, computes shipping and tax,
takes the stock, charges a card, and produces an order that then moves through shipping and
delivery.

The catalog and the cart are the easy half; every candidate gets them right. Checkout is where the
design is decided. It is a sequence of stages that must run in a fixed order — you cannot compute
tax before discounts, or shipping before you know whether the discounted subtotal clears the
free-shipping threshold — and each stage is independently subject to change. The stage that
changes fastest is pricing. A retailer runs a category sale this week, a buy-two-get-one next
week, a coupon campaign the week after, and often all three at once on the same cart. If the
checkout method contains the promotion logic, every campaign is a code change to the most
dangerous method in the system.

So the design question is really two questions. How do you express checkout as an ordered pipeline
whose stages can be reordered and replaced, and how do you express a promotion as a self-contained
object that can be added to a list without anybody else knowing? Underneath both sits an
unglamorous requirement that senior candidates catch and juniors do not: money is integer minor
units, not floats, and rounding happens once at each point of application rather than accumulating
through a chain of multiplications.

## Requirements


### Functional

1. Maintain a catalog of products with a SKU, title, price and category, queryable by SKU and by
   category.
2. Build a per-customer cart: add products with a quantity, merge repeat adds of the same SKU,
   remove lines, and report a subtotal.
3. Run checkout as an ordered pipeline of steps, each of which can be replaced or reordered
   without touching the others.
4. Apply promotions through a rule list: percent off a category, buy-N-get-one-free on a SKU, and
   a coupon code gated on a minimum spend — stacking correctly on one cart.
5. Cap total stacked discount at a configured percentage of subtotal, so promotions cannot
   compound into an absurd price.
6. Compute shipping through a pluggable calculator and tax as a percentage of the discounted
   base.
7. Take stock atomically across every line, and charge the total through a pluggable payment
   gateway; on a decline, restock what was taken.
8. Produce an `Order` that moves through a validated status machine: placed, shipped, delivered,
   or cancelled.

### Non-functional

All monetary arithmetic is exact — integer minor units with a single half-up rounding at each
percentage application, never floating point. The stock decrement is the only genuinely contended
operation and must be atomic across all lines of an order. Carts are per-customer and single
threaded by construction, so they carry no lock. Pipeline steps and pricing rules must be pure
with respect to each other: a rule reads the context and appends a discount, and does not reach
into the cart to mutate it.

### Out of scope

Persistence, user accounts and authentication. Real payment integration, 3-D Secure and refunds
beyond the compensating restock. Search and ranking over the catalog — see the search-index and
typeahead problems for that. Multi-currency carts (`Money` refuses to mix currencies rather than
converting). Shipment tracking, returns, and the reverse-logistics state machine. Warehouse-level
inventory, which is the inventory-management problem.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every amount that crosses this boundary is a `Money` in integer minor units. No float ever enters
or leaves, and mixing currencies raises rather than converting.

### `Cart.add(product, quantity=1) -> CartLine`
- **Guarantees** repeat adds of the same SKU **merge into one line** with a summed quantity, so a
  cart never contains two lines for one product.
- **Guarantees** the unit price is **captured at add time**, not looked up at checkout. A catalog
  price change does not disturb an in-flight cart — which also means a stale cart can legitimately
  check out at yesterday's price. That is a business decision this boundary has already made; if
  it is the wrong one, it must be re-decided at the contract, not patched at checkout.
- **Raises** `ShopError` for a non-positive quantity.
- **Not thread-safe, on purpose.** A cart belongs to one customer's request. Sharing one across
  threads is a caller error, not something this class defends against.

### `checkout(cart, coupon=None) -> Order`
The whole pipeline in one call, and the only method with interesting failure semantics.
- **Guarantees the ordering of stages**: discounts before tax, and shipping thresholds evaluated
  against the *discounted* subtotal. A caller cannot get tax computed on the pre-discount base,
  because the ordering is not a caller concern.
- **Guarantees stock is taken before the card is charged.** An unpaid order is a lost sale; a paid
  but unshippable order is a refund and a support ticket. The cheaper failure is chosen
  deliberately.
- **Guarantees stock is taken all-or-nothing across every line.** A three-line order never
  half-succeeds and leaves the customer holding a partial basket.
- **Guarantees the returned `Order` carries an itemised, labelled discount list that sums exactly
  to the discount total**, and that subtotal − discounts + shipping + tax reconciles to the total
  to the minor unit. This is what the customer sees and what support reconciles against; it is a
  guarantee, not a convenience.
- **Guarantees total discount never exceeds the configured cap**, and that the cap appears as a
  *visible* negative adjustment in the itemisation rather than a silent clamp. A cart can trigger
  three campaigns at once; the caller can always explain the final number.
- **Raises** `EmptyCartError` before anything expensive runs; `OutOfStockError` naming the SKU, the
  quantity wanted and the quantity held, with **no stock consumed and no charge attempted**;
  `PaymentDeclinedError` carrying the gateway's reason, after the taken stock has been restocked.
- **Atomicity is bounded and the boundary is stated:** the restock on decline is a *compensating
  action*, not a rollback. A crash between `take` and the decline handler leaves stock consumed
  with no order and no charge, and nothing here reconciles it.
- **Not idempotent.** There is no idempotency key, so a retried checkout after an ambiguous gateway
  timeout may double-charge. A caller that retries must supply its own deduplication.

### `Order.transition_to(status) -> OrderStatus`
- **Guarantees** only transitions in the explicit table are permitted; `DELIVERED` and `CANCELLED`
  are terminal.
- **Raises** `OrderStateError` naming both the current and the attempted state, leaving the order
  unchanged.

### `InventoryView.take(lines) -> None` / `restock(sku, quantity) -> None`
- **Guarantees** the availability check for every line and the decrement of every line are one
  critical section. Two concurrent checkouts for the last unit cannot both pass.
- `restock` is unconditional and unvalidated — it exists to undo a `take`, and it will happily
  create stock that never existed if a caller misuses it.

### Read-only views
`Catalog.get(sku)` (raises `ProductNotFoundError`), `Catalog.in_category(category)`,
`InventoryView.available(sku)`, `Cart.lines`, `Cart.subtotal`, `CheckoutService.order(order_id)`.
- `available` is a **snapshot** and must never be used to decide whether to check out — call
  `checkout` and handle `OutOfStockError`. Checking then acting is the oversell bug in one line.
- `Cart.lines` returns a fresh list, but the `CartLine` objects in it are live and mutable.
- Promotions are evaluated at checkout, not at add-to-cart, so a total shown on a cart page and a
  total returned by `checkout` may legitimately differ if a campaign ends in between.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
