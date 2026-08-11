# Extensions — Event Sourcing

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Overdraft watch list *(SDE-1)*

**Ask.** Compliance wants a report nobody planned for: which accounts have gone below zero, how
deep they went, how many separate overdraft episodes they had, and every moment where the balance
sat further into the red than the facility the bank agreed to. The report must cover accounts that
were overdrawn last year, before anyone thought of asking.

**Requirements.**
1. A read model keyed by account with: current balance, current agreed limit, episode count,
   number of events observed while below zero, deepest point reached, and a list of balances that
   exceeded the limit.
2. It must answer for events already in the log, and keep answering for events appended after it
   is registered.
3. A breach cannot come from a withdrawal — `BankAccount.withdraw` rejects those. It arises when
   the limit moves *under* an already-negative balance, so the projection has to fold
   `OverdraftLimitChanged` as well as the money events.
4. `ProjectionEngine.rebuild` on the report must reproduce identical numbers.

**Contract delta.** None. No new events, no aggregate change, no store change — the write side
never learns this report exists.

**Why this tier.** `Projection` + `ProjectionEngine.register` is already the seam; a new read model
is a subclass and one call. Editing anything in the core would mean the seam was not being used.

Solution: [`extension_1_overdraft_watch.py`](extension_1_overdraft_watch.py)

## Extension 2 — Durable projection checkpoints *(Senior)*

**Ask.** `Projection.position` lives in memory, so every process restart replays the entire log
into every read model. Give projections a durable checkpoint — persist `(position, state)`, resume
from it on boot, and fold only the suffix. The catch: the projection is being fed by a live
subscription at the moment you capture it.

**Requirements.**
1. A `CheckpointStore` holding the latest `(position, state)` per projection, and an opt-in
   capability on a projection to capture and resume.
2. Capture must be atomic with respect to `handle`: the position and the state must belong to the
   same prefix of the log. Show what a capture that reads them separately produces, and show that
   resuming from it loses an event permanently and silently.
3. Resume + catch-up must equal a full replay from position zero, and must fold strictly fewer
   events than a cold start.
4. Projections that do not opt in behave exactly as before.

**Contract delta.** An optional capability, plus a promise: a checkpoint is only ever a cache of a
prefix of the log. If a resumed projection and a full replay disagree, the checkpoint is wrong —
never the log.

**Why this tier.** The concurrent capture is the whole problem. It forces the reader to notice that
`handle` mutates state and position together under one lock, and that any capture must take *that*
lock rather than inventing its own.

Solution: [`extension_2_projection_checkpoints.py`](extension_2_projection_checkpoints.py)

## Extension 3 — Schema evolution: a 2019 event, replayed today *(Staff)*

**Ask.** `MoneyDeposited` has changed shape twice. In 2019 it carried float dollars and no
reference; in 2021 it carried integer cents and a `memo`; today it carries `amount` and
`reference`. The 2019 rows are still in the log, and today's `BankAccount._apply` raises on sight
of them. Make the whole system — aggregate, repository, every projection — read the old shapes,
without rewriting a single stored event.

**Requirements.**
1. An upcaster chain (v1 → v2 → current) applied in a decorator around the store, so reads are
   translated once and every consumer benefits. No `isinstance(event, ...V1)` branch in the
   aggregate or in any projection.
2. Upcasters must be total, pure, and deterministic. The v1 → v2 step converts float dollars to
   cents and must state its rounding rule and its error bound.
3. The 2021 migration shipped a truncating conversion (`int(19.99 * 100) == 1998`). Fix it, and
   show what the fix does to snapshots taken under the old rule.
4. Prove that a snapshot's version number is not enough to detect a changed interpretation, and
   make snapshots detect it anyway.

**Contract delta.** Writes are unchanged and always in the current shape. Reads gain "any
historical shape is readable by today's code" and lose "the same log always yields the same
state" — that becomes "the same log *and the same schema version* yield the same state". The
schema version is now part of observable state, and snapshots taken under an older one are
discarded, not trusted.

**The tension.** `solution.py` promises replay reproduces state exactly, and that a snapshot is a
cache whose loss costs time and not correctness. Upcasting strains both. A 2019 event has no
`reference`, so the upcaster must invent one — replay reproduces *today's interpretation* of
history, not history's own words, and no amount of care recovers the missing field. The resolution
taken here is to make the upcaster set explicit and fingerprinted rather than to pretend it is not
an input: replay is a pure function of `(log, upcaster set)`. That in turn exposes the second,
nastier problem — a snapshot is a fold under the upcaster set installed when it was taken, so
changing an upcaster leaves every snapshot silently encoding the old reading while its version
number still matches. There the cache stops costing time and starts costing correctness, so the
snapshot is stamped with the upcaster fingerprint and a mismatch is treated as a miss. The price of
being allowed to reinterpret history is that every cache of it must be cheap to throw away.

Solution: [`extension_3_schema_evolution.py`](extension_3_schema_evolution.py)
