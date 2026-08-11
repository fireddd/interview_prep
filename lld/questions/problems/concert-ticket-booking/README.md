# Concert Ticket Booking

> Design an on-sale: fifty thousand people hit refresh at ten o'clock for two thousand seats, and
> the system has to pick winners fairly without melting.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/concert-ticket-booking)

## Problem

A tour goes on sale at a published minute. Demand arrives as a spike measured in tens of thousands
of requests per second against a seat map with a few thousand rows in it. Every fan wants a
specific seat, wants to see it before they pay, and needs a couple of minutes with a payment form.
That combination — exclusive resources, a human-length checkout, and contention ratios of 30:1 — is
what makes this a different problem from every other booking system, even though the state machine
is the same three states.

Three things follow from the spike. First, you cannot let everyone touch the seat map: at that
contention level almost every request is a failed compare-and-set, and the system spends its entire
capacity producing "seat gone" errors. A virtual waiting room caps the number of concurrent
shoppers, so contention on the seat map is a function of admitted shoppers rather than of arriving
fans. Second, a hold must expire on its own. Fans abandon checkouts constantly, and a seat that
requires human intervention to come back is a seat that never comes back — but a timer per hold
does not survive an on-sale, so expiry has to be a data structure. Third, fairness becomes an
explicit design decision. Whoever you admit first wins, so the admission rule is policy, and the
answer differs between "first come first served" and "lottery among everyone who arrived in the
first minute".

The other adversary is bots. Ticket limits and short holds are not features, they are the
enforcement mechanism, and both belong in the core rather than in a fraud service bolted on later.

## Requirements

### Functional

1. Queue arriving fans and admit a bounded number of them into a shopping session with its own TTL.
2. Refuse any seat operation from a fan who is not currently admitted.
3. Hold a set of seats atomically: either every requested seat is taken, or none is.
4. Expire holds after a TTL and return the seats to the map without operator involvement.
5. Confirm a hold into an order, making the seats permanently sold.
6. Enforce a per-fan ticket limit across all live holds.
7. Compute the hold TTL through a pluggable policy that may react to current demand.
8. Support pluggable admission fairness (FIFO, lottery) without touching the seat map.
9. Report free seats and queue depth.

### Non-functional

Contention is the entire problem. Seats are locked by a per-section stripe so that a race on one
section does not serialise the venue; multi-section holds take the stripes in sorted order.
Expiry is a min-heap with lazy deletion, so a sweep costs O(k log n) for the k holds that actually
died rather than O(n) over every live hold. All time comes from an injected clock, and the demo
runs a real eight-thread race rather than asserting about locking in a comment.

### Out of scope

Payment processing, delivery and ticket transfer, dynamic pricing and resale, seat-map rendering
and best-available recommendation (the movie-ticket problem in this archetype covers contiguous
allocation), presale codes and access lists, and the CDN and edge-queue infrastructure that a real
waiting room would sit behind.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `SeatStatus` | free / held / sold — the only three states a seat has |
| `Seat` | One physical seat with section, row, price, status and the hold that owns it |
| `Hold` | Immutable record of a fan's claim on seats plus its expiry instant |
| `Order` | A confirmed purchase |
| `AdmissionPolicy` | Strategy deciding who leaves the queue when slots open |
| `FifoAdmission`, `WeightedLotteryAdmission` | Queue order, or a seeded draw from the head of the queue |
| `HoldPolicy` | Strategy computing the checkout TTL |
| `FixedHoldTtl`, `LoadAdaptiveHoldTtl` | Constant window, or one that shrinks as demand per free seat rises |
| `WaitingRoom` | Bounded admitted set plus the queue; the load shedder |
| `HoldRegistry` | Live holds plus a min-heap of expiries with lazy deletion |
| `TicketExchange` | Facade: queue, admit, hold, release, confirm, sweep, with the section lock stripes |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `join_queue(fan) -> int`
Returns the fan's position in line. **Guarantees** a repeat join by the same identity is collapsed
rather than buying a second place — the position returned is the one they already had.

### `admit_next() -> list[str]`
Returns the fans just admitted into the shopping room. **Guarantees** the number admitted is bounded
by free room capacity, not by queue length; who gets picked is the admission policy's decision and
callers must not assume queue order.

### `hold(fan, seat_ids) -> Hold`
The only mutating seat operation, and the only one that matters.
- **Caller must** be currently admitted. Being in the queue is not enough.
- **Guarantees** **all seats or none.** A hold that fails leaves every requested seat exactly as it
  found it — there is no partial claim to clean up.
- **Guarantees** the returned `Hold` carries its own `expires_at`. That instant is authoritative and
  is not extended by anything the caller does afterwards.
- **Raises** `NotAdmittedError` (queued or expired session), `SeatUnavailableError` (naming which
  seats went), `TicketLimitError` (this request plus live holds would exceed the per-fan cap). Three
  distinct errors because the client's next move differs for each: wait, re-pick, or buy fewer.

### `confirm(hold_id) -> Order`
Payment cleared.
- **Guarantees** the seats become permanently sold — `SOLD` is terminal and no sweep or release can
  take them back — and the fan's shopping-room slot is given up, admitting someone behind them.
- **Raises** `HoldExpiredError` when the hold has already been swept or consumed. Confirm and sweep
  race by design and exactly one wins; a caller that saw a live hold a millisecond ago may still get
  this.

### `release(hold_id) -> Hold`
Voluntary abandon; seats return immediately. **Raises** `InvalidTransitionError` if the hold is not
live — including when it already expired, which is not an error the caller needs to distinguish.

### `sweep() -> list[Hold]`
Reclaims abandoned checkouts and returns what died. Runs implicitly on the entry points, so a caller
never has to schedule it for correctness; call it explicitly only to reclaim promptly during a quiet
event.

### Read-only views
`queue_depth()`, `free_seats(section=None)` and `demand_ratio()` are **snapshots**, stale the instant
they return — during an on-sale, extremely stale. Never check `free_seats` and then hold on the
result; `hold` is the only authority.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one lock over the seat map, sell on click

Seats are `FREE` or `SOLD`. A global lock makes "is FLOOR-A1 free? then take it" atomic. For a
32-seat club this is the right answer.

**What breaks.** Nobody buys a ticket in one instruction. Payment takes forty seconds, and both
options are wrong: mark `SOLD` before the card clears and the on-sale ends with hundreds of unpaid
ghost seats, or leave it `FREE` and the fan loses the seat at the final button. One mutex also
serialises every request in the building.

### V2 — a `HELD` state under per-section stripes

`hold` compare-and-sets every requested seat inside one critical section — all or nothing, so a
partial grab never happens. Locks are striped per section, taken in sorted name order when a hold
spans two, because a FLOOR shopper should not wait on STAND.

**What breaks.** Holds have to die on their own. A timer per hold does not survive fifty thousand
checkouts, and scanning every live hold on each request makes the cheapest operation O(n) exactly
when n is largest.

### V3 — `HoldRegistry`, a min-heap keyed by expiry

`pop_expired` pops only what actually died: O(k log n) for the k dead holds. Confirmed and released
holds are left in the heap and skipped on pop — lazy deletion beats removing from the middle.

**What breaks.** The seat map survives; the system does not. Fifty thousand fans chase two thousand
seats and nearly every request is a compare-and-set that *loses*, so throughput is spent on failure.
Meanwhile a scripted client quietly holds forty seats.

### V4 — bound who is allowed to shop at all

`WaitingRoom` admits at most `room_capacity` fans, so contention is capped no matter how many showed
up, and `TICKET_LIMIT` caps live seats per fan. `AdmissionPolicy` (FIFO versus a seeded
`WeightedLotteryAdmission`) and `HoldPolicy` (`LoadAdaptiveHoldTtl` shrinks checkout toward 120s as
`demand_ratio` climbs) are injected, because those are the rules every on-sale argues about.

**What it costs.** A second queueing system with its own session TTL and an O(n) `position` scan.
Tombstones sit in the heap until they surface. And `live_for` counts holds, not orders — a fan who
completes a purchase is stopped from buying four more only by having been evicted from the room.

## Design patterns

**Strategy** appears at `AdmissionPolicy` and `HoldPolicy`, which are the two levers an on-sale
argues about in the war room. Admission decides fairness — the demo runs the same queue through
FIFO and through a seeded lottery and gets different winners with no other code change. `HoldPolicy`
decides how much rope each shopper gets; `LoadAdaptiveHoldTtl` reads the demand ratio and shortens
checkout when the queue outnumbers the remaining seats.

**State** appears at `SeatStatus`. The transitions are deliberately few and all of them happen
inside a stripe lock, so "is this seat free" and "take this seat" are never two separate decisions.
The sold state is terminal, which is what makes the sweep safe to run at any time.

**Lock striping** is the concurrency pattern. One lock per section rather than one for the venue
means the floor and the stands contend independently; sorted acquisition for multi-section holds
means no cycle. This is the thing the interviewer is actually probing, and the eight-thread race in
the demo is the proof.

**Lazy deletion** in `HoldRegistry` is the small algorithmic trick that makes expiry cheap. Released
and confirmed holds are removed from the dict but left in the heap; the pop path re-validates
against the dict and skips ghosts, so no operation ever has to find and remove an interior heap
entry.

## Key decisions and trade-offs

I chose a bounded waiting room over letting everyone into the seat map with optimistic retries.
Optimistic concurrency is the right answer when conflicts are rare; here conflicts are the common
case, and the retry storm is what takes the site down. Capping admitted shoppers converts an
unbounded contention problem into a bounded one and gives the fan an honest position number instead
of an error page. The cost is that the queue is now a first-class piece of infrastructure with its
own fairness and abuse problems — the lottery policy exists because FIFO rewards whoever automated
the join.

I chose an expiry heap plus sweep-on-access over a timer per hold or a background thread per seat.
A quarter-million concurrent holds is a quarter-million timers; the heap is one allocation per hold
and the sweep only touches what actually died. The trade is that seats are not returned at the exact
instant they expire — they come back on the next operation that sweeps — which is invisible during
an on-sale because operations arrive constantly, and would need a one-second ticker for a quiet
event.

I chose to validate all seats and then mutate them, inside one acquisition of the relevant stripes,
rather than take seats one at a time. Partial holds are worse than failures: a fan who gets two of
the three seats they asked for is a support ticket, and a system that half-holds under load
fragments its own seat map. The demo asserts that a failed hold leaves the seat it *could* have
taken untouched.

I chose per-fan ticket limits enforced at hold time rather than at checkout. Enforcing at checkout
lets a bot hold two hundred seats and pick four, denying everyone else for the TTL. The limit is
therefore a contention control, not a commercial rule, which is also why it lives next to the lock
rather than in a pricing service.

## Concurrency and failure modes

The central race is many threads holding the same seat. `hold` acquires the section stripes, checks
every requested seat, and writes them all in one critical section, so exactly one thread observes
`FREE` and the rest get `SeatUnavailableError`. The demo runs eight real threads through a
`threading.Barrier` and asserts a single winner, which is a test that fails immediately if someone
"optimises" the check outside the lock.

The waiting room has its own lock, taken independently of the seat stripes and never while holding
one. `is_admitted` is therefore a read that can go stale between the check and the hold — a fan
whose session expires mid-request may still complete one hold. That is deliberate: the alternative
is holding the room lock across seat work, which re-serialises everything the striping bought.

Sweeping and confirming can race on the same hold. Both go through `HoldRegistry.discard`, which is
an atomic dict pop under the registry lock, so exactly one of them wins: either the sweep frees the
seats and `confirm` raises `HoldExpiredError`, or the confirm sells them and the sweep finds
nothing. The residual failure is the classic one — payment succeeds at the gateway while the hold
expires locally — and the honest answer is to authorise rather than capture until confirm returns,
and to reconcile.

Clock skew across nodes would let one server consider a hold expired while another still honours
it. The registry takes an injected clock precisely so that in production it can be fed a single
authoritative time source rather than each node's wall clock. A crash loses the in-memory heap; the
holds themselves carry `expires_at`, so a restart that rebuilds from persisted holds recovers the
correct expiry rather than extending everything.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Not one race — the contention ratio. Fifty thousand fans against two thousand
> seats means the overwhelming majority of seat operations are *supposed* to fail, and a design that
> is perfectly locked still dies spending all its capacity producing "seat gone". Something has to
> bound how many people touch the seat map at all.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Seats, holds and orders are objects with a three-value seat status, not booleans scattered across a dict.
- Hold → confirm works end to end and a held seat cannot be held twice in a single-threaded run.

### Senior — expected
- A bounded waiting room sits in front of the seat map, so contention is a function of *admitted* shoppers rather than of arriving fans.
- Seat locks are striped by section with sorted acquisition for multi-section holds — one global lock is correct and turns a venue into a serial queue.
- Expiry is a min-heap with lazy deletion swept on access, not a timer per hold: a quarter-million holds must not mean a quarter-million timers.
- A multi-seat hold validates every seat and then writes every seat inside one critical section; a partial hold is worse than a rejection.

### Staff — differentiators
- Treats the per-fan ticket limit and the short TTL as **contention controls** against bots, not as commercial rules, and puts them next to the lock rather than in a fraud service.
- Makes fairness an explicit, swappable decision and notes that FIFO rewards whoever automated the join — then keeps the lottery seeded so admission is replayable and auditable afterwards.
- Names the payment-versus-expiry residual honestly: money clears at the gateway while the hold dies locally, so authorise rather than capture and reconcile.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×1 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Letting every request reach the seat map. The design gets the locking right and still falls over,
because it is doing a hundred thousand failed compare-and-sets per second. The waiting room is the
answer and it belongs in the first two minutes of the discussion.

One global lock over the seat map. Correct, simple, and it turns a distributed venue into a single
serial queue. Striping by section is one line of code and shows you were thinking about throughput.

Holding seats without a TTL, or expiring them with a thread per hold. The first leaks the venue's
inventory to abandoned carts; the second falls over at the scale that makes this problem
interesting.

Checking availability and then taking the seat in two separate critical sections. It looks fine in
a single-threaded test and double-sells under load.

Ignoring the ticket limit and treating bots as somebody else's problem. Limits, short TTLs and
queue fairness are the same conversation.

Making a failed multi-seat hold partially succeed.

## Follow-up questions

1. **How would you make the waiting room work across many servers?** The queue becomes a shared
   ordered structure (Redis sorted set or a token service) and admission issues a signed session
   token with an expiry, so the seat-map servers validate the token locally without a round trip.
2. **How do you stop one fan queueing a thousand times?** Identity at the queue door — device
   fingerprint, account, payment instrument — and dedupe on join; `WaitingRoom.join` already
   collapses duplicates for a known identity.
3. **What would you change for a general-admission event with no seat map?** Seats become a counter
   and holds become reservations against it. The waiting room, the expiry heap and the ticket limit
   are unchanged, which is a good sign the decomposition is right.
4. **How would you implement best-available seat selection?** Rank free seats by a quality score per
   section and hand out the top n under the same stripe lock. Contention drops sharply because fans
   stop fighting over identical seats — that is a policy, and it plugs in next to `HoldPolicy`.
5. **How do you handle a fan who wants to extend their hold?** Push a new expiry into the heap and
   update the hold; the lazy-deletion pop already skips the stale entry. Allow it once, and never
   under high demand ratio, or you have re-invented the unbounded hold.
6. **What happens when the payment provider is slow?** Holds expire while money is in flight. Either
   extend the hold at the moment payment is initiated, or authorise-then-capture and treat a
   late-arriving success as a refund case. Say which you chose and why.
7. **How would you support presales and access codes?** A code grants earlier queue entry or a
   separate queue with its own capacity. It is a second `WaitingRoom` instance, not a change to the
   seat map.
8. **How do you audit fairness afterwards?** The lottery is seeded and the queue order is recorded,
   so admission is replayable. That is why `WeightedLotteryAdmission` takes a seed instead of using
   the global RNG.

## Complexity

`hold` is O(s log s) to order the stripes plus O(s) for s requested seats. `confirm` and `release`
are O(s). `HoldRegistry.pop_expired` is O(k log n) for k expired holds among n live ones.
`WaitingRoom.admit` is O(m) for m selected fans plus the policy's own cost — FIFO is O(m), the
lottery is O(w) in its window; the `deque.remove` in admit is O(q) and would become a dict of
positions or a token ring at real queue sizes. `free_seats` is O(n) and is a UI query that should be
served from a cache. Space is O(seats + holds + queue).

## Run it

```bash
python3 problems/concert-ticket-booking/solution.py
```

The demo queues five fans into a room that admits two, refuses a seat request from a fan still in
line, and shows the adaptive TTL shortening under demand. It then runs eight real threads through a
barrier at a single seat and asserts exactly one winner, expires an abandoned hold so the seats and
the room slot both come back, fails a payment against the expired hold, admits the next fans, sells
seats permanently, and finally runs the same queue through a seeded lottery to show admission
fairness is a swappable policy.
