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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Immutable amount in integer minor units, with currency-checked arithmetic and half-up percentages. |
| `Product` | Immutable catalog entry: SKU, title, price, category. |
| `Catalog` | Product store with lookup by SKU and a category index. |
| `InventoryView` | Available counts plus an all-or-nothing `take`; owns the oversell lock. |
| `CartLine` | One SKU in a cart with its quantity and captured unit price. |
| `Cart` | Per-customer line items and subtotal. |
| `Discount` | A labelled amount produced by one pricing rule. |
| `PricingContext` | Mutable accumulator threaded through the pipeline: discounts, shipping, tax, derived totals. |
| `PricingRule` | Strategy interface for one promotion: `applies` then `apply`. |
| `PercentOffCategoryRule` | Percentage off every line in a category. |
| `BuyNGetOneFreeRule` | Cheapest-unit-free mechanics per group of N on one SKU. |
| `CouponRule` | Flat amount off, gated on a code and a minimum spend. |
| `PricingEngine` | Runs rules in a fixed order and enforces the total-discount cap. |
| `ShippingCalculator` | Strategy interface for shipping cost. |
| `FlatRateShipping` | Flat rate, free above a threshold. |
| `PerItemShipping` | Per-unit rate. |
| `PaymentGateway` | Strategy interface for charging; returns a `PaymentResult` rather than raising. |
| `AlwaysApproveGateway` | Test gateway that approves everything. |
| `LimitGateway` | Gateway that declines above a per-transaction ceiling. |
| `PaymentResult` | Approval flag, transaction id, decline reason. |
| `OrderStatus` | Closed set of order states. |
| `Order` | The placed order and its guarded `transition_to`. |
| `CheckoutStep` | One stage of the checkout pipeline. |
| `ValidateCartStep` | Rejects an empty cart before anything expensive happens. |
| `ApplyPricingStep` | Runs the `PricingEngine`. |
| `ShippingStep` | Writes shipping cost into the context. |
| `TaxStep` | Writes tax on the discounted base. |
| `CheckoutService` | Runs the pipeline, takes stock, charges, and records the order. |
| `ShopError` | Base exception; `ProductNotFoundError`, `OutOfStockError`, `EmptyCartError`, `PaymentDeclinedError` and `OrderStateError` specialise it. |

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

## Design evolution

### V1 — a cart of lines and a float total

`Cart` holds `(product, quantity)`, the total is `sum(price * qty)`, checkout decrements stock and
charges the card. Repeat adds merge; the unit price is captured at add time.

**What breaks.** The money is wrong in a way that only surfaces in accounting. Floats cannot hold
₹19.99, and the itemised lines the customer sees do not sum to the amount charged. There is no
rounding *point*, so error accumulates through every multiplication.

### V2 — `Money` in integer minor units

Frozen, currency-checked, built from a major-unit string through `Decimal`, with one half-up
rounding at each percentage application — the demo asserts the totals reconcile in paise. Discount,
shipping and tax are computed inline in `checkout`.

**What breaks.** Three campaigns land at once — 15% off electronics, buy-2-get-1 on a SKU, a coupon
over ₹5,000. Applied in sequence each rule sees the previous one's discounted price, so the order of
the `if` branches silently changes the price and stacking can go below cost.

### V3 — additive rules into a context, steps in a list

Each `PricingRule` computes against the original subtotal and appends a labelled `Discount` to
`PricingContext`, which derives `discount_total`, `taxable_base` and `total`. Order-independent and
itemisable for free, with `PricingEngine` capping stacking via a *visible* negative adjustment.
Checkout becomes an ordered list of `CheckoutStep`s.

**What breaks.** Everything after pricing. Two concurrent checkouts for the last unit both pass a
per-line availability check and both decrement, and a three-line order can half-succeed. A declined
card after stock was taken leaves the stock consumed.

### V4 — atomic take, then charge, then a guarded order

`InventoryView.take` holds its lock across *both* the check loop and the decrement loop, so it is
all-or-nothing across lines. Stock is taken before the charge, because paid-but-unfulfillable is a
refund and an apology while held-but-unpaid is a restock. `charge` returns a `PaymentResult` —
a decline is a business outcome — and `CheckoutService` restocks before raising.

**What it costs.** The restock is a compensating action, not a rollback: crash between `take` and
the decline handler and the stock stays consumed until a sweeper that does not exist here notices.
A gateway timeout is ambiguous and needs an idempotency key this code lacks. And promotions run at
checkout, so the cart page and the checkout page disagree when a campaign ends.

## Design patterns

**Strategy** appears three times, which is unusual and justified: `PricingRule`,
`ShippingCalculator` and `PaymentGateway` are the three things a retailer changes independently of
the checkout flow. Each has two concrete implementations in the file, and the demo swaps the
shipping calculator and the gateway on an otherwise identical service to show that the change is
localised. The test for whether a Strategy is earned is whether you can name two real variants;
all three pass it.

**Chain of Responsibility** is the checkout pipeline. `CheckoutService` holds an ordered list of
`CheckoutStep`s and runs each against a shared `PricingContext`. The order is data, declared once
in `build_service`, so inserting a fraud-check step or a gift-wrap step is a list edit. Unlike the
classic formulation, no step can halt the chain except by raising — which is deliberate, because a
step that silently swallows the rest of checkout is a support ticket nobody can debug.

**Composite-style accumulation** is what `PricingContext` provides. Rules do not compute a final
price; they append a `Discount` with a label, and the context derives `discount_total`,
`taxable_base` and `total` from the accumulated list. That keeps every rule independent of every
other rule's arithmetic, and it means the order shows the customer an itemised breakdown for free,
which is the thing that actually reduces support load.

**State machine** governs `Order`. `_LEGAL_TRANSITIONS` is an explicit map from state to allowed
successors, and `transition_to` raises `OrderStateError` naming both states. Delivered and
cancelled are terminal, which the demo asserts by trying to cancel a delivered order.

**Value object** is `Money`. Frozen, slotted, ordered, arithmetic-checked for currency mismatch,
and constructed from a major-unit string through `Decimal` so no float ever enters the system. The
demo asserts the totals reconcile exactly in paise, which is a real test rather than a claim.

## Key decisions and trade-offs

I chose integer minor units with a `Money` wrapper over `Decimal` used directly, because the
wrapper is where the currency check and the single rounding point live. `Decimal` alone gets the
arithmetic right and still lets you add rupees to dollars. The trade-off is a small amount of
boilerplate on every operator, and the fact that `percent` rounds at each application means the
sum of individually rounded discounts can differ by a paisa from a discount computed on the
combined base. That is the standard retail behaviour and it is what customers see itemised, so
rounding per line is the correct choice — but it must be a choice, not an accident.

I chose to make rules independent and additive, each computing its discount against the original
subtotal, rather than sequential where each rule sees the previously discounted price. Additive
rules are order-independent and explicable to a customer; sequential ones compound and produce
prices nobody can reproduce by hand. The cost is that stacking can exceed what the business
intended, which is exactly why `PricingEngine` carries an explicit cap that appends a visible
negative "promotion cap" adjustment rather than silently clamping. I would flip to sequential
application only if the business genuinely wanted compounding, and I would then fix the rule order
in configuration and document it loudly.

I chose to take stock before charging the card rather than after. An order that is paid but
unfulfillable is a refund, an apology and a support ticket; an order that holds stock but was
never paid is a compensating restock and a lost sale. The first failure is worse, so stock goes
first. The trade-off is that the restock on decline is a compensating action, not a rollback: if
the process dies between `take` and the decline handler, the stock stays consumed until a sweeper
notices. In production the correct shape is a reservation with a TTL — which is precisely the
inventory-management problem — and `InventoryView` here is deliberately the thin slice of it that
checkout needs.

I chose to have `PaymentGateway.charge` return a `PaymentResult` rather than raise on decline. A
decline is an expected business outcome, not an exceptional condition, and modelling it as a
return value forces the caller to handle it; the exception is raised one level up by
`CheckoutService` after the compensating restock has run. Network failures against a real gateway
would still be exceptions, and they are a different case with a different answer — retry with an
idempotency key.

I chose a mutable `PricingContext` passed through the pipeline over immutable context objects
returned from each step. Immutability would be cleaner and would make each step trivially
testable in isolation, but it means every step reconstructs a full context and the code fills with
`replace(ctx, ...)` noise. With four steps the mutable version is more readable; past ten steps,
or if steps ever ran concurrently, I would flip.

## Concurrency and failure modes

There is exactly one genuinely shared mutable structure here: the counts inside `InventoryView`.
A `Cart` belongs to one customer's request and carries no lock on purpose — adding one would be
the "sprinkle locks everywhere" mistake. `InventoryView.take` holds its lock across both the check
loop and the decrement loop, which is the whole point: checking availability for every line and
then decrementing every line must be one critical section, otherwise two concurrent checkouts for
the last unit both pass the check and both decrement. It is also all-or-nothing across lines, so a
three-line order never half-succeeds and leaves the customer with a partial basket.

`CheckoutService._lock` guards only the order registry, because the pipeline itself touches no
shared state — each checkout has its own `PricingContext`. That separation is intentional: the
lock that matters is inside inventory, held for microseconds, and the lock around order recording
is not on the contended path.

What still breaks. The gap between `take` and `charge` is not transactional. A crash there leaves
stock consumed with no order and no charge, and nothing in this design reconciles it; the
production answer is a reservation with an expiry sweeper plus an outbox so the order and the
charge are recorded atomically. A gateway timeout is ambiguous — the charge may or may not have
landed — and the only correct handling is an idempotency key per checkout attempt so a retry
cannot double-charge, which this code does not implement and would need before going anywhere
near real money. Prices are captured into `CartLine` at add-to-cart time, so a catalog price change
does not disturb an in-flight cart; that is deliberate, but it means a stale cart can check out at
yesterday's price, and whether that is a feature or a loophole is a business decision that should
be made explicitly. Finally, promotions are evaluated at checkout, not at add-to-cart, so the cart
page and the checkout page can show different totals if a campaign ends in between.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** One cart triggers all three campaigns at once — 20% off apparel, buy-two-get-one on a SKU in that category, and a coupon. Each rule computes against the original subtotal, so their sum can exceed what the goods are worth. A design without a cap sells at a loss; a design that clamps the total silently leaves an itemised breakdown that no longer adds up to the amount charged, and support can never explain the bill.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A cart prices, a coupon applies, and checkout produces an order with a total.
- Money is a value object over integer minor units and order status is an enum — not floats and strings.

### Senior — expected
- Checkout is an ordered list of steps, so "insert a fraud check" or "move shipping before pricing" is a list edit, not surgery on the method that takes payment.
- Each promotion is a self-contained rule appending a *labelled* discount; the engine derives the totals, so no rule knows about any other rule.
- Stacked discount is capped, and the cap is a visible line in the itemisation rather than a silent clamp — the breakdown always sums to what was charged.
- Stock is taken all-or-nothing across lines and before the charge, with a compensating restock on decline.

### Staff — differentiators
- Says why stock goes before money in one sentence — an unpaid order is recoverable, an unshippable one is not — rather than reaching for payment first by reflex.
- Names the non-transactional gap between `take` and `charge` unprompted, and reaches for a TTL reservation plus an idempotency key rather than claiming it is atomic.
- Notices that rounding per line and rounding on the combined base differ by a minor unit, and picks one *because* it is what the customer sees itemised.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Using floats for money. It survives every demo and fails in production the first time a
percentage discount lands on a price ending in an odd number of paise. The fix costs twenty lines
and there is no excuse for skipping it.

Putting promotion logic inside `checkout` as a chain of if-statements. It is the single most
common failure on this problem, and the tell is that the interviewer's follow-up — "add a
buy-two-get-one" — requires editing a method that also takes payment.

Applying tax before discounts, or computing shipping thresholds against the pre-discount subtotal.
Both are ordering bugs that produce plausible-looking numbers, which is what makes them dangerous.
Making the ordering explicit in a step list is how you stop arguing about it.

Letting promotions stack without a cap. Three overlapping campaigns on one cart is normal, and
without a cap the store occasionally sells at a loss. The cap belongs in the engine, and it should
be visible in the itemisation rather than a silent clamp.

Charging before reserving stock. Candidates reach for it because payment feels like the risky step
that should happen first. It is the wrong order, and being able to say why in one sentence is the
senior signal.

Modelling order status as a string. Every illegal transition then becomes a runtime surprise
somewhere far from where the bug was introduced. An enum plus an explicit transition table costs
five lines.

Making the cart thread-safe. It is not shared, and a lock there signals that the candidate
reaches for concurrency primitives by reflex rather than by analysis.

## Follow-up questions

1. **How would you add a "free shipping over X" promotion?** It already exists as
   `FlatRateShipping(free_above=...)`, but if it should be a campaign rather than a shipping
   policy, make it a `PricingRule` that discounts `ctx.shipping` — which requires moving
   `ShippingStep` before `ApplyPricingStep`, and that reordering is a one-line change precisely
   because the pipeline is data.
2. **How do you make promotions configurable without deploying code?** Rules become data:
   a rule type identifier plus parameters, loaded from a table and instantiated by a small factory.
   The interface stays; only construction moves. Arbitrary logic still needs a deploy, which is the
   honest boundary of the approach.
3. **How would you handle a cart whose price changed between add and checkout?** Store the price
   captured at add time (as here) and re-validate at checkout against the catalog, showing the
   customer a diff if it moved. The alternative — always pricing live — is simpler but surprises
   customers at the last step.
4. **How do you prevent double-charging on a retry?** Generate an idempotency key per checkout
   attempt, pass it to the gateway, and have the gateway return the original result for a repeated
   key. Without it, any timeout is a coin flip.
5. **How would you support multi-currency?** `Money` already refuses to mix currencies, so the
   change is a conversion boundary: prices stored per currency in the catalog, one currency chosen
   per cart at creation, and no arithmetic across the boundary. Converting inside `Money` would be
   the wrong place because rates are a service, not a value object.
6. **What if inventory lives in another service?** `InventoryView` becomes a client, `take`
   becomes a reservation call returning a hold id, and checkout becomes a saga: reserve, charge,
   confirm, with compensating release on any failure. The interface here is already shaped for
   that substitution.
7. **How would you add tax rules that vary by jurisdiction and product category?** `TaxStep` grows
   from a flat percentage into a strategy taking the shipping address and the line's category —
   the same Strategy move already made for pricing and shipping, applied to the step that is
   currently a constant.
8. **How would you test that a new promotion does not interact badly with existing ones?** Because
   rules are independent and additive, generate carts across the parameter space and assert
   invariants — total never negative, cap never exceeded, itemisation always sums to
   `discount_total`. That property-based approach is only possible because rules do not see each
   other.

## Complexity

Let `L` be the number of distinct lines in a cart, `Q` the total unit count, and `R` the number of
pricing rules.

`Catalog.get` is O(1); `in_category` is O(size of category). `Cart.add` and `remove` are O(1);
`subtotal` is O(L). `PricingEngine.price` is O(R times L) in the worst case, since a rule may scan
every line — `PercentOffCategoryRule` does, `CouponRule` does not. In practice `R` is small and
fixed per campaign period. `FlatRateShipping` is O(1) and `PerItemShipping` is O(L).

`InventoryView.take` is O(L) and holds the lock for that duration, which is the only place
contention exists. `checkout` overall is O(R times L) dominated by pricing, plus one gateway call
whose latency dwarfs everything else — worth noting, because it means the pipeline's algorithmic
cost is irrelevant next to the network hop, and the real optimisation is not holding any lock
across it. `Order.transition_to` is O(1) against the static transition table.

Space is O(catalog size) for the products and their category index, O(L) per cart, and O(orders)
for the order registry.

## Run it

```bash
python3 problems/online-shopping/solution.py
```

The demo builds a three-line cart, checks out with a coupon, and shows all three pricing rules
stacking with an itemised breakdown, then asserts the totals reconcile exactly in paise. It walks
the order through placed to shipped to delivered and shows a cancel-after-delivery rejected by the
transition table. It then exercises three failures: overselling the last unit, a payment declined
by a gateway ceiling with its compensating restock verified, and an empty cart rejected at the
first pipeline step. Finally it swaps the shipping strategy on an otherwise identical service to
show the seam changing the bill and nothing else.
