# Extensions — Coffee Shop Ordering

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Money stays exact throughout — integer minor units, never float — and every extension asserts it.

## Extension 1 — Cold foam and the reusable-cup discount *(SDE-1)*

**Ask.** Two new customisations. Cold foam is a paid add-on whose price scales with the cup, like
milk choice. Bringing your own tumbler takes 10c off.

**Requirements.**
1. Cold foam reads the size through the decorator chain rather than storing it, so `resized`
   reprices it for free.
2. The reusable-cup discount is **per drink and per cup** — two lattes on one order, only one in
   your own tumbler, must not both get it.
3. Neither change costs the core file anything.

**Contract delta.** None. Both are decorators on the existing customisation chain.

**Why this tier.** The interesting one is the cup discount, because it is a *negative* surcharge.
The README puts promotions out of scope at the order level — they belong to `discount-engine`,
applied to the subtotal. This one belongs on the drink precisely because it is per-drink and
per-cup, and recognising that boundary is the exercise.

Solution: [`extension_1_cold_foam.py`](extension_1_cold_foam.py)

## Extension 2 — Ticket leases *(Senior)*

**Ask.** A barista who dies mid-drink loses that ticket permanently — the order sits in
`IN_PROGRESS` forever. Add a lease with a timeout so an unfinished ticket returns to the queue.
A drink deliberately dropped on the floor is the same machinery: a lease voluntarily given up.

**Requirements.**
1. An expired lease returns the ticket to the queue for another barista.
2. A remake is a voluntary release, reusing the same path.
3. The original barista's late completion must not be accepted.

**Contract delta.** A ticket may now be served twice; only one completion counts.

**Why this tier.** The timeout is not the hard part — what the timeout *creates* is. Once a ticket
can be handed to a second barista, the first one is not dead, it is **slow**, and it will
eventually come back and say "done". Accept that completion and `Order.complete_one` runs twice
for one drink. This is the same shape as the task queue's stale-receipt problem, and it needs the
same answer: a lease identity that the late worker no longer holds.

Solution: [`extension_2_ticket_leases.py`](extension_2_ticket_leases.py)

## Extension 3 — "About four minutes" *(Staff)*

**Ask.** The till wants to tell the customer when their drink will be ready.

**Requirements.**
1. Quote a wait at order time.
2. State what the quote guarantees and what it does not.
3. A quote must be beatable — one that is never early is padded into uselessness.

**The tension.** The arithmetic is three lines: sum `prep_seconds` over the tickets ahead, divide
by the number of baristas. The work is deciding what the number *means* once it has been said out
loud to a human being.

`shop.place` documents, in the client contract, that it **does not guarantee ordering** — "tickets
are served by the queue policy, so a mobile order placed second may be made first". A wait quote
is a claim about a queue that is explicitly allowed to reorder itself *after* the claim is made.
So the quote cannot be a promise about this drink's position; it has to be a statement about a
distribution, with a stated confidence and a stated failure mode.

The demo enforces the second half of that honesty: an assertion fires if the padding is so
generous that the quote is never beaten, because a quote that is never early is not a forecast,
it is a shrug.

Solution: [`extension_3_wait_quote.py`](extension_3_wait_quote.py)
