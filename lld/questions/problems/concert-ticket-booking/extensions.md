# Extensions — Concert Ticket Booking

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Presale access codes *(SDE-1)*

**Ask.** The label mails a presale code to the fan club a week before the general on-sale. On the
morning itself everybody stands in the same queue, but a fan holding a valid code should be let into
the shopping room ahead of the general public — without the fan club swallowing the entire room,
because an on-sale where no general-public fan is ever admitted is a presale wearing a disguise.

**Requirements.**
1. A fan presenting a valid code is admitted ahead of fans without one.
2. A configurable `share` caps how much of each admission round the presale may take; the general
   public gets the rest.
3. If one pool runs dry, the round backfills from the other — an empty slot helps nobody.
4. Codes can be revoked centrally when one leaks, taking effect on the next admission round.
5. An unrecognised code confers nothing; the fan is ordered as general public.
6. Priority must compose with whatever fairness rule is in force — FIFO today, seeded lottery
   tomorrow — without knowing how that rule picks.

**Contract delta.** None. `admit_next()` already promises that "who gets picked is the admission
policy's decision and callers must not assume queue order", and this is the case that sentence was
written for. A presale code does not bypass the room: an unadmitted code holder calling `hold` still
gets `NotAdmittedError`.

**Why this tier.** It drops straight into the `AdmissionPolicy` seam as a decorator. Any edit to
`WaitingRoom`, `admit_next` or `TicketExchange` means the Strategy seam was not being used.

Solution: [`extension_1_presale_codes.py`](extension_1_presale_codes.py)

## Extension 2 — A ticket limit that actually limits *(Senior)*

**Ask.** Touts are getting far more than four tickets each, and the seat map is not to blame — every
seat has exactly one owner. Two holes: the limit counts only *live holds*, so paying and re-joining
the queue resets it; and the check is a read outside the section stripes, so eight parallel requests
from one identity all see "0 held" and all pass. Make the per-fan limit mean what it says under
both concurrency and repeat visits.

**Requirements.**
1. The limit counts seats *ever purchased* plus seats *currently held*, per identity.
2. The check-and-increment is one atomic operation; N simultaneous requests from one identity can
   never collectively exceed the limit.
3. A hold that fails for any reason — not admitted, seat gone, bad seat id — releases the allowance
   it reserved.
4. A voluntary `release` and an expiry sweep both refund the allowance; a `confirm` never does.
5. The allowance must be refunded for holds that die inside `confirm`'s implicit sweep, not only
   for holds the caller explicitly releases.
6. No new deadlock: the quota lock must never be held while a section stripe is held.

**Contract delta.** `hold` still raises `TicketLimitError`, but the quantity counted changes from
"seats currently held" to "seats ever purchased + seats currently held", and the check becomes
authoritative under concurrency rather than advisory. A fan who legitimately needs a larger
allowance must be granted one; they can no longer manufacture one by paying and coming back.

**Why this tier.** New state (a per-identity counter) that must stay consistent with an existing
lifecycle across four exit paths, plus a lock-ordering decision. The eight-thread race is the
acceptance test: the base implementation passes a single-threaded test and loses this one.

Solution: [`extension_2_lifetime_limit.py`](extension_2_lifetime_limit.py)

## Extension 3 — Extending a hold when the gateway is slow *(Staff)*

**Ask.** The payment provider is taking ninety seconds tonight and fans are watching their seats
evaporate on the payment page — the shoppers who were *furthest along* are the ones being cancelled.
The war room wants a "keep my seats" button. Decide whether the system can offer one, and if so,
what it is allowed to promise afterwards.

**Requirements.**
1. `extend(hold_id) -> Hold` moves a live hold's expiry and returns the new snapshot.
2. At most once per hold, by at most a fixed bounded grant.
3. Refused when the demand ratio exceeds a configured threshold, with an error distinct from
   "your hold is already gone" — the caller's next move differs.
4. A hold already past its expiry can never be extended back to life, even if no sweep has run yet.
5. Extension must not corrupt the expiry heap or force a rewrite of `pop_expired`.
6. `Hold` values a caller already has must not mutate under them.
7. Prove under real threads that (a) eight simultaneous asks yield exactly one grant, and (b) an
   extend racing a sweep past the expiry reclaims the seat exactly once and grants nothing.

**Contract delta.** `extend` is new. `Hold.expires_at` is downgraded from "authoritative and not
extended by anything the caller does afterwards" to "authoritative for this snapshot" — the exchange
is now the authority and any cached `Hold` may be stale. The venue-side reclaim bound moves from
`ttl` to `ttl + grant_seconds`. Everything else is unchanged.

**Why this tier.** The code is thirty lines; the work is deciding what the system may still promise.

**The tension.** The client contract does not merely omit this feature, it forbids it: *"That instant
is authoritative and is not extended by anything the caller does afterwards."* That sentence is what
lets a caller cache a `Hold` and what lets the venue promise an abandoned seat comes back within a
bounded time. Two honest resolutions: keep the contract and authorise-rather-than-capture, letting
the hold die and reconciling a late success as a refund; or renegotiate. I renegotiated, narrowly.
What survives is the guarantee the *venue* depends on — automatic reclaim within a bounded time, the
bound merely moving from `ttl` to `ttl + grant` because the grant is at-most-once and fixed. What
dies is the guarantee the *caller* had, that one float was final — the cheaper of the two, and the
one whose breakage a caller can detect by re-reading the returned `Hold` rather than discover as a
silently leaked seat. The stated cost: extension is refused exactly when the queue is deepest, which
is exactly when a fan most wants it. This is a slow-gateway mitigation, not a fan feature, and the
UI should say so.

Solution: [`extension_3_hold_extension.py`](extension_3_hold_extension.py)
