# Pop Quiz — Low-Level Design, Phase 8: Machine Coding

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> decisions an interviewer actually probes in a timed machine-coding round —
> not every edge case. If you can answer all of a problem's questions, you own
> it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech wallet`

<!-- FORMAT: `## Problem — file` then numbered questions. All answers live under
     the `# ANSWERS` banner at the bottom, same `## Problem` + number. -->

## Machine-Coding Round Playbook — `day_59_machine_coding_playbook.py`
1. What is the single most important fact about this round — what beats what?
2. Walk the standard 5-step loop you run for EVERY machine-coding problem.
3. What's the 90-minute time budget, and which block must never hit zero?
4. Where do you put pattern seams — which pattern for which axis of change?
5. What is the rubric's gating item, and roughly the priority order below it?
6. Name the common mistakes and the rubric point each one costs you.
7. Which clarifying questions are usually load-bearing?
8. What does over-engineering cost you, and how is "just enough design" scored?

## Data-Structure Design Playbook ("design a StickyList") — `day_59b_data_structure_design_playbook.py`
1. In "design a `<made-up-name>`", what is the actual test — the noun or the adjective — and why?
2. How do you disambiguate "Sticky" in one move before choosing any representation?
3. What is the operation-profile method, and what does it protect you from?
4. Why is a plain vector wrong for "sticky = stable handles", and what structure is right?
5. Draw the vector / node-hashmap / flat-hashmap / slot-map tradeoff — where does reference stability live?
6. Two senior signals: what's the hashmap subtlety, and what's the tail-latency fix?
7. What is the actual deliverable candidates run out of time before, and what one sentence expresses "sticky"?
8. What's the time budget for a ~35-45 min ADT round, and what's the recovery line if you've stalled on vector-vs-hashmap?

## Digital Wallet & UPI Payments — `day_60_digital_wallet.py`
1. What are the core entities and interfaces you'd sketch first?
2. What is THE thing PhonePe/Paytm/Razorpay/CRED probe, and how do you build it?
3. How do you make illegal money states (negative balance) unrepresentable?
4. How do you make a P2P transfer atomic — both legs or neither?
5. What is the double-entry invariant, and why does it make reversals trivial?
6. Which patterns go where, and what stays closed for modification?
7. Name the edge cases you must handle explicitly.
8. Live extension: "support refund/reversal" — how, with zero core change?

## E-commerce Order & Inventory — `day_61_ecommerce_order_inventory.py`
1. What are the core entities, and which one owns the correctness crux?
2. Where and how is oversell prevented — what makes reservation safe?
3. Which pattern models the order lifecycle, and what does it make impossible?
4. How do cancel and return restore stock, and how is double-restore prevented?
5. How is the order total computed extensibly?
6. Tricky: two carts fight over the last unit — what guarantees exactly one wins?
7. Live extension: returns after delivery — what does adding it cost?
8. Key tradeoff: "reserve == immediate decrement" vs a hold-with-TTL?

## Coupon / Offer Engine — `day_62_coupon_offer_engine.py`
1. What are the two axes of change, and the two abstractions that isolate them?
2. How does eligibility work — what pattern, and how is an offer deemed eligible?
3. How are stackable vs exclusive offers modeled and selected?
4. Why is `running_total` threaded through the offers as they apply?
5. Buy-X-get-Y-free: which units become free, and how is the discount computed?
6. How does `ctx.add()` guarantee the payable can never go negative?
7. Live extension: a coupon-code-gated offer — how, and the subtle interaction?
8. How do you switch from "stack everything" to "best single offer"?

## Ride-Hailing / Cab Booking — `day_63_ride_hailing.py`
1. What two things do interviewers mutate live, and where do they live?
2. What matching strategies exist, and what's the seam that keeps them pluggable?
3. Why is surge pricing a Decorator and NOT a subclass of StandardPricing?
4. How is the ride lifecycle encoded, and how are illegal transitions caught?
5. Driver availability: where is it flipped, and how is a driver never stranded?
6. How are "no driver available" and cancellation handled cleanly?
7. Which common live extensions does the design already accommodate, and why?
8. Fare rule: at completion, what inputs drive the price?

## In-Memory KV Store / Cache — `day_64_inmemory_kv_store.py`
1. What are the four concerns (entities), each owning one responsibility?
2. Is TTL expiry lazy or eager, and why is the clock injected?
3. How is eviction made pluggable, and which policies are implemented?
4. How are transactions modeled, and what four properties does that buy?
5. What is the tombstone sentinel for?
6. Inside an open transaction, what do reads see, and how does nesting resolve?
7. Live extension: add FIFO eviction — what does it take?
8. When the store is full, what does `_make_room` do before evicting a live key?

## Multi-Channel Notification System — `day_65_notification_system.py`
1. What are the core entities and the three patterns that carry the design?
2. How does a channel hide its transport, and what's the shared interface?
3. How does retry work — what does `max_attempts` count, and what actually sends?
4. How is the do-not-disturb window checked, including the midnight-wrap case?
5. Is an opt-out a failure or a skip, and how is it made auditable?
6. What is the Observer for, and what does it decouple?
7. Live extension: "add WhatsApp" — how many existing lines change, and why?
8. How is the whole flow made deterministic and unattended (no real I/O)?

## Job / Task Scheduler — `day_66_job_scheduler.py`
1. What are the core entities, each owning one concern?
2. Why is the heap keyed by `(-priority, run_at, seq)` — what ordering results?
3. How are dependencies modeled, cycles rejected, and readiness decided?
4. What does `tick(now)` do, and why is it a fixed-point relaxation loop?
5. How does a recurring job re-arm itself after success?
6. How are retry and backoff made swappable without touching the engine?
7. How is the scheduler made deterministic and testable?
8. Live extension: cap runs per tick (max concurrency) — how is it enabled?

## Stock Exchange / Order Matching Engine — `day_67_order_matching_engine.py`
1. What is the #1 correctness rule — at whose price does a trade execute?
2. Price-time priority needs which two data structures, and why two?
3. What are the core entities?
4. How do partial fills work, and when does an order's remainder rest?
5. LIMIT vs MARKET vs IOC: what single decision point separates them?
6. What is lazy heap cleanup, and why does it keep the hot path simple?
7. Why integer ticks for price and quantity?
8. How are best bid, best ask, spread, and depth reported?

## Spreadsheet / Formula Engine — `day_82_spreadsheet_engine.py`
1. Why is `eval()` banned, and what replaces it?
2. What are the core entities and the patterns behind them?
3. How does an edit recompute cells, and why not just recompute the whole sheet?
4. How is a circular reference detected, and why is a rejected edit safe?
5. How are functions (SUM, AVG, ...) made extensible?
6. How is an empty referenced cell valued, and what does divide-by-zero do?
7. How does the parser get operator precedence right without `eval()`?
8. Live extension: "add AVG/MIN/MAX" — what exactly changes?

## Listing Search with Filters — `day_83_listing_search.py`
1. What are the three composable stages of the search pipeline?
2. How are filters modeled, AND-combined, and what are amenities-subset semantics?
3. How is a multi-key sort made stable AND fully deterministic?
4. What does pagination return, and what happens on an out-of-range page?
5. Why keep filter/sort/paginate as separate stages instead of one function?
6. Live extension: geo-distance or keyword filter — what does adding it touch?
7. Name the edge cases the demo must cover.
8. What is the split of responsibility between Catalog and SearchEngine?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Machine-Coding Round Playbook
1. A PARTIALLY-complete program that RUNS and demonstrates the happy path beats
   a "complete" design that does not run. Interviewers run your code;
   compile/runtime failure at the end is the most common way strong candidates
   fail.
2. CLARIFY (lock scope, surface the extension axis) → ENTITIES & INTERFACES
   (name the nouns and the ABC seams) → HAPPY PATH FIRST (one golden flow, no
   edge cases) → MAKE IT RUNNABLE EARLY (write main() and run it ASAP) → THEN
   EXTEND (edge cases, second strategy, the live extension). Same order every
   problem.
3. 10 clarify / 15 core design / 45 implement / 10 demo / 10 extension-or-buffer.
   The demo (driver) block must NEVER hit zero — an unproven design reads as
   incomplete.
4. One ABC per real extension axis: Strategy for pluggable rules (coupons,
   pricing, payment, matching), State for lifecycles (order/ride status),
   Observer for fan-out (notifications, status hooks), Factory for creation
   (channels). Put the seam exactly where the problem will extend.
5. Gating: WORKING DEMO FIRST (does it run?). Then in priority order: class
   design & SRP (cohesive classes, no God class) → extensibility/OCP (new type
   without editing existing classes) → correctness & edge cases → cleanliness
   (enums over magic strings, small methods) → appropriate patterns without
   over-engineering.
6. No working main() → auto-fail on rubric #1; premature abstraction → burns the
   clock and questions judgement; ignoring edge cases → correctness; God classes
   → SRP; no enums/interfaces (magic strings, if/elif on type) → no OCP seam;
   hard-coding rates/rules → can't extend; no demo left → design unproven;
   re-reading the problem → you didn't clarify up front.
7. Scope (which flows in/out today), multiplicity (one user/warehouse or many),
   the extension axis ("more coupon types / payment methods?"), concurrency
   (single-threaded ok or thread-safe?), money as integer paise/cents, and
   idempotency (can the same request arrive twice?).
8. A pattern with no extension behind it is a liability — it burns the clock and
   reads as poor judgement (AbstractCouponFactoryBuilderVisitor for a 90-min
   build). "Just enough design" is itself a scored signal, so you match seams to
   the actual axes of change, no more.

## Data-Structure Design Playbook ("design a StickyList")
1. The ADJECTIVE. The noun is just the rough shape — every container is some
   kind of "list"/map/queue. The adjective ("Sticky", "versioned", "LRU")
   compresses the ONE property they want you to design around. Anchoring on the
   noun (List → vector) is the classic miss.
2. State its 2-3 candidate meanings (stable handles / access-affinity / tombstone)
   and force a yes-no scenario the interviewer must answer: "if I hold a handle
   to X and then erase a neighbour Y, is my handle to X still valid and pointing
   at X?" That single question collapses the ambiguity — asking it is the signal.
3. Derive the structure from the OPERATION PROFILE = operations × frequency ×
   guarantees (index vs key lookup, ordered vs access-order iteration, handle
   STABILITY, ordering, p50-vs-tail latency, allocation, concurrency). It stops
   the name from picking the representation and makes the choice falsifiable.
4. Vector erase shifts every later element's index and growth reallocates the
   buffer — both invalidate outstanding handles, so locality is moot. Right
   answer: a SLOT MAP — contiguous storage + free-list + generational handles
   (index, generation): O(1) erase, stable handles, safe stale detection (no ABA).
5. vector: O(1) index, no key lookup, best locality, NO stability. node hashmap:
   O(1) key, pointer-chasing/worst locality, stable. flat hashmap: O(1) key, good
   locality, NOT stable (rehash moves). slot map: O(1) handle, best locality,
   STABLE. Reference stability lives in node-hashmap and slot-map only.
6. (a) "Hashmap" is underspecified: a node-based `unordered_map` pointer-chases
   and destroys the cache locality you wanted — the locality-preserving choice is
   a FLAT/open-addressing map. (b) vector realloc AND hashmap rehash are both p99
   spikes; pre-size/`reserve()` an arena so growth never hits the hot path.
7. The API + INVALIDATION CONTRACT — for an ADT the interface IS the design
   (signatures + per-op Big-O). The one sentence that expresses "sticky":
   "erase invalidates ONLY that handle; every other handle stays valid and keeps
   pointing at the same element."
8. ~5 disambiguate / ~10 profile + tradeoff / ~15 implement one structure /
   ~5 API + Big-O / ~5 edge cases. Recovery line: "Given usage X I commit to a
   slot map; here's the API and Big-O; if lookups were by external key I'd add a
   flat index map — let me build the slot map fully." Commit, land one complete
   design, don't explore two forever.

## Digital Wallet & UPI Payments
1. Money (value object, integer paise), Wallet (owns balance, only credit/debit
   mutate it), LedgerEntry (one signed leg), Transaction (balanced entries +
   status + request_id), Ledger (append-only), PaymentGateway (Strategy for
   top-up source), and TransactionService (Facade + idempotency cache).
2. IDEMPOTENCY. Every mutating request carries a client-supplied request_id keyed
   to the Transaction it produced; a replay returns the ORIGINAL result and moves
   zero additional money. Implemented as a `request_id -> Transaction` cache
   checked at the top of every mutating method.
3. Money is a frozen value object in integer paise whose `__post_init__` rejects
   negatives; Wallet.debit raises InsufficientFundsError instead of going below
   zero. Illegal states are unconstructable, and float rounding bugs are gone.
4. Debit the source, then credit the destination inside a try/except; if the
   credit fails, credit the debit back (rollback). Both legs move or neither —
   no wallet is left half-updated.
5. Every transaction's signed legs sum to exactly zero (`net_paise() == 0`),
   enforced by Ledger.record. Because money only ever moves through balanced
   entries, a reversal is "just another balanced transaction" (flip every leg's
   sign) and you can assert the whole ledger balances at any time.
6. Strategy = PaymentGateway (swap top-up source / decline logic); Facade =
   TransactionService (one API over wallets + ledger + idempotency); Value Object
   = Money; lightweight State = TransactionStatus. New gateways, cashback,
   decline rules, and reversal all bolt on without editing Wallet or Ledger (OCP).
7. Insufficient balance (reject, no partial move), atomic rollback on a failed
   leg, idempotent replay (no double charge), a declined gateway top-up, and the
   double-entry-balances-to-zero invariant.
8. `reverse_transaction()` posts a compensating double-entry txn (flip each
   original leg's sign, re-apply the balance moves) and flips the original to
   REVERSED. Only a SUCCESS non-reversal txn can be reversed, and the reversal is
   itself idempotent. Wallet/Ledger are untouched (OCP).

## E-commerce Order & Inventory
1. Money, Product, InventoryRepository (single source of truth for stock),
   CartItem/Cart, Order/OrderLine, OrderState subclasses, PricingStrategy, and
   OrderService (Facade). InventoryRepository owns the correctness crux.
2. In exactly ONE place: `InventoryRepository.reserve()`. It validates the WHOLE
   basket first, then mutates — so if any line is short, ALL stock is left
   untouched (all-or-nothing, never partial, never negative). Placement funnels
   through here, so two orders can't both take the last unit.
3. The State pattern: each OrderState subclass permits only its legal transitions
   and the base raises IllegalTransition for the rest. Shipping a cancelled order
   or cancelling a delivered one is impossible by construction, and per-state
   rules are localized.
4. Both route through `InventoryRepository.release()`; cancel (from CREATED/
   CONFIRMED) and return (from DELIVERED) call `order._restore_stock()`. A
   `_stock_held` flag flips false after restoring so stock is never double-
   restored.
5. Via a PricingStrategy (Strategy pattern) — SimplePricing or
   PercentageDiscountPricing — so discounts/coupons drop in without editing Order
   or OrderService.
6. The single in-process InventoryRepository with an atomic reserve: cart A's
   reserve decrements to zero, then cart B's reserve sees `stock < qty` and raises
   OutOfStockError — stock stays 0, never -1.
7. Almost nothing: add one ReturnedState subclass reachable from DeliveredState;
   it restores stock through the same release() seam. The core (Order,
   OrderService) is untouched — that's the State pattern paying off (OCP).
8. Immediate decrement is simple and is the interesting correctness case
   (all-or-nothing), but it can't hold inventory during a payment window. A
   hold-with-TTL reservation is more realistic but adds a reservation ledger and
   expiry; the atomic-decrement seam is already isolated so it can be wrapped.

## Coupon / Offer Engine
1. (1) A new offer TYPE → a new Offer subclass (Strategy); (2) a new ELIGIBILITY
   condition → a new EligibilityRule (Chain-of-Responsibility-style pipeline).
   The engine imports neither concrete class, so it's closed for modification.
2. Each offer carries a list of EligibilityRule objects (MinCartValue, Category,
   Segment, FirstOrder, Validity, CouponCode). The offer is eligible iff EVERY
   rule in its list is satisfied for the OfferContext. A new rule is a new class
   dropped into an offer's list.
3. Each offer has a `stackable` flag; the CombinationSelector strategy decides.
   GreedyStackSelector applies all stackable offers by priority, but if any
   exclusive (stackable=False) offer is eligible it takes the best one ALONE.
   BestSingleSelector picks the one offer with the largest discount.
4. So percentage offers discount "what's LEFT" after earlier offers, not the
   original subtotal. `ctx.running_total` shrinks as each offer applies; e.g.
   adding a Rs.50 flat first drops a following 10% offer's base, so the total
   isn't a naive sum.
5. The cheapest qualifying units become free: flatten the category into per-unit
   prices, sort ascending, take `num_groups * free_qty` from the front, and sum
   them as the discount.
6. `ctx.add()` clamps the discount to `[0, running_total]` before subtracting, so
   no single offer can ever drive the payable below zero, and a zero discount is
   a no-op (not recorded).
7. Register a new FlatOffer whose rule list includes a CouponCodeRule("SUMMER") —
   no engine change. Without the code it's ineligible; with it, it stacks in, and
   the extra Rs.50 flat lowers the base that the percentage offer applies to, so
   net discount rises by less than 50 (the running-total interaction).
8. Swap the CombinationSelector strategy (GreedyStack → BestSingle). The offers
   themselves are untouched; only which combination applies changes.

## Ride-Hailing / Cab Booking
1. Matching policy and pricing policy — the two things graders mutate mid-round.
   Each lives behind a Strategy interface (MatchingStrategy, PricingStrategy), so
   RideBookingService's flow never changes.
2. NearestDriverStrategy, HighestRatedStrategy, SoonestArrivalStrategy — all
   implement `choose(pickup, drivers)`. The service holds a MatchingStrategy and
   exposes `set_matcher()`; swapping it is the interviewer's favourite ask and
   touches zero service code (OCP).
3. Because SurgePricing wraps ANY PricingStrategy and scales its output, so "surge
   on a pooled fare" composes for free. A subclass of StandardPricing would
   explode into StandardSurge / PoolSurge / ... combinations.
4. As an explicit state machine driven by a `_LEGAL_TRANSITIONS` table
   (REQUESTED→ASSIGNED→STARTED→COMPLETED, with CANCELLED as an off-ramp).
   `_transition()` raises if the target isn't in the current state's legal set —
   e.g. completing a ride that was never STARTED.
5. Availability is flipped in exactly two spots: set busy on assign, freed via
   `_free_driver()`. Both COMPLETE and CANCEL route through `_free_driver()`, so
   a cancelled ride can never strand a driver as permanently busy.
6. If the matcher returns None, the service cancels the ride and raises
   NoDriverAvailableError. Cancellation transitions the ride to CANCELLED and
   frees the driver through the same seam.
7. Scheduled rides (matching is decoupled from request time — a future ride just
   calls the same matcher later) and pooling (a PooledRide + PoolPricing that
   splits the fare), because Ride is COMPOSED with a PricingStrategy rather than
   welded to solo pricing.
8. Trip distance (grid geometry, e.g. Manhattan pickup→drop) and estimated
   minutes (distance / assumed speed), fed to the PricingStrategy (base + per-km
   + per-min), optionally scaled by the surge decorator. Computed at complete().

## In-Memory KV Store / Cache
1. Clock (injectable time), EvictionPolicy (victim choice), TransactionLayer
   (pending writes/tombstones), and KVStore (Facade orchestrating base map, TTL,
   eviction, txns). Each is unit-testable alone.
2. LAZY — expiry is checked on access (get), which lazily deletes an expired key
   and returns None. The clock is INJECTED (FakeClock) so tests advance time
   deterministically instead of sleeping on the wall clock.
3. Via the Strategy pattern: EvictionPolicy with record_access/remove/
   evict_candidate. LRU (OrderedDict recency) and LFU (frequency counts,
   earliest-insertion tiebreak) are implemented and interchangeable — the store
   never changes.
4. As a STACK of copy-on-write overlay layers (TransactionLayer). This gives
   isolation, nesting, read-your-writes, and O(1) rollback (just drop the top
   dict); commit merges the layer down one level (or into the base at the
   outermost).
5. To distinguish "deleted inside this transaction" from "absent." A key mapped
   to `_TOMBSTONE` in an overlay reads as not-present without touching the base
   map until commit.
6. Reads see your own uncommitted writes (read-your-writes) — `_resolve` walks
   the txn stack top-down before the base. Nesting: an inner rollback discards
   only the innermost overlay, restoring the outer layer's value; the outermost
   commit lands changes in the base.
7. One more EvictionPolicy subclass (FIFOPolicy: access does NOT change position,
   only first insertion) plus one constructor argument. The engine is closed for
   modification (OCP).
8. `_make_room` first tries `_purge_expired()` to reclaim space from stale-but-
   uncollected keys, and only if still full does it call the policy's
   evict_candidate — so expired entries don't cause premature eviction of live
   keys.

## Multi-Channel Notification System
1. Channel (Strategy/Adapter), ChannelFactory (registry), TemplateEngine,
   UserPreferences (opt-in + DND), RetryPolicy, DeliveryObserver/AuditLog, and
   NotificationService (Facade). Patterns: Strategy/Adapter, Factory, Observer
   (plus dependency injection of clock + scripted transports).
2. Each Channel wraps a different transport behind one `send(recipient, message)`
   that calls the channel's `format()` (EMAIL/SMS/PUSH wire shape) then the
   transport. The dispatcher never special-cases a channel.
3. A loop up to `max_attempts` (the TOTAL number of tries, including the first).
   Each interim failure records RETRY, the terminal one records FAILED, and ONLY
   a successful attempt actually emits a payload through the transport.
4. `UserPreferences.in_dnd(hour)`: if start ≤ end it's a normal `[start, end)`
   window; if start > end it wraps midnight (e.g. 22→06), matching when
   `hour >= start OR hour < end`. During DND the send is suppressed (recorded
   SUPPRESSED).
5. A silent SKIP, not a failure — but recorded as OPTED_OUT via the observer so
   it's auditable. Preferences gate before the transport is ever touched.
6. Observer decouples "what happened" from "who cares": every attempt
   (SUCCESS/RETRY/FAILED/SUPPRESSED/OPTED_OUT) is pushed to registered listeners
   (AuditLog); a metrics sink or alert hook could be added without touching the
   send path.
7. One Channel subclass (WhatsAppChannel) plus one `factory.register("whatsapp",
   WhatsAppChannel)` call. The dispatcher/core changes zero lines — that's the
   Factory + Strategy seam (OCP).
8. Failures are INJECTED via a scripted Transport (a list of success/fail
   booleans, no real network) and time comes from a FakeClock. Retry, DND, and
   success tests are fully deterministic, instant, and do no real I/O or sleeping.

## Job / Task Scheduler
1. VirtualClock (time), JobState (lifecycle enum), RetryPolicy (Strategy),
   JobStatusListener (Observer), Job (data), DependencyGraph (edges + cycle
   detection + readiness), and Scheduler (Facade + engine with a registry and a
   ready-heap).
2. heapq is a MIN-heap, so negating priority pops the HIGHEST priority first;
   then earliest `run_at`; then `seq` (FIFO insertion order). The result is a
   total, stable, deterministic ordering of which due job runs next.
3. DependencyGraph stores prereq edges; `submit` calls `add`, which runs a DFS
   coloring cycle check and rolls back the node if the edge would close a cycle
   (rejected at submit time). A job is READY only once ALL its prereqs have
   reached SUCCESS at least once.
4. `tick(now)` advances virtual time to `now` and repeatedly pops the single
   highest-priority job that is due AND dependency-satisfied, runs it, and loops
   — because running a job may unblock a dependent, it's a fixed-point relaxation
   until nothing else is runnable. Returns the ids that ran, in execution order.
5. On success, if the job is recurring it re-arms: set `run_at += interval`,
   transition back to PENDING, and push it onto the heap again. Recurrence is
   just "re-arm to PENDING" — no special machinery.
6. RetryPolicy is a Strategy (NoRetry / FixedRetry / ExponentialRetry) with
   `should_retry(attempts)` + `backoff(attempts)`. On failure the engine consults
   it to re-queue with a delay or terminally FAIL — a new backoff is a new class,
   no scheduler edit.
7. The clock is an injected VirtualClock and time only moves via `tick(now)`;
   the scheduler never reads the wall clock and never sleeps, so identical inputs
   give identical execution order and outcomes.
8. `tick(now, max_concurrency=k)` caps how many jobs run this tick by stopping the
   drain loop once `len(ran) == k` — enabled because the ready-heap is drained
   through one limiter, no engine rewrite.

## Stock Exchange / Order Matching Engine
1. The trade executes at the RESTING (passive) order's price. The aggressor
   crosses the spread and gets price improvement at the price already on the
   book. Guess this wrong and you fail the round regardless of code quality.
2. Two nested orderings need two structures: a per-side PRICE HEAP picks the best
   level (asks = min-heap, bids = max-heap via negated prices) in O(log n); a
   `collections.deque` per price level enforces TIME priority (FIFO) with O(1)
   front ops. A dict {price → PriceLevel} gives O(1) level access.
3. Side/OrderType enums, Order (id, side, type, price, quantity, remaining, seq),
   Trade (aggressor id, resting id, resting price, quantity), PriceLevel (FIFO
   deque at one price), and OrderBook (the engine).
4. An incoming order matches the best crossing level's front order for
   `min(incoming.remaining, resting.remaining)`; a resting order may be partially
   consumed and keep its remainder. A LIMIT order's unfilled remainder rests on
   the book; MARKET/IOC remainders never rest.
5. `_should_rest(order)`: LIMIT returns True (rest the remainder), MARKET and IOC
   return False. The matching loop is identical for all three — order-type
   behavior collapses to one branch, so adding IOC was a flag + a branch, not a
   rewrite (OCP).
6. Emptied price levels are removed from the dict but their stale prices are left
   on the heap and skipped on the next `best_bid()/best_ask()` query (popped
   lazily). This avoids costly heap deletions mid-match and keeps the hot path
   simple.
7. To keep arithmetic exact — money and quantities must never be matched on
   floats (rounding corrupts fills). Prices are integer ticks (paise/cents).
8. best_ask/best_bid read the heap top after lazy cleanup; spread = ask − bid;
   depth(side) returns (price, total_quantity) per non-empty level, best price
   first (bids high→low, asks low→high).

## Spreadsheet / Formula Engine
1. `eval()` is unsafe and inauditable. Instead: a real Tokenizer (lexer) + a
   recursive-descent Parser producing an AST whose nodes evaluate themselves
   (Interpreter pattern) against a value-lookup callback.
2. Token/Tokenizer (lex), Expr AST nodes — Num, CellRef, RangeRef, BinOp,
   FuncCall, Neg (Interpreter) — Parser (recursive descent), FunctionRegistry
   (OCP seam), Cell (raw + ast + cached value + deps), and SpreadsheetEngine
   (Facade + dep graph + topo recompute).
3. A dependency graph (cell → dependents) plus a topological sort recomputes ONLY
   the edited cell and its transitive dependents, each exactly once, in an order
   where every input is already fresh. Naive full-sheet recompute is
   O(cells) per edit AND order-fragile (wrong if evaluated in the wrong order).
4. Before mutating, a DFS with a "visiting" set runs over the PROPOSED edges from
   the edited cell; reaching the cell again raises CycleError. Because it
   validates a trial graph first, a rejected set leaves the sheet byte-for-byte
   unchanged (transactional edit). Self-reference (C1=C1+1) is a cycle too.
5. Via a FunctionRegistry mapping name → callable over a list of numbers. Adding
   AVG/MIN/MAX is one `register()` call; the tokenizer, parser, and engine never
   change (OCP).
6. An empty/never-set referenced cell reads as 0. Divide-by-zero raises EvalError
   (a sentinel was rejected as an option in clarification).
7. Recursive descent with one method per grammar rule at descending precedence:
   `expr` (+ −) → `term` (* /) → `factor` (unary minus) → `primary` (number,
   funccall, cell ref, or parenthesized expr). Precedence falls out of the
   call structure — no operator table, no eval().
8. Nothing in the engine: register the extra callables on the FunctionRegistry
   (`AVG`, `MIN`, `MAX`). The tokenizer, parser, and engine are untouched, and
   transitive recompute still works through them.

## Listing Search with Filters
1. FILTER → SORT → PAGINATE, composed in order by SearchEngine.search(). Each
   stage is a separate, independently testable concern.
2. Each Filter is a Strategy with a `matches(listing) -> bool` predicate
   (City/PriceRange/MinGuests/Amenities/MinRating); the engine AND-combines them
   (a listing survives only if EVERY filter matches). Amenities semantics: the
   listing must have ALL requested amenities (request set ⊆ listing amenities).
3. A list of SortSpec(key_fn, descending) applied stably from LOWEST to HIGHEST
   priority (so the primary key wins), over a base already sorted by id. Python's
   stable sort plus the id base-tiebreak make the result fully deterministic.
4. A Page DTO carrying the requested slice PLUS the true total match count (before
   pagination) so the UI can show "showing 1–20 of 137". An out-of-range page
   returns an empty items list but still the real total.
5. They change for different reasons (new filter vs new sort key vs new page
   size); keeping them separate lets each vary without disturbing the others
   (SRP + OCP). A monolithic search() would need editing for every new capability.
6. One new Filter subclass with a `matches()` predicate (GeoDistanceFilter via
   haversine, or KeywordFilter substring match), passed into the query. The
   SearchEngine is never edited — the Strategy seam.
7. Single filter, AND-combined filters, amenities-subset (ALL required),
   multi-key sort direction, pagination boundaries + out-of-range page, and an
   empty result (total 0, 0 pages).
8. Catalog only STORES and hands out listings (single responsibility); the
   SearchEngine only ORCHESTRATES the filter→sort→paginate pipeline. Clean seams
   mean storage, filtering, sorting, and paging each evolve alone.
