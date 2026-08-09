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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
