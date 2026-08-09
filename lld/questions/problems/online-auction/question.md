# Online Auction

> A bid is a secret ceiling, not a price, and the whole design follows from that one sentence.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/online-auction)

## Problem


You are building the bidding engine for a marketplace. A seller lists a lot with a starting price,
a duration and possibly a reserve; buyers place bids; when the clock runs out the highest bidder
wins and pays. Stated like that it is a max-tracker with a timer, and a candidate who builds that
has missed the problem.

The thing that makes a real auction interesting is proxy bidding. A bidder does not name a price,
they name the most they are willing to pay, and the system bids on their behalf only as far as it
has to. If Alice sets a ceiling of one hundred dollars and Bob sets forty, Bob does not win at
forty and Alice does not pay one hundred — Alice leads at forty-one, one increment above Bob, and
Bob is told he was outbid before his browser has finished the request. Bob's own bid is what raised
the price against him. Get this wrong in either direction and you have either a first-price auction
wearing a second-price costume, or a system that leaks the leader's ceiling, which lets any
attacker bid exactly one increment under it every time.

Wrapped around that engine are three more things the interviewer will push on. Minimum increments,
because without them a lot moves in one-cent steps and a thousand bids buy ten dollars. Anti-sniping,
because a hard deadline turns a week-long auction into a reflex test at the last two seconds and
systematically underprices lots — the fix is to extend the end when a late bid lands, with a cap so
two stubborn bidders cannot keep the lot open forever. And the lifecycle, because a lot in draft
must not take bids, a closed lot must not take bids, and settling a lot that never met its reserve
is a bug that ships money. Underneath all of it sits contention: many bidders hit one popular lot at
the same instant, and the read-decide-write of "what is the price, am I above it, install me as
leader" has to be a single atomic step.

## Requirements


### Functional

1. Accept a proxy bid as a maximum, and reveal to the bidder only whether they are leading and
   what the current price is — never the leader's ceiling.
2. Resolve the leader by the eBay rule: the highest maximum leads at one increment above the second
   highest, capped at its own maximum, with exact ties going to whoever committed first.
3. Reject a bid whose maximum does not clear the current price plus the configured minimum
   increment, and expose `next_valid_bid()` so a UI can show the number rather than guess it.
4. Extend the end time when a bid lands inside the anti-sniping window, up to a configured cap,
   and move the auction into an extended state when it happens.
5. Enforce the lifecycle draft to open to extended to closed to settled, rejecting every other
   transition, and refusing bids outside the live states or after the end time.
6. Refuse a bid from the seller of the lot.
7. Decide the outcome at close: sold, no bids, or reserve not met — and refuse settlement of
   anything not sold.
8. Broadcast bid, outbid, extension, open and close events to registered observers without the
   auction knowing what they do.
9. Keep the increment ladder and the extension rule pluggable, with more than one implementation
   of each.

### Non-functional

Placing a bid is the hot path and must be atomic per lot: computing the required amount, comparing
it to the stored leader and installing the new leader is one critical section, or two bidders both
read the same price and both become leader. Contention is within a lot, never across lots, so the
locking must be per auction — a house-wide lock would serialise every listing behind the busiest
one. Observers may be slow or broken and must not be able to delay or fail a bid. All money is
integer cents; an increment ladder built on floats produces bids that are a hundredth of a cent too
low. Time is injected, so anti-sniping — a property of a two-minute window — is tested in
microseconds with exact assertions rather than sleeps.

### Out of scope

Payment capture, escrow and dispute resolution; `settle()` marks the lifecycle terminal and assumes
someone else moved the money. Persistence and recovery — everything here is in memory, and a real
system writes the bid log durably before acknowledging. Fraud detection beyond the self-bidding
check: shill rings, bid retraction and account reputation are their own system. Search, browse and
recommendations. Dutch auctions, sealed-bid auctions and buy-it-now, though the increment and
extension seams are where they would attach. Push transport to browsers, which is the pub/sub layer
sitting behind `AuctionObserver`.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Money is integer cents everywhere. The increment ladder is integer arithmetic, so a required bid is
an exact number a UI can display; a float ladder produces required amounts a hundredth of a cent
under the real one and bids that are accepted when they should not be.

**The confidentiality guarantee.** A bid is a **secret ceiling, not a price**. Nothing this
boundary returns — no result, no event, no snapshot — ever discloses the leader's maximum. That is
not politeness: if the ceiling leaks, an attacker walks the lot up one increment at a time and the
second-price auction becomes a first-price one.

### `open() -> float`
Moves `DRAFT` to `OPEN` and returns the absolute end time, computed from the clock at this instant
plus the configured duration. **Raises** `InvalidTransitionError` if the lot is not in draft.

### `place_bid(bidder_id, max_amount) -> BidResult`
The hot path, and the one with real semantics.
- **Caller must** pass the **most the bidder is willing to pay**, not the price they want to pay.
- **Caller must** clear `next_valid_bid()`. **Raises** `BidTooLowError` carrying both the offered
  and the required amount, so the client can re-render rather than guess.
- **Guarantees** the read-decide-write — compute the required amount, compare against the stored
  leader, install the new leader, check for an extension — is **one atomic step per lot**. Two
  bidders cannot both read the same price and both become leader. Contention is per lot, never
  across lots.
- **Guarantees** the eBay rule: the highest maximum leads at one increment above the second
  highest, capped at its own maximum, and an **exact tie goes to whoever committed first** — ordered
  by a monotonic sequence number, not a timestamp, because timestamps collide.
- **`accepted=True` does not mean you are winning.** A losing bid is still accepted and still
  raises the price, and the same call reports `leading=False`. That is correct, not a bug: the
  bidder's maximum is real information about what the lot is worth, and the incumbent's proxy is
  entitled to spend one increment more. Read `leading`, never `accepted`, to decide what to show.
- **`BidResult` carries `your_max` and the leader's id, and never the leader's max.** The `Outbid`
  event carries the same fields for the same reason — an outbid notification must be renderable
  without access to the ceiling.
- **Raises** `SelfBiddingError` for the seller of the lot — deliberately distinct from
  `BidTooLowError`, because one is fraud and the other is a retry.
- **Raises** `AuctionNotLiveError` for a lot in draft, already closed, or past its end time. Note
  the last one: a bid arriving after the deadline is refused by the **clock**, not by the state,
  because nothing closes a lot on its own.

### `next_valid_bid() -> Cents`
What the bid box shows. **Derived, never stored**, so it cannot go stale — but it is a snapshot of
a contended lot. Do not check it and then bid as two steps and treat a rejection as a bug; a
competing bid a millisecond earlier legitimately raises it.

### `close(*, force=False) -> Outcome`
- **Idempotent on purpose.** A timer sweep and a seller's manual close genuinely race, and the
  second caller receives the **same `Outcome`** rather than an exception it would have to
  distinguish from a real error.
- **Caller must** wait for the end time, or pass `force=True` — the seller-cancellation path and
  the only way to end a lot early. **Raises** `AuctionNotLiveError` with the remaining time.
- **Guarantees** the outcome distinguishes **no bids** from **reserve not met**. Both are `sold =
  False` and the seller cares which.

### `settle() -> Outcome`
- **Guarantees** only a sold lot can be settled. **Raises** `ReserveNotMetError` on a lot that
  closed unsold, and `InvalidTransitionError` on a lot not yet closed or already settled. Settling
  a lot that never met its reserve is the bug that ships money.
- Terminal. This contract marks the lifecycle done and **assumes someone else moved the money** —
  there is no payment capture behind it.

### `subscribe(observer) -> AuctionObserver`
- **Guarantees** observers are notified **outside** the lock and each is **isolated**: one that
  raises is counted in `observer_failures` and skipped. A broken audit log cannot fail or delay a
  bid.
- **Fire and forget.** A notification that fails is not retried, so a bidder can lose the lead and
  never be told. Events are immutable, so they are safe to share across the threads they are
  dispatched on — but the order two observers see events in can differ under contention.

### Read-only views

`snapshot()` is the read to use: every field is taken under the lock, so the price, the leader and
the end time **agree with each other**. Reading `price` and `leader_id` as separate properties
gives you two different instants and a UI that contradicts itself. All of them are point-in-time on
a live lot.

`bid_history` returns the raw `Bid` objects, **including every bidder's maximum**. It is an audit
and compliance read, not a bidder-facing one — exposing it through any API a bidder can reach
defeats the entire design.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
