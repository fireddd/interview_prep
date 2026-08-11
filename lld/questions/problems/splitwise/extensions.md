# Extensions — Splitwise

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Every one of these must preserve the guarantee the client contract leads with:
`sum(balances().values()) == 0`, exactly, after every operation.

## Extension 1 — Itemised restaurant bills *(SDE-1)*

**Ask.** Six people, one bill. Ana had the steak, Bo had a salad, and the tax and tip apply to the
whole table. Splitting equally is wrong and splitting by exact amounts ignores that tax and tip
still have to land somewhere.

**Requirements.**
1. Each line item is attributed to the people who consumed it.
2. Tax and tip are apportioned in proportion to each person's item subtotal.
3. The parts sum to the bill exactly — no cent created or lost.

**Contract delta.** None. A new `SplitStrategy` alongside equal, exact, percentage and share.

**Why this tier.** `SplitStrategy` is already the seam, and `allocate` already solves the
residue problem. This is assembling two existing pieces correctly.

Solution: [`extension_1_itemised_split.py`](extension_1_itemised_split.py)

## Extension 2 — Voiding and amending an expense *(Senior)*

**Ask.** Someone fat-fingers 500 instead of 50, and three more expenses land before anyone
notices. The log is append-only, so the correction has to be an entry, not an edit.

**Requirements.**
1. Void an expense by appending a reversal, never by mutating or deleting history.
2. Amend = void plus re-add, and the two must be linked so the audit trail reads as one action.
3. A reversal is itself un-voidable — you cannot void a void.
4. Balances after a void equal balances had the expense never been added.

**Contract delta.** `history()` grows entries that reference earlier ones; balances are unchanged
in meaning.

**Why this tier.** Append-only correction is a lifecycle with its own invariants, and requirement 3
is the one that bites: without it, repeated voiding double-credits and the zero-sum guarantee
survives while the numbers become nonsense.

Solution: [`extension_2_void_amend.py`](extension_2_void_amend.py)

## Extension 3 — Multi-currency groups *(Staff)*

**Ask.** The trip is Lisbon. Dinners in EUR, the hire car in USD, and everyone wants to see one
number in their own currency.

**Requirements.**
1. Expenses may be recorded in any currency.
2. Balances stay exact and zero-sum.
3. Members can see a single-currency view at a supplied rate.
4. Settlement semantics across currencies must be stated, not implied.

**The tension.** Per-currency balances each sum to zero, so `sum(rate × balance)` is
mathematically still zero — but you cannot pay a fractional cent. Round each member's converted
balance independently and the residues stop cancelling: EUR balances of +667/−333/−334 at 1.08
become +720.36/−359.64/−360.72, which round to +720/−360/−361 and sum to **−1**. A cent has been
invented and the ledger no longer balances.

The resolution is to stop pretending there is one ledger. Per-currency books are authoritative and
exact; the converted single-currency figure is a **report**, balanced by the same
largest-remainder rule the base solution already uses for splitting, and labelled with the rate it
used. Settlement stays inside a currency, because the rate on the day you actually pay is a fact
about the world rather than about the group — baking a guess into an append-only log makes it
permanently unauditable.

Solution: [`extension_3_multi_currency.py`](extension_3_multi_currency.py)
