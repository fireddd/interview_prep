# Restaurant Management

> Design the host stand: fit a party onto tables that may have to be pushed together, predict how
> long they will sit, and quote an honest wait to the people at the door.

**Archetype:** Booking & Reservation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/restaurant-management)

## Problem

A restaurant takes reservations and walks in guests. The floor is a fixed set of tables of
different sizes, split across zones — main room, patio, bar — and some of those tables are next to
each other and can be pushed together. A party of six in a room whose largest table seats four is
not a rejection; it is a two-top joined to a four-top, provided the two are adjacent and in the
same zone.

So the allocation unit is not a table, it is a *combination* of tables, and the search is over
connected subsets of a small graph. That is the first hard part. The second is that unlike a hotel
night or a flight seat, the resource has no fixed release time: a table is blocked for as long as
the party sits there, which nobody knows in advance. Every downstream number — whether a 19:30
reservation is safe, what wait to quote the walk-in, how many covers you can book tonight — is
derived from an estimate that is wrong in both directions. A restaurant that assumes 90 minutes for
everyone either double-seats tables or leaves them empty.

The rest is the familiar hold, confirm, seat, complete lifecycle with restaurant-specific edges: a
clean-down gap between parties, a party that leaves early and hands the table back before its
window ends, and a walk-in waitlist that has to be quoted and then honoured in order.

## Requirements

### Functional

1. Model tables with size, zone and adjacency, and enumerate legal combinations for a party size.
2. Rank feasible combinations through a pluggable policy and reserve the best free one.
3. Estimate turn time per party size through a pluggable estimator, plus a fixed clean-down gap.
4. Hold a reservation with a TTL, confirm it, and expire it back onto the floor if unconfirmed.
5. Seat a confirmed party and complete the cover, feeding the actual duration back to the estimator.
6. Release the table early when a party leaves before its predicted end.
7. Quote a wait for a walk-in party as the earliest instant a legal combination is free.
8. Maintain a FIFO waitlist and seat the front party as soon as the floor allows.
9. Refuse outright any party that no legal combination can seat.

### Non-functional

Seating decisions happen at human speed — a few per minute — so the floor takes one coarse lock and
the design pays no lock-ordering complexity for it. Combination enumeration is bounded by a cap of
three tables per party, which keeps the search at C(n, 3) over a floor of tens of tables. Turn-time
learning is online and O(1) per completed cover. Hold expiry uses an injected clock so tests and
demos are deterministic.

### Out of scope

Menus, orders, kitchen tickets and billing; server sections and tip pooling; deposits and
no-show fees; multi-restaurant or franchise routing; the seating *forecast* problem of deciding how
many reservations to accept for a service; and physical accessibility constraints beyond zone.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Zone` | Closed set of floor areas; combinations may not cross zones |
| `Table` | A physical table: id, seats, zone, and house rotation priority |
| `Seating` | Value object naming the tables, the half-open window and the seats committed |
| `TableSchedule` | Sorted occupancy intervals for one table; free-check, occupy, release, resize |
| `FloorPlan` | Tables plus adjacency; enumerates connected legal combinations and finds a free one |
| `CombinationRanker` | Strategy ordering feasible combinations |
| `LeastWastedSeats`, `PreferZoneThenFewestTables` | Minimise empty seats, or fill a preferred zone first |
| `TurnTimeEstimator` | Strategy predicting how long a party of n will sit |
| `FixedTurnTime`, `AdaptiveTurnTime` | Fixed bands, or an EWMA that learns from completed covers |
| `Reservation` | Unit of work: party, seating, state, hold expiry, seated time |
| `ReservationState` | held / confirmed / seated / completed / cancelled / no_show / expired |
| `WalkIn`, `Waitlist` | A quoted walk-in party and the FIFO queue of them |
| `SeatingService` | Facade: hold, confirm, cancel, seat, complete, quote, waitlist |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior and
Staff attempts — what changes is what you build behind it, which is what the level bands measure.

### `window_for(party_size, start) -> tuple[datetime, datetime]`
The seating window a party of that size would occupy — start and predicted end. Pure projection.

### `hold(guest, party_size, start) -> Reservation`
- **Guarantees** a table or legal combination of tables is committed for the whole predicted turn,
  not merely the start time.
- **Raises** `NoTableFitsError` when no combination can seat the party at any time;
  `SlotUnavailableError` when it fits but not at that slot. The distinction is deliberate — one is
  permanent, the other is a retry.

### `confirm(reservation_id)` / `cancel(reservation_id)`
- **Raises** `HoldExpiredError` / `InvalidTransitionError` respectively.

### `seat(reservation_id, now) -> Reservation`
Mark the party as seated.

### `complete(reservation_id, now) -> timedelta`
Close the cover. Returns actual turn duration.
- **Guarantees** the table returns to the pool immediately — possibly earlier than predicted — and
  the duration estimator learns from the actual. Later `quote_wait` calls reflect this.

### `quote_wait(party_size, now) -> timedelta`
Earliest instant a legal combination is free for a full predicted turn.
- **Raises** `NoTableFitsError` if the party can never be seated.

### `join_waitlist(guest, party_size, now) -> WalkIn`
### `seat_next_walk_in(now) -> Reservation | None`
- **Guarantees** strict front-of-queue order. Returns `None` when nothing can be seated now.
  Seating a later party first is explicitly not permitted, even if it fits better.

### `waitlist_depth() -> int`
Snapshot.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one table, one 90-minute slot

Every table owns a list of booked slots. A booking takes the smallest table that seats the party and
marks it busy for 90 minutes. It is how a paper book works.

**What breaks.** A party of six arrives on a floor whose biggest table is a 4-top, and you turn them
away while T2 sits directly against T3 — push them together and you have six seats. But T1 and P1
also seat four between them and they are in different rooms. The unit is not a table; it is a legal
*set* of tables.

### V2 — `FloorPlan` searches connected same-zone combinations

Combinations up to `MAX_TABLES_PER_PARTY` are enumerated, filtered to one zone and a connected
subgraph of the adjacency map, then ranked. `LeastWastedSeats` gives a party of four the 4-top T4
rather than two pushed 2-tops, so the pairs stay free for the sixes.

**What breaks.** The 90 minutes was a guess, wrong in both directions. The six-top that leaves at
20:05 keeps T2+T3 blocked until 20:30, so the waiting party hears "two hours" for an empty table;
the party that lingers to 21:15 overruns a confirmed reservation.

### V3 — turn time as a strategy, and a resizable slot

`TurnTimeEstimator` is injected: `FixedTurnTime` bands by party size, `AdaptiveTurnTime` folds each
completed cover into a weighted mean. `complete` calls `TableSchedule.resize`, so a party that
leaves early moves *its own* end, never the next party's start.

**What breaks.** The door is unserved. Someone holds T2+T3 on the phone and never confirms, and the
tables stay dead. Walk-ins have nowhere to stand and the host quotes waits from memory.

### V4 — holds with a TTL, a quoted wait, and a FIFO line

`hold → confirm` with `_sweep_expired` returns abandoned slots. `quote_wait` evaluates only the
instants where the answer can change — now, plus every moment a relevant table frees — and
`Waitlist` seats strictly from the head.

**What it costs.** Combination search is brute force over C(n, 3). One `_floor_lock` covers the
whole floor rather than per-table locks, because a combination spans several tables and ordered
multi-acquire is not worth it at one seating decision per second. And a head-of-line party that
cannot be seated blocks the queue, on purpose.

## Design patterns

**Strategy** carries the two things that genuinely vary. `TurnTimeEstimator` is the prediction
model; `AdaptiveTurnTime` learns per party size from `observe`, and swapping in a
day-of-week-aware or ML-backed estimator changes nothing else in the system. `CombinationRanker`
is the floor-management opinion: the same search produces the same feasible set, and the ranker
decides whether the restaurant protects its large tables or fills the patio first. The demo swaps
it and the same party lands on a different table.

**Value Object** appears at `Seating` and `Table`, both frozen. `Seating` is what the host stand
prints and what the schedule stores, so it carries the tables, the window and the seat count as one
immutable fact rather than three fields on the reservation.

**State machine** appears at `ReservationState` with `_require` as the guard. Complete is only
legal from seated, which is what lets `complete` trust `seated_at` when it computes the actual
duration to feed back to the estimator.

**Template method**, lightly: `TurnTimeEstimator.observe` has a no-op default so fixed estimators
do not have to implement learning, and `AdaptiveTurnTime` overrides it. That is why
`SeatingService.complete` can call `observe` unconditionally.

## Key decisions and trade-offs

I chose brute-force enumeration over connected subsets, capped at three tables, rather than a
smarter search. A dining room has tens of tables, C(n, 3) is a few thousand tuples, and the code is
obviously correct — you can read `candidate_combos` and believe it. The cap is doing the real work:
without it the search is exponential and the answer is operationally useless anyway, because no
host pushes five tables together. I would precompute the legal combinations per zone at startup and
keep them sorted if the floor grew past a hundred tables, which turns the per-request cost into a
scan of a precomputed list.

I chose to block the table for estimate plus clean-down at booking time, and to *shrink* the window
when the party actually leaves, rather than blocking optimistically and extending. Shrinking is
safe: it can only free capacity, and the reservation that follows was already valid. Extending is
the dangerous direction, because the next party is already promised the table. The cost is that an
under-estimate causes real-world chaos the model cannot fix — the design's answer is to make the
estimator learn, not to pretend the estimate is a contract.

I chose one lock for the whole floor. A combination spans several tables, so per-table locks would
mean ordered multi-acquire on every booking and a real deadlock risk for a system doing perhaps one
decision per second. This is the case where the senior answer is "a coarse lock is enough here";
I would revisit only for a chain-wide service where floors are independent, and then the natural
shard is one lock per restaurant, not per table.

I chose a strict FIFO waitlist that blocks when the front party cannot be seated, rather than
skipping ahead to a party that fits. Skipping maximises table utilisation and destroys trust — the
couple watching a later-arriving couple get seated is the whole reason people hate waitlists. If
the business wanted throughput I would make it an explicit `WaitlistPolicy` seam with a bounded
skip window, so the unfairness is capped and visible.

## Concurrency and failure modes

The race is two hosts committing overlapping reservations for the same combination. `hold` performs
the search and all the `occupy` writes inside `_floor_lock`, so the loser re-searches against the
winner's writes and either lands on another combination or gets `SlotUnavailableError`.
`quote_wait` takes the same lock, so a quote is a consistent snapshot — but it is only a snapshot,
and by the time the guest says yes a reservation may have taken the slot. That is why
`seat_next_walk_in` re-checks availability rather than trusting the quote.

The failure the design cannot fix is a party that stays past its window. The tables are marked free
at the predicted end and the next reservation is told to sit down at an occupied table.
`TableSchedule.resize` is the hook — a host who marks the cover long extends the block and the next
party's quote updates — but the reservation that was already confirmed for that slot is now wrong,
and the only real remedy is a re-seat onto a different combination or an apology. Making the
estimator adaptive reduces the frequency; nothing eliminates it.

A crash between hold and confirm leaves tables blocked until the TTL sweep, which is deliberately
short here (minutes, not the hotel's twenty) because the floor is small and the contention window
is a single service. Clock skew is a non-issue for the schedule, which is in wall-clock service
time, but matters for hold expiry, which is why that uses an injected monotonic clock instead.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The resource has no known release time. A party seated at 19:00 with a
> 90-minute estimate is still ordering dessert at 21:00, and the schedule has already promised
> that combination to a confirmed 20:45. Every quote, every booking limit and every waitlist
> position downstream is derived from a number that is wrong in both directions.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Tables, zones, parties and reservations are objects; reservation state is a closed enum with a guarded transition.
- A party is seated on a single table that fits, and the table is blocked for a window rather than a point in time.

### Senior — expected
- The allocation unit is a **combination** of tables, and combining respects adjacency and zone — a party of six is a two-top joined to an adjacent four-top, not a rejection.
- Turn time is an estimate behind a seam, fed by actual completed covers, not a constant baked into the booking method.
- The block covers the predicted turn *plus* clean-down, and an early departure shrinks the window — shrinking is safe, extending is not.
- "No combination can ever seat this party" and "it fits but not at this slot" are distinct errors: one is permanent, the other is a retry.

### Staff — differentiators
- Says a single floor lock is the right call here and gives the reason (one seating decision per second, combinations span several tables so per-table locks mean ordered multi-acquire) instead of reaching for fine-grained locking reflexively.
- Chooses strict FIFO on the waitlist over throughput, names the trust cost of skipping ahead, and proposes a bounded skip window as the seam if the business wants the utilisation.
- Admits the overrun is unfixable by the model — the estimator only reduces its frequency — rather than pretending the estimate is a contract.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Treating a table as the allocation unit. The moment the interviewer says "we can push tables
together", availability becomes a search over connected subsets and a per-table lookup is wrong.

Allowing any set of tables to combine. Combining must respect adjacency and zone, or you seat a
party of eight half indoors and half on the patio; the connectivity check is three lines and it is
the difference between a toy and a design.

Assuming a fixed turn time and never revisiting it. It is the assumption every downstream number
depends on, and the interviewer will ask what happens when it is wrong.

Seating a party of two at a six-top because it was the first free table. Waste is a ranking
criterion, and protecting large tables is why the ranker exists.

Forgetting the clean-down gap, so the schedule says a table is free the instant the previous party
stands up.

Quoting a wait by dividing the queue length by some average. The correct quote is derived from the
actual schedule: the earliest instant a legal combination is free for the predicted duration.

## Follow-up questions

1. **How would you handle reservations with a hard end time, like pre-theatre seating?** Pass an
   explicit window into `hold` instead of deriving the end from the estimator, and treat the
   estimate as a lower bound. The schedule already stores arbitrary intervals.
2. **How do you stop the floor fragmenting — small parties scattered so no six-top can be formed?**
   That is a bin-packing concern and it belongs in `CombinationRanker`: penalise combinations that
   consume a table adjacent to a currently-free one, which is a lookahead the ranker can compute.
3. **How would you support online reservations for a whole service at once?** Precompute the
   feasible start times for each party size by walking the union of table free-intervals, and cache
   it per service; each booking invalidates only the combinations it touches.
4. **What about no-shows?** Add a grace period after the reservation start, then a `no_show`
   transition that releases the tables — the state is already in the enum. Charge via a deposit
   policy, which is a new seam and does not touch seating.
5. **How would the estimator use more than party size?** `TurnTimeEstimator` receives the party
   size today; widen it to take the `Reservation` and it can key on time of day, zone, day of week
   or the guest's history without any other class changing.
6. **How do you handle a large group that needs the private room?** Model the room as a zone with
   one table, and put the "large parties may only use this zone" rule into the ranker or into a
   pre-filter on `candidate_combos`.
7. **What changes across multiple restaurants?** One `SeatingService` per restaurant, each with its
   own floor and lock, and a thin router above them. Nothing in the core assumes a single floor
   except the coarse lock, which becomes per-restaurant naturally.

## Complexity

`candidate_combos` is O(C(n, 3) * k) for n tables, with the connectivity check O(k * degree) per
candidate; precomputing per zone at startup makes the per-request cost a linear scan of the ranked
list. `TableSchedule.is_free` is O(m) in that table's intervals, which is a handful per service.
`hold` is therefore O(combos * k * m), and `quote_wait` multiplies that by the number of candidate
instants, which is bounded by the intervals on the relevant tables. `observe` is O(1). Space is
O(n) tables plus O(R) reservations plus O(R * k) schedule entries.

## Run it

```bash
python3 problems/restaurant-management/solution.py
```

The demo seats a two-top on an exact-fit table, pushes a two-top and a four-top together for a
party of six, sends the next six to the patio pair, refuses a party of twelve outright, and quotes
a two-hour wait to a walk-in. It then shows a party leaving early — the estimator learns from the
short cover and the waitlisted party is seated well ahead of its quote — followed by a ranker swap
that changes which table a two-top gets, a cancellation freeing a slot, and a TTL sweep.
