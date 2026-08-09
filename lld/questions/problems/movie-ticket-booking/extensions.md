# Extensions — Movie Ticket Booking

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Best-fit allocation *(SDE-1)*

**Ask.** The 19:00 house sells out its couples and then turns away every family, with twenty-odd
seats still empty. `CentredAllocator` optimises for the party standing in front of it — middle row,
centred in the segment — and in doing so cuts a ten-seat row into two fours. Add a house policy that
optimises for the *map* instead: give a party the tightest free stretch that will hold it, and push
them against an end of that stretch so the leftover is one usable gap rather than two small ones.

**Requirements.**
1. Rank candidate runs by the damage they do to the row: orphan gaps first, then how many leftover
   gaps the placement creates, then total waste in the chosen stretch.
2. An exact-fit stretch must beat a roomier one, even when the roomier one is a better seat.
3. Where all of that ties, the house's usual view preference decides, so the policy still behaves
   like a cinema.
4. Aisle segments remain hard boundaries; the free stretch is found by walking to the segment edge.
5. The allocator must not invent runs: when no legal run exists it still fails the same way.

**Contract delta.** None. `hold` still returns a run that is adjacent, in one row and inside one
aisle segment, and still raises `NoContiguousBlockError` when no such run exists. Only *which* legal
run a party is offered changes, and the contract never promised that.

**Why this tier.** `SeatAllocator` is a template method: `choose` is fixed, `rank` varies. A new
house policy is exactly one method, with no change to `SeatMap` or `CinemaService`.

Solution: [`extension_1_best_fit.py`](extension_1_best_fit.py)

## Extension 2 — Split group seating *(Senior)*

**Ask.** A party of six in an auditorium whose aisles cut every row into fours is told "sold out"
while half the house is empty. The box office's answer has always been "two of you sit in the row
behind". Teach the system to offer that — but only when the split is one a family would actually
accept.

**Requirements.**
1. `hold_group(customer, show_id, party)` returns one run when the party fits in one, and otherwise
   the best legal split.
2. A `SplitPolicy` decides which splits are legal: minimum part size (never seat someone alone),
   maximum number of parts, parts in consecutive rows front to back, and each part's columns
   overlapping the part in front of it.
3. Taking several runs is all-or-nothing, including on the explicit-seats path where a later run
   can genuinely be gone. A partial take must roll back.
4. Cancelling returns every run — and so must the TTL sweep, which is the path that leaks silently.
5. Price is a sum over runs, because the parts can sit in different row tiers.
6. Prove under real threads that two parties racing for the last viable plan produce exactly one
   booking and no stranded seats.

**Contract delta.** `hold_group` is new and may return a booking whose seats span rows; `hold` is
untouched and still guarantees a single run. A caller holding a group booking must read `.runs` /
`.seat_ids()` rather than `.run`, which now names only the first part.

**Why this tier.** The search is the easy half. The unit of work changes from one `SeatRun` to
several, and every invariant that quietly assumed one run — atomicity of the take, the release path
reached from both `cancel` and the sweep, the single pricing call — has to be re-examined.

Solution: [`extension_2_split_groups.py`](extension_2_split_groups.py)

## Extension 3 — Protected inventory for groups *(Staff)*

**Ask.** Protect a few group-sized blocks on every showing: refuse to sell them to parties of one or
two, and release them automatically an hour before the film starts. Decide what the system is
allowed to promise once some free seats are not for sale.

**Requirements.**
1. Withhold a bounded number of group-sized blocks per showing, capped at a share of the house.
2. The withheld blocks are chosen by the house's own allocator, so what is protected is what a group
   would actually be given.
3. Protection lifts automatically at `starts_at - release_before`, with no operator involvement.
4. Parties at or above the group size are unaffected; small parties are steered elsewhere silently
   while alternatives exist.
5. `hold_specific` must not be a hole in the protection.
6. A party refused because of protection must be able to tell that apart from a genuinely full
   house, without every existing `except` clause being rewritten.
7. The protection window is relative to the showing's wall-clock start time, while hold TTLs run off
   the monotonic clock. Do not conflate them.

**Contract delta.** `hold` may now refuse a small party while adjacent seats are free, raising
`SeatsWithheldError` — a subclass of the documented `NoContiguousBlockError` — that names the release
time; `hold_specific` does the same for clicked seats. `protected_runs(show_id)` and
`bookable_seats(show_id, party)` are new. Parties of `group_size` or more see no change.

**Why this tier.** The code is a Strategy decorator and two overrides. The work is deciding what to
promise once "free" and "bookable" stop meaning the same thing.

**The tension.** Two requirements collide, and both are real: *sell every seat* — a showing is the
most perishable inventory there is — and *a family of four can sit together*, which is impossible to
guarantee if the map fragments freely. No ranking satisfies both, because the conflict is about
time: you must refuse a customer with money now to serve one who may never arrive. So the resolution
is an explicitly bounded bet rather than a cleverer allocator: **time-boxed**, so that the worst case
of a wrong guess is a *late* sale rather than an empty seat (the demo asserts the refused couple gets
the seats at 18:00); **capped** at a share of the house, so a small room withholds nothing; and
**chosen by the allocator itself**, so the withheld seats are the ones a group would want. The
contract change is the second half: `NoContiguousBlockError` is documented as meaning a run of that
length does not exist, and protection makes that sentence a lie — a lying error is worse than a
missing feature, because the UI then says "sold out" when the truth is "come back at 18:00". Making
`SeatsWithheldError` a *subclass* keeps every existing catch working with its meaning intact while
letting callers who care say something true.

Solution: [`extension_3_group_inventory.py`](extension_3_group_inventory.py)
