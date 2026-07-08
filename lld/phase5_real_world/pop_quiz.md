# Pop Quiz — Low-Level Design, Phase 5: Real-World LLD

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> design decisions an interviewer actually probes — not every edge case. If you
> can answer all of a design's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech parking_lot`

<!-- FORMAT: `## Design — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Design` + number. -->

## Parking Lot — `day_35_parking_lot.py`
1. Name the core entities and how they nest (lot → … → vehicle).
2. How does the design decide which spots a vehicle can use WITHOUT a chain of `isinstance` / `if vehicle_type == ...` checks?
3. Which pattern makes pricing swappable, and where does it plug in?
4. Walk the `park_vehicle` algorithm — how is a spot found and a ticket produced?
5. Why is `ParkingLot` described as a Facade, and what does that buy the caller?
6. The lot must be thread-safe for concurrent entry/exit. Where is the race, and how would you guard it?
7. How do you extend the design for EV-charging or handicapped spots without rewriting `park_vehicle`?
8. What's the key tradeoff between the Singleton and dependency-injection approaches for the lot instance?

## Library Management System — `day_36_library_system.py`
1. Name the main services under the `Library` facade and what each owns.
2. How is a Book's multiple-copies requirement modeled, and what two counters track availability?
3. Which pattern handles overdue fines, and why not hard-code the fine formula?
4. Walk the `borrow` flow — what three checks gate a successful borrow?
5. How is an overdue fine computed on return, and what determines "overdue"?
6. Why is `Catalog` a separate class (Repository), and what does it isolate?
7. A book is borrowed and someone wants it — how does the design extend to reservations, and what pattern notifies the waiter?
8. Where's the concurrency risk in borrow/return, and what invariant must a lock protect?

## Elevator System — `day_37_elevator.py`
1. Name the core classes and how a floor request flows from button press to an elevator moving.
2. Which pattern makes the dispatch policy swappable, and name two concrete strategies.
3. How does `NearestElevatorStrategy` score a same-direction elevator vs an idle one vs one going the wrong way?
4. How does an `Elevator` decide its `direction`, and what does `step()` do each tick?
5. What's the difference between a hall call (`request_elevator`) and a car call (`select_floor`)?
6. Why model direction/door as explicit states rather than booleans, and which pattern is that?
7. The SCAN/LOOK "elevator algorithm" — what's the core idea and why is it efficient?
8. How would you add emergency/fire-service priority without touching the normal dispatch path?

## Snake & Ladder — `day_38_snake_and_ladder.py`
1. Name the core classes and which one owns the turn loop.
2. How are snakes and ladders stored for O(1) landing lookup, and what does `get_final_position` return?
3. What board-integrity rule is enforced when adding a snake/ladder, and where?
4. Walk `play_turn` — what's the sequence from roll to win check?
5. What's the "overshoot" rule when a roll would exceed the final square, and how is it handled?
6. Which pattern makes the die pluggable, and why would you want that?
7. How does turn rotation work across N players, and where does it advance?
8. How would you add a "bonus turn on rolling a 6" special square without rewriting `play_turn`?

## Splitwise — `day_39_splitwise.py`
1. Name the core classes and what `BalanceSheet` stores.
2. Which pattern models the split types, and name the three concrete splits.
3. How does `EqualSplit` guarantee the shares sum exactly to the amount despite rounding?
4. What validation do `ExactSplit` and `PercentSplit` each enforce before returning shares?
5. How does `add_expense` update net balances between payer and participants?
6. Explain the debt-simplification algorithm — what's the goal and how does the greedy match work?
7. Why are all money amounts `round(..., 2)` everywhere — what bug is being avoided?
8. How would you add a "split by shares/weights" type, and what stays untouched?

## Rate Limiter — `day_40_rate_limiter.py`
1. Which pattern lets you swap algorithms behind one interface, and what two methods does the interface expose?
2. Explain Token Bucket — how do refill and consumption work, and what behavior does it uniquely allow?
3. What is the Fixed Window Counter's headline flaw, and when does it bite?
4. How does Sliding Window Log work, and what's its cost tradeoff vs the others?
5. Compare the four algorithms on accuracy, memory, and burst handling.
6. Why is every strategy wrapped in a `threading.Lock`, and what's the race without it?
7. Token Bucket stores `[tokens, last_refill_time]` per key and computes refill lazily — why lazy instead of a background timer?
8. For millions of users this is single-process/in-memory. What breaks in a distributed deployment and how do you fix it?

## Pub-Sub Messaging — `day_41_pub_sub.py`
1. Name the core classes and the role of the `MessageBroker`.
2. Which two patterns are at the heart of this design, and what does each contribute?
3. How does `FilteredSubscriber` add per-subscriber filtering without changing the broker or the wrapped subscriber?
4. Walk a `publish` call from broker to delivered count.
5. What does the `on_message` return value mean, and how does the topic use it?
6. Why does a failing subscriber not break delivery to the others?
7. What does "at-least-once delivery" require, and what's missing here to guarantee it?
8. How does pub-sub differ from the plain Observer pattern, and what does the topic indirection buy you?

## Logger Library — `day_42_logger.py`
1. Name the core classes and what the client passes on each `log()` call (and what it does NOT pass).
2. How does a message get routed to the right sink if the caller never names a sink?
3. Which pattern makes sinks pluggable, and how does `SinkRegistry` avoid an `if sink_type == ...` ladder?
4. Why is `Logger` a Singleton, and what's the standard testability objection to that?
5. How does level-based filtering work — both the global min level and per-sink levels?
6. Where is the timestamp added, and why there rather than at the call site?
7. What does `config_from_dict` do, and why decouple config from code (Builder)?
8. How would you add a `DatabaseSink` — which files/classes change and which don't?

## ATM — `day_43_atm.py`
1. Name the core entities and what `CashInventory` maps.
2. Which pattern models the ATM lifecycle, and name the states in order.
3. Why does the State pattern beat a big `if self.status == ...` guard for the "invalid in current state" checks?
4. Walk the greedy withdrawal algorithm — how are denominations chosen and when does it FAIL?
5. Give a case where the ATM has enough total cash but withdrawal still fails, and why greedy can miss a valid combination.
6. Why are amounts kept as integers (rupees/smallest unit) rather than floats?
7. Only `PinVerifiedState` permits withdraw/deposit — how is that enforced across the state classes?
8. What is `withdraw_unsafe` for, and what does its existence tell you about the state guard?

## Vending Machine — `day_44_vending_machine.py`
1. Name the states in the state machine and the transitions between them.
2. Why is this "the canonical State-pattern problem" — what makes a status-flag approach rot?
3. Which pattern handles change-making, and why validate change availability BEFORE committing to dispense?
4. Walk the `select` → `dispense` happy path, including where the float is committed.
5. How does cancel/refund work, and why is it safe in both HasCoin and Dispensing states?
6. Why are coins kept in cents as an enum rather than float dollars?
7. When and how does the machine transition to SOLD_OUT, and what does it reject there?
8. Greedy change-making is used — when is greedy provably optimal, and when would it fail to make change that exists?

## Movie Ticket Booking — `day_45_booking_service.py`
1. Name the entity hierarchy from City down to Seat, and what a `Show` owns.
2. What is THE hard part of this problem the interviewer drills into, and which mechanism solves it?
3. Walk the seat lifecycle statuses and the three operations that transition them.
4. Why is `hold_seats` "validate ALL before mutating ANY" — what property does that give a multi-seat request?
5. How does the in-process lock table map to a real production implementation?
6. Walk `confirm_booking` — what happens on payment success vs decline?
7. What role does the `SeatHold` TTL play, and what background process does it imply?
8. Which pattern isolates the payment integration, and why put a seam there?

## Tic-Tac-Toe — `day_46_tic_tac_toe.py`
1. Name the classes and the clean separation of concerns between Board, Player, and Game.
2. What's the naive win-detection approach and its cost, and what does this design use instead?
3. Explain the signed-counter win trick — how do X and O contribute, and what signals a win?
4. Which pattern decouples "how a move is chosen" from the game loop, and name two strategies.
5. How does the design generalize from 3×3 to N×N with K-in-a-row, and where does win detection branch?
6. What are the terminal states and how does `Game.play` detect each?
7. Why does making players Strategy-driven (scripted/bot) matter for testing this LLD?
8. What's the next step up from `FirstAvailableStrategy` for an unbeatable bot?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Parking Lot
1. `ParkingLot` (facade) → `ParkingFloor[]` → `ParkingSpot[]` → each spot optionally holds a `Vehicle`. Supporting types: `Vehicle` (Motorcycle/Car/Truck via `VehicleType`), `ParkingSpot` (Compact/Regular/Large via `SpotType`), `Ticket` (links vehicle+spot+entry time), and a `PricingStrategy`.
2. Enums (`VehicleType`, `SpotType`) plus a `VEHICLE_SPOT_MAP` lookup table that says which spot types each vehicle fits. Fit checks are dictionary lookups, not type branches — new types are a map entry, not new `if`s.
3. Strategy — `PricingStrategy` (ABC) with `HourlyPricing`, `FlatRatePricing`. The lot holds one and calls `pricing.calculate(ticket)` on exit, so you swap pricing without touching `ParkingLot`.
4. Iterate floors in order; each floor's `find_available_spot(vehicle_type)` returns the first available spot whose type is in the vehicle's valid set; `spot.park(vehicle)`, mint a `Ticket` with an incremented id, store it in `_active_tickets`, return it. If no floor has a spot, raise "No available spot."
5. It's the single entry point (`park_vehicle` / `unpark_vehicle` / `display_availability`) that hides floors, spots, tickets, and pricing. The caller never touches the internal composite tree.
6. Two callers can both see the same spot as available and both `park`, or double-dispense. Guard the find-and-park as one atomic critical section (a lock per floor/lot, or an atomic compare-and-set on `spot.vehicle`), so the check and the claim can't interleave.
7. Add a new `SpotType` (e.g. EV) and extend `VEHICLE_SPOT_MAP`; optionally a priority/assignment strategy. `park_vehicle`'s loop is unchanged because it's driven by the map, not hard-coded types.
8. Singleton guarantees one lot and is convenient globally, but it's global mutable state — hard to test, hidden dependency, awkward with multiple lots. DI passes the lot in explicitly: more wiring, but testable and flexible. The lesson prefers DI.

## Library Management System
1. `Catalog` (search + book storage/Repository), `MemberRegistry`/`_members` (members), `BorrowingService` (borrow/return/renew + records), `ReservationService` (reserve/fulfill), `FineCalculator` (Strategy), `NotificationService` (Observer). `Library` is the facade tying them together.
2. A `Book` has `total_copies` and `available_copies`; adding an existing ISBN increments both. `is_available` is `available_copies > 0`. Borrow decrements available, return increments it.
3. Strategy — `FineStrategy` (ABC) with `DailyFine(rate_per_day)`. Fines vary (weekend, holiday, member tier), so you make the policy pluggable instead of baking a formula into the return path.
4. (a) Book must exist, (b) a copy must be available (`is_available`), (c) the member must be under `max_books`. Then decrement copies, append the ISBN to the member, create a `BorrowRecord` with a 14-day due date.
5. On return, set `return_date`; if `is_overdue` (return/now past `due_date`), days = `(return_date - due_date).days`, fine = `fine_strategy.calculate(days)`. Otherwise 0.
6. `Catalog` is the data-access layer (Repository) for books — add/find/search. It isolates storage/query from the borrowing logic, so you could swap an in-memory dict for a DB without touching `BorrowingService`.
7. When no copy is available, queue a reservation; when a copy is returned, fulfill the head of the queue. Observer (`NotificationService`) notifies the waiting member that the held title is now available.
8. Concurrent borrows of the last copy can both pass the `is_available` check and drive `available_copies` negative. A lock must make the check-and-decrement (and the member-count check) atomic per book.

## Elevator System
1. `ElevatorSystem` (facade) holds `Elevator[]` and a `SchedulingStrategy`; a `Request` (floor + direction). A hall call → `request_elevator` → strategy assigns an elevator → `elevator.add_destination(floor)` → `step()` moves it toward destinations.
2. Strategy — `SchedulingStrategy` (ABC). Concretes: `NearestElevatorStrategy`, plus SCAN and LOOK are named as the classic elevator algorithms.
3. Idle elevator: cost = raw distance to the request. Same-direction and correctly positioned (UP and at/below the floor, or DOWN and at/above): cost = the along-the-way distance. Wrong direction / would have to reverse: distance **+ 10 penalty**. Pick the minimum-cost elevator.
4. `_update_direction`: IDLE if no destinations, UP if all destinations are above the current floor, DOWN if all below. `step()` moves one floor in the current direction; if it lands on a destination it discards it, recomputes direction, and returns the arrival floor.
5. Hall call (`request_elevator(floor, direction)`) is the outside button — the system chooses which elevator answers. Car call (`select_floor(elevator_id, floor)`) is the inside button — a destination added to a specific elevator.
6. `Direction` and `DoorState` are enums so illegal combos are impossible and behavior/rendering keys off named states, not overlapping booleans. That's the State pattern (the lesson lists State for door/direction lifecycle).
7. SCAN/LOOK: keep moving in one direction serving every request along the way, then reverse and sweep back (LOOK reverses as soon as there's nothing further ahead). It avoids thrashing back and forth and bounds the worst-case wait — the disk-scheduling "elevator algorithm."
8. Add a priority/emergency request type and a strategy (or a pre-empt hook) that overrides normal assignment — the dispatch is already behind `SchedulingStrategy`, so emergency handling is a new strategy or a flag, not a rewrite of `ElevatorSystem`.

## Snake & Ladder
1. `Board` (size + snakes/ladders maps), `Player` (name + position), `Dice` (roll), and `SnakeLadderGame`, which owns the turn loop, current-player index, and winner.
2. Two dicts: `_snakes` maps head→tail, `_ladders` maps bottom→top. `get_final_position(pos)` returns `(final_position, event_description)` — the tail/top if the square is a snake head/ladder bottom, else the position unchanged.
3. When adding a snake its head must not already be a ladder bottom (and vice versa) — enforced in `Board.add_snake`/`add_ladder`, which raise on conflict. (Plus `Snake` requires head > tail, `Ladder` bottom < top.)
4. Roll die → `new_pos = position + roll`. If `new_pos > size`, stay put (overshoot). Else resolve snake/ladder via `get_final_position`, move there, and if `position >= size` set the winner. Then advance `current_player_idx`.
5. If the roll would carry you past the final square you don't move — you must land exactly on (or, per this code, `>=`) the last square to win, so an overshoot forfeits the turn's movement.
6. Strategy — `Dice` is pluggable, so you can substitute a loaded/weighted or multi-face die without changing the game loop.
7. `_current_player_idx = (idx + 1) % len(players)` at the end of each `play_turn`, cycling through the player list. `current_player` reads that index.
8. Add a special-squares map (square→effect) or subclass the board/turn rule and consult it after moving — the fixed `play_turn` template calls a hook, so bonus/skip turns don't rewrite the core sequence.

## Splitwise
1. `User`, `Expense` (payer + amount + `shares`), a `SplitStrategy`, and `BalanceSheet`, which stores a nested `balances[a][b]` = how much a owes b (net, signed). `SplitwiseApp` is the facade.
2. Strategy — `SplitStrategy.calculate_shares` returns `{user_id: amount_owed}`. Concretes: `EqualSplit`, `ExactSplit`, `PercentSplit`.
3. It rounds each share to 2 dp, sums them, and pushes the leftover `diff = amount - sum(shares)` onto the first participant so the shares total exactly the expense (no penny lost/gained to rounding).
4. `ExactSplit`: the supplied exact amounts must sum to the expense (within 0.01) or it raises. `PercentSplit`: the percentages must sum to 100 (within 0.01) or it raises, then converts each percent to an amount.
5. For each participant's share (excluding the payer), `balances[participant][payer] += share` and the mirror `balances[payer][participant] -= share` — participants now owe the payer, payer is owed.
6. Goal: settle everyone with the fewest transactions. Compute each person's NET position, split into creditors (positive) and debtors (negative) sorted by magnitude, then greedily match the biggest debtor to the biggest creditor for `min(debt, credit)`, advancing whichever hits zero. Produces a minimal-ish `(debtor, creditor, amount)` list.
7. Floating-point money accumulates representation error; rounding to 2 dp at every step (shares, balances, settlements) keeps cents exact and stops tiny residues from showing as nonzero debts. (Integers/cents would be even safer.)
8. Add a `SharesSplit` strategy (weights → proportional amounts) and register it in the app's `_strategies` map. `Expense`, `BalanceSheet`, and the facade flow are untouched.

## Rate Limiter
1. Strategy — `RateLimitStrategy` (ABC) with `is_allowed(key)` and `get_remaining(key)`. `RateLimiter` is a facade wrapping any strategy and returning a `RateLimitResult`.
2. A bucket holds up to `capacity` tokens and refills at `refill_rate` tokens/sec; each request consumes one, denied when empty. It uniquely allows **bursts** up to capacity while enforcing the average rate over time.
3. It can allow up to **2× the limit at a window boundary** — a burst at the end of one window plus a burst at the start of the next both count as "in limit," so two windows' worth land in a short span.
4. It stores a timestamp per request in a deque, evicts those older than the window, and counts what's left. Most accurate (true rolling window, no boundary burst) but **O(N) memory per key** in the number of requests in the window.
5. Token Bucket: good accuracy, O(1)/user, allows bursts. Fixed Window: fair accuracy, O(1)/user, 2× burst at boundary. Sliding Window Log: best accuracy, O(N)/user, no burst. Sliding Window Counter: good accuracy, O(1)/user, weighted (interpolates across windows).
6. `is_allowed` does read-modify-write (refill/check/decrement, or clear/increment). Two threads could both read "under limit" and both increment, letting extra requests through or corrupting the counter. The lock makes each check atomic.
7. Lazy refill computes `elapsed * rate` on access, so idle keys cost nothing and there's no timer thread per key — it scales to millions of keys without background work; a timer per bucket would be prohibitive.
8. In-memory state lives in one process, so N app servers each enforce their own limit (effectively N× the real limit) and lose state on restart. Fix: move counters to a shared store (Redis) with atomic ops / Lua scripts (e.g. `INCR`+`EXPIRE`, or a token-bucket script) so all servers share one limit.

## Pub-Sub Messaging
1. `Message` (id, topic, payload, timestamp, headers), `Topic` (its subscriber list + message log), `Subscriber` (ABC with `on_message`), and `MessageBroker` — the central hub that creates topics, routes subscriptions, and publishes.
2. Observer (Topic notifies its subscriber list — the core subscribe/notify) and Mediator (the broker coordinates publishers and subscribers so neither references the other). Decorator (`FilteredSubscriber`) and Facade (broker) are secondary.
3. It's a Decorator: it wraps an inner `Subscriber`, applies `filter_fn(message)` in its own `on_message`, and only forwards matching messages (returning True/ack for filtered-out ones). Neither the broker nor the wrapped subscriber changes.
4. `broker.publish(topic, payload)` mints a `Message` with a counter id, ensures the topic exists, and calls `topic.publish(msg)`, which appends to the log and calls `on_message` on each subscriber, counting acks and returning the delivered count.
5. `on_message` returns True when the subscriber acknowledges (successfully processed) the message. The topic counts only Trues as delivered; a False or exception means not-acked.
6. `topic.publish` wraps each `on_message` in try/except and logs failures, so one subscriber raising doesn't abort the loop — the remaining subscribers still receive the message.
7. At-least-once = every subscriber eventually gets the message, redelivering on failure/no-ack. This design detects non-ack (return value / exception) but has no retry, no persistence, and no redelivery — so it's best-effort; you'd add a retry queue / durable log / dead-letter queue.
8. Plain Observer wires subject→observers directly (tight coupling, one subject). Pub-sub adds a topic/broker layer between publisher and subscriber, so they're fully decoupled — publishers don't know subscribers, topics fan out to many subscribers, and you can scale/route/persist per topic.

## Logger Library
1. `Logger` (facade/singleton), `LogLevel` enum, `Message` (content, level, namespace, timestamp), `Sink` (ABC) with `FileSink`/`ConsoleSink`, `LoggerConfig`, `SinkConfig`, and `SinkRegistry`. The client passes **content, level, namespace** — it does NOT name a sink.
2. Routing is by level: each configured sink carries the set of levels it accepts; `log()` iterates sinks and writes to those whose level set contains the message's level. The caller stays sink-agnostic.
3. Strategy — pluggable `Sink` implementations. `SinkRegistry` maps `sink_type` string → `Sink` class and instantiates via `SinkClass(**options)`, so adding a sink is a `register()` call, not a new branch in a factory `if`.
4. One logger per process gives a single shared config/sink set and a global access point. The objection: global mutable state is hard to isolate in tests (shared instance across tests, hidden dependency) — DI is often cleaner.
5. Two layers: a global `log_level` drops any message below the minimum before formatting; then per-sink `levels` sets decide which sinks receive a message that passed the global gate.
6. In `log()`, when the `Message` is constructed (`timestamp` default), then formatted with the configured `ts_format`. Centralizing it guarantees one consistent, config-driven timestamp for every sink rather than each call site formatting its own.
7. `config_from_dict` builds a `LoggerConfig` from a plain dict (e.g. YAML) — pulling out `ts_format`/`log_level` (global) and `sink_type`/`levels`, with everything else going into sink `options`. Decoupling config from code (Builder) lets you re-point sinks/levels/format without recompiling.
8. Write a `DatabaseSink(Sink)` and `_SINK_REGISTRY.register("DATABASE", DatabaseSink)`. `Logger`, `LogLevel`, `Message`, `LoggerConfig`, and the routing loop are untouched — the registry + Strategy seam absorbs the new type.

## ATM
1. `Denomination` (enum, face value), `CashInventory` (maps denomination→count, with add/deduct/total), `WithdrawResult`/`DepositResult` value objects, and `ATM` (holds inventory + current state).
2. State — `ATMState` (ABC) with `IdleState → CardInsertedState → PinVerifiedState`, cycling back to Idle on eject.
3. Each state overrides only the operations legal in it; everything else inherits a default "Invalid in current state." Adding/removing a state is a class, not another branch in an ever-growing conditional — behavior is co-located with the state.
4. Greedy: sort denominations high→low; for each, take `min(available, remaining // value)` notes, subtract from `remaining`. If `remaining != 0` at the end, it FAILS ("cannot form exact amount"). It also fails up front if amount ≤ 0 or exceeds total inventory. On success it deducts from inventory.
5. Total value is enough but the specific denominations can't form the amount exactly (e.g. need to make 30 with only 20s and a 20-remainder of 10 that isn't stocked). Greedy also can miss combinations a smarter (DP) search would find — taking the largest note first can strand a remainder that a different mix would have covered.
6. Money in floats introduces representation error and rounding bugs; integer smallest-units make totals and comparisons exact.
7. Only `PinVerifiedState` overrides `withdraw`/`deposit` to call the ATM's `_do_withdraw`/`_do_deposit`; every other state inherits the base "invalid" response, so the guard is structural — you can't reach the transaction from the wrong state.
8. `withdraw_unsafe`/`deposit_unsafe` bypass the state machine (admin/tests) by calling the internal `_do_*` directly. Their existence shows the real safety lives in the **state guard**, not in `_do_withdraw` — the internals assume they're only reached from `PinVerified`.

## Vending Machine
1. `NoCoinState`, `HasCoinState`, `DispensingState`, `SoldOutState`. Transitions: NoCoin --insert--> HasCoin --insert(top-up) stays / --select(funds+change OK)--> Dispensing --dispense--> NoCoin (or SoldOut when the last item leaves); cancel from HasCoin/Dispensing refunds → NoCoin/SoldOut.
2. Behavior depends entirely on what the machine is currently doing — "dispense" is meaningless before paying, "insert" tops up after paying, everything is locked during dispensing. A big `if self.status == ...` ladder duplicates this across every method and rots; making each phase a State object co-locates the rules.
3. Strategy — `ChangeMaker` (`GreedyChangeMaker`). You validate `make_change(change_due, projected_float)` in `HasCoinState.select` **before** entering Dispensing so you never vend a product and then discover you can't give change — you reject early ("cannot make change, pick cheaper or cancel").
4. `select`: check slot exists, in stock, funds ≥ price, and change is makeable against the projected float; set `_pending` slot, go to `DispensingState`. `dispense`: commit the inserted coins into the float, carve out the change, decrement the slot, reset balance, and go back to NoCoin/SoldOut, returning product + change.
5. Cancel refunds the currently-inserted coins (`_refund_balance`). It's safe because the inserted coins are held separately and only committed to the float at dispense time — in both HasCoin and Dispensing (pre-commit) nothing has been merged into the float yet, so refunding can't overdraw it.
6. Same as ATM: floats cause money rounding bugs. Cents as an enum keep balances/change exact and enumerate the accepted coins.
7. `_idle_or_soldout()` returns `SoldOutState` when every slot is empty; it's invoked after each dispense/cancel, so the machine flips to SOLD_OUT once the last item leaves. There it rejects coins ("returned") and selections until restocked.
8. Greedy is optimal for **canonical** coin systems (like US coins), where largest-first always yields a valid minimal set. For non-canonical denominations greedy can strand a remainder and return None even though a different combination (found by DP) would sum exactly — so greedy may falsely report "can't make change."

## Movie Ticket Booking
1. `City` → `Theater` (belongs to a city, has `Screen`s) → `Screen` (hosts shows) → `Show` (a movie on a screen at a time; owns its `Seat`s keyed by seat_id). Plus `Movie`, `SeatHold`, `Booking`, `Payment`.
2. Concurrency — preventing double booking (two users must never get the same seat for the same show). Solved by a per-show seat lock: seats carry a `SeatStatus`, and `hold_seats` atomically flips AVAILABLE→HELD; the first to hold wins, a second is rejected.
3. `AVAILABLE → HELD → BOOKED` (or HELD → AVAILABLE on release/expiry). `hold_seats` does AVAILABLE→HELD, `confirm_booking` does HELD→BOOKED, `release_hold` does HELD→AVAILABLE.
4. It first checks that EVERY requested seat exists and is AVAILABLE, then flips them all to HELD. This makes a multi-seat request **all-or-nothing (atomic)**: if any one seat is taken, none are held — no partial holds, no silently grabbing the available ones.
5. The in-process check-and-set (validate then flip, uninterrupted) IS the lock here. In production the same invariant is a DB row lock, a unique `(show_id, seat_id)` constraint, or a Redis `SETNX` — same logic, the lock just lives in the datastore.
6. Look up the hold, sum seat prices, call the `PaymentGateway`. On approval: flip the held seats to BOOKED, drop the hold, create and store a `Booking`. On decline: `release_hold` (seats back to AVAILABLE) and raise — so a failed payment never strands seats.
7. The hold is a short-lived lock (`HOLD_TTL`, 5 min) so an abandoned checkout doesn't lock seats forever. It implies a reaper/sweeper (or lazy expiry check) that releases holds whose `expires_at` has passed, returning seats to AVAILABLE.
8. Strategy — `PaymentGateway` (swap card/wallet/mock). The seam isolates the external, slow, failure-prone integration so the booking logic depends on an interface, and you can test with a mock that always approves.

## Tic-Tac-Toe
1. `Symbol`/`GameStatus` enums, `Board` (grid + win detection), `MoveStrategy` (how a move is chosen), `Player` (symbol + strategy), `Game` (turn loop + terminal detection). Board knows only cells/win-lines, Player only how to pick a move, Game owns the loop — clean separation.
2. Naive: rescan the whole board after each move, O(N²). This design keeps incremental signed counters per row, per column, and the two diagonals — O(1) per move.
3. Each move adds +1 for X, −1 for O to the touched row, column, and (if on them) the main/anti diagonal counters. Right after X plays, if any touched counter equals +win_len (or −win_len for O), that line is complete — a win.
4. Strategy — `MoveStrategy.next_move(board, symbol)`. Concretes: `ScriptedStrategy` (replays a fixed move list) and `FirstAvailableStrategy` (first free cell, deterministic bot).
5. `Board` takes `size` and `win_len` (K). For the classic K == N case a full row/col/diagonal counter hitting ±N is a win (O(1)). For K < N it falls back to `_has_k_run`, scanning the four lines through the last move for a K-length run.
6. WIN (the move that just completed a line — `place` returns True) or DRAW (`board.is_full()` with no win). `Game.play` checks `won` first, then fullness, after every move.
7. It makes the game fully deterministic and unattended — scripted move lists or a rule-based bot replace `input()`, so the whole game runs and asserts outcomes without human interaction, which is exactly what you need to unit-test an LLD.
8. Minimax (game-tree search, optimal play) — the standard step up from a first-available/greedy bot to an unbeatable one.
