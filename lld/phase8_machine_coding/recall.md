# Recall — Phase 8: Machine Coding

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase8_machine_coding`.

## Day 59 — The Machine-Coding Round Playbook
- Q: What single principle dominates the rubric, and what's the 90-minute time budget?
  A: A partially-complete program that RUNS beats a complete design that doesn't — run early, run often, write `main()` early. Budget: 10 clarify / 15 design / 45 implement (runnable within the first ~20) / 10 demo driver / 10 extension buffer.
- Q: Recite the standard loop and where the three seam patterns go.
  A: Loop: clarify → entities & interfaces → happy path → make runnable early → then extend. Seams: Strategy for pluggable rules, State for lifecycles, Observer for fan-out — one ABC per REAL extension axis, not speculative.
- Q: Which clarifying questions actually change the design?
  A: Scope in/out, multiplicity (single vs many), the extension axis, concurrency, money-as-integers, and idempotency. Their answers decide your entities and where seams belong.
- Q: Name three anti-patterns that each cost a specific rubric point.
  A: No working `main()` (fails "working demo first"); premature abstraction / a pattern with no extension behind it (fails "don't over-engineer"); God classes and `if/elif`-on-type chains (fail SRP and OCP seams). Also: hard-coded rates, no enums.

## Day 59b — The Data-Structure Design Playbook (ambiguous ADT / "design a StickyList")
- Q: In "design a `<made-up-name>`", what is the actual test, and what's the first move?
  A: The ADJECTIVE encodes the requirement; the NOUN is just the rough shape (every container is a "list"). First move: decode the adjective into 2-3 candidate meanings and disambiguate with a concrete scenario ("if I hold a handle to X and erase a neighbour Y, is my handle to X still valid?") BEFORE picking any representation.
- Q: What's the method that keeps you from letting the name pick the structure?
  A: Derive structure from the OPERATION PROFILE = operations × frequency × guarantees. Extract ops (index vs key lookup, ordered vs access-order iteration), reference/handle STABILITY, ordering, latency shape (p50 vs tail), allocation, concurrency — then the container falls out and the choice is falsifiable.
- Q: For "sticky = stable handles", why is a vector wrong and what's the right structure?
  A: Vector erase shifts indices and growth reallocates — both invalidate outstanding handles, regardless of cache locality. Right answer: a SLOT MAP — contiguous storage (keeps locality) + a free-list (O(1) reuse) + generational handles (index, generation) giving O(1) erase, stable handles, and safe stale-handle detection (no ABA).
- Q: Two senior signals in the vector-vs-hashmap tradeoff?
  A: (1) "Hashmap" is underspecified — a node-based `unordered_map` pointer-chases and kills the cache locality you valued; the locality-preserving choice is a FLAT/open-addressing map. (2) Tail latency: vector realloc AND hashmap rehash are both p99 spikes — pre-size/`reserve()` an arena so growth never hits the hot path.
- Q: What's the deliverable candidates most often run out of time before, and why does it matter?
  A: The API + INVALIDATION CONTRACT. For an ADT the interface IS the design: signatures, per-op Big-O, and the rule "erase invalidates ONLY that handle; all others stay valid" — that sentence expresses the "sticky" property as a contract. Budget ~5 min to disambiguate, commit early, and land ONE complete design.

## Day 60 — Digital Wallet & UPI-style Payments
- Q: How is money modeled to make illegal states unrepresentable, and where can a balance change?
  A: `Money` = frozen value object in integer paise; `__sub__` raises rather than going negative. A balance mutates ONLY inside `Wallet.credit/debit` (debit enforces non-negative). No floats.
- Q: How is idempotency implemented, and what must a replay do?
  A: A client `request_id` keyed to the Transaction it produced (cache in `TransactionService`). A replay returns the SAME transaction object and moves ZERO additional money. The #1 payments probe.
- Q: Why is double-entry bookkeeping the correctness backbone?
  A: Every transaction must net to zero (`Ledger.record` rejects otherwise). Reversals/refunds become "just another balanced transaction" (flip the signs), and you can assert the whole ledger balances at any time.
- Q: What's the seam for new top-up sources, and how is a transfer made atomic?
  A: New source/decline/cashback = a new `PaymentGateway` Strategy (or decorator) — core untouched. Transfer atomicity = debit-then-credit inside a try/except that rolls back the debit on any failure: both legs or neither.

## Day 61 — E-commerce Order & Inventory Management
- Q: Where and how is oversell prevented — in exactly one place?
  A: `InventoryRepository.reserve()` validates the WHOLE basket first, THEN decrements → all-or-nothing (two-pass validate-then-mutate). Never partial, never negative. `release()` restores; `_stock_held` guards against double-restore.
- Q: Why model the order lifecycle with the State pattern instead of a status enum + ifs?
  A: Each `OrderState` subclass encodes only its legal transitions (base raises `IllegalTransition` by default), making illegal transitions impossible by construction and localizing per-state rules. Adding RETURNED was one new subclass — core untouched (OCP).
- Q: What are the two extension seams and their responsibilities?
  A: State (`OrderState`) owns the lifecycle; Strategy (`PricingStrategy`) owns totals/discounts — swap either without editing `OrderService`/`Order`. Repository isolates the atomic stock mutation.
- Q: The oversell test — two carts fight over the last unit — what invariant holds?
  A: One `reserve()` succeeds, the other fails cleanly; stock ends at 0, never −1. Because reserve validates the full basket BEFORE mutating any stock.

## Day 62 — Discount / Coupon / Offer Engine
- Q: Two axes of change → two abstractions. What are they?
  A: A new offer TYPE = a new `Offer` subclass (Strategy, implements `apply(ctx)`). A new eligibility CONDITION = a new `EligibilityRule` (Chain of Responsibility) dropped into an offer's rule list. The engine imports neither concrete class.
- Q: What does `OfferContext.running_total` do and why does it matter?
  A: It threads the shrinking total through the pipeline so a later percentage offer discounts "what's left," and `ctx.add()` clamps each discount to `[0, running_total]` so payable can never go negative. Offer priority/order changes the net.
- Q: How is "best single coupon vs stack them" made pluggable?
  A: `CombinationSelector` is itself a Strategy — `GreedyStackSelector` vs `BestSingleSelector`. Swapping it changes behavior without touching any `Offer`. Exclusive (`stackable=False`) offers model "can't combine" without special-casing.
- Q: How does BXGY (buy-X-get-Y) decide which item is free, and how is money represented?
  A: It flattens category units, sorts ascending, and makes the CHEAPEST qualifying unit free. Money as integer minor-units (paise/cents) — floats for money are an instant red flag.

## Day 63 — Ride-Hailing / Cab Booking
- Q: The two things interviewers mutate live are behind interfaces — which two, and the pattern?
  A: `MatchingStrategy` (Nearest/HighestRated/SoonestArrival, swappable via `set_matcher()`) and `PricingStrategy` (passed per request) — both Strategy. The service flow never changes (OCP).
- Q: Why is `SurgePricing` a Decorator, not a subclass of `StandardPricing`?
  A: It wraps ANY `PricingStrategy` × a multiplier, so "surge on a pooled fare" composes for free — avoiding a subclass explosion (StandardSurge/PoolSurge…). Ride is composed-WITH a pricing object, not welded to one.
- Q: How is the ride lifecycle kept correct, and where is driver availability toggled?
  A: A data-driven transition table (`_LEGAL_TRANSITIONS`, dict-of-sets); completing an un-started ride raises instead of silently charging. Availability flips in exactly two places (assign / `_free_driver`); both COMPLETE and CANCEL route through `_free_driver`, so a cancel never strands a driver as busy.
- Q: A booking finds no available driver — what happens?
  A: The ride is cancelled and a `NoDriverAvailableError` is raised — no half-created ride is left dangling.

## Day 64 — In-Memory Key-Value Store / Cache
- Q: Why inject a `Clock`, and how is TTL then tested?
  A: The store never reads the wall clock; TTL is checked against an injected `Clock`. Tests use a `FakeClock` and `advance()` instead of `sleep()` → deterministic and instant.
- Q: How are transactions modeled to give O(1) rollback and nesting?
  A: A stack of copy-on-write overlay dicts of pending writes; reads resolve top-down (read-your-writes). Rollback = pop the overlay dict (O(1)); commit merges one level down. A `_TOMBSTONE` sentinel distinguishes "deleted in txn" from "absent".
- Q: Is TTL expiry lazy or active here, and what does `_make_room` do first?
  A: Lazy — expiry is checked on access, keeping the hot path simple. On a full store `_make_room` purges expired entries BEFORE evicting a live victim, so stale keys don't trigger premature eviction.
- Q: What's the extension seam for eviction, and name the policies?
  A: `EvictionPolicy` Strategy (`record_access`/`remove`/`evict_candidate`): LRU (OrderedDict), LFU (counts + insertion-seq tiebreak), FIFO (position unchanged on access). Adding FIFO mid-round = one subclass + one constructor arg, engine unchanged.

## Day 65 — Multi-Channel Notification System
- Q: How is each channel modeled so the dispatcher never special-cases one?
  A: A `Channel` ABC (Strategy + Adapter) with `format()`/`send()`; Email/SMS/Push each adapt to their wire shape behind that one interface. A registry-based `ChannelFactory` maps name → constructor.
- Q: Adding WhatsApp mid-round touches how much dispatcher code, and why?
  A: Zero — one new `Channel` subclass + one `factory.register()` call. The Factory registry decouples channel creation from the dispatcher (OCP).
- Q: How are retry, DND, and success made deterministic in tests?
  A: Failures are injected via a scripted `Transport` (a list of booleans); time via a `FakeClock`. No real I/O, no sleep. DND correctly handles the midnight-wrap window (`hour >= start or hour < end`).
- Q: Where do preferences gate, and what are the non-failure skip states?
  A: Preferences gate BEFORE the transport. Opt-out → OPTED_OUT (an auditable skip, not a failure); DND → SUPPRESSED. Outcomes stream to Observers (`AuditLog`), so metrics/alerting can be added without touching the send path.

## Day 66 — Job / Task Scheduler
- Q: How is the ready queue ordered, and why negate priority?
  A: A min-heap keyed `(-priority, run_at, seq)`: highest priority first, then earliest `run_at`, then FIFO by insertion sequence. Negate priority because `heapq` is a min-heap.
- Q: How are dependencies and cycle-freedom handled?
  A: `DependencyGraph` stores prereq edges; a job is ready when prereqs ⊆ succeeded (a prereq must succeed ONCE, not per recurrence). Cycles are rejected at SUBMIT time via DFS 3-coloring (a back-edge to a GRAY node = cycle), keeping the graph a valid-DAG invariant.
- Q: What are the two OCP seams, and how is recurrence modeled?
  A: `RetryPolicy` (Strategy: NoRetry/Fixed/Exponential backoff) and `JobStatusListener` (Observer) — the engine stays closed for modification. Recurrence = on success re-arm to PENDING with `run_at += interval`. Retry = reschedule `run_at + backoff`.
- Q: Why inject a `VirtualClock`, and how are stale heap entries handled?
  A: `tick(now)` makes time an argument → deterministic, no sleep/flake. Jobs are re-armed (not heap decrease-key); stale entries whose `run_at`/`seq`/`state` no longer match are dropped when popped.

## Day 67 — Stock Exchange / Order Matching Engine
- Q: At what price does a trade execute, and why is this the #1 checked rule?
  A: At the RESTING (passive) order's price — the aggressor crosses the spread and receives price improvement. Getting this wrong fails the round.
- Q: Price-time priority needs two data structures — what are they, and why not one?
  A: A per-side price heap picks the best level (asks min-heap, bids max-heap via negated prices, O(log n)); a `deque` per `PriceLevel` enforces FIFO time priority (O(1) front). One container can't do both orderings; a dict gives O(1) level lookup.
- Q: How does adding a new order type (e.g. IOC) stay OCP, and what do MARKET/IOC do?
  A: All order-type behavior collapses to one decision — `_should_rest`: LIMIT rests, MARKET/IOC don't. New type = a flag + one branch; the matching loop is untouched. MARKET/IOC match immediately and discard any unfilled remainder (never rest).
- Q: What's the crossing rule, and why integer ticks?
  A: BUY matches asks ≤ its limit, SELL matches bids ≥ its limit; MARKET takes any. Prices/quantities are integer ticks — never float money in a matcher. Emptied levels are cleaned lazily off the heap top.

## Day 82 — Spreadsheet / Formula Engine
- Q: How are formulas evaluated safely (no `eval`), and what pattern do AST nodes use?
  A: A Tokenizer + recursive-descent Parser (expr→term→factor→primary) builds an AST with correct precedence; each `Expr` node evaluates itself against a lookup callback (Interpreter pattern). No `eval()` — safe and auditable.
- Q: What's the OCP seam for functions like AVG/MIN/MAX?
  A: A `FunctionRegistry` keyed by name (callables over `list[float]`). Adding a function is one `register()` call — the tokenizer, parser, and engine never change.
- Q: How does an edit recompute efficiently, and why is that better than naive recompute?
  A: A dependency graph (cell → dependents) + topological sort recomputes ONLY the edited cell's transitive dependents, each once, inputs-first (O(affected + edges)). Naive full-sheet recompute is O(cells) per edit and order-fragile.
- Q: How is cycle detection made transactional?
  A: DFS with a "visiting" set runs over the PROPOSED graph (trial edges) BEFORE mutating; if a cycle is found the edit is rejected and the sheet is left byte-for-byte unchanged. A self-reference counts as a cycle.

## Day 83 — Listing Search with Filters
- Q: How are filters modeled and combined?
  A: Each `Filter` is a Strategy with a `matches(listing) → bool` predicate (City/PriceRange/MinGuests/Amenities/MinRating); the engine AND-combines them (`all(f.matches(l))`). Adding geo-distance/keyword = one new `Filter` subclass passed into the query — engine never edited.
- Q: Search is a three-stage pipeline — what are the stages, and why separate them?
  A: filter → sort → paginate. Each stage changes for a different reason and is independently testable (SRP). A monolithic `search()` would need editing for every new capability.
- Q: How is multi-key sort implemented deterministically?
  A: A list of `(key_fn, descending)` SortSpecs applied stably from LOWEST to HIGHEST priority (relies on Python's stable sort so the primary key wins), with a final `id` tiebreak. Sort keys are declared by the caller, not baked in.
- Q: What does the `Page` DTO carry, and why the true total?
  A: The sliced items PLUS the true total match count (before pagination), page, page_size, and `num_pages` — so the UI can show "1–20 of 137" and out-of-range pages return empty items without losing the total. 1-based paging.
