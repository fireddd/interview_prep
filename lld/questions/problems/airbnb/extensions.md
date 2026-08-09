# Extensions — Airbnb

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Host-set per-date rates *(SDE-1)*

**Ask.** Hosts keep emailing support to ask why they cannot charge more for the night of the city
marathon. Let a host set a price on individual dates for their own listing; every other night keeps
whatever the current pricing rule produces. The weekly and monthly discounts must still apply on
top of the resulting total.

**Requirements.**
1. A host can set, clear and overwrite a rate for one `(listing, night)` pair, or for a whole range.
2. Nights the host has not touched keep the existing behaviour, including the weekend surge.
3. The length-of-stay discount still applies to the resulting total.
4. Overrides are per listing — setting a rate on one listing must not move another listing's price.
5. A rate edited after a booking is taken does not re-price that booking.

**Contract delta.** None. `quote` still returns cents and still mutates nothing; `hold` still
stamps the quote on the booking at hold time.

**Why this tier.** `PricingPolicy` is the seam and it is already decorator-shaped
(`LengthOfStayDiscountPricing` proves it), so this is one new policy class and zero edits to the
calendar, the service or the search path.

Solution: [`extension_1_calendar_rates.py`](extension_1_calendar_rates.py)

## Extension 2 — Listings with several identical units *(Senior)*

**Ask.** An aparthotel host lists "Studio, Baixa" once and owns five of them. Guests should be able
to book the same week five times over on that one listing, and the sixth should be refused.
Availability stops being a boolean over an interval and becomes a count.

**Requirements.**
1. A listing carries a unit count; a stay is bookable while fewer than that many reservations
   overlap *every night* of it.
2. Two back-to-back stays that merely touch a longer request consume one unit between them, not
   two — the number that matters is peak concurrent occupancy, not the count of overlapping rows.
3. `search`, `hold`, `confirm`, `cancel` and the TTL sweep keep working untouched.
4. Releasing a booking returns *that booking's* unit; the expiry sweep must not hand back capacity
   that was never taken.
5. Under concurrent holds on the same window, a listing with N units sells exactly N — prove it
   with threads, not with a comment.

**Contract delta.** The exclusivity guarantee now means one *unit* of the listing rather than the
whole listing. `host_calendar` can report several blocked ranges covering the same night, one per
sold unit — a visible shape change for anything rendering that snapshot.

**Why this tier.** `Listing.calendar` is a constructor field and the service touches only four
methods on it, so the substitution is free — but the counting, the release-by-owner rule and the
atomicity of check-then-reserve are all yours to get right.

Solution: [`extension_2_multi_unit.py`](extension_2_multi_unit.py)

## Extension 3 — Cancellation windows that do not pay the host twice *(Staff)*

**Ask.** Hosts want a real cancellation policy: free until seven days out, 50% inside that, nothing
inside 48 hours. Product wants the cancelled dates back on the market the instant the guest hits
cancel, because these are the best-selling dates of the year.

**Requirements.**
1. A `CancellationPolicy` seam computes what comes back at cancellation time from the business date.
2. Inventory is released immediately, before any money moves.
3. If the released nights resell, the guest gets back what those nights actually recovered, capped
   at what they forfeited for them. The host is never paid twice for one night.
4. Only a *confirmed* resale draws down the fee — a hold that expires must refund nothing.
5. `refunded + retained == paid` at every intermediate state, and a settlement reports whether it
   is final.
6. Nights that arrive unsold close the settlement at the ceiling.

**Contract delta.** `cancel(booking_id, today)` takes the business date — the injected clock is
monotonic and cannot answer "how many days before arrival is it" — and returns a `Settlement`
rather than a `Booking`. The number in it is **not final**; any UI showing "refunded X" must show
`final` alongside it. `confirm` gains a side effect: confirming a booking can refund money to a
different, already-cancelled guest.

**The tension.** "The dates return to the pool" and "the fee compensates the host for nights they
can no longer sell" are both correct and cannot both hold — if the dates resell, the host collects
twice for one night. Withholding the nights until the fee window closes preserves the fee and
destroys inventory; making the fee final keeps the code simple and double-charges the guest. The
resolution keeps immediate release absolutely and demotes the fee to a *ceiling* drawn down by
resale, which means `cancel` no longer returns a final number — that is the guarantee being
renegotiated, and it is the whole cost of the design.

Solution: [`extension_3_cancellation_refunds.py`](extension_3_cancellation_refunds.py)
