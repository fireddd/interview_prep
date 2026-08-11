# Low Level Design — 90 Interview Problems
A study repo covering all **90 low-level-design problems** catalogued at [crackingwalnuts.com/low-level-design](https://crackingwalnuts.com/low-level-design), organised by the same 12 *archetypes* the source uses.
Every problem folder contains:
- `README.md` — problem statement, functional & non-functional requirements, core abstractions, a **design evolution** that starts naive and lets each version break until the shipped design falls out, the design patterns that carry the solution, common mistakes, and follow-up questions an interviewer will actually ask.
- `question.md` — the problem as an interviewer would hand it to you: statement, requirements, and
  the client contract. Nothing else, so a first attempt is not primed by the answer.
- `solution.py` — a self-contained, runnable reference implementation (standard library only) ending in a `__main__` demo you can execute directly.
- `extensions.md` plus `extension_1..3.py` — three follow-ups written as questions, escalating
  SDE-1 → Senior → Staff, each with a runnable solution.

Every problem also carries a **client contract** (what a caller may rely on, fixed across all three
levels) and a **grading layer** — expectations by level, the problem's named hard case, and a
weighted self-review rubric. See [docs/grading.md](docs/grading.md).

```bash
python3 problems/parking-lot/solution.py
python3 run_all.py          # smoke-test every solution
python3 run_extensions.py   # smoke-test every extension
```

## Practising rather than reading

Reading a reference solution teaches the design but never tells you whether *your* attempt would
have passed. The grading layer exists to close that loop: read `question.md`, write down the
ambiguity you'd raise and the case you expect to break your design, implement against the client
contract, then score yourself before opening `solution.py`.

## Why archetypes matter
Ninety problems are not ninety designs. They are twelve recurring shapes wearing different domain clothes. A hotel, a cinema seat, an airline row and a locker are the same *hold → confirm → release* reservation core. An elevator, a printer spooler and a thread pool are the same *queue → dispatch → allocate* scheduler. Learn the twelve shapes and the ninety collapse into a handful. See [docs/framework.md](docs/framework.md) for the 90-minute attack plan and [docs/patterns.md](docs/patterns.md) for the pattern cheat sheet.

## Index
| # | Archetype | Problems |
|---|---|---|
| 1 | **Booking & Reservation** | 10 |
| 2 | **Cache & Storage** | 9 |
| 3 | **Catalog & Search** | 6 |
| 4 | **Game & Simulation** | 9 |
| 5 | **Matching / Feed** | 6 |
| 6 | **Parser / Framework** | 16 |
| 7 | **Payment & Ledger** | 6 |
| 8 | **Pub/Sub & Notification** | 7 |
| 9 | **Rate Limiting / Throttling** | 2 |
| 10 | **Resource Allocation & Scheduling** | 8 |
| 11 | **Rule / Pricing Engine** | 4 |
| 12 | **Workflow / State Machine** | 7 |

### Booking & Reservation (10)

1. [Airbnb](problems/airbnb/) — [`README`](problems/airbnb/README.md) · [`solution.py`](problems/airbnb/solution.py)
2. [Car Rental](problems/car-rental/) — [`README`](problems/car-rental/README.md) · [`solution.py`](problems/car-rental/solution.py)
3. [Hotel Management](problems/hotel-management/) — [`README`](problems/hotel-management/README.md) · [`solution.py`](problems/hotel-management/solution.py)
4. [Restaurant Management](problems/restaurant-management/) — [`README`](problems/restaurant-management/README.md) · [`solution.py`](problems/restaurant-management/solution.py)
5. [Airline Management](problems/airline-management/) — [`README`](problems/airline-management/README.md) · [`solution.py`](problems/airline-management/solution.py)
6. [Concert Ticket Booking](problems/concert-ticket-booking/) — [`README`](problems/concert-ticket-booking/README.md) · [`solution.py`](problems/concert-ticket-booking/solution.py)
7. [Movie Ticket Booking](problems/movie-ticket-booking/) — [`README`](problems/movie-ticket-booking/README.md) · [`solution.py`](problems/movie-ticket-booking/solution.py)
8. [Meeting Scheduler](problems/meeting-scheduler/) — [`README`](problems/meeting-scheduler/README.md) · [`solution.py`](problems/meeting-scheduler/solution.py)
9. [Course Registration](problems/course-registration/) — [`README`](problems/course-registration/README.md) · [`solution.py`](problems/course-registration/solution.py)
10. [Amazon Locker](problems/amazon-locker/) — [`README`](problems/amazon-locker/README.md) · [`solution.py`](problems/amazon-locker/solution.py)

### Cache & Storage (9)

11. [LRU Cache](problems/lru-cache/) — [`README`](problems/lru-cache/README.md) · [`solution.py`](problems/lru-cache/solution.py)
12. [LFU Cache](problems/lfu-cache/) — [`README`](problems/lfu-cache/README.md) · [`solution.py`](problems/lfu-cache/solution.py)
13. [Multi-Level Cache](problems/multi-level-cache/) — [`README`](problems/multi-level-cache/README.md) · [`solution.py`](problems/multi-level-cache/solution.py)
14. [HashMap](problems/hashmap/) — [`README`](problems/hashmap/README.md) · [`solution.py`](problems/hashmap/solution.py)
15. [In-Memory File System](problems/in-memory-file-system/) — [`README`](problems/in-memory-file-system/README.md) · [`solution.py`](problems/in-memory-file-system/solution.py)
16. [File Storage (Dropbox)](problems/dropbox/) — [`README`](problems/dropbox/README.md) · [`solution.py`](problems/dropbox/solution.py)
17. [Pastebin](problems/pastebin/) — [`README`](problems/pastebin/README.md) · [`solution.py`](problems/pastebin/solution.py)
18. [Connection Pool](problems/connection-pool/) — [`README`](problems/connection-pool/README.md) · [`solution.py`](problems/connection-pool/solution.py)
19. [URL Shortener](problems/url-shortener/) — [`README`](problems/url-shortener/README.md) · [`solution.py`](problems/url-shortener/solution.py)

### Catalog & Search (6)

20. [Search Index Engine](problems/search-index/) — [`README`](problems/search-index/README.md) · [`solution.py`](problems/search-index/solution.py)
21. [Typeahead Autocomplete](problems/typeahead-autocomplete/) — [`README`](problems/typeahead-autocomplete/README.md) · [`solution.py`](problems/typeahead-autocomplete/solution.py)
22. [Inventory Management](problems/inventory-management/) — [`README`](problems/inventory-management/README.md) · [`solution.py`](problems/inventory-management/solution.py)
23. [Online Shopping](problems/online-shopping/) — [`README`](problems/online-shopping/README.md) · [`solution.py`](problems/online-shopping/solution.py)
24. [Library Management](problems/library-management/) — [`README`](problems/library-management/README.md) · [`solution.py`](problems/library-management/solution.py)
25. [Music Streaming (Spotify)](problems/music-streaming/) — [`README`](problems/music-streaming/README.md) · [`solution.py`](problems/music-streaming/solution.py)

### Game & Simulation (9)

26. [Tic Tac Toe](problems/tic-tac-toe/) — [`README`](problems/tic-tac-toe/README.md) · [`solution.py`](problems/tic-tac-toe/solution.py)
27. [Chess](problems/chess/) — [`README`](problems/chess/README.md) · [`solution.py`](problems/chess/solution.py)
28. [Snake & Ladder](problems/snake-and-ladder/) — [`README`](problems/snake-and-ladder/README.md) · [`solution.py`](problems/snake-and-ladder/solution.py)
29. [Minesweeper](problems/minesweeper/) — [`README`](problems/minesweeper/README.md) · [`solution.py`](problems/minesweeper/solution.py)
30. [Sudoku Solver](problems/sudoku-solver/) — [`README`](problems/sudoku-solver/README.md) · [`solution.py`](problems/sudoku-solver/solution.py)
31. [Hangman](problems/hangman/) — [`README`](problems/hangman/README.md) · [`solution.py`](problems/hangman/solution.py)
32. [Deck of Cards](problems/deck-of-cards/) — [`README`](problems/deck-of-cards/README.md) · [`solution.py`](problems/deck-of-cards/solution.py)
33. [Bowling Alley](problems/bowling-alley/) — [`README`](problems/bowling-alley/README.md) · [`solution.py`](problems/bowling-alley/solution.py)
34. [Game World (Tile Engine)](problems/game-world/) — [`README`](problems/game-world/README.md) · [`solution.py`](problems/game-world/solution.py)

### Matching / Feed (6)

35. [Ride Sharing (Uber)](problems/ride-sharing/) — [`README`](problems/ride-sharing/README.md) · [`solution.py`](problems/ride-sharing/solution.py)
36. [Food Delivery (Swiggy)](problems/food-delivery/) — [`README`](problems/food-delivery/README.md) · [`solution.py`](problems/food-delivery/solution.py)
37. [Social Media Feed](problems/social-media-feed/) — [`README`](problems/social-media-feed/README.md) · [`solution.py`](problems/social-media-feed/solution.py)
38. [LinkedIn](problems/linkedin/) — [`README`](problems/linkedin/README.md) · [`solution.py`](problems/linkedin/solution.py)
39. [Stack Overflow](problems/stack-overflow/) — [`README`](problems/stack-overflow/README.md) · [`solution.py`](problems/stack-overflow/solution.py)
40. [CricInfo](problems/cricinfo/) — [`README`](problems/cricinfo/README.md) · [`solution.py`](problems/cricinfo/solution.py)

### Parser / Framework (16)

41. [MVC Framework](problems/mvc-framework/) — [`README`](problems/mvc-framework/README.md) · [`solution.py`](problems/mvc-framework/solution.py)
42. [ORM Data Mapper](problems/orm-data-mapper/) — [`README`](problems/orm-data-mapper/README.md) · [`solution.py`](problems/orm-data-mapper/solution.py)
43. [Dependency Injection Container](problems/di-container/) — [`README`](problems/di-container/README.md) · [`solution.py`](problems/di-container/solution.py)
44. [AOP Framework](problems/aop-framework/) — [`README`](problems/aop-framework/README.md) · [`solution.py`](problems/aop-framework/solution.py)
45. [Plugin Architecture](problems/plugin-architecture/) — [`README`](problems/plugin-architecture/README.md) · [`solution.py`](problems/plugin-architecture/solution.py)
46. [Middleware Pipeline](problems/middleware-pipeline/) — [`README`](problems/middleware-pipeline/README.md) · [`solution.py`](problems/middleware-pipeline/solution.py)
47. [API Gateway](problems/api-gateway/) — [`README`](problems/api-gateway/README.md) · [`solution.py`](problems/api-gateway/solution.py)
48. [Expression Evaluator](problems/expression-evaluator/) — [`README`](problems/expression-evaluator/README.md) · [`solution.py`](problems/expression-evaluator/solution.py)
49. [Regex Matcher](problems/regex-matcher/) — [`README`](problems/regex-matcher/README.md) · [`solution.py`](problems/regex-matcher/solution.py)
50. [Spreadsheet Engine](problems/spreadsheet-engine/) — [`README`](problems/spreadsheet-engine/README.md) · [`solution.py`](problems/spreadsheet-engine/solution.py)
51. [Logging Framework](problems/logging-framework/) — [`README`](problems/logging-framework/README.md) · [`solution.py`](problems/logging-framework/solution.py)
52. [Cross-Platform UI Toolkit](problems/ui-toolkit/) — [`README`](problems/ui-toolkit/README.md) · [`solution.py`](problems/ui-toolkit/solution.py)
53. [Game Framework](problems/game-framework/) — [`README`](problems/game-framework/README.md) · [`solution.py`](problems/game-framework/solution.py)
54. [Text Editor](problems/text-editor/) — [`README`](problems/text-editor/README.md) · [`solution.py`](problems/text-editor/solution.py)
55. [Document Builder](problems/document-builder/) — [`README`](problems/document-builder/README.md) · [`solution.py`](problems/document-builder/solution.py)
56. [Form Validation Engine](problems/form-validation/) — [`README`](problems/form-validation/README.md) · [`solution.py`](problems/form-validation/solution.py)

### Payment & Ledger (6)

57. [Payment System](problems/payment-system/) — [`README`](problems/payment-system/README.md) · [`solution.py`](problems/payment-system/solution.py)
58. [Digital Wallet](problems/digital-wallet/) — [`README`](problems/digital-wallet/README.md) · [`solution.py`](problems/digital-wallet/solution.py)
59. [Splitwise](problems/splitwise/) — [`README`](problems/splitwise/README.md) · [`solution.py`](problems/splitwise/solution.py)
60. [Invoice & Billing](problems/invoice-billing/) — [`README`](problems/invoice-billing/README.md) · [`solution.py`](problems/invoice-billing/solution.py)
61. [Stock Brokerage](problems/stock-brokerage/) — [`README`](problems/stock-brokerage/README.md) · [`solution.py`](problems/stock-brokerage/solution.py)
62. [ATM](problems/atm/) — [`README`](problems/atm/README.md) · [`solution.py`](problems/atm/solution.py)

### Pub/Sub & Notification (7)

63. [Pub/Sub System](problems/pub-sub-system/) — [`README`](problems/pub-sub-system/README.md) · [`solution.py`](problems/pub-sub-system/solution.py)
64. [Notification System](problems/notification-system/) — [`README`](problems/notification-system/README.md) · [`solution.py`](problems/notification-system/solution.py)
65. [Chat Room](problems/chat-room/) — [`README`](problems/chat-room/README.md) · [`solution.py`](problems/chat-room/solution.py)
66. [Video Conferencing](problems/video-conferencing/) — [`README`](problems/video-conferencing/README.md) · [`solution.py`](problems/video-conferencing/solution.py)
67. [Collaborative Editor](problems/collaborative-editor/) — [`README`](problems/collaborative-editor/README.md) · [`solution.py`](problems/collaborative-editor/solution.py)
68. [Event Sourcing System](problems/event-sourcing/) — [`README`](problems/event-sourcing/README.md) · [`solution.py`](problems/event-sourcing/solution.py)
69. [Online Auction](problems/online-auction/) — [`README`](problems/online-auction/README.md) · [`solution.py`](problems/online-auction/solution.py)

### Rate Limiting / Throttling (2)

70. [Rate Limiter](problems/rate-limiter/) — [`README`](problems/rate-limiter/README.md) · [`solution.py`](problems/rate-limiter/solution.py)
71. [Circuit Breaker](problems/circuit-breaker/) — [`README`](problems/circuit-breaker/README.md) · [`solution.py`](problems/circuit-breaker/solution.py)

### Resource Allocation & Scheduling (8)

72. [Elevator System](problems/elevator-system/) — [`README`](problems/elevator-system/README.md) · [`solution.py`](problems/elevator-system/solution.py)
73. [Parking Lot](problems/parking-lot/) — [`README`](problems/parking-lot/README.md) · [`solution.py`](problems/parking-lot/solution.py)
74. [Thread Pool Executor](problems/thread-pool/) — [`README`](problems/thread-pool/README.md) · [`solution.py`](problems/thread-pool/solution.py)
75. [Job Scheduler](problems/job-scheduler/) — [`README`](problems/job-scheduler/README.md) · [`solution.py`](problems/job-scheduler/solution.py)
76. [Printer Spooler](problems/printer-spooler/) — [`README`](problems/printer-spooler/README.md) · [`solution.py`](problems/printer-spooler/solution.py)
77. [Traffic Signal](problems/traffic-signal/) — [`README`](problems/traffic-signal/README.md) · [`solution.py`](problems/traffic-signal/solution.py)
78. [Hospital Management](problems/hospital-management/) — [`README`](problems/hospital-management/README.md) · [`solution.py`](problems/hospital-management/solution.py)
79. [Smart Home Controller](problems/smart-home/) — [`README`](problems/smart-home/README.md) · [`solution.py`](problems/smart-home/solution.py)

### Rule / Pricing Engine (4)

80. [Discount Engine](problems/discount-engine/) — [`README`](problems/discount-engine/README.md) · [`solution.py`](problems/discount-engine/solution.py)
81. [Feature Flag System](problems/feature-flags/) — [`README`](problems/feature-flags/README.md) · [`solution.py`](problems/feature-flags/solution.py)
82. [RBAC Permission System](problems/rbac-permissions/) — [`README`](problems/rbac-permissions/README.md) · [`solution.py`](problems/rbac-permissions/solution.py)
83. [Coffee Shop Ordering](problems/coffee-shop/) — [`README`](problems/coffee-shop/README.md) · [`solution.py`](problems/coffee-shop/solution.py)

### Workflow / State Machine (7)

84. [Workflow Engine](problems/workflow-engine/) — [`README`](problems/workflow-engine/README.md) · [`solution.py`](problems/workflow-engine/solution.py)
85. [Vending Machine](problems/vending-machine/) — [`README`](problems/vending-machine/README.md) · [`solution.py`](problems/vending-machine/solution.py)
86. [Task Management](problems/task-management/) — [`README`](problems/task-management/README.md) · [`solution.py`](problems/task-management/solution.py)
87. [Undo/Redo Manager](problems/undo-redo-manager/) — [`README`](problems/undo-redo-manager/README.md) · [`solution.py`](problems/undo-redo-manager/solution.py)
88. [Browser History](problems/browser-history/) — [`README`](problems/browser-history/README.md) · [`solution.py`](problems/browser-history/solution.py)
89. [Online Coding Judge](problems/online-coding-judge/) — [`README`](problems/online-coding-judge/README.md) · [`solution.py`](problems/online-coding-judge/solution.py)
90. [File Compression System](problems/file-compression/) — [`README`](problems/file-compression/README.md) · [`solution.py`](problems/file-compression/solution.py)

## Repo layout

```
.
├── catalog.json          # machine-readable list of all 90 problems
├── docs/
│   ├── framework.md      # how to attack any LLD question in 90 minutes
│   └── patterns.md       # design patterns, when each one earns its keep
├── problems/<slug>/
│   ├── README.md
│   └── solution.py
└── run_all.py            # executes every solution, reports failures
```

## Attribution

Problem list sourced from [Cracking Walnuts — Low Level Design](https://crackingwalnuts.com/low-level-design). All write-ups and code in this repo are original.

## License

MIT — see [LICENSE](LICENSE).
