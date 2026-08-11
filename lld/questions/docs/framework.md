# A repeatable framework for any LLD interview

Low-level design rounds fail for boring reasons. Candidates start typing before they know what
the thing does, they invent five interfaces nobody asked for, or they build something correct
that cannot absorb the follow-up question. The fix is a script you run every time, so the only
thing you have to think about is the domain.

## The 90-minute shape

Ninety minutes with a keyboard is a machine-coding round, not a whiteboard one. The deliverable
is code that **runs and demonstrates itself**, so the plan has a different centre of gravity: you
are not sketching a design and defending it, you are shipping a small working system and then
explaining the choices inside it.

One rule dominates the others. **Keep something runnable at all times.** From about minute 25
there should never be a window where you could not hit run and show output. Candidates lose this
round far more often by having 400 lines of half-finished code at minute 88 than by having a
modest system that works.

**Minutes 0–10 — clarify and shrink.** Ask what is in scope and, more importantly, say out loud
what you are leaving out. "I will model seat holds and confirmation; I will assume payment is an
external service that returns success or failure." An interviewer almost never objects to a
narrowed scope stated deliberately, and almost always objects to one narrowed silently. Settle
three things that determine most of your structure: is concurrency in play, does money appear, and
does anything expire. Then say which parts you intend to *stub* — naming a stub up front is a
scoping decision; discovering one at minute 85 is a failure.

**Minutes 10–20 — write the contract before the classes.** List the five or six operations the
outside world performs, with real signatures and the errors they raise:
`park(vehicle) -> Ticket`, `checkout(ticket_id) -> Receipt`, `availability() -> dict[SpotSize, int]`.
This is what you are graded against, and it makes the nouns appear on their own instead of you
guessing at them. If an operation needs a parameter you have not modelled, you just found an
entity. Write it as actual code — a class with `...` bodies — not as a comment block, so the file
already imports and runs.

**Minutes 20–35 — a thin skeleton that executes end to end.** Domain types with real fields,
enums for the closed sets, and every method stubbed so the happy path runs from top to bottom and
prints something.

Upgrade the `...` bodies from the previous block as you go. A `...` body compiles but returns
`None`, so nothing downstream of it can run; what you want here is a stub that *returns a
plausible value of the right type* — a hardcoded `Ticket`, an empty dict, a fixed price. That is
the difference between a file that imports and a file that demonstrates something, and it is why
this block exists at all. Two kinds of stub, and the distinction matters for the rest of the hour:
signature placeholders die by minute 35, returning stubs survive to the end.

It will be wrong; that is fine. What you have bought is a harness: from here
every change is verifiable in seconds, and you will never be debugging three interacting unknowns
at once.

Prefer composition over inheritance until you have three cases that genuinely differ in
*behaviour*, not just in data — a `Vehicle` with a `size` enum beats `Car`/`Truck`/`Bike`
subclasses that override nothing.

**Minutes 35–65 — the one hard part, properly.** Every problem has exactly one genuinely hard
piece: allocation under contention, dispatch policy, eviction order, cycle detection, rounding
that has to land somewhere deterministic. This is the half hour that decides the round. Implement
it for real — the lock in the right place, the residue allocated by a stated rule, the state
machine refusing illegal transitions — and grow the demo as you go so each part is exercised the
moment it exists.

The CRUD around it keeps its returning stub — permanently, with a one-line comment saying so.
Nobody has ever been rejected for not writing a getter. This is the one place a stub is a finished
deliverable rather than a step, which is why it is worth naming out loud rather than leaving the
interviewer to wonder whether you ran out of time.

**Minutes 65–78 — make it demonstrable.** A `main()` that builds a small scenario and asserts real
values, not truthiness. Interviewers key in their own cases and watch what happens, so make that
easy: deterministic output, an injectable clock rather than `sleep`, and a printed trace a reader
can follow. If a number in your demo is surprising — a residue, a bound, an off-by-one that is
actually correct — say why in a comment before they ask.

**Minutes 78–90 — extensibility and failure.** Answer the question they were going to ask: "how
would you add X?" Point at the seam — the interface, the registry, the strategy slot — where X
plugs in without editing existing classes, and if you have two minutes, actually add it. Then name
two or three things that break: a double-booking race, a crash between hold and confirm, a clock
that moves backwards. Naming the failure is most of the credit, and naming what you deliberately
did *not* build is most of the rest.

### If you are running out of time

Cut in this order, and say you are cutting:

1. Extra implementations of a strategy you have already built one of. One `PricingPolicy` proves
   the seam; the second only proves you can type.
2. Persistence and serialisation.
3. Observability — metrics, structured logging, tracing.
4. Input validation *beyond* what the contract promises to raise.

That last one needs a line of its own, because it is the one people cut wrong. The errors your
contract documents are not validation, they are behaviour: if you said `park` raises
`LotFullError`, that is a feature and it stays. What you may drop is everything you never
promised — type checks on arguments, defensive `assert`s, null guards on your own internals.
Cutting the first kind is cutting the contract, and the contract is what you are graded against.

Never cut the demo, and never cut the hard part — a system with one policy that correctly handles
contention beats three policies that race.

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
