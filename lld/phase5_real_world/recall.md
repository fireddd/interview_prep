# Recall — Phase 5: Real-World LLD

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase5_real_world`.

## Day 35 — Parking Lot System
- Q: What's the core modeling decision for vehicles and spots, and how is a spot chosen?
  A: Vehicle (ABC) -> Motorcycle/Car/Truck and ParkingSpot (ABC) -> Compact/Regular/
     Large, with VehicleType/SpotType enums. A vehicle is assigned the nearest
     available spot matching its type.
- Q: Which pattern handles pricing, and why is that the right seam?
  A: Strategy (PricingStrategy) — hourly / flat / weekend pricing can be swapped
     without touching the ParkingLot class.
- Q: Which patterns cover creation, global access, and full/empty notification?
  A: Factory to create spots/vehicles, Singleton (or DI) for the single ParkingLot,
     Observer to notify when the lot becomes full or has availability.
- Q: Where is the extensibility seam for a new vehicle or spot type?
  A: A new subclass plus an enum value; new pricing = a new PricingStrategy — no
     edits to the ParkingLot core.

## Day 36 — Library Management System
- Q: How is the system decomposed, and what pattern is the top-level object?
  A: A Library Facade delegating to Catalog (search/add/remove Books),
     MemberRegistry, BorrowingService (borrow/return/renew via BorrowRecords),
     ReservationService, FineCalculator, and NotificationService.
- Q: Which pattern computes fines, and which abstracts data access?
  A: Strategy for FineCalculator (weekend/holiday variants swap in); Repository for
     Catalog and MemberRegistry (data-access abstraction).
- Q: Why is Facade the right choice for the Library entry point?
  A: It hides many subsystems (catalog, borrowing, reservations, fines,
     notifications) so clients don't have to wire them together.
- Q: What are the main extensibility seams?
  A: Pluggable search and notification, a reservation queue when a book is
     unavailable, and new fine strategies — all added without changing existing services.

## Day 37 — Elevator System
- Q: Which pattern makes scheduling swappable, and name the strategies.
  A: Strategy (SchedulingStrategy): NearestElevator, SCAN, and LOOK — each assigns
     requests to elevators via a swappable policy.
- Q: What does the State pattern model in an elevator?
  A: Each elevator's direction (UP/DOWN/IDLE) and door state; behavior depends on
     the current state.
- Q: Which patterns model a floor request and an arrival notification?
  A: Command models floor requests as objects; Observer notifies when an elevator
     arrives. ElevatorSystem is the Facade.
- Q: Where do extensions like express service or emergency priority hook in?
  A: A new scheduling algorithm is a new Strategy; express floors, priority/
     emergency requests, and weight capacity sit behind the same Scheduler + State seams.

## Day 38 — Snake & Ladder Game
- Q: What are the core entities and the invariants enforced on the board?
  A: A Game controller/facade over Board (cells + snakes + ladders), Player[]
     (name + position), and Dice. `__post_init__` enforces Snake head > tail and
     Ladder bottom < top.
- Q: Which patterns apply and where?
  A: Strategy for Dice (weighted/loaded variants), Facade for the Game, State for
     player position and game state (playing/won), Template for the fixed
     `play_turn` sequence.
- Q: What's the key extensibility seam?
  A: Snakes and ladders are configurable data, so custom boards, special squares
     (bonus/skip), multiple dice, and undo are added without changing the turn loop.

## Day 39 — Splitwise (Expense Sharing)
- Q: What's the core modeling decision for splitting an expense?
  A: A SplitStrategy interface with `calculate_shares(amount, participants) ->
     {user_id: amount}`, implemented as Equal/Exact/Percent. An Expense holds payer,
     participants, amount, and split type.
- Q: How is floating-point handled in an equal split?
  A: Round each share to 2 decimals, compute the remainder `amount - sum(shares)`,
     and add it to the first participant so the total reconciles exactly.
- Q: Which patterns are used across the app?
  A: Strategy for splits, Facade (SplitwiseApp), Observer to notify on a new
     expense, Repository for balance tracking; a DebtSimplifier minimizes transactions.
- Q: Where is the extensibility seam for a new split rule?
  A: A new SplitStrategy subclass — balance tracking and the app stay unchanged.

## Day 40 — Rate Limiter
- Q: What's the core design decision, and which algorithms plug in?
  A: A RateLimitStrategy interface (`is_allowed(key)`, `get_remaining(key)`) with
     interchangeable algorithms: TokenBucket, FixedWindowCounter, SlidingWindowLog,
     SlidingWindowCounter.
- Q: How does Token Bucket work and what property makes it popular?
  A: A bucket refills at a constant rate up to a capacity; each request consumes a
     token and is denied when empty. It allows bursts up to capacity while smoothing
     the average rate. Refill is computed lazily from elapsed time.
- Q: Which patterns and non-functional constraints matter?
  A: Strategy (swap algorithm), Facade (RateLimiter), Decorator (as middleware).
     NFRs: O(1) per check, thread-safe (lock), memory-efficient for millions of keys.
- Q: Where's the extensibility seam?
  A: A new algorithm is a new RateLimitStrategy honoring the same
     `is_allowed`/`get_remaining` contract, so middleware is untouched.

## Day 41 — Pub-Sub Messaging System
- Q: What's the core structure, and how does it differ from classic Observer?
  A: Topics and Subscribers with a MessageBroker in between; publishers and
     subscribers are fully decoupled — unlike classic Observer where the subject
     holds direct observer references.
- Q: Which patterns apply and where?
  A: Observer (core Topic/Subscriber), Mediator (broker coordinates pub<->sub),
     Decorator (FilteredSubscriber wraps another subscriber), Strategy (delivery:
     sync/async/queue), Facade (MessageBroker).
- Q: How is message filtering added without changing subscribers?
  A: A FilteredSubscriber Decorator wraps an existing subscriber and forwards only
     matching messages — composition instead of a subclass explosion.
- Q: What extensions hang off the broker seam?
  A: Dead-letter queue, disk persistence, consumer groups, async delivery, message
     TTL, and replay-from-offset.

## Day 42 — Logger Library
- Q: What's the core structure of the logger?
  A: A Singleton Logger (one per process) fanning records out to pluggable Sinks
     (File, Console), with level filtering, configured via a Builder
     (LoggerConfig / config_from_dict).
- Q: Which pattern models sinks, and why a Singleton?
  A: Strategy — each Sink is a swappable output target. Singleton so all clients
     share one logger instance and configuration per process.
- Q: How do you add a new output type without touching the Logger?
  A: Implement a new Sink (DatabaseSink, SyslogSink) and register it in the
     SinkRegistry (Registry pattern); config then references it by name.
- Q: What are the extensibility directions?
  A: Async writing, namespace-based filtering, and multiple sinks per level from config.

## Day 43 — ATM
- Q: How is cash modeled, and why integers?
  A: A CashInventory maps a Denomination enum -> count; amounts are kept as integers
     (smallest unit) to avoid float bugs. A withdrawal returns a breakdown
     `{denom: count}`.
- Q: What algorithm dispenses a withdrawal amount?
  A: Greedy — dispense the largest denomination first to minimize the number of
     notes/coins; fail if inventory can't make the exact amount.
- Q: Which pattern drives the ATM lifecycle, and what are the states?
  A: State — Idle -> CardInserted -> PinVerified -> transaction -> Idle; each state
     permits a different set of operations.
- Q: Why State over status flags here?
  A: Illegal operations (e.g. withdraw before PIN) are rejected by the state object
     itself rather than by scattered if-checks, and adding a state doesn't touch
     existing ones.

## Day 44 — Vending Machine
- Q: Why is the vending machine the canonical State-pattern problem?
  A: Behavior depends entirely on the current phase — "dispense" is meaningless
     before payment. An `if self.status == ...` ladder rots, so each phase is a
     first-class State: NoCoin, HasCoin, Dispensing, SoldOut.
- Q: Walk the state transitions.
  A: NoCoin --insert--> HasCoin (more coins top up the balance) --select w/ funds-->
     Dispensing --> back to NoCoin (or SoldOut when the last item leaves); cancel
     refunds and returns to NoCoin.
- Q: Which pattern makes change, and what's the tricky change invariant?
  A: Strategy (ChangeMaker, greedy) — a pluggable change policy. The machine tracks
     its own coin float and refunds the user if it cannot make exact change.
- Q: What's the extensibility invariant to state in the interview?
  A: Adding a new coin type or product must not touch the state logic, and illegal
     operations must fail loudly rather than corrupt state.

## Day 45 — Movie Ticket Booking Service
- Q: What's the genuinely hard part of this problem, and the core invariant?
  A: Concurrency, not the data model: two users must never book the same seat for
     the same show. Enforced with an explicit per-show seat lock/hold.
- Q: What's the seat lifecycle and the locking mechanism?
  A: SeatStatus AVAILABLE -> HELD -> BOOKED (or HELD -> AVAILABLE on release/expiry).
     A short-lived SeatHold locks seats; the first locker wins and a second is
     rejected. Production equivalents: a DB row lock, Redis SETNX, or a unique index.
- Q: Which patterns are used?
  A: Facade (BookingService), Strategy (PaymentGateway — card/wallet/mock),
     Repository (in-memory stores keyed by id), State-ish (SeatStatus governs allowed
     actions).
- Q: What's the entity hierarchy?
  A: City -> Theater -> Screen -> Show (a Movie on a Screen at a start time, owns its
     Seats) -> Seat; a Booking ties confirmed seats to a Payment.

## Day 46 — Tic-Tac-Toe
- Q: How are responsibilities separated, and why does that generalize?
  A: Board knows only cells and win lines; MoveStrategy knows only how to pick a move;
     Game owns the turn loop and terminal detection. This cleanly generalizes to an
     N x N board with a K-in-a-row win rule.
- Q: What's the efficient win-detection technique (the "how would you scale it")?
  A: Keep a signed counter per row, per column, and for the two diagonals; X adds +1,
     O adds -1. After a move, if any touched counter hits +N/-N (or ±K), that player
     won — O(1) per move, no full-board rescan.
- Q: Which pattern decouples the player, and what drives loop termination?
  A: Strategy (MoveStrategy — ScriptedStrategy, FirstAvailableStrategy bot) decouples
     move choice from the game loop; GameStatus (IN_PROGRESS/WIN/DRAW) drives termination.
