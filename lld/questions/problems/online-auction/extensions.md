# Extensions — Online Auction

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two facts about the core carry all three. **The increment ladder is the only thing that decides
how much a raise is worth** — `Auction` calls `minimum_increment` twice on the hot path and knows
nothing else about how the number arrives. And **the published price is a function of a private
ceiling**: the engine sets `price = previous_leader_ceiling + increment`, so every number the
auction prints is somebody's secret plus a known constant. Extension 1 lives on the first fact.
Extension 3 is about the second.

The running example throughout is the README's hard case: Alice's hidden $100.00 ceiling against
Bob's $40.00. Alice wins and pays $41.00, never her ceiling. Each extension asks a different
question about that one transaction.

## Extension 1 — Ladders that compose *(SDE-1)*

**Ask.** Three complaints from three different people, all of them about increments. Buyers say
$41.00 looks like a bug and $45.00 looks like a price. Sellers with a reserve are being walked from
$10.00 to $500.00 in fifty-cent nuisance bids, one outbid email each. And the marketplace team
wants "at least 5% and at least $5.00" without a fourth policy class. Solve all three without
touching `solution.py`.

**Requirements.**
1. `RoundedIncrement(inner, unit)` — widen each step so the resulting price lands on a clean
   multiple, without ever being *looser* than the policy it wraps.
2. `ReserveAwareIncrement(inner, reserve, coarse_step)` — coarse below the reserve, the wrapped
   ladder at or above it.
3. `CompositeIncrement(*policies)` — the strictest rule wins.
4. All three are decorators over an `IncrementPolicy`, so they stack in any order, and a
   `ReserveWatch` observer tells the seller the reserve is cleared using only the public price.

**Contract delta.** None. Purely additive: no signature changes, no weakened invariant. The price
still only rises, the leader is still never charged above their own ceiling, the leader's ceiling
is still unpublished. One caveat a client must internalise about `RoundedIncrement`: roundness is a
property of the *ladder*, not a promise about the final price. When the next rung sits above a
bidder's own maximum, `place_bid` clamps to that maximum — a ceiling somebody typed by hand cannot
be rounded, because rounding it means charging them more than they authorised. The demo asserts
that case rather than hiding it.

**Why this tier.** The seam is already there and the work is to notice how much of it there is.
`minimum_increment` is called with *the exact number the auction is about to add to* —
`minimum_increment(previous_ceiling)` when pricing a displacement, `minimum_increment(price)` when
computing `next_valid_bid()`. That single detail is what makes rounding expressible from outside
the class: the argument *is* the base, so `_round_up(base + step, unit) - base` is a pure function
of what you were handed. Miss it and you reach for a subclass of `Auction`. The reserve-aware
policy is the same observation used the other way — the switch is on the base, so the first bid to
land at or above the reserve is also the first priced by the fine ladder.

There is one trap: money and rounding. `math.ceil((base + step) / unit) * unit` routes cents
through a float and produces a ladder that is occasionally a hundredth of a cent short, which is
exactly what the module docstring in `solution.py` warns about. Integer arithmetic throughout, and
the demo checks 1,460 rungs.

Solution: [`extension_1_increment_ladders.py`](extension_1_increment_ladders.py)

## Extension 2 — A soft close that cannot be used as a weapon *(Senior)*

**Ask.** `SlidingWindowExtension` extends on *any* accepted bid inside the window, capped only by a
global count. Bob knows he cannot beat Alice's proxy — that is not a reason to stop. He drops a
minimum bid every few seconds in the closing window; each is accepted, each extends, and the lot
stays open for as long as he keeps typing, or until he has burned the global cap so that a genuine
late bidder meets a hard deadline. The incumbent can do the same by raising her own ceiling. Make
the extension a reward for competition rather than an instrument available to anyone with a
keyboard.

**Requirements.**
1. Extend only for a bid that actually **changed the leader**. A bid that moves the price without
   taking the lead buys no time; nor does the leader bidding against herself.
2. A **per-bidder budget** on top of the global cap, so two colluding accounts cannot alternate.
3. **Decaying extensions** with a floor — 60s, 30s, 15s, then 10s — so the tail converges instead
   of ambling.
4. Every decision, granted *or* refused, recorded with a reason. "Why is this lot still open" is a
   question support gets asked.
5. `ExtensionPolicy.extend` is handed a clock and a deadline. It is not told who bid. Solve that
   without widening the interface every existing policy would then have to ignore.

**Contract delta.** `solution.py` is unchanged and `Auction` still works standalone.

- **New handle.** Clients bid through `SoftCloseAuction.place_bid(bidder_id, max_amount)`, which
  returns the same `BidResult`. Reads and lifecycle calls are delegated unchanged.
- **Weakened promise.** Under `SlidingWindowExtension` a client could assume "an accepted bid in
  the window extends the auction unless the cap is hit". That is now false: a bid can be accepted,
  move the price, and buy nothing. `BidResult` never claimed otherwise — it carries `accepted`,
  `leading` and `price`, not a deadline — so a client wanting the new end reads `ends_at` or
  watches `AuctionExtended`, which was always the correct way to ask.
- **Fails closed.** A bid the policy cannot attribute gets a hard deadline. Anything placed on the
  wrapped `Auction` directly, bypassing the facade, extends nothing. A hard deadline is a safe
  default; an unattributable extension is not.
- **Locking.** The facade's gate is always taken *before* the auction's lock and never the reverse,
  so the two cannot deadlock.

**Why this tier.** The new state has to interact correctly with three existing invariants at once,
and each interaction is a place to get it wrong. The state machine: `OPEN → EXTENDED` must happen
on a granted extension and *not* on a refused one. The global cap: the ledger's grant count and the
auction's `extensions` are now two names for one fact, and they must never disagree — which is why
the policy refuses, rather than records, an extension that `Auction._maybe_extend` would discard
for not moving the deadline. And the price: none of this may let the price move backwards.

The interesting design question is how the policy learns who bid. Widening `extend()` costs every
existing policy a parameter it ignores; storing the bidder on the `Auction` means editing the file
that must not be edited. The resolution is composition — `SoftCloseAuction` arms the policy with
the bidder and the incumbent immediately before delegating — plus one observation about the core:
the auction's lock is an `RLock` and `extend` runs on the thread holding it, so the policy can ask
`auction.leader_id` for the leader *as of this bid* and get a re-entrant, race-free answer. That is
the fact the whole rule turns on, and it is free.

Worth noticing on the way: the incumbent who raises her own ceiling in the window not only gets no
extension, she raises the price against her own previous ceiling and pays for the privilege. The
base engine already did that; the demo asserts it, because a rule with a built-in deterrent is
worth more than one that needs enforcing.

Solution: [`extension_2_soft_close.py`](extension_2_soft_close.py)

## Extension 3 — What is the auction allowed to say? *(Staff)*

**Ask.** Decide what a proxy auction may reveal, to whom, and when — then implement the decision and
measure what it costs.

**Requirements.**
1. Demonstrate the leak rather than assert it: recover a bidder's exact ceiling from published
   figures, with the ladder as the only other input.
2. Publish something a live auction can still run on, that does not invert to a ceiling.
3. Give the seller — the one party with both an interest and a second account — the *poorest* view
   in the system, and defend the choice.
4. Extend the self-bidding rule from "the seller's user id" to "anyone the risk team has tied to
   the seller".
5. State what the resolution does **not** fix, and quantify what it charges honest bidders.

**Contract delta.** `solution.py` is untouched; `Auction` alone behaves exactly as before. Clients
opting into `SealedAuction` accept a strictly narrower contract:

- `place_bid` returns `SealedBidResult`, not `BidResult`. **`price` is gone.** Migration: `leading`
  for the verdict, `ask` for what to bid next, `view(...)` for a band, `close()` for the exact
  number.
- `view(audience, viewer_id=...)` replaces `snapshot()` as the read path and returns different
  things to different audiences. Every optional field being `None` means "you are not entitled to
  this", never "unknown". `Audience.AUDITOR` is unrestricted, and exists so that compliance is
  never the reason to widen anyone else's view.
- `SelfBiddingError` is now raised for linked accounts as well as for `seller_id`.
- The wrapped `Auction` is deliberately **not** exposed. Handing it out hands out the exact price
  and every promise above with it. Observers register through `subscribe_confidential`, documented
  as trusted in-house code, because an observer is a hole in all of it.

**The tension.** `solution.py` states its privacy promise twice — "the leader's own ceiling is
never revealed or fully spent", and, on `OutbidNotifier`, "that is the one number an auction must
never leak". Both are true about the *leader*. Neither is true about anybody else, and the leader's
turn to be somebody else comes on the next bid.

The engine computes `price = previous_leader_ceiling + increment`. The price is public. The ladder
is public. So the published price is an *invertible function of a private ceiling*: solve
`m + increment(m) = price` and the solution set has one element. The README's own example publishes
$41.00, which is Bob's $40.00 plus a known $1.00 — no attack required, that is the ordinary path
every auction takes. And a seller with a second account extracts Alice's number in one bid: bid
absurdly high, watch the price land on $102.50, subtract the $2.50 band step. `SelfBiddingError`
compares one string; it has never heard of the seller's cousin.

This is not a bug in an otherwise sound design. It is the mechanism working as specified, and it
undermines the mechanism's own justification. Proxy bidding is worth having because bidding your
true value is safe — you will not be charged it. That is only true while ceilings are secret, and
the system's public output is what breaks the secrecy. Price discovery requires publishing a price;
the price *is* the private information.

**The resolution.** You cannot publish an exact second price and keep ceilings secret, so stop
publishing an exact price while the auction is live. `LadderBand` publishes an interval whose width
is a small multiple of the increment *already in force at that price* — a fixed width is absurd at
both ends of a catalogue, $25 being invisible on a car and most of a paperback, so the blur is
sized to the tick bidders already tolerate. The exact figure is sealed until close, and then
reaches the winner, the seller and the auditor, because those are the parties owed a number.
Identities are per-auction salted handles, so a ceiling that leaks attaches to `h:0fce0092` on this
lot and to nothing else — the cross-auction dossier is what turns one leak into a business model.

The load-bearing refusal is the seller's missing `leader_handle`. Shilling is only profitable if
you can push the price up and stop before you win; a seller who cannot see whether their probe is
currently leading is a seller running a real risk of buying their own lot at their own inflated
price, on which they also owe fees.

**What it does not fix, stated plainly.** Banding does not close the leak, and the demo proves the
residual rather than glossing it. Two admissions:

*Settlement always tells.* The seller must be told the exact amount they are owed, and that number
still pins the underbidder's ceiling exactly. What the handles buy is that it pins it to a
pseudonym.

*A boolean is a bit.* `leading` is information a bidder is entitled to, and it supports a search
whatever the price feed does. But the search is **one-sided**, and that asymmetry is the actual
defence: "you were outbid" is free and only ever raises a *lower* bound; "you are leading" is the
only answer that bounds the ceiling from above, and it costs you the lot. The demo runs the hunt —
four free probes pin Alice's ceiling to *above* $95.00, and the fifth, the only one that could
close the interval, takes the lead and leaves 850 candidates instead of one. Mallory then owes
$102.50 for a camera she was only measuring. The claim is not that extraction is impossible; it is
that extraction is expensive, lossy and auditable, and that its terminal state is winning your own
auction.

**What it charges honest bidders.** A banded ask is a coarser tick, so a minimum-increment bidder
climbs in bigger jumps and the lot clears higher. The demo measures it instead of asserting it
away: three minimum bids clear at $13.00 on an exact ask and $16.50 on a banded one. That surcharge
is the price of secrecy, it is charged to the innocent, and it is still the right trade — because
the alternative is a second-price auction whose second price is public, which is a first-price
auction with extra steps.

Solution: [`extension_3_disclosure.py`](extension_3_disclosure.py)
