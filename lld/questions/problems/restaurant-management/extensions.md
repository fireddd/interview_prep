# Extensions — Restaurant Management

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Anti-fragmentation seating *(SDE-1)*

**Ask.** The floor keeps fragmenting. The host seats a party of four on T3, the bridge table in
the middle of the main room, and every eight-seat combination in the house dies with it — T3+T4,
T1+T2+T3 and T2+T3+T4 all contained T3. Seat that same four on T4 instead and the waste is
identical, the table count is identical, but the party of eight at 19:30 can still be seated.
Teach the house to break ties in favour of the floor it leaves behind.

**Requirements.**
1. When two combinations are equally good by the current ranker's primary criterion, prefer the
   one that leaves the largest connected group still formable.
2. The preservation term must be a tie-break only. Waste (or zone, depending on the inner ranker)
   still wins outright — a two-top must never be pushed onto a six-top to protect a combination.
3. Cap the protected size at the largest party the house actually wants to seat, so the ranker
   does not chase capacity it will never sell.
4. It must decorate *any* `CombinationRanker`, keeping that ranker's own primary criterion first.

**Contract delta.** None. Every method behaves exactly as documented; the same party simply lands
on a different table. That is the tell that the seam was in the right place.

**Why this tier.** Which of the feasible combinations you take *is* the floor-management opinion
that `CombinationRanker` exists to carry, so this is a ranker and nothing else — zero changes to
`SeatingService` or `FloorPlan`.

Solution: [`extension_1_anti_fragmentation.py`](extension_1_anti_fragmentation.py)

## Extension 2 — Kitchen capacity as a second resource *(Senior)*

**Ask.** A table is only half of a cover; the other half is a burner and a pass. The line
saturates long before the dining room does — seven tables can sit empty while the kitchen is
three tickets deep and physically cannot fire another entree for fifteen minutes. Seating must
now clear *two* resources, and a party that the floor can seat but the kitchen cannot cook for
must be refused cleanly.

**Requirements.**
1. Model the kitchen as a bucketed load board: `covers_per_bucket` covers per 15-minute ticket
   bucket. A party loads only the buckets its *fire window* touches — the first half hour of the
   seating, when the orders land — not the whole turn. That asymmetry is why kitchen load cannot
   be folded into `TableSchedule`.
2. `hold` must commit both resources or neither. No caller, on any thread, may observe a state
   where the tables are taken and the kitchen is not, or vice versa.
3. Every release path — `cancel`, hold expiry — must return both resources.
4. `quote_wait` must account for both. A quote that only checks the floor is a lie.
5. Find and fix the ordering bug the second resource introduces into `seat_next_walk_in`.

**Contract delta.** `hold` gains a new failure mode, `KitchenSaturatedError` — a sibling of
`SlotUnavailableError`, not a replacement, so callers catching `RestaurantError` are unaffected
and callers catching `SlotUnavailableError` specifically must widen. `quote_wait` keeps its
signature but "seatable" now means floor-free *and* line-clear, so quotes get longer (not wrong),
and its search becomes bounded by a `quote_horizon` because kitchen relief lands on bucket
boundaries, an infinite set.

**Why this tier.** It forces the atomicity question. The interesting answer is that no two-phase
commit is needed: `_floor_lock` is a single coarse `RLock` over the whole floor, so putting the
kitchen *under that same lock* makes a compensating cancel invisible and the pair commit as one.
Adding a second lock would reintroduce exactly the ordering problem the base design avoided. The
`seat_next_walk_in` bug is the payoff — it pops the head of the queue and *then* calls `hold`,
which was safe only while its pre-check covered every reason `hold` could fail.

Solution: [`extension_2_kitchen_capacity.py`](extension_2_kitchen_capacity.py)

## Extension 3 — What the house actually promises *(Staff)*

**Ask.** The host stand reads `quote_wait` out loud to the guest. Decide whether it should. Then
decide what number the house quotes, what it guarantees, what happens when a table overruns past
a guest's quoted time, and what the guest gets when the guarantee breaks.

**Requirements.**
1. Separate the number used for planning from the number spoken to a guest, and size the gap
   between them from *measured* overruns rather than a typed-in fudge factor.
2. State a confidence level to the guest as a number. A guarantee without a miss rate is not a
   contract.
3. Add a way to observe an overrun *while it is happening*, not only at `complete`, and make the
   floor's schedule — and therefore every downstream quote — reflect it immediately.
4. When a promise is missed, record the breach permanently, issue a remedy by rule rather than on
   complaint, and only then issue a fresh promise. A promise is never edited in place.
5. Feed every breach back so the padding grows. Demonstrate the boundary: name a slip size that
   is inside the contract and one that is outside it, and assert both.

**Contract delta.** `quote_wait` keeps its exact old semantics and gains a documented
prohibition — planning only, never spoken. A new guest-facing `PromisingHost.promise(...)`
returns a `Promise` carrying `expected`, `promised`, `deadline` and `confidence`, with
`promised >= expected` always. A new verb `note_still_seated(res_id, now)` makes lingering
observable and moves the schedule. And a new obligation lands on the house: `reconcile(now)` must
be called or breaches go unremedied — the guarantee is only as good as the polling.

**The tension.** `quote_wait` is documented as "the earliest instant a legal combination is free
for the whole predicted turn". Every word is true and the number is *exact* — an exact answer
computed from a **guess**. Turn length comes from `TurnTimeEstimator`, and `AdaptiveTurnTime` is
an EWMA: a smoothed average, under the truth roughly half the time. The base class already
concedes overruns are normal — that is what `TableSchedule.resize` is for — yet it plans as
though they are not and hands the host a number that reads to a guest as a commitment. Speaking
it converts a point estimate into a promise you break half the time. That is the whole bug, and
none of it is a coding error.

*Resolution.* Three quantities, deliberately separated: **expected** (`quote_wait`, unchanged,
internal, never spoken), **promised** (`expected` plus the empirical 90th-percentile overrun,
rounded to five minutes — the only number the guest hears and the only one the house is bound
to), and **confidence** (0.9, quoted explicitly). Rejected: guaranteeing `expected` and comping
every miss, which makes the house's costs a direct function of estimator error, the one quantity
it cannot control. Also rejected: quoting a range, which is not a promise but a refusal to make
one — the guest anchors on the low end anyway. The resulting guarantee is honestly statistical,
not absolute: the pad covers slips up to its own size and nothing beyond, and what the system
offers is convergence rather than correctness — every breach widens the pad until the observed
miss rate falls under `1 - coverage`.

Solution: [`extension_3_wait_promises.py`](extension_3_wait_promises.py)
