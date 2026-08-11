# Invoice & Billing

> Design the billing engine: turn line items into an invoice through a fixed discount-then-tax
> pipeline, prorate mid-cycle plan changes, and generate recurring invoices without duplicates.

**Archetype:** Payment & Ledger · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/invoice-billing)

## Problem

A SaaS company bills two kinds of thing. There are one-off invoices — a customer buys twelve
widgets, two manuals and an onsite installation, gets a bulk discount on the widgets and a ten
percent coupon on the order, and pays VAT at twenty percent on everything except the manuals,
which are zero-rated. And there are subscriptions — a monthly plan that must produce an invoice on
the same day every month, forever, without ever producing two for the same period.

The hard part of the first kind is not arithmetic, it is order. The subtotal, the discounts and
the tax are not three independent numbers you add up; they are stages, and each stage feeds the
next. Tax is charged on the discounted amount, not the gross, so applying tax first overcharges
the customer and gets you a regulator's attention. An order-level coupon has to be pushed back
down to the individual lines before tax is computed, because two lines can have different rates
and "ten percent off the order" has to mean ten percent off each line's tax base too. Get the
order wrong and every number on the invoice is defensible in isolation and wrong in total.

The hard part of the second kind is time. A customer upgrades from Basic to Pro on the sixteenth
of a thirty-day month; they have paid for a full month of Basic, so they are owed a credit for
fifteen unused days and charged for fifteen days of Pro. Months have different lengths, the
thirty-first of January plus one month is a date that does not exist, and a billing job that runs
twice — because a deploy restarted it — must not bill anyone twice. The interviewer wants to see
proration expressed as a policy rather than a formula buried in a service, and idempotency
expressed as a key rather than a hope.

## Requirements

### Functional

1. Build an invoice from line items, each with a description, integer quantity, unit price and a
   category that determines its tax treatment.
2. Apply line-scoped discounts against a single line's gross, and invoice-scoped discounts against
   the running post-line-discount net.
3. Apportion every invoice-scoped discount back to the lines pro rata, so each line's tax base
   reflects it.
4. Apply tax per line, on the post-discount net, at that line's own rate.
5. Never let a discount produce a negative line or a negative invoice.
6. Record every rule's contribution as a named adjustment, so the printed invoice explains itself.
7. Enforce an invoice status machine: draft to issued to paid, with void reachable from draft and
   issued but not from paid.
8. Generate recurring invoices for each elapsed subscription period, idempotently — re-running the
   billing job for the same date issues nothing new.
9. Price a mid-cycle plan change through a pluggable proration policy, crediting the unused
   remainder of the old plan and charging the remainder of the new one.

### Non-functional

Amounts are exact integer minor units; rates are `Decimal`; the two meet in exactly one function
with an explicit rounding mode. The parts always sum to the whole — an apportioned discount is
distributed by largest remainder so no cent is created or destroyed. The billing run is safe to
re-run and safe to run concurrently with a customer-initiated plan change. All dates are real
`datetime.date` values with correct month arithmetic, and nothing reads the wall clock, so the
demo is deterministic.

### Out of scope

Payment collection, dunning and retries (that is the payment system's job), credit notes as
separate documents, multi-currency invoices and FX, tax jurisdiction determination and nexus
rules, usage-based and metered billing, revenue recognition and deferred revenue schedules, PDF
rendering, and persistence.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Money` | Exact amount as integer minor units plus currency; clamping, and no float arithmetic. |
| `LineItem` | One billable line: description, quantity, unit price, tax category. |
| `DiscountScope` | Whether a discount applies to one line or to the whole invoice. |
| `DiscountRule` | Abstract reduction; sees a line or the running net depending on scope. |
| `PercentageDiscount` | A rate off the base it is given. |
| `FixedAmountDiscount` | A fixed sum off, clamped so it cannot exceed the base. |
| `VolumeDiscount` | Line-scoped rate that applies only above a quantity threshold. |
| `TaxRule` | Abstract per-line tax rate, charged on the post-discount net. |
| `FlatRateTax` | One rate for every line. |
| `CategoryRateTax` | Rate per product category with a default. |
| `ReverseChargeTax` | Zero-rated: the buyer self-accounts for the tax. |
| `InvoiceStatus` | Draft, issued, paid, void. |
| `LineTotal` | One line fully computed: gross, discount, tax, and derived net and total. |
| `Adjustment` | A named record of what one rule contributed, at which stage. |
| `Invoice` | The document: line totals, adjustments, derived sums, and its status machine. |
| `InvoiceBuilder` | The pricing pipeline; applies the stages in one documented order. |
| `BillingPeriod` | Half-open date range with day counts and remaining-day arithmetic. |
| `Plan` | A subscription plan: id, name, per-period price. |
| `ProrationPolicy` | Abstract rule for pricing a partial period. |
| `DailyProration` | Charges the remaining days as a Decimal ratio of the period. |
| `NoProration` | Charges a full period regardless of when the change happened. |
| `Subscription` | A customer on a plan, with its current billing period. |
| `SubscriptionBiller` | Owns subscriptions, runs recurring billing idempotently, prices changes. |

The helpers `apply_rate`, `sum_money`, `apportion` and `add_months` carry the fiddly arithmetic:
Decimal-to-cents quantisation, currency-safe summation, largest-remainder distribution, and month
arithmetic that clamps 31 January plus one month to the end of February.

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two types cross this boundary and they are not interchangeable. **Amounts** are
`Money(minor: int, currency: str)` — a `float` raises rather than rounding. **Rates** are
`Decimal`. They meet in exactly one place, with the rounding mode named once, so a caller can
predict every cent on the document. The arithmetic guarantees that follow from that:

- `invoice.total == invoice.net + invoice.tax_total`, exactly, always.
- `invoice.discount_total` equals the sum of the per-line discounts, exactly. An invoice-scoped
  discount is apportioned to lines by largest remainder, so the residue lands on specific lines
  rather than vanishing or being duplicated, and the same inputs apportion the same way every run.
- Nothing on the document is ever negative as a result of a discount. A discount larger than its
  base is clamped, which means `discount_total` can legitimately be **less** than the sum of what
  the rules nominally offered.

### `add_line(item) -> InvoiceBuilder` / `with_discount(rule) -> InvoiceBuilder` / `with_tax(rule) -> InvoiceBuilder`
Fluent — each returns the builder. Registration order matters **within** a discount scope (rules
compound against the running remaining base) and not **across** scopes.
- **Caller must** keep every line in the builder's currency. **Raises** `CurrencyMismatchError`.
- **Caller must not** share a builder across threads. It is deliberately unsynchronised; it is a
  single-caller object created and consumed inside one method.
- A `LineItem` may carry a **negative** unit price — that is how a credit is expressed — but
  quantity must be positive, so the sign lives in one field.

### `build() -> Invoice`
- **Guarantees** the pricing stages run in one fixed order regardless of the order you registered
  rules in: gross, then line-scoped discounts, then invoice-scoped discounts *apportioned back to
  the lines*, then per-line tax on the post-discount net, then total. Tax is never computed on the
  gross.
- **Guarantees** every rule that fired leaves a named `Adjustment` recording its stage and its
  contribution, so the total is explainable line by line without re-running the pipeline.
- **Guarantees** each line's tax uses **that line's own rate** against **that line's own
  post-discount net** — which is why an order-level coupon reduces a zero-rated line's base and a
  standard-rated line's base independently.
- **Raises** `InvalidInvoiceError` on an invoice with no lines.

### `transition_to(status) -> None`
Draft to issued to paid; void is reachable from draft and issued and **not** from paid.
- **Raises** `InvoiceStateError` on any other move, leaving the status unchanged. "Void this paid
  invoice" is answered in code, not in a runbook — a paid invoice is corrected by a separate credit
  document, never by editing it.

### `subscribe(customer, plan, start) -> Subscription`
Opens a subscription whose first billing period is the half-open range `[start, start + 1 month)`.
Month arithmetic clamps, so 31 January plus a month is the end of February — and the anchor day
then **drifts** to that clamped day for subsequent periods. That is a documented limitation of this
contract, not an accident.

### `run_billing(as_of) -> list[Invoice]`
- **Guarantees** idempotency keyed on `(subscription, period_start)`: re-running for the same date
  returns `[]` and issues nothing. The key is derived from the data, so a retry after a partial
  failure recomputes it and finds the invoice already there.
- **Returns only what this call created**, not every invoice — use `invoices` for the full set.
- **Not atomic across subscriptions.** A crash mid-run leaves some rolled forward and some not.
  That is survivable *because* the operation is re-runnable, but invoices written before the crash
  are already visible.
- **Surprise worth naming:** it issues one invoice per *elapsed* period, so a subscription dormant
  for a year produces twelve invoices in one call.

### `change_plan(subscription_id, new_plan, effective) -> Invoice`
- **Caller must** pass an `effective` date inside the subscription's current period. **Raises**
  `ProrationError` otherwise, rather than silently prorating a nonsensical fraction.
- **Guarantees** the returned invoice is already `ISSUED` and contains the new plan's remainder as
  a charge and the old plan's unused remainder as a **negative line, not a discount** — so a coupon
  can never apply to a credit, and the credit keeps the tax treatment of what it reverses.
- **Guarantees** the subscription's plan is updated only after the invoice is successfully built.
- **Not idempotent.** Two calls issue two invoices and credit twice; dedupe upstream if the client
  may retry.

### Read-only views

`invoices` returns a snapshot tuple of everything issued so far. `gross`, `discount_total`, `net`,
`tax_total` and `total` on an `Invoice` are derived on access from its line totals rather than
cached, so they cannot disagree with the lines. `Invoice.totals` and `Invoice.adjustments` are
frozen; the only mutable thing about an issued invoice is its status.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — float amounts, tax on the total

Sum `quantity * unit_price` into a float, subtract the discount, multiply by the tax rate, `round`
to two places.

**What breaks.** Twelve widgets at 9.99 less 10% is `107.892`, and 20% VAT on that is
`21.578000000000003`. Which cent you bill depends on which rounding call ran — and Python's own
`round(2.675, 2)` returns `2.67`, because 2.675 is not 2.675 in binary. A rate like `0.0825` has no
exact binary form either. Amounts become integer minor units, rates become `Decimal`, and the two
meet in one function: `apply_rate`, whose `ROUND_HALF_UP` is stated once rather than scattered.

### V2 — exact arithmetic, ad-hoc stages

`Money` is cents, rates are `Decimal`, and the invoice still computes one gross, one discount and
one tax figure.

**What breaks.** The books line is zero-rated and the widgets are at 20%, so a single invoice-level
tax figure is simply wrong. And order is not a detail: taxing the widget line's 119.88 gross
charges 23.98 where the discounted 97.10 base owes 19.42 — a 4.56 overcharge on one line.

### V3 — one documented pipeline, remainders included

Five stages in a fixed order: gross, line discounts, invoice discounts, per-line tax, total. The
load-bearing move is that an invoice-wide coupon is *apportioned back to the lines* by largest
remainder, so each line's tax base is right and no cent is created or lost. `clamped_to` stops a
50.00 goodwill discount on a 2.00 sticker from going negative.

**What breaks.** The customer already has the PDF. A mid-cycle plan change, a wrong plan, a billing
job that ran twice — none is fixable by rebuilding the document, because the number is in their
accounts too.

### V4 — issued documents are immutable; corrections are new ones

`_LEGAL` permits DRAFT → ISSUED → PAID and voiding before payment, never PAID → VOID. A plan change
issues a *new* invoice whose credit for the unused Basic is a negative-priced line rather than a
discount, so it carries the tax treatment of what it reverses and no coupon touches it.
`run_billing` keys on `(subscription, period start)`, so a re-run issues nothing.

**What it costs.** Proration becomes a policy you can misconfigure: the identical upgrade bills
30.00 under `DailyProration` and 60.00 under `NoProration`. The `_issued` map is the only thing
between a retried job and double billing, and it grows forever. And apportionment is deterministic
without being intuitive — the odd cent lands by rule, not by anything the customer would predict.

## Design patterns

**Builder** is `InvoiceBuilder`, and it is the right pattern here for a specific reason: an
invoice has a lot of optional inputs (any number of lines, discounts and taxes) and one
non-negotiable construction order. A constructor with six arguments would let a caller assemble
the pieces and then compute them in whatever order they liked. The builder makes the order a
property of the type — `build()` is the only path to an `Invoice`, and it runs the stages in the
sequence documented in its own docstring.

**Strategy** appears three times, once per axis of variation. `DiscountRule` covers promotions,
which change constantly. `TaxRule` covers jurisdictions and product categories, which change when
you enter a new market. `ProrationPolicy` covers the commercial decision about mid-cycle changes,
which is a pricing-team choice and not an engineering one — the demo shows the same upgrade
costing 30.00 under `DailyProration` and 60.00 under `NoProration` with no other change.

**State machine** is `Invoice.transition_to` over the `_LEGAL` table, the same shape used in the
payment problem. It exists because "void a paid invoice" is a real support request and the answer
has to be no, in code, rather than in a runbook.

**Value object** is `Money`, `LineItem`, `LineTotal` and `Adjustment` — all frozen, all slotted.
`LineTotal` deliberately keeps gross, discount and tax as separate fields with net and total
derived, so the invoice can show its working. A single `amount` field would be smaller and would
make every customer dispute unanswerable.

**Memento-ish audit trail** is the `adjustments` tuple. Each rule that fired records its label,
its stage and what it contributed, which is what turns a total into an explanation.

## Key decisions and trade-offs

I chose integer minor units for amounts and `Decimal` for rates, rather than one type for both.
Amounts are genuinely discrete — an invoice line is a whole number of cents — and integers make
addition exact and free. Rates are genuinely fractional: 8.25 percent is `Decimal("0.0825")`, a
value `float` cannot hold and `int` cannot express. The interesting consequence is that the two
must meet somewhere, and I made that somewhere a single function, `apply_rate`, with the rounding
mode named once. I would use `Decimal` for amounts too if the domain had sub-cent line values —
per-API-call pricing at 0.0004 each — but then I would still quantise at the invoice boundary,
because you cannot send someone a bill for a third of a cent.

I chose to apportion invoice-level discounts back to the lines rather than subtracting them from
the total at the end. Subtracting at the end is one line of code and it is wrong whenever two
lines have different tax rates: a ten percent order discount has to reduce the twenty-percent
line's tax base and the zero-percent line's tax base proportionally, and if you only touch the
total you have charged tax on money the customer did not pay. The cost is the largest-remainder
apportionment, which is fiddly; the benefit is that the invoice is defensible line by line. I
would flip only in a single-rate jurisdiction, and even then I would not, because jurisdictions
change and this bug is silent.

I chose to model a proration credit as a negative-priced line item rather than as a discount.
They look the same on the total and they are not the same thing. A credit reverses a charge, so it
carries that charge's tax treatment and must not be reduced by a coupon; a discount is a reduction
of the current charge. Putting the credit in the discount pipeline would let `SPRING10` apply to
it, which is nonsense. The trade-off is that a line item with a negative unit price is slightly
odd, and I accept that because `LineItem` still requires a positive quantity, so the negative sign
lives in exactly one place.

I chose idempotency keyed on `(subscription_id, period_start)` over a "last billed" timestamp. A
timestamp comparison is subject to clock skew and to the retry-after-partial-failure case, where
the invoice was written but the timestamp update was not. The key is derived from the data itself,
so a re-run recomputes the same key and finds the same invoice. I would move this to a unique
index on those two columns in a database the moment there is more than one billing worker,
because the in-process dict protects one process.

I chose half-open billing periods, `[start, end)`, over inclusive ranges. It makes `days` a plain
subtraction, makes consecutive periods abut with no gap and no overlap, and removes the entire
class of off-by-one bugs that come from asking whether the last day is included. `add_months`
clamping the day is the one genuinely ugly piece — 31 January plus one month has to be 28
February, and then the period after it starts on 28 February, which drifts the anchor. A real
billing system stores the original anchor day separately and re-derives from it; that is a
sensible follow-up rather than something to hide.

## Concurrency and failure modes

The shared mutable state is the subscription set and, inside each subscription, the current
billing period. `SubscriptionBiller` guards both with an `RLock` because a scheduled billing run
and a customer clicking upgrade can genuinely happen at the same instant, and both read the period
and then advance or price against it. Without the lock, a plan change could be priced against a
period the billing run has already rolled past, producing a credit for days that were never
charged.

`InvoiceBuilder` and `Invoice` are deliberately unsynchronised. A builder is a single-caller
object and an invoice is effectively immutable apart from its status. Adding locks there would be
the "sprinkle locks everywhere" anti-pattern; the honest statement is that a builder must not be
shared between threads, and the type makes that easy to respect because it is created and consumed
inside one method.

What still breaks. The idempotency dict is process-local, so two billing workers will both issue
an invoice for the same period; that needs a unique constraint. A crash midway through
`run_billing` leaves some subscriptions rolled forward and others not — this is survivable
precisely because the operation is idempotent and re-runnable, which is the reason it was designed
that way, but the invoices already written are visible while the run is incomplete. The
`add_months` clamp drifts the billing anchor for month-end subscriptions, so a customer who signs
up on 31 January silently migrates to the 28th. And `run_billing` loops `while period.end <=
as_of`, so a subscription that was dormant for a year generates twelve invoices in one run, which
is arguably correct and definitely a surprise if you are not expecting it.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A ten-percent order-level coupon on an invoice holding one standard-rated line
> and one zero-rated line. Subtract the coupon from the total at the end and every number is
> individually defensible, the total is right, and the tax is wrong — you have charged VAT on money
> the customer never paid. The coupon has to be pushed back onto each line's tax base, by largest
> remainder, before tax is computed.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- An invoice is built from `LineItem` objects with a category and a status enum, not a list of
  dicts and a `paid` boolean; amounts are integer minor units and rates are `Decimal`, never
  `float` — a float tax rate is an automatic fail, because the drift shows up as a tax filing that
  does not tie out to the invoices.
- Discounts are applied before tax.

### Senior — expected

- Order is a property of the type, not a convention: there is one path to a built invoice and it
  runs gross, line discount, apportioned invoice discount, tax, total.
- Invoice-level discounts are apportioned back to lines so each line's tax base is right, and the
  apportioned parts sum back to exactly the discount applied.
- Rounding happens once, where a `Decimal` rate becomes cents — not at every stage, where the
  errors compound.
- Recurring billing is idempotent on `(subscription, period)`, not on "did the job run today",
  because the job can fail halfway.

### Staff — differentiators

- Separates a proration credit from a discount and can say why they are not the same object: a
  credit reverses a charge and inherits its tax treatment, a discount reduces the current charge
  and stacks with coupons.
- Notices that `add_months` clamping drifts the billing anchor for month-end subscribers, and
  proposes keeping the original anchor day rather than deriving each period from the last one.
- Names half-open `[start, end)` periods as the thing that kills the off-by-one class outright, and
  flags that many jurisdictions require gapless invoice numbers — which an in-process counter
  cannot promise.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Computing tax on the gross. It is the single most common error in this problem and it is
invisible in a test with no discounts.

Subtracting an order-level discount from the total instead of apportioning it. Correct total, wrong
tax, and wrong in a way that only shows up when two lines have different rates.

Rounding at every step. Rounding the line discount, then the line net, then the tax, then the
total compounds error; the rule is to keep exact values and quantise once, at the point where a
rate becomes cents.

Using `float` for a tax rate. `0.1 + 0.2` is the usual illustration, but the practical version is
that a 7.25 percent rate stored as a float multiplied across a thousand invoices drifts, and the
tax filing does not tie out to the invoices.

Doing month arithmetic with `timedelta(days=30)`. Months are not thirty days; a subscription that
bills every thirty days drifts through the calendar and produces thirteen invoices some years.

Treating a proration credit as a discount. It gets stacked with coupons and taxed wrongly.

Making the recurring job idempotent by checking "did I run today". The job can partially fail; the
guard belongs on the unit of work — a subscription's period — not on the run.

## Follow-up questions

1. **How do you stop the billing anchor from drifting for month-end subscriptions?** Store the
   original anchor day on the subscription and derive each period from it rather than from the
   previous period's end, clamping only for display. Then 31 January, 28 February, 31 March.
2. **How would you add usage-based billing?** Usage becomes a `LineItem` whose quantity is read
   from a metering store at period close. The pipeline is unchanged; what is new is the metering
   boundary and the question of what happens to usage recorded after the invoice was cut.
3. **How do you issue a credit note against an already-paid invoice?** Create a separate document
   that references the original and contains negative lines, rather than editing the original. The
   same append-only discipline a ledger uses, and for the same reason.
4. **What if discounts should stack in a specific order, or not stack at all?** Give
   `DiscountRule` a priority and a stackable flag and sort by priority inside each scope. The
   pipeline already applies rules sequentially against a running base, so exclusivity is a filter
   step rather than a rewrite.
5. **How would you support tax-inclusive pricing?** Prices then contain the tax, so the net is
   derived by dividing by `1 + rate` and the tax is the remainder. That is a second `TaxRule`
   behaviour rather than a rate, so I would split the interface into `rate_for` plus an
   inclusive/exclusive mode and compute the base accordingly.
6. **How do you handle a customer who upgrades and downgrades three times in one month?** Each
   change issues a prorated invoice against the current period, and they compose correctly because
   each credits only what the previous change charged. The product question is whether to invoice
   each change immediately or accumulate them into the next cycle; the second is
   `change_plan` returning a draft invoice that the billing run merges.
7. **Where does the invoice number come from at scale?** A per-tenant, per-year monotonic sequence
   with no gaps, which usually means a database sequence or a dedicated allocator, because many
   jurisdictions require invoice numbers to be gapless.
8. **How do you test that the pipeline order is right?** Property tests: for any set of lines and
   rules, the sum of line nets equals the invoice net, the sum of apportioned discounts equals the
   discount that was applied, and tax equals the sum of per-line tax on post-discount bases.

## Complexity

`InvoiceBuilder.build` is O(L · (D + T)) for L lines, D discount rules and T tax rules — every
rule visits every line once — plus O(L log L) per invoice-scoped discount for the largest-remainder
sort in `apportion`. In practice L, D and T are all small. `Invoice`'s derived totals are O(L) and
recomputed on access rather than cached, which is a deliberate choice while L is tiny.
`run_billing` is O(S · P) for S subscriptions and P elapsed periods each, with an O(1) idempotency
check per period. `change_plan` is O(1). `add_months` and every `BillingPeriod` operation are O(1).
Space is O(I · L) for retained invoices plus O(S) subscriptions plus O(I) idempotency keys.

## Run it

```bash
python3 problems/invoice-billing/solution.py
```

The demo builds a three-line invoice with a line-scoped bulk discount and an order-level coupon,
prints each stage's contribution, and shows the zero-rated line paying no tax while the standard
line is taxed on its post-discount net — alongside what taxing before the discount would have
charged instead. It then clamps a 50.00 goodwill discount against a 2.00 order, runs three months
of recurring subscription billing and proves a repeated run issues nothing, prorates a mid-cycle
upgrade into a 45.00 charge and a 15.00 credit, shows the same upgrade costing double under
`NoProration`, and finishes by refusing to void a paid invoice and refusing to prorate a date
outside its period.
