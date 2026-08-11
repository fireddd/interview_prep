# Extensions — Invoice & Billing

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Amounts are integer minor
units and rates are `Decimal`, and they meet in exactly one quantisation** — `apply_rate`, rounding
`ROUND_HALF_UP`, once. And **`total == net + tax_total`, exactly, always**, which is checkable in
one line and is the first assertion in all three files.

## Extension 1 — A relief certificate, a capped coupon and a promotion window *(SDE-1)*

**Ask.** The buyer files an exemption certificate for protective equipment: zero-rated, everything
else unchanged. Sales want "10% off, up to 50.00". Marketing want SPRING10 to fire only in April.
Add all three without touching the core.

**Requirements.**
1. The exemption composes with whatever rate table the jurisdiction already uses — it must not fork
   `CategoryRateTax` into a second copy with some zeroes in it.
2. The cap reuses `Money.clamped_to` rather than inventing a second rounding rule.
3. The promotion window takes the issue date as an argument. Nothing reads the wall clock.
4. Zero core changes: no new stage, no new field on `LineItem`, no edit to `InvoiceBuilder`.

**Contract delta.** None. `ExemptionTax` is a `TaxRule`, `CappedPercentageDiscount` and
`WindowedDiscount` are `DiscountRule`s, and all three enter through `with_tax` / `with_discount`
like every built-in. Stage order, apportionment, clamping and `total == net + tax_total` are
untouched. One documented behaviour does the work quietly: a rule that computes a non-positive cut
leaves no `Adjustment`, so a promotion outside its window is invisible on the printed document
rather than showing as a zero line.

**Why this tier.** Two of the three new rules are decorators over rules that already exist, which is
the seam paying off — a relief is not a new tax hierarchy and a promotion window is not a new
discount hierarchy. The demo's 10%-capped-at-50.00 coupon lands on three lines with grosses of
1000.00, 60.00 and 1.00-ish, and `apportion` splits the 50.00 as 43.10 / 2.59 / 4.31: the odd cent
goes to a specific line by largest remainder, and taxing each line's own post-discount net then
gives 191.38 rather than the 200.00 a naive "discount the total at the end" would have charged.

What you notice on the way is the shape of the seam's limit. `TaxRule.rate_for` returns a *rate*,
so anything that is genuinely a rate composes freely — but a per-unit excise duty (0.05 per litre,
regardless of price) has no rate to return, and the only way to express it here is a fake rate
derived by dividing by the net, which breaks the moment the net is zero. That is not a bug in this
extension; it is the seam telling you where its next version has to go.

Solution: [`extension_1_relief_rules.py`](extension_1_relief_rules.py)

## Extension 2 — Credit notes and partial payments *(Senior)*

**Ask.** The customer pays 500.00 against a 1144.79 invoice, then returns one of two server racks
and one of three patch cables, then pays the rest, then cancels the contract entirely. An invoice
that has been sent can never be edited. Model everything that happens *after* issue.

**Requirements.**
1. A correction is a **new document** — separately numbered, referencing the original, carrying
   negative lines — never a mutation of the original's totals.
2. Partial credits must reverse the original **to the cent**. Credit one of three units, then the
   other two, and the three credits must sum to exactly the line's issued gross, discount and tax.
3. Payments are idempotent on the bank's reference, and over-application is refused.
4. Status still means payment: clearing the balance drives `ISSUED -> PAID`.

**Contract delta.** All additive. `register(invoice)` accepts only an `ISSUED` invoice and raises
`LedgerError` otherwise. `apply_payment(number, reference, amount)` is idempotent on `reference` —
a retry returns the original `Receipt` and moves nothing; the same reference with different details
raises `PaymentError`, as does a payment exceeding the balance. `credit(number, {index: qty},
reason)` returns a `CreditNote` whose `document` is an already-`ISSUED` `Invoice` with negative
lines, and raises `CreditNoteError` on an unknown line or an over-credit. `balance(number)` may go
**negative**, which is a refund owed and is exposed as `refund_due(number)`.

**Why this tier.** The new state has to interact with two invariants that already exist and were
written to be inflexible, and neither of them bends.

The first is the rounding. A credit note for one of three units cannot recompute tax from a rate:
the invoice's tax was quantised once, at issue, and re-deriving 1/3 of it would leave a cent
stranded or invent one. So each line is cut into per-unit slices *by the same `apportion` the
builder uses*, once, at register time, and each credit note consumes the next slices in order. The
demo's cable line carries a 1.00 discount over three units — 0.34 / 0.33 / 0.33 — and the extra
minor unit lands on the first unit deterministically, not on whichever credit note support happened
to cut first. Full reversal then falls out as an assertion rather than a hope: two credit notes
totalling -1144.79 against an invoice of 1144.79, and per line, per component, exact.

The second is the status machine, and this is where the tier is decided. Crediting a **paid**
invoice does not un-pay it. `PAID` is terminal by design, and the temptation is to add
`PAID -> VOID` so the books "close". That is wrong twice: void means the document should never have
existed, whereas a credit note means it existed and was later reversed — different audit trails,
different tax filings — and the money did move, so the customer is owed a refund rather than owed
nothing. The resolution is to stop conflating the two axes: **status tracks payment, balance tracks
money.** A fully credited, fully paid invoice stays `PAID` with a balance of -601.20 and a refund
due of exactly what was paid. The demo asserts that and then asserts the invoice still refuses to be
voided.

A smaller decision worth naming: a credit note that clears the balance of an *unpaid* invoice does
not mark it `PAID` either, for the same reason — nothing was paid. `settled()` answers "is anything
outstanding", which is a different question from "did the customer pay", and the ledger keeps both.

Solution: [`extension_2_credit_notes.py`](extension_2_credit_notes.py)

## Extension 3 — What is frozen at issue, and what is looked up live? *(Staff)*

**Ask.** A tax authority asks for INV-2026-0001 in 2033. Since it was issued, VAT went from 20% to
23%, protective equipment became zero-rated, the company was acquired and renamed and moved, the
support address changed, and a credit note was raised against it. Reproduce the document.

**Requirements.**
1. Draw the line between frozen and live explicitly, and make it executable rather than a docstring.
2. A late invoice for an old supply must be taxed by the **supply** date, not by today.
3. Make an undetected change in the reproduced numbers impossible, including a change in the
   *rounding rule* that leaves every stored field intact.

**The tension.** The core contract says the derived totals are "derived on access from its line
totals rather than cached, so they cannot disagree with the lines". That is exactly right for a
live document, and it is precisely the problem for a legal one: it means every reprint is computed
by *today's code*. `apply_rate`'s `ROUND_HALF_UP` is a module constant; change it in 2029 for some
perfectly good reason and every historical invoice silently reprints with different money. The
document that goes to the auditor is a function of the current build, and nothing in the type system
says otherwise.

Three answers exist. **Cache the totals on the invoice at issue** — which directly contradicts the
contract's reason for deriving them, and buys a document whose printed total can disagree with its
own lines with no way to tell which is right. **Reconstruct from the rules** — store which
`TaxRule` objects were used and re-run them, which fails because a rule is *code*: the class may
have been edited, renamed, or deleted, and a `CategoryRateTax` whose rate table was corrected in
place reconstructs the wrong number while looking perfectly healthy. Or **freeze the resolved
values and audit the recomputation**.

The third is the one that survives, and the reason is worth saying out loud: the other two both try
to pick a single source of truth, and the honest position is that there are two and they must be
*checked against each other*. So the archive freezes the resolved per-line `Decimal` rate (a value,
never the rule object), every per-line integer of gross, discount and tax, the seller's legal
identity as it stood that day, the regime id, the supply date, and a sha256 seal over all of it —
and `verify()` re-derives the tax from the frozen rate and the current `apply_rate`, compares it to
the frozen integer, compares the document's own lines to the frozen integers, and re-seals. The
contract's "derived, never cached" property is kept intact and promoted from a convenience into an
audited invariant: recomputation is still how the number is produced, but disagreeing with the
issued document is now a `LegalReproductionError` instead of a quiet correction.

**Frozen at issue.** Number, issue date, supply date, currency, seller legal name / address / tax
id, regime id, per-line resolved rate, per-line gross, discount and tax, the declared rounding mode,
and an executable *signature* of that rounding mode.

**Looked up live.** The regime and seller identity for a *new* document — resolved `as_of` the
supply date, which is why a late invoice issued in April 2027 for a November 2026 supply still
totals 1188.00 under the 2024 regime while a genuine 2027 order totals 1197.00. And, on a reprint:
the duplicate banner, today's support and remittance details, and cross-references to later
documents. That last one is the clean case for "live" — a credit note raised in 2027 could not
possibly have been frozen into a 2026 document, and the demo asserts its reference appears in the
live block and nowhere in the frozen one.

Two instruments, because the failure modes are not alike. Tampering — and `Invoice` is a plain
dataclass, so `record.document.totals = keep[:1]` is legal Python — is caught by comparing the
document to the frozen integers and by the seal. A **rounding change** is not: no field is missing,
no total is edited, the stored data is pristine and the recomputation just happens to produce a
different cent. So rounding is caught by *probing* it — `apply_rate(Money(1), Decimal("0.5"))` is 1
under half-up and 0 under bankers', so a three-probe signature is frozen onto every document, and a
build that rounds differently makes every archived invoice refuse to reprint rather than reprint
wrongly.

Finally, `EffectiveDated` has an `as_of(date)` and deliberately **no** `current()`. The one method
that would let a caller price a 2026 supply at a 2027 rate is simply absent from the type, which is
the same move `InvoiceBuilder` makes with stage order: make the wrong thing unsayable rather than
documented. The unresolved edge is the invoice number — per-year and gapless here only because one
process owns the counter, and many jurisdictions require gaplessness, so at scale it belongs in a
database sequence and not in `itertools.count`.

Solution: [`extension_3_frozen_at_issue.py`](extension_3_frozen_at_issue.py)
