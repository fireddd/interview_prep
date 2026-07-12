# Interview Questions — phase5_real_world

_Real-world Low-Level Design problems. Firm-attributed questions for this phase, grounded in the day's content. Day numbers point to the content/exercise file that prepares you for each question._

- "Design a parking lot. Walk me through the classes, how you assign a spot to a vehicle, and how you'd add EV charging spots later without rewriting the assignment logic." — Amazon (Day 35)
- "Your parking lot pricing changes for weekends and holidays. Which design pattern isolates that, and how do you swap it at runtime?" — Flipkart (Day 35)
- "Design a library management system: books, members, checkouts, holds, and fines. How do you model a book that has multiple physical copies?" — Microsoft (Day 36)
- "Design the control system for a bank of elevators. How does a single elevator pick its next stop, and how does the dispatcher decide which elevator answers a hall call?" — Uber (Day 37)
- "Model Snake and Ladders. How do you represent the board, and where does the game-loop logic live versus the board rules?" — Atlassian (Day 38)
- "Design Splitwise. How do you record who owes whom, and how would you simplify a web of debts among a group into the minimum number of transactions?" — Google (Day 39)
- "Design a rate limiter. Compare token bucket, fixed window, and sliding-window log — what does each get wrong, and which would you put in front of a payments API?" — Stripe (Day 40)
- "Implement a token-bucket rate limiter and expose it as a decorator that can wrap any handler. How do you key limits per client?" — Amazon (Day 40)
- "You need to throttle 'add to cart' spikes during a flash sale. Which rate-limiting algorithm avoids the boundary burst problem of fixed windows, and why?" — Flipkart (Day 40)
- "Design a pub-sub message broker. How do subscribers register interest, how do you support wildcard topics, and how would you add message replay?" — Meta (Day 41)
- "Design a logging library. The caller passes level, namespace, and content but never names a sink — how does a message reach the right file or console, and how do you add a database sink without touching the logger?" — Microsoft (Day 42)
- "Walk me through the ATM cash-dispensing algorithm. Given denominations and their counts, how do you dispense a requested amount with the fewest notes, and what do you do when you can't make it exactly?" — Amazon (Day 43)
- "Model the ATM's lifecycle — insert card, PIN, withdraw, eject — with the State pattern. Why is a state machine better than a status flag here?" — Google (Day 43)
- "Design a vending machine using the State pattern. Enumerate the states and, for each, which operations are legal. What happens if someone presses 'dispense' before inserting any coins?" — Uber (Day 44)
- "Your vending machine took the money but can't make change from its coin float. Where in the flow do you detect that, and what's the correct behavior?" — DoorDash (Day 44)
- "Design BookMyShow. Focus on the booking path: how do you stop two users from booking the same seat for the same show at the same time?" — Swiggy (Day 45)
- "In your movie-booking design, a user requests three seats but one is already taken. What happens to the other two, and how do you keep the hold atomic?" — Flipkart (Day 45)
- "How would you implement the seat lock in production rather than in-process? Compare a database row lock, a unique constraint on (show_id, seat_id), and Redis SETNX with a TTL." — DoorDash (Day 45)
- "Design a movie search that returns shows by city and movie. How do you keep the read path fast as the catalog grows?" — Meta (Day 45)
- "Design Tic-Tac-Toe generalized to an N x N board with K-in-a-row to win. How do you detect a win in O(1) per move instead of rescanning the board?" — Google (Day 46)
- "In your Tic-Tac-Toe design, how do you decouple 'how a player chooses a move' (human, scripted, bot) from the game loop? Which pattern, and what's the interface?" — Atlassian (Day 46)
- "Across these designs — parking lot, ATM, vending machine, order lifecycle — the State and Strategy patterns keep recurring. Give me a rule of thumb for when you reach for State versus Strategy." — Jane Street (Day 43-46)
- "In your elevator, walk through the LOOK algorithm: how does a car serve all requests in its current direction before reversing, and how do you prevent a hall call in the opposite direction from being starved during a busy up-rush? Then give the dispatcher's cost function — what does it score to pick which car answers a hall call?" — Uber (Day 37)
- "Splitwise must support equal, exact-amount, and percentage splits, and you'll add 'by shares' later. Model this so the add-expense path never grows an if/elif on split type. Which pattern, what's the interface each split implements, and where does the rounding-remainder problem live?" — PhonePe (Day 39)
- "In your library system, when a checked-out book is returned and members are waiting on a hold queue, notify the next member automatically. Which pattern, and how do you avoid notifying someone who already obtained a copy elsewhere or whose hold expired?" — Booking.com (Day 36)
- "Your logger must route a WARNING to both console and file but send DEBUG only to file, and next week ERROR-only to Slack. Model the level-based routing as a chain of handlers each with its own threshold, so adding the Slack sink touches zero existing code. How does this differ from the caller picking sinks explicitly?" — Databricks (Day 42)
- "Make token-bucket and sliding-window rate limiters interchangeable behind one `allow(client_id) -> bool` interface so the calling handler never knows which is active. Which pattern, where exactly is the extension seam for a future 'leaky bucket', and how do you keep each limiter's per-client state isolated?" — Netflix (Day 40)
- "In Snake and Ladders, model the board as a jump map and the dice as a swappable strategy (fair die, loaded die for testing, always-6). Where does a single turn's logic live so that landing on a ladder-then-snake chain resolves correctly, and why keep board rules out of the game loop?" — Airbnb (Day 38)
- "You're building an order-status pipeline where the customer app, the merchant dashboard, and analytics all need live updates. Which pattern avoids polling, and how do you keep a slow observer from blocking the others?" — Optiver (Day 41, 44-46)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded. Items with an `↳ Src:` link trace to a specific Medium write-up._

- "Implement Chess following OOD principles (~90 min)." — DE Shaw
  - ↳ Twist: then point to exactly where you used inheritance, encapsulation, overloading, and overriding; name the benefits of polymorphism and the access-modifier differences. (DE Shaw runs a dedicated LLD/OOD round — 'you get cooked with LLD, that's the norm there' — and grills the fundamentals as follow-ups.)
- "Design a canvas (n×m grid) with draw(r,c), delete(r,c), and move(r1,c1,r2,c2)." — DE Shaw
  - ↳ Twist: optimize the naive O(N) operations to O(log N) using a hashmap + queue.
- "Design browser history: add link, visit-with-timestamp, remove link, delete a range." — DE Shaw
  - ↳ Twist: model it LRU-cache-style; this exact problem recurred across three separate loops.
- "Design a coupon / coupon-management system (LLD)." — DE Shaw
- "Implement an order book / matching engine with price-time priority and O(log N) best-price access." — Optiver / IMC
  - ↳ Twist: a match executes at the RESTING order's price, not the aggressor's; interviewers push on complexity bounds and allocator / cache behavior, not just correctness. (HFT LLD is C++ but model it in the OOD sense; cache-aware design is the signature.)
  - ↳ Note: this and the two Optiver cache-aware items below are **Optiver-*style* practice problems** (from a C++ interview-prep blog), **not** documented on Medium as actually-asked Optiver questions. Per the Medium write-ups, Optiver's real LLD signal is the classic **LRU cache** and "guess the class from its code" (see items further down).
- "Given a struct-of-tuples 'price-alert router', restructure it Array-of-Structs → Structure-of-Arrays so the hot path streams only the cache lines it needs; make removal O(1) via swap-and-pop." — Optiver
  - ↳ Twist: cache-friendliness as an explicit design axis — the signature Optiver LLD move.
- "Would you back this lookup with std::vector + linear scan or with unordered_map? Justify." — Optiver
  - ↳ Twist: contiguous memory is cache-friendly for small N; articulate the migration path to a pooled-allocator hash map as N grows.
- "You're shown a class's output/behavior from a few lines of code — recognize the data structure, then implement it." (It is an LRU cache.) — Optiver
  - ↳ Twist: Optiver wants the CLASSICAL LRU — hashmap + doubly-linked list, O(1). A deque-based version "gives correct output but isn't efficient" and the interviewer stays visibly unsatisfied.
  - ↳ Lesson: "guess the class from its code = LRU" recurs across many Optiver loops (one candidate "memorized the LRU code the day before"). Know classical LRU cold — it's the single most reliable Optiver LLD item on Medium.
  - ↳ Src: [Optiver SWE test 2024](https://noinsights.medium.com/optiver-software-engineer-test-2024-c51cb8c14d61) · [CDC story](https://medium.com/@harshitofficial99987/cdc-story-no-rocket-science-just-simple-stuff-2325dea9f7e2) · [My CDC story](https://medium.com/@arudeep2005/my-cdc-story-67de45b5467b)
- "Implement a class to manage trade products, choosing your own data structures — then make it thread-safe mid-interview." — Optiver
  - ↳ Twist: the thread-safety requirement is added AFTER you've designed the class; a related round hands you function templates "to implement as if executed by threads."
  - ↳ Src: [My CDC intern story](https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5)
- "OA implementation problems: a Supermarket Checkout event simulation (OnCustomerEnter / OnBasketChange / OnCustomerExit; smaller IDs are closer to the exit) and a 'Lion Exhibition' problem." — Optiver
  - ↳ Src: [Optiver SWE test 2024](https://noinsights.medium.com/optiver-software-engineer-test-2024-c51cb8c14d61)
