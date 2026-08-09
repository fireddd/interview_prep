# A repeatable framework for any LLD interview

Low-level design rounds fail for boring reasons. Candidates start typing before they know what
the thing does, they invent five interfaces nobody asked for, or they build something correct
that cannot absorb the follow-up question. The fix is a script you run every time, so the only
thing you have to think about is the domain.

## The 45-minute shape

**Minutes 0–5 — clarify and shrink.** Ask what is in scope and, more importantly, say out loud
what you are leaving out. "I will model seat holds and confirmation; I will assume payment is an
external service that returns success or failure." An interviewer almost never objects to a
narrowed scope that is stated deliberately, and they almost always object to one that is narrowed
silently. Nail down the read/write ratio, whether concurrency is in play, and whether persistence
matters — those three answers determine most of your structure.

**Minutes 5–12 — write the API before the classes.** List the five or six operations the outside
world performs: `park(vehicle) -> Ticket`, `unpark(ticket) -> Fee`, `availability(type) -> int`.
This is the contract you will be graded against, and it forces the nouns to appear on their own
instead of you guessing at them. If an operation needs a parameter you have not modelled yet, you
just discovered an entity.

**Minutes 12–25 — entities and relationships.** Turn the nouns into classes with real fields.
Prefer composition over inheritance until you have three concrete cases that genuinely differ in
behaviour, not just in data — a `Vehicle` with a `size` enum beats `Car`/`Truck`/`Bike`
subclasses that override nothing. Mark ownership: who creates what, who holds the only mutable
reference, what happens when a parent dies. Draw the class diagram even if it is ugly; the
interviewer is reading your decomposition, not your handwriting.

**Minutes 25–38 — behaviour, and the one hard part.** Every problem has exactly one genuinely
hard piece: seat allocation under contention, elevator dispatch policy, eviction order, cycle
detection in spreadsheet formulas. Spend your remaining time there and implement it properly.
The CRUD around it can stay as method stubs with a one-line comment; nobody has ever been
rejected for not writing a getter.

**Minutes 38–45 — extensibility and failure.** Answer the question they were going to ask:
"how would you add X?" Show the seam — the interface, the registry, the strategy slot — where X
plugs in without editing existing classes. Then name two or three things that break: what happens
on a double-booking race, on a crash between hold and confirm, on a clock that moves backwards.
Naming the failure is most of the credit.

## Getting the first class list out of the prompt

Before the five questions, there is a mechanical pass that costs ninety seconds and stops you
staring at a blank page. Read the prompt four times and mark it up:

1. **Nouns** — candidate classes. *Parking lot, floor, spot, car, ticket* becomes `ParkingLot`,
   `Level`, `ParkingSpot`, `Vehicle`, `Ticket`. Most survive; a few turn out to be fields.
2. **Verbs** — candidate methods, and the class each belongs on. *Park, unpark, report
   availability* tells you `park` lives on the lot, `available_count` on the level.
3. **What changes while running** — mutable state, so almost certainly an entity. A spot's
   occupancy, the open tickets, the per-level counts.
4. **What never changes** — a value with no identity, so a frozen dataclass or an enum. The
   size-to-vehicle mapping, a money amount, a spot class.

Then one filter: anything in (4) that a deployment might want to *swap* is a strategy, not a
constant. "Fixed but configurable" means a small interface plus an injected implementation — never
an `if/elif` chain inside the method that uses it.

The pass is deliberately dumb. It is not meant to produce the final design; it is meant to produce
a list you can argue with, which is much easier than inventing one.

## The five questions that unlock any problem

Ask them in this order and the design writes itself.

What is the *unit of work* — the single thing that gets created, moved through states, and
retired? Booking, ride, order, job, message. Find it and it becomes your central entity.

What is its *state machine*? List the states and the legal transitions. If two states have the
same allowed transitions, you have one state, not two. This alone answers "what do I need to
persist" and "where do the races live."

What is *contended*? Seats, parking spots, drivers, connections, cache slots. Contention decides
whether you need locking, optimistic versioning, or a queue, and it is where the interviewer will
push.

What *varies*? Pricing rules, notification channels, eviction policies, matching strategies. Each
axis of variation is a strategy interface. Each one you fail to spot becomes an if-else chain the
interviewer will ask you to extend.

What is *pluggable later*? New vehicle type, new payment method, new game piece. This is the
extensibility answer, prepared in advance rather than improvised at minute 44.

## Signals that separate levels

A mid-level candidate produces classes that work. A senior candidate produces classes that work
and names the trade-off they chose — "I am using optimistic locking here because holds are short
and conflicts are rare; under heavy contention I would switch to a queue per seat." A staff
candidate does that and then explains what they deliberately did *not* build, and what would have
to become true for that decision to flip.

Concretely, for a senior signal: justify every pattern you use in one sentence, and say when it
would be over-engineering. Strategy for pricing is worth it because pricing rules change weekly.
A factory for a two-member enum is not. The willingness to say "a dict is enough here" reads as
stronger than reflexively reaching for a pattern.

## Common ways this goes wrong

Designing the database schema instead of the object model. LLD is about objects, boundaries, and
behaviour; if you find yourself drawing tables, you have drifted into HLD.

God classes. If your `ParkingLot` allocates spots, computes fees, prints tickets and handles
payment, split it. One reason to change per class.

Inheritance for data variation. Subclasses should differ in *behaviour*. If the only difference
is a field value, use a field.

Silent concurrency. Saying nothing about two users booking the last seat at once is the single
most common gap. Even a sentence — "I would take a row-level lock on the seat, or use a
compare-and-swap on version" — closes it.

Patterns as decoration. Naming Observer, Factory and Singleton in the first two minutes signals
memorisation. Introduce a pattern at the moment the problem demands it and say why.

## How to use this repo

Read the problem README first and try the design yourself on paper for fifteen minutes before
opening `solution.py`. Compare decompositions, not code style — the question worth asking is
"did I find the same seams," not "did I name the class the same thing." Then take one follow-up
from the README and actually implement it; the extensibility claim is only real if the change
turns out to be additive.

Work archetype by archetype rather than alphabetically. After three booking problems the fourth
takes ten minutes, and that transfer is the entire point.
