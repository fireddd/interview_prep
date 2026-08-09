# Extensions — Library Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

The scarce resource is always a physical `Copy`, and every extension is really about the same
question the core asks — *who gets the next one, and how do we know?* Nothing here edits
`solution.py`; the clock is always injected, so every run is deterministic.

## Extension 1 — Grace days, a fine ceiling, and a digest *(SDE-1)*

**Ask.** The board wants a friendlier fine schedule: forgive the first couple of late days
outright, and never bill more than a fixed ceiling for one loan. Separately, overdue notices are
spamming members — send at most one message per member per run.

**Requirements.**
1. The new fine rule must work over *any* existing `FinePolicy`, not just the flat one. Forgiveness
   and harshness are two different decisions and must stay in two different objects.
2. Forgiving the per-loan bill must not quietly forgive the block threshold — a member who
   accumulates enough small charged loans still gets blocked from borrowing.
3. Notifications must not do real I/O inline; the library announces while holding its lock.
4. Zero edits to the core.

**Contract delta.** None. `Library.__init__` already takes a `FinePolicy` and `Library.subscribe`
already takes any `Notifier`. Existing call sites are unaffected, and `Loan.fine_charged` /
`Member.fines_due` keep their meaning. The only behavioural change is the number the library
charges — which is precisely the choice the Strategy seam exists to hand to the caller.

**Why this tier.** Both seams are already cut and documented; the work is recognising that the
right shape is a *wrapper* rather than a fourth sibling of `FlatDailyFinePolicy`. The one judgement
call worth having an opinion about is `block_threshold`: delegating it to the inner policy rather
than relaxing it too is the difference between "we are being kind about a late book" and "we
accidentally disabled the borrowing block".

Solution: [`extension_1_grace_fines.py`](extension_1_grace_fines.py)

## Extension 2 — Branches, and the copy that is on the road *(Senior)*

**Ask.** The library has more than one building. Copies live at a branch, patrons are served at a
branch, and a copy can be shipped between them. A copy in transit belongs to neither branch's
available count.

**Requirements.**
1. `available_at(branch, isbn)` must exclude in-transit copies from *both* branches simultaneously,
   and a copy on the road must not be lendable by anyone — including a caller who goes straight to
   `Library.borrow`.
2. Every copy of a title must be accounted for at all times: shelf-per-branch + in-transit +
   on-loan + reserved + lost must equal the catalogue count. The demo asserts this after every
   state change.
3. A copy that is on loan, already in transit, or reserved for a member cannot be shipped.
4. Counter service is lend → ship → queue, in that order, and the queue step must satisfy the
   core's existing `place_hold` precondition honestly rather than by bypassing it.

**Contract delta.** Additive. `Library`, `Catalog` and `HoldQueue` are untouched, and a program
that ignores `BranchNetwork` sees exactly the single-branch library it always had. Callers who opt
in take on three obligations: stock copies via `network.stock` (a copy with no home branch raises),
borrow via `serve`/`borrow_at` (`library.borrow` stays correct but is branch-blind), and call
`deliver` explicitly — nothing is timer-driven.

**Why this tier.** The new state is small; the collisions with existing invariants are not, and
there are three of them.

- *A copy in transit must not be lendable.* Rather than inventing a status the core cannot see,
  transit parks the copy as `CopyStatus.HELD` with `held_for="TRANSIT:<id>"`. No member has that
  id, so `_claim_copy` already refuses it and `available_count` already excludes it. The core's
  vocabulary was sufficient — the work was noticing that and speaking it.
- *`place_hold` refuses while any copy is available anywhere.* After branches, that is the right
  rule for the wrong reason. `serve` resolves it by ordering: by the time it falls through to
  `place_hold`, the remote copy has already been parked for shipping, so the precondition is met
  truthfully rather than worked around.
- *`_claim_copy` hands out the first available copy of a title, wherever it sits.* `borrow_at`
  masks foreign shelves for the duration of the call and lifts the mask in a `finally`. The mask is
  not a lie: from the counter at *south*, a copy on *north*'s shelf genuinely is not on the shelf.
  Masking only makes the core agree with the patron.

The judgement call is what an arriving copy does when holds have piled up behind the transfer that
was opened for someone else. An earmarked transfer honours its earmark and leaves the queue alone —
the requester asked *before* those holds existed, and letting shipping time cost them their place
punishes them for the van.

Solution: [`extension_2_branch_transfers.py`](extension_2_branch_transfers.py)

## Extension 3 — Hold priority, pickup expiry, and the walk-in *(Staff)*

**Ask.** Researchers should get some priority in the hold queue without standard members starving.
A hold that is never collected must not park a copy forever. And a clerk facing a patron holding a
book that has sat unclaimed on the hold shelf for two weeks needs an answer better than "no".

**Requirements.**
1. Priority must not be permanent rank, and the demo must show a standard member overtaking a
   researcher purely by waiting.
2. A reservation must have a deadline. When it lapses, the copy is re-offered to the next member in
   priority order, or goes back on the shelf if nobody is left. An abandoned hold is *dropped*, not
   re-queued.
3. No background threads and no timers. Expiry must be observable deterministically from an
   injected clock.
4. The README's hard case must still hold: without an explicit authorisation, a walk-in cannot take
   a live reservation, and a returned copy still reaches the queue before the shelf.
5. A bump that fails — the walk-in is blocked on fines, or at their loan limit — must leave nothing
   half-done.

**The tension.** The core makes three promises, and once holds can expire and humans can stand at a
desk, at most two of them survive.

- **(A) The queue is absolute.** `_promote_next_hold` — *"a returned copy belongs to the queue
  before it belongs to the shelf"* — plus `_claim_copy` refusing every `HELD` copy that is not
  yours. Together: if you are next, the copy is yours, full stop.
- **(B) No copy leaves circulation indefinitely.** The core has no pickup deadline, so a member who
  places a hold and never returns parks that copy in `HELD` forever. It is the abandoned shopping
  cart, and the README names it as the Staff-level tell.
- **(C) The person at the counter can be served.** A clerk cannot answer "the system says no"
  about a book that is physically in front of both of them and claimed by nobody who ever came.

(A) and (B) are in direct conflict — an absolute claim with no deadline *is* an indefinite claim.
(A) and (C) conflict in the window where a reservation is stale but not yet reaped.

**The resolution.** Downgrade (A) from a guarantee about *copies* to a guarantee about *offers*,
and pay for the downgrade three times.

1. **Offer, not entitlement.** The new invariant is stated plainly: *you are offered a copy in
   priority order, and it is yours if you collect it inside the shelf window.* (B) is then bought
   outright — no reservation outlives `shelf_days`. Priority itself becomes a **head start** rather
   than a rank: the tier bonus lapses after `head_start_days`, after which the queue falls back to
   placement order, so a researcher can delay a standard member but can never bury one.
2. **Sweep before decide.** Expiry is lazy and reaped at the top of every desk operation, never on
   a timer. That ordering is the whole trick: the walk-in wins exactly when the reservation has
   genuinely lapsed and never a second earlier. Without an override, `walk_in` on a live
   reservation still raises `NoCopyAvailableError`, and because `PriorityHoldQueue` substitutes
   *underneath* `return_copy` rather than racing it, the atomic promote-inside-the-lock behaviour
   the README asks for is preserved unchanged.
3. **Override as a compensated exception, not a hole.** Bumping requires a named authoriser, is
   written to an audit log, notifies the bumped member, and re-queues them with a boost that makes
   them first for the next copy — and if the walk-in turns out to be ineligible, the reservation,
   the copy status and the queue all roll back. The library trades *"never bumped"* for *"bumped at
   most once, then first in line"*, which is the only version of the rule a human at a desk can
   actually execute.

What was deliberately *not* done: making `_claim_copy` prefer whoever is physically present (that
makes the queue decorative again, which is the exact failure the README warns about), and running a
background expiry thread (that makes every test time-dependent for no gain, since expiry only ever
needs to be correct at the moment somebody asks).

**Contract delta.** Breaking, for callers who opt in, and the breaks are the point.

- `library.holds` is replaced by `PriorityHoldQueue`. `place_hold` still returns an `int`, but it
  now means *priority rank at this instant*, not arrival index, and it moves as head starts lapse.
  Code that cached a position number is wrong.
- A hold can now be **lost**. `place_hold` no longer eventually yields a copy; it yields an offer
  with a deadline, and callers must surface `shelf_days` to members or they will be blindsided.
- Returns and borrows should go through `desk.return_copy` / `desk.checkout` / `desk.walk_in`.
  Calling `library.return_copy` directly still promotes correctly — the substitution is transparent
  — but the deadline is stamped at the next reconcile rather than at the promotion.
- `walk_in` may raise `NoCopyAvailableError` while a physical copy sits on the hold shelf. That is
  not a bug to route around; it is promise (A) still doing its job.

Solution: [`extension_3_hold_expiry.py`](extension_3_hold_expiry.py)
