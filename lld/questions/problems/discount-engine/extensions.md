# Extensions — Discount Engine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Bundle pricing *(SDE-1)*

**Ask.** Merchandising wants meal deals: "any bag of beans + any mug + two croissants for 30.00".
It is not a percentage, not a flat amount off, and not buy-X-get-Y — the *bundle* has a price, and
the discount is whatever the components would have cost minus that price, once for every complete
bundle the cart can form. A cart with two bags of beans, four mugs and six croissants forms two
bundles.

**Requirements.**
1. A `BundlePrice` promotion configured with components (SKU + units per bundle) and a bundle price.
2. Count complete bundles across the cart; a missing component means no bundle and a readable skip.
3. The saving is apportioned across the component lines by the list value each contributes, so
   `refund_for` still returns the discounted share when one croissant comes back.
4. It must stack, cap and refund like every other rule with no engine change: register it and the
   existing pipeline ranks it, lets `StackingPolicy` judge it, clamps it per line and against
   `DiscountCap`.

**Contract delta.** None. Every guarantee in `## Client contract` holds unchanged — per-line splits
still sum exactly to `discount_total`, the cap still scales rather than drops, the skip trail still
explains a bundle that could not be formed.

**Why this tier.** `Promotion.compute(cart, base) -> list[Money]` is already the seam. If writing
this forces a `bundle` branch inside `quote`, the Strategy seam was not being used.

Solution: [`extension_1_bundle_price.py`](extension_1_bundle_price.py)

## Extension 2 — Funded campaigns *(Senior)*

**Ask.** Finance funds "20% off, up to 100.00 of give-away **in total**". Not per cart — across
every cart, every till, until the money runs out. When only 4.00 of the campaign is left, the
correct discount on the next cart is 4.00, and the customer after that gets nothing and must be
told why.

**Requirements.**
1. A `CampaignBudget` pool per promotion where `funded = spent + held + available` holds to the
   cent under concurrency.
2. Pricing is not spending. A checkout takes a **hold**; the order placement captures it, and an
   abandoned cart's hold **expires** and returns the money to the pool.
3. The award must never exceed what was reserved. Because the award *depends* on the grant, a
   single price-then-reserve pass is wrong — the grant has to feed back into pricing.
4. A partially funded award is scaled, not dropped, and its per-line split still sums exactly to
   the amount.
5. An exhausted campaign must stop *ranking* as if it were funded, or `BestOfferOnly` picks an
   offer that cannot pay.
6. Decide and state a starvation policy for the customer who arrives when the pool is nearly dry.

**Contract delta.** `quote(cart)` is no longer a pure function of (cart, snapshot, clock) — it now
also reads the pools, and it reserves nothing, so its answer can already be stale. A new mutating
`checkout(cart) -> Reservation` holds the funds and must be captured or left to lapse. New skip
reason: `"campaign budget exhausted (<spent> of <funded> spent)"` — the base engine's
`"no qualifying items"` would be a lie, and the skip trail is part of the contract.

**Why this tier.** It adds shared mutable state with a lifecycle (hold → capture, or hold → expire)
that must hold under concurrent tills, and it makes the reader confront ordering: you cannot know
the price until you know the grant, and you cannot ask for the grant until you know the price.

Solution: [`extension_2_campaign_budget.py`](extension_2_campaign_budget.py)

## Extension 3 — Versioned rule sets *(Staff)*

**Ask.** A chargeback lands three years after the order. The card network wants to know why the
customer was charged 84.40 and which promotions produced it. Re-price that historical order today,
to the identical cent and the identical award trail, on a catalogue that has since had four
releases, a retired coupon and a different cap.

**Requirements.**
1. An append-only `VersionedCatalog`: every change publishes a numbered, immutable `CatalogVersion`
   with a content fingerprint. Nothing is edited in place; `retire` becomes "publish without it".
2. A `Receipt` records the addresses of the inputs — version, fingerprint, the clock reading, and
   any state outside the cart — alongside the figures it must reproduce.
3. `reprice(receipt)` returns a `Quote` identical in total, per-line splits and award trail;
   `verify(receipt)` says so.
4. Decide what happens when an input cannot be named: a rule holding a lambda, a truncated history,
   a receipt whose external ceiling was never captured. Each must fail loudly, not re-price against
   something plausible.

**Contract delta.** `quote(cart)` is replaced by `price(cart, order_id, environment=...) ->
Receipt`; `register`/`retire` are replaced by `publish(...)`. The cap and the stacking policy move
out of the engine constructor and into the version — they are pricing inputs, and leaving them
outside the versioned data would let a cap change silently break every prior order while every
fingerprint stayed valid. `Quote` itself is unchanged.

**The tension.** The base contract deliberately refuses this: *"Re-quoting the same cart five
minutes later may legitimately price differently because a window closed. Never re-derive at
capture."* That sentence is right, and the extension does not repeal it. But the same section calls
`quote` *a pure function of the cart, the snapshot and the clock reading* — and a pure function is
reproducible exactly when you can name its inputs. The base engine cannot: the snapshot is whatever
was in a mutable dict, and the clock reading is discarded. So the resolution is not to freeze the
output harder; it is to make the inputs addressable and record their addresses.

The honest limit falls out of that, and is enforced at publish time rather than discovered at
replay time: reproducibility is promised only for rules that are pure functions of `(cart, base)`.
Extension 2's funded campaign is the counterexample — its award depended on how much budget was
left at that instant, which no version can contain — so that ceiling must be captured on the
receipt as `environment`, and a rule whose fields cannot be canonically rendered is refused at
`publish`. A fingerprint that cannot see a field is a fingerprint that lies. The fingerprint is
deliberately conservative in one direction: `Decimal("0.20")` and `Decimal("0.2")` price identically
but hash differently, because a false *difference* costs one redundant version row while a false
*sameness* would let two rule sets share an address and make history silently wrong.

**The new guarantee.** An archived receipt re-prices exactly, for as long as the catalogue rows
survive. Not promised: that today's price for that cart matches, or that a receipt whose
environment was never captured can be replayed at all — that case raises.

Solution: [`extension_3_versioned_catalog.py`](extension_3_versioned_catalog.py)
