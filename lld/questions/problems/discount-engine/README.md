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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount in integer minor units; refuses float and cross-currency arithmetic. |
| `apply_rate` | The single Decimal-rate-to-cents conversion, ROUND_HALF_UP, stated once. |
| `apportion` | Largest-remainder split of an amount across weights; loses and invents no cent. |
| `CartLine` | One SKU, quantity, unit price and the tags promotions select on. |
| `Cart` | Lines, customer tier and presented coupon codes; the immutable pricing input. |
| `LineSelector` | Specification interface deciding which lines a promotion touches. |
| `AnyLine` / `TaggedLines` / `SkuIn` | Whole-cart, category and hand-picked selection. |
| `Promotion` | The rule interface: `compute(cart, base) -> list[Money]`, plus window, coupon, group and stacking metadata. |
| `PercentageOff` | N% off each matching line, rounded once per line. |
| `AmountOff` | A flat sum off the matching lines, apportioned across them by value. |
| `TieredSpendDiscount` | Spend-threshold ladder; the best qualifying `SpendTier` wins. |
| `BuyXGetY` | Pools matching units across lines and frees the cheapest ones. |
| `DiscountCap` | Ceiling on total discount as a ratio of subtotal, an absolute amount, or both. |
| `StackingPolicy` | Chooses which candidate offers may coexist. |
| `CumulativeStacking` | Applies everything compatible, honouring exclusivity and group uniqueness. |
| `BestOfferOnly` | Applies the single most valuable offer and records why the others lost. |
| `Offer` | A candidate promotion and what it would be worth against the undiscounted cart. |
| `Award` | What a promotion actually took, with its per-line split. |
| `Skipped` | A promotion that did not apply, and the reason a support agent can read out. |
| `LineQuote` | One line's gross, discount and net, and its per-unit refund split. |
| `Quote` | The priced cart: totals, award trail, skip trail, and `refund_for`. |
| `DiscountEngine` | The registry and the five-stage pipeline. |
| `FakeClock` | Test clock, the reason promotion windows are testable without sleeping. |
| `PricingError` | Base exception; currency, cart, promotion, duplicate and refund errors specialise it. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — an if/elif inside checkout

`checkout` walks the cart and a chain of branches subtracts each live campaign: 15% off coffee, then
five pounds if the coupon was typed. Floats, one function, correct on Tuesday.

**What breaks.** 15% of two 18.50 bags is 5.550000000000001, and the till stops reconciling against
the warehouse by a few pence nobody can locate. Then the chain itself: every campaign is an edit to
`checkout`, the branch order silently *is* the price, and a support agent asked "why is this 3.00
off?" can only be shown the source.

### V2 — promotions as objects, in a total order

`Promotion.compute(cart, base) -> list[Money]` is the whole rule interface, `Money` is integer minor
units, and `apply_rate` is the one ROUND_HALF_UP conversion in the system. `LineSelector` lifts
"which lines?" out of every rule. Evaluation sorts by `(-priority, id)` — never dict insertion
order, because two replicas holding the same catalogue must not quote two prices.

**What breaks.** The rules start interacting. `coffee15`, `spend`, `bakery3for2` and the `SAVE5`
coupon all qualify on one cart and cumulatively take far more than the merchandiser intended; two
coupon rules both fire because nothing says only one may; and a 25%-off clearance rule meant to
apply *alone* stacks happily on top of the rest.

### V3 — stacking policy and a cap

`StackingPolicy` becomes the seam. `CumulativeStacking` honours `Stacking.EXCLUSIVE` and allows at
most one promotion per named `group`, so `coupon` is enforced structurally; `BestOfferOnly` is the
same interface with a different answer. `DiscountCap` bounds the total, and the award that crosses
the line is **scaled over its own line weights** rather than dropped.

**What breaks.** A refund. One croissant comes back from an order carrying four awards, one of them
spread across three lines. Returning list price hands back more than was charged; refunding the
order line by line loses or invents a cent.

### V4 — awards apportioned back to the lines

Shipped. Every `Award` carries a `per_line` split produced by `apportion`, a largest-remainder
division that neither loses nor invents a cent, so `refund_for(sku, n)` is exact and refunding every
line returns precisely `quote.total`. Application runs each surviving rule against `remaining`
balances, so a second percentage discounts the already-discounted price, while *ranking* still uses
gross so offers are compared on equal footing. Every rule that did not fire lands in `Skipped` with
a reason a support agent can read aloud.

**What it costs.** `compute` is called twice per promotion — once to rank, once to apply — so a rule
must be pure and cheap. Order dependence is real, not incidental: when the cap binds, which award is
scaled follows `(-priority, id)`, making priority a merchandising decision rather than a hint.

## Design patterns

**Strategy** appears three times, which is the point of the design. `Promotion.compute` is the
pricing rule, with four implementations that share no code and all plug into the same pipeline;
`LineSelector.matches` is the eligibility rule, so "15% off coffee" and "15% off these three SKUs"
are the same promotion object with a different selector; and `StackingPolicy.select` is the
combination rule, so a merchant who forbids stacking swaps `CumulativeStacking` for
`BestOfferOnly` and changes nothing else. The three seams are independent on purpose — adding a
fifth rule shape does not touch stacking, and changing the stacking policy does not touch the
rules.

**Specification** is what `LineSelector` really is: a reusable boolean over a domain object,
composable in principle and injected into rules that do not know how selection works. It is a
separate abstraction from `Promotion` because the same predicate ("anything tagged bakery") is
reused by unrelated rules, and because it is the natural place to hang the next requirement —
excluding items already marked down.

**Value objects** carry the money model. `Money` is frozen, holds an integer count of minor units
and a currency, rejects floats in its constructor and raises on cross-currency arithmetic;
`Award`, `Skipped`, `Offer`, `LineQuote` and `Quote` are all frozen too. Nothing in the pipeline
mutates a value it was handed, which is what allows the engine to snapshot the catalogue and then
compute without a lock.

**Dependency injection of the clock** makes promotion windows testable. `Promotion.is_active(now)`
compares against a time the engine supplies from an injected callable, so the demo can price a
flash sale, step one hour forward, and prove the same cart now costs full price — deterministically
and instantly.

## Key decisions and trade-offs

I chose to evaluate every promotion twice — once against the gross cart to rank candidates, once
against the running balances to apply them — over evaluating once. Ranking needs a common base:
comparing "10% off" against "5.00 off" is meaningless unless both were measured against the same
cart, and `BestOfferOnly` is unusable without it. Application needs the running base, because a
second percentage discount should apply to the already-discounted price, not to list. Doing both
costs one extra pass over the lines per promotion, which is nothing against the network call that
fetched the cart. I would collapse it to a single pass only if the catalogue grew into the
thousands per cart, at which point I would pre-filter by selector before evaluating anything.

I chose sequential application against the remaining balance over additive application against
gross. Two stacked 10% promotions therefore take 19% of the original, not 20%. This is the
industry norm and it makes the per-line clamp trivially correct, since no rule can ever take more
than what is left on a line. The cost is that the price now depends on the order of application,
which is exactly why the order is a documented total sort by `(-priority, id)` rather than
whatever the registry dict happened to hold. If a merchant demanded that stacked percentages be
additive, I would express that as a different `StackingPolicy` that applies all awards against a
frozen base, not as a change to the rules.

I chose to cap by scaling the crossing award proportionally rather than by dropping it. Dropping
is simpler and it produces a total that is under the cap, but the resulting price is discontinuous
in the cart — adding one item can make the customer's discount jump down by twelve dollars — and
the per-line split of a dropped award is lost. Scaling keeps the discount exactly at the allowance
and keeps the apportionment proportional to what the rule was trying to take. The subtlety is that
the scaled award is no longer "15% off coffee" in any meaningful sense, so the receipt must show
the actual amount, not the rate. I would flip to dropping if a regulator required that an
advertised percentage be applied exactly or not at all.

I chose to apportion every discount down to line items at quote time rather than storing an
order-level discount and computing refunds later. The refund path is where discount engines
actually lose money: refunding the list price gives away the promotion, and refunding
`net / quantity` in floating point loses or invents cents that then fail reconciliation. Storing
the split costs one `Money` per line per award and makes `refund_for` a slice-and-sum. The
invariant worth stating out loud is that refunding every unit of every line returns exactly the
order total, and the demo asserts it.

I chose to record skipped promotions with reasons rather than silently returning the price. Every
discount engine I have worked on grew this eventually, because the support queue fills with "my
code did not work" and nobody can answer without it. It costs an allocation per non-applying rule
and it is the single highest-value feature in the file for anyone operating the system.

## Concurrency and failure modes

The only shared mutable state is the promotion registry. Merchandisers add and retire promotions
from an admin thread while checkout threads price carts, so the registry is guarded by an
`RLock` — but the lock is held only for the dictionary read in `DiscountEngine.promotions`, which
copies the values out and sorts them outside the critical section. Everything downstream of that
snapshot is frozen: `Cart`, `Promotion`, `Money`, `Award`. That is what makes a quote a pure
function of its snapshot, and it is why pricing never blocks pricing. The demo runs six threads
quoting the same cart while a seventh registers and retires a promotion twenty-five times, and
asserts that every one of the hundred and fifty totals equals either the with-promotion or the
without-promotion price — never a mixture, which is the observable signature of a torn read.

What still breaks. A cart quoted at time T and submitted at time T plus five minutes may price
differently at submission if a window closed in between, so the quote has to be the artefact the
order is created from, not something re-derived at capture; the engine deliberately returns a
`Quote` object rather than a bare total for exactly that reason. Coupon redemption limits are not
enforced here at all — two threads presenting the same single-use code both get it, because
uniqueness needs a durable atomic counter and this registry is in-memory. Clock skew between
replicas puts a flash sale live on one box a second before another, which is visible to customers
refreshing; the fix is a shared time source or a grace window, not a tighter lock. And the engine
trusts the cart it is handed: nothing here validates that the unit prices came from the catalogue
rather than from a manipulated client payload.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two stackable discounts whose application order changes the final price — percentage-then-fixed differs from fixed-then-percentage.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Discounts are objects with eligibility and an amount, not inline arithmetic at checkout.
- A cart total is computed and a single discount applies correctly.

### Senior — expected
- Eligibility rules compose — AND/OR/NOT over a context object — rather than growing one boolean expression.
- Application order is explicit and deterministic; stacking rules (at most one percentage, unlimited fixed) are enforced.
- The result explains itself: which rules fired and what each contributed.
- Money arithmetic is exact and never goes negative.

### Staff — differentiators
- Raises the order-dependence problem before implementing, since it is a business decision disguised as a technical one.
- Separates 'best discount for the customer' from 'first applicable discount' and knows the former is a search.
- Discusses how a rule set is versioned so a historical order can be re-priced.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Representing money as a float. `0.1 + 0.2` is the canonical example and a discount engine hits it
on every single order. The related, subtler version is computing a percentage discount as a float
and rounding at the end, which produces a total that does not equal the sum of the lines.

Applying an order-level discount as a single number and never pushing it down to the lines. The
cart total is right and the design looks finished, and then the first partial refund is wrong and
there is no way to reconstruct the right answer.

Splitting a discount across lines with division instead of largest-remainder apportionment. Three
lines and a ten-cent discount is 3.33 cents each, which is either 9 cents or 12 depending on your
rounding, and either way the parts no longer sum to the whole.

Letting the rules decide whether they stack. It seems natural to give each promotion a
`can_combine_with` method, and it produces an O(n squared) tangle of pairwise rules that nobody can
reason about. Stacking is a property of the catalogue, so the policy belongs in one object.

Depending on registration order for the result. Two application servers with the same promotions
loaded in a different sequence then quote different prices for the same cart, and the bug reports
are unreproducible. Sort by an explicit key with a total tie-break.

Shipping without a cap. A cap is four lines and it is the difference between a bad afternoon and
an incident. The related mistake is capping by dropping awards, which makes the price a
discontinuous function of the cart.

Applying buy-X-get-Y per line instead of pooling across matching lines, and freeing the most
expensive units instead of the cheapest. Customers notice both.

Returning only a number. Without the award and skip trail, support cannot explain a price, finance
cannot reconcile a promotion's cost, and marketing cannot measure whether a campaign fired.

## Follow-up questions

1. **How do you enforce a single-use coupon across a fleet?** Redemption is not a pricing concern
   — it is a durable atomic reservation, keyed by code and customer, taken at order placement and
   released if the order fails. The engine stays pure; a `RedemptionStore` gate sits in
   `_eligibility` and is the one place that talks to a database.
2. **Marketing wants a promotion that depends on the customer's order history.** That is an
   attribute the engine does not have, so widen the input: `Cart` already carries `customer_tier`,
   and the general form is a customer-attributes mapping evaluated by a selector, which turns this
   into the same targeting problem `feature-flags` solves.
3. **How would you A/B test two competing promotions?** Assign the customer to a bucket with a
   consistent hash of their id, and gate each promotion on the bucket — again a `_eligibility`
   check. The important part is that the assignment must be stable across sessions, or a customer
   sees the price change as they refresh.
4. **The catalogue grows to ten thousand promotions. What breaks?** The full scan per quote.
   Index promotions by the tags and SKUs their selectors reference, so a cart evaluates only the
   rules that can possibly match; the selector interface is what makes that index derivable rather
   than hand-maintained.
5. **How do you price a cart that changes one line at a time?** Do not incrementalise the rules —
   thresholds and buy-X-get-Y are not incremental. Re-quote the whole cart, which is microseconds,
   and cache the quote keyed by a hash of the cart contents plus the catalogue version.
6. **Where does tax go?** After discounting, on the net, per line — which is exactly why the
   discount is apportioned to lines. Two lines with different tax rates and one order-level
   discount is the case that proves an unapportioned discount is wrong.
7. **How do you support a discount on shipping rather than items?** Model shipping as a line with a
   reserved tag and let a selector target it. The alternative — a special case in the engine — is
   how pricing engines rot.
8. **A rule needs to say "cheapest item free, but only for gold customers on Tuesdays."** Three
   independent seams already cover it: `BuyXGetY` for the mechanic, a tier check in eligibility,
   and the active window for the day. If the conditions genuinely multiply, promote eligibility
   itself to a composable `Condition` interface rather than adding fields to `Promotion`.
9. **How do you verify a change to the catalogue is safe before it goes live?** Replay yesterday's
   carts through the new catalogue and diff the totals and the award trails. The engine being a
   pure function of (cart, catalogue, now) is what makes that replay trustworthy.

## Complexity

Let `L` be the number of cart lines, `P` the number of registered promotions, `Q` the total
quantity of units in the cart, and `A` the number of awards that survive selection.

`DiscountEngine.promotions` is O(P log P) for the sort, under a lock held only for the O(P) copy.
`Promotion.compute` is O(L) for the percentage, amount and tier rules — each is one pass with one
`Decimal` multiply per line. `BuyXGetY` is O(Q log Q) because it materialises and sorts the
eligible units to free the cheapest ones; for a cart with a hundred units that is irrelevant, and
if it were not, a counting sort over distinct unit prices makes it O(Q).

A quote is therefore O(P log P + P·L + Q log Q): every promotion is evaluated once against gross
during ranking and once more against the running balances if it is chosen, so the constant is two
rather than one. `StackingPolicy.select` is O(P) for both implementations. `apportion` is
O(L log L) per capped award, and the cap binds at most once.

Space is O(L·A) for the per-line splits plus O(P) for the registry and the skip trail. `refund_for`
is O(q) in the line's quantity for the unit split; caching that split on `LineQuote` would make it
O(1) amortised, at the cost of making the value object no longer trivially immutable.

## Run it

```bash
python3 problems/discount-engine/solution.py
```

The demo prices one cart twelve ways on a fake clock. It shows four promotions stacking
cumulatively with a printed award and skip trail, buy-2-get-1 pooling six croissants and freeing
the two cheapest, a coupon skipped with a readable reason when the code is absent, and the same
four rules registered in reverse order producing an identical price. It then makes a clearance
rule exclusive so everything else is suppressed, swaps in `BestOfferOnly` to show a no-stacking
merchant paying more, tightens the cap to 10% so the last award is scaled down to the allowance
exactly, refunds one croissant at its discounted share and the whole order for exactly the total,
steps past a flash sale window, and finally runs six pricing threads against a churning catalogue
to show that no quote ever sees half an edit.
