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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Auction` | One lot: lifecycle, proxy-bidding engine, anti-sniping and observer dispatch. |
| `AuctionHouse` | Registry of lots plus house-wide observers, and the `close_due` sweeper. |
| `AuctionState` | The closed set of lifecycle states, paired with the `_LEGAL_TRANSITIONS` table. |
| `Bid` | An immutable ceiling with a sequence number, which is the tie-breaker. |
| `BidResult` | What the bidder is told: accepted, leading, current price — never the leader's max. |
| `Outcome` | The verdict at close: sold, winner, price and the reason when unsold. |
| `AuctionSnapshot` | A consistent read of a live lot, taken under the lock so its fields agree. |
| `IncrementPolicy` | Strategy for the minimum meaningful raise at a given price. |
| `FixedIncrement` | One step at every price; fine for one category, wrong across a catalogue. |
| `TieredIncrement` | The eBay ladder, binary-searched because it is called twice per bid. |
| `PercentageIncrement` | A percentage of the price with a floor, smooth where the ladder is steppy. |
| `ExtensionPolicy` | Strategy for anti-sniping: given a late bid, where does the end move to. |
| `NoExtension` | Hard deadline, so a snipe wins by definition. |
| `SlidingWindowExtension` | Push the end out when a bid lands inside the window, capped by count. |
| `AuctionEvent` | Base for the broadcast: `AuctionOpened`, `BidAccepted`, `Outbid`, `AuctionExtended`, `AuctionFinished`. |
| `AuctionObserver` | One-method listener interface, so adding an observer never widens it. |
| `AuditTrail` | Every event in order, for compliance. |
| `OutbidNotifier` | Reacts to `Outbid` alone; the email and push pipeline. |
| `PriceTicker` | Records price changes only, which makes its history a monotonicity proof. |
| `FlakyObserver` | Raises on every event, to demonstrate that dispatch isolates listeners. |
| `AuctionError` | Base exception; `InvalidTransitionError`, `AuctionNotLiveError`, `BidTooLowError`, `SelfBiddingError` and `ReserveNotMetError` specialise it. |
| `FakeClock` | The injected clock that turns a two-minute anti-sniping test into a microsecond one. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — highest bid wins, reject anything not higher

The lot stores `price` and `leader_id`, and a bid is accepted if it strictly exceeds the price.

**What breaks.** A bid of $110.01 is legal, so a $100 lot crawls up a cent at a time and takes
four hundred bids to reach $150. And a bidder who would happily pay $500 has to sit at the
keyboard re-bidding — the lot goes to whoever is awake, not to whoever values it most.

### V2 — proxy bids and an increment ladder

A `Bid` is a *ceiling*. The highest maximum leads at one increment above the second highest,
capped at its own maximum, and an exact tie goes to the earlier sequence number — which is why a
bidder can be outbid by the same call that accepted their bid.

**What breaks.** The snipe. A bid landing at T−0.4s against a hard deadline wins by arriving late,
not by being higher — the honest $500 ceiling loses to $505 at the buzzer with no chance to reply.

### V3 — an extension policy for the endgame

`SlidingWindowExtension` pushes `ends_at` out when a bid lands inside the window and flips the lot
`OPEN → EXTENDED`, capped by `max_extensions` so a war cannot run forever.

**What breaks.** Two bidders in the same millisecond both call `next_valid_bid()`, read the same
price, and both install themselves as leader. And `OutbidNotifier` runs inline inside `place_bid`,
so one slow email holds the lot — while `FlakyObserver` raising loses the bid.

### V4 — one lock per lot, publish after releasing it

`place_bid` computes the required amount, compares, installs the leader and extends in a single
critical section on the *auction's own* lock, never a house-wide one. Events accumulate in a list
and `_publish` runs after the lock drops, wrapping each `observer.notify` so a raising listener
only increments `observer_failures`.

**What it costs.** Observers are notified outside the critical section, so under concurrent bids
the event order can trail the price order; `snapshot()` is the authority, not the event stream.
Nothing has a thread, so an expired lot stays `OPEN` until someone calls `close_due`, with
`_assert_biddable` as the backstop. And once `max_extensions` is spent, the sniper wins.

## Design patterns

**State** is the lifecycle, and the important part is that it is a table rather than a scatter of
`if` statements. `_LEGAL_TRANSITIONS` maps each `AuctionState` to the states reachable from it, and
every change goes through `Auction._transition`, which raises `InvalidTransitionError` on anything
else. That is why settling twice, opening a closed lot or bidding on a draft are all one mechanism
with one error type, and why adding a `SUSPENDED` state is one line in the table plus its guard.
The self-loop on `EXTENDED` is deliberate: repeated snipes re-enter the same state and must not be
special-cased.

**Strategy** appears twice, on the two axes that actually vary between marketplaces.
`IncrementPolicy` has three implementations and `ExtensionPolicy` has two, and the demo runs the
identical pair of bids through all three increment policies to show the resulting price differ
while nothing else in the code changes. That is the answer to "how would you support a charity
auction where every bid must raise by ten percent" — it is a constructor argument.

**Observer** is the bid broadcast. `Auction.subscribe` takes anything implementing
`AuctionObserver.notify(event)`, and the auction publishes typed events without knowing whether the
listener writes an audit row, sends an email or pushes to a websocket. The interface is one method
rather than one method per event type, so a listener that only cares about `Outbid` filters with an
`isinstance` check and adding `AuctionExtended` later breaks nobody. `AuctionHouse.subscribe`
attaches an observer to every lot, existing and future, which is how the audit trail gets universal
coverage without the auction knowing the house exists.

**Dependency injection of the clock** is doing real work here rather than being decoration.
`Auction` takes `clock: Callable[[], float]` and never calls `time.monotonic()` inline, so the demo
opens a lot with a hundred-second duration, jumps to t=95, and asserts that the end moved to exactly
t=110 — the sliding window, the extension cap and the past-the-deadline rejection all verified with
exact equality and zero elapsed real time.

**Value objects** — `Bid`, `BidResult`, `Outcome`, `AuctionSnapshot` and the event types are all
frozen slotted dataclasses. That matters more than usual here because they cross a thread boundary:
events are handed to observers running on the bidder's thread after the lock is released, and an
immutable event is safe to share without copying.

## Key decisions and trade-offs

I chose to store the bidder's maximum and let the auction compute the price, rather than storing a
price per bid. This is the whole design. It makes the leader's ceiling a secret the engine keeps,
which is what stops an attacker from walking a lot up one increment at a time, and it makes
"outbid" a synchronous result of someone else's bid rather than a background job. The cost is that
the system now holds information a bidder would very much like to keep private, so the ceiling must
never appear in an API response, a log line or an outbid notification — which is why `BidResult`
carries `your_max` and the leader's id but not the leader's max, and why `OutbidNotifier` is written
to prove it does not have access to it.

I chose to have a losing bid still raise the price, and to tell the bidder they were outbid in the
same call that accepted their bid. It reads strangely the first time — you were accepted and you
lost — but it is correct: their maximum is real information about what the lot is worth, and the
incumbent's proxy is entitled to spend one increment more. The alternative, rejecting any bid below
the hidden ceiling, leaks the ceiling by trial and error. I would only change this for a sealed-bid
format, where the whole point is that the price is not discovered incrementally.

I chose exact ties to go to the incumbent, ordered by a monotonic `sequence` rather than by
timestamp. Timestamps collide — at millisecond resolution under load, and always under a fake clock
— so ordering by them is ordering by nothing. The sequence counter is allocated under the auction
lock, which makes it both the tie-breaker and a dense audit index; the demo asserts the sequence is
gapless after eight concurrent bids, which is a lost-update detector.

I chose to cap extensions by count rather than to extend indefinitely. Uncapped anti-sniping is
theoretically the fairest rule and operationally a disaster: two determined bidders can keep a lot
open for hours, and every downstream system that assumed auctions end has to grow a timeout. The
cap makes the end predictable at the cost of allowing a snipe on the final extension, which is a
trade real marketplaces make. If the constraint were a shipping cut-off rather than a fairness rule
I would extend freely against an absolute wall instead — a third `ExtensionPolicy`, no other change.

I chose to notify observers outside the auction lock and to isolate each one in a `try`. Holding
the lock across an email send would let one slow listener block every bidder on the lot, and letting
a listener's exception propagate would fail a bid that has already been committed to the auction's
state — the worst of both worlds. The consequence is that observers can observe events slightly out
of order relative to each other under contention, and that a failed notification is counted in
`observer_failures` rather than retried. That is the right default for a ticker and the wrong one
for an audit log, which in production wants a durable queue rather than an in-process callback.

I chose to make `close()` idempotent and to require the end time to have passed unless forced. A
timer sweep and a seller's manual close genuinely race, and the second caller wants the same
`Outcome` rather than an exception it has to distinguish from a real error. `force=True` exists for
the seller cancellation path and is the only way to end a lot early.

## Concurrency and failure modes

The shared mutable state per lot is the price, the leader, the bid list, the sequence counter, the
end time and the state itself, and every one of them is written inside `place_bid`. The race is the
classic read-decide-write: two bidders both read a price of forty-one dollars, both decide their
maximum clears it, and both install themselves as leader, so one bid vanishes and the price is
whatever the loser happened to write last. `Auction` holds a re-entrant lock across the whole of
`place_bid` — validation, leader resolution, price update and the extension check are one critical
section. It is re-entrant because `place_bid` calls `next_valid_bid`, which takes the lock itself so
it can also be called from outside; the alternative is a private unlocked variant, which is the same
thing with more code.

`AuctionHouse` has its own lock, and it guards only the registry dictionary. It is never held across
a bid, because a house-wide lock on the hot path would serialise every lot in the marketplace behind
the most popular one — which is exactly the traffic pattern a marketplace has.

The demo proves this rather than asserting it. Eight threads, released together by a barrier, bid
maxima from fifty to a hundred and twenty dollars on one lot. Whichever order they arrive in, the
holder of the highest maximum must lead, the price must never exceed that maximum, the accepted and
rejected counts must sum to eight, the ticker's price history must be sorted, and the sequence
numbers must be dense from one. The number accepted varies with arrival order — that is real, and it
is why a bidder can be legitimately rejected as too low for an amount that would have been fine a
millisecond earlier — but the winner does not vary.

What still breaks. Nothing closes an auction on its own: there is no timer thread, so an expired lot
stays nominally live until `close_due` or a bidder notices, and a bid arriving one microsecond after
the end is rejected by the clock check rather than by the state. That is the right design for
testability and it means the "closed" state is eventually consistent with the clock. Observers are
fire-and-forget, so a dropped notification is dropped — a bidder can lose the lead and never be
told. There is no durability at all, so a crash loses every bid; the real fix is to append the bid
to a log before acknowledging, which turns this into the event-sourced sibling problem. Clock skew
between the machine that opened the lot and the one taking bids shifts the end time, which is why
production auctions carry an absolute end timestamp from a single authority rather than a duration.
And `observer_failures` is a counter with no alerting behind it, which is how a silently broken
notification pipeline stays broken.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Alice has a hidden ceiling of $100; Bob bids $40. Bob's own bid must push the
> price to $41 *against him*, Alice must still lead, and Bob must be told he was outbid **in the
> same call that accepted his bid** — while Alice's $100 never appears in a response, an event or a
> log line. A max-tracker passes every happy-path demo and gets all three of those wrong.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- A bid stores the bidder's **maximum**, not a price, and the price is derived from the top two
  maxima. Money is integer cents.
- The lifecycle is a state enum with a transition table, so a draft lot and a closed lot both
  refuse bids through one mechanism.

### Senior — expected

- Computing the required amount, comparing against the leader and installing the new leader is one
  critical section — per lot, not house-wide, because contention is always within a lot.
- Ties resolve to the incumbent by a monotonic sequence number rather than a timestamp, and the
  candidate can say why timestamps do not work.
- Minimum increments are a policy object, not a constant, and `next_valid_bid()` is exposed so the
  UI shows the number instead of guessing it.
- Anti-sniping extends the end when a late bid lands, **capped**, and the candidate can say what
  uncapped extension does to every downstream system that assumed auctions end.

### Staff — differentiators

- Treats the leader's ceiling as a secret the system is holding on the bidder's behalf, and audits
  the whole surface for it — result objects, events, notification payloads — rather than just not
  printing it.
- Explains that rejecting a bid below the hidden ceiling would leak that ceiling by trial and
  error, which is why a losing bid is accepted and raises the price instead.
- Names what nothing here does: no timer closes a lot, so "closed" is only eventually consistent
  with the clock; observers are fire-and-forget, so a bidder can lose the lead in silence; and
  clock skew between the machine that opened the lot and the one taking bids moves the deadline,
  which is why real auctions carry an absolute end time from one authority.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing the bid as a price instead of a maximum. Everything else follows from this and it cannot be
retrofitted: once the bid record is a price, proxy bidding is a second system rather than the
system, and outbid notifications become a background job that races the next bid.

Charging the winner their maximum. It is a second-price auction; the winner pays one increment above
the runner-up. Getting this wrong is the single most common failure on this problem and it is
visible in one demo line — Frank's ceiling was three hundred dollars and he paid two hundred and
fifty-five.

Leaking the leader's maximum. Returning it in the bid response, logging it, or — subtly — letting an
attacker infer it by observing which bids are rejected. The engine must accept any bid above the
current required amount and let the proxy answer it, precisely so that a rejection carries no
information about the ceiling.

Comparing timestamps to break ties. Under load they collide, and the loser of a tie is decided by
float rounding. A monotonic sequence allocated under the same lock as the bid costs nothing and is
correct.

Extending without a cap, or extending on every bid rather than only late ones. The first lets two
bidders keep the lot open indefinitely; the second turns every auction into a variable-length one
and breaks anything that scheduled work against the advertised end.

Validating the state and then acting on it in two lock scopes, or with no lock at all. This is the
time-of-check-to-time-of-use bug every allocation problem has, and on a popular lot it happens
constantly rather than occasionally.

Letting an observer fail a bid. A broken analytics listener should not be able to reject money. The
inverse mistake is also common: swallowing the exception silently instead of counting it, so the
failure is invisible.

Modelling the lifecycle with booleans — `is_open`, `is_closed`, `is_settled`. They admit states that
cannot exist, and the transition rules end up duplicated in every method that reads them.

Using floats for money. The increment ladder makes this worse than usual, because a computed
required bid of `4100.000000001` rejects a bid of exactly forty-one dollars.

## Follow-up questions

1. **How do you scale one very popular lot past a single process?** The lot is the consistency
   boundary, so shard by auction id and pin each lot to one owner — bids for a lot route to its
   owner and the in-process lock still works. If a single lot outgrows one machine, move the
   leader resolution into a compare-and-set on a versioned row and retry on conflict.
2. **How would you make bids durable?** Append the bid to a write-ahead log before acknowledging,
   and rebuild the leader by replaying it — which is exactly the event-sourcing problem next door.
   The price and leader become a projection, and a crash costs only unacknowledged bids.
3. **What if two bidders submit the same maximum at the same instant on different machines?** The
   sequence number has to come from somewhere authoritative — the store's version, a per-lot
   counter, or the log offset. Wall-clock timestamps from two machines cannot order them.
4. **How do you stop shill bidding beyond blocking the seller's own account?** Graph analysis over
   the audit trail: accounts that bid on one seller's lots and never win, shared payment
   instruments, correlated login IPs. The `AuditTrail` observer is the data source, which is an
   argument for the observer seam rather than a side effect of it.
5. **How would you add buy-it-now?** A price at which the auction closes immediately, checked in
   `place_bid` before the proxy resolution and driving a direct transition to `CLOSED`. The
   interesting part is that it must disappear once the price passes it, which is a rule about the
   lifecycle rather than about bidding.
6. **How do you notify ten thousand watchers of a price change?** Not with in-process observers.
   `PriceTicker` becomes a publisher onto a real pub/sub topic keyed by lot, and browsers subscribe
   through a websocket fanout tier. The auction's contract does not change — it still publishes one
   event per accepted bid.
7. **What happens if the winner does not pay?** A second-chance offer to the runner-up at their
   maximum, which requires retaining the losing proxies after close rather than discarding them —
   the bid history is kept for exactly this reason — plus a lifecycle branch from `CLOSED` that
   this implementation deliberately does not have.
8. **Would you extend the auction on a bid that does not change the price?** It cannot happen here:
   every accepted bid raises the price, because a bid that does not clear the increment is rejected.
   That is a property worth stating, because if you allow zero-increment bids you have also created
   a way to keep an auction open forever for free.
9. **How do you test anti-sniping without waiting two minutes?** Inject the clock. It is the reason
   the demo can assert the end moved to exactly t=110 and that the third snipe moved nothing,
   instead of sleeping and hoping.

## Complexity

Let `B` be the number of bids on a lot, `K` the number of lots and `O` the number of observers.

`Auction.place_bid` is O(1) plus O(log bands) for the increment lookup — `TieredIncrement` binary
searches, `FixedIncrement` and `PercentageIncrement` are O(1) — plus O(O) for the dispatch, which
happens outside the lock. Critically it does not scan the bid history: the leader and the price are
maintained incrementally, so a lot with ten thousand bids resolves the ten-thousand-and-first in the
same time as the second. The lock is held for the O(1) part only.

`next_valid_bid`, `close`, `settle` and `snapshot` are all O(1). `AuctionHouse.close_due` is O(K)
and takes the registry lock only to copy the list, so it never blocks a bid; `live()` is likewise
O(K).

Space is O(B) per lot for the bid history plus O(1) for the leader, price and lifecycle fields, and
O(K) for the registry. The bid history is the only thing that grows without bound, and it is kept
deliberately — for the audit trail and for second-chance offers — rather than by accident. Each
observer adds whatever it chooses to retain: `AuditTrail` is O(events), `PriceTicker` is O(distinct
prices), and `OutbidNotifier` in production would keep nothing at all.

## Run it

```bash
python3 problems/online-auction/solution.py
```

The demo runs one Leica through its whole life on a fake clock: a draft lot refuses a bid, Alice's
hundred-dollar ceiling leaves the price at ten, Bob's forty is outbid inside the same call that
accepted it, Bob's raise takes the lead at one increment above Alice's ceiling rather than his own,
Carol's exact tie loses to the earlier commitment, a bid inside the increment and a bid from the
seller are both refused, three snipes at t=95, t=105 and t=118 show two extensions and then the cap
holding, a bid one second late is rejected, and the lot sells for two hundred and fifty-five against
a winning ceiling of three hundred. It then shows a reserve auction closing unsold under the
sweeper and refusing settlement, the same two bids priced three different ways by three increment
policies, the identical snipe winning outright under `NoExtension`, and eight concurrent bidders
racing one lot to prove the highest maximum always leads, the price never moves backwards, and the
bid sequence has no holes.
