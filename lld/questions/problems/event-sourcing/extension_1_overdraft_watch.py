"""Extension 1 (SDE-1) — an overdraft-usage read model, invented after the fact.

Compliance wants to know which accounts dipped below zero, how deep they went, and how many
days-worth of events they spent there. Nothing on the write side knows this question exists, and
nothing on the write side has to: `Projection` + `ProjectionEngine` are already the seam, so a new
read model is a subclass and a `register()` call. The proof that it dropped into the seam cleanly
is that it answers the question about events written *before* it was conceived — including a
rebuild from position zero that reproduces the answer exactly.

The one thing this projection has to get right is that overdraft is a function of the *running*
balance and the *current* limit, so it must fold `OverdraftLimitChanged` too — a read model that
only listens to deposits and withdrawals silently reports the wrong thing the day a limit moves.

Client contract delta: none. No new events, no aggregate change, no store change. The read side
grew a table; the write side never noticed.

    python3 problems/event-sourcing/extension_1_overdraft_watch.py
"""
from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    AccountClosed,
    AccountOpened,
    BalanceProjection,
    BankAccount,
    InMemoryEventStore,
    MoneyDeposited,
    MoneyWithdrawn,
    OverdraftLimitChanged,
    Projection,
    ProjectionEngine,
    RecordedEvent,
    Repository,
)


@dataclass
class OverdraftRecord:
    """What compliance asked for, per account."""

    balance: int = 0
    limit: int = 0
    episodes: int = 0          # times the balance crossed from >= 0 to < 0
    events_in_overdraft: int = 0  # events observed while below zero
    deepest: int = 0           # most negative balance ever reached (as a positive magnitude)
    breaches: list[int] = field(default_factory=list)  # balances that exceeded the agreed limit

    @property
    def in_overdraft(self) -> bool:
        return self.balance < 0


class OverdraftWatchProjection(Projection):
    """account -> overdraft history. Built by folding the same log everything else folds.

    Note there is no `if account in self.records` guard on the money events: `AccountOpened` is
    always the first event in a stream, so the record exists by the time any amount arrives. That
    is an ordering guarantee the log gives for free and a relational read model would not.
    """

    def __init__(self) -> None:
        super().__init__()
        self.records: dict[str, OverdraftRecord] = {}

    def _apply(self, recorded: RecordedEvent) -> None:
        match recorded.event:
            case AccountOpened(overdraft_limit=limit):
                self.records[recorded.stream_id] = OverdraftRecord(limit=limit)
                return
            case _:
                record = self.records.get(recorded.stream_id)
                if record is None:
                    return  # a stream that is not an account: not our business

        was_overdrawn = record.in_overdraft
        match recorded.event:
            case MoneyDeposited(amount=amount):
                record.balance += amount
            case MoneyWithdrawn(amount=amount):
                record.balance -= amount
            case OverdraftLimitChanged(limit=limit):
                record.limit = limit
            case AccountClosed():
                return

        if record.in_overdraft:
            if not was_overdrawn:
                record.episodes += 1
            record.events_in_overdraft += 1
            record.deepest = max(record.deepest, -record.balance)
            if -record.balance > record.limit:
                record.breaches.append(record.balance)

    def _reset(self) -> None:
        self.records.clear()

    def worst_offenders(self, top: int = 3) -> list[tuple[str, int]]:
        ranked = sorted(self.records.items(), key=lambda kv: -kv[1].deepest)
        return [(sid, rec.deepest) for sid, rec in ranked if rec.deepest][:top]


def main() -> None:
    store = InMemoryEventStore()
    accounts = Repository(store, BankAccount)

    # --- history written before anyone thought of an overdraft report ---------
    ada = accounts.create("acct-ada")
    ada.open("Ada", overdraft_limit=500)
    ada.deposit(1_000, "salary")
    ada.withdraw(1_200, "rent")      # -200, inside the agreed 500 limit
    ada.deposit(300, "refund")       # +100, out of overdraft
    ada.withdraw(400, "car")         # -300, second episode
    accounts.save(ada)

    grace = accounts.create("acct-grace")
    grace.open("Grace", overdraft_limit=0)
    grace.deposit(50, "opening")
    grace.withdraw(50, "coffee")     # exactly zero: not overdrawn
    accounts.save(grace)

    # --- the report is invented now, and reads the past ----------------------
    engine = ProjectionEngine(store)
    balances = engine.register(BalanceProjection())
    watch = engine.register(OverdraftWatchProjection())

    ada_rec = watch.records["acct-ada"]
    assert ada_rec.balance == -300, ada_rec.balance
    assert ada_rec.episodes == 2, ada_rec.episodes
    assert ada_rec.events_in_overdraft == 2, ada_rec.events_in_overdraft
    assert ada_rec.deepest == 300, ada_rec.deepest
    assert ada_rec.breaches == [], ada_rec.breaches
    assert watch.records["acct-grace"].episodes == 0
    assert watch.worst_offenders() == [("acct-ada", 300)], watch.worst_offenders()
    print(f"ada: balance={ada_rec.balance} episodes={ada_rec.episodes} deepest={ada_rec.deepest}")
    print(f"grace: episodes={watch.records['acct-grace'].episodes}")

    # --- live appends flow through the same subscription ---------------------
    ada = accounts.load("acct-ada")
    ada.set_overdraft(1_000)         # limit raised while already at -300
    ada.withdraw(400, "tuition")     # -700: legal, the aggregate checks against 1_000
    accounts.save(ada)
    assert ada_rec.limit == 1_000, ada_rec.limit
    assert ada_rec.deepest == 700, ada_rec.deepest
    assert ada_rec.breaches == [], ada_rec.breaches
    assert balances.balances["acct-ada"] == -700
    print(f"live: deepest={ada_rec.deepest} limit={ada_rec.limit} breaches={ada_rec.breaches}")

    # A breach cannot come from a withdrawal — the aggregate rejects those. It comes from the
    # *limit* moving under a balance that is already negative, which `withdraw` never sees.
    # That is exactly why this projection has to fold OverdraftLimitChanged.
    ada = accounts.load("acct-ada")
    ada.set_overdraft(500)           # bank pulls the facility back; -700 is now out of bounds
    accounts.save(ada)
    assert ada_rec.limit == 500, ada_rec.limit
    assert ada_rec.breaches == [-700], ada_rec.breaches
    assert ada_rec.events_in_overdraft == 5, ada_rec.events_in_overdraft
    print(f"limit pulled back to {ada_rec.limit}: breach recorded {ada_rec.breaches}")

    # --- the tier's hard part: the read model is disposable ------------------
    # Drop it, rebuild from position zero, and every number must be identical. If a projection
    # cannot survive this, it is holding state that is not in the log.
    before = {sid: (r.balance, r.episodes, r.deepest, list(r.breaches))
              for sid, r in watch.records.items()}
    applied = engine.rebuild(watch)
    after = {sid: (r.balance, r.episodes, r.deepest, list(r.breaches))
             for sid, r in watch.records.items()}
    assert applied == store.size, (applied, store.size)
    assert after == before, (before, after)
    assert watch.position == store.size
    print(f"rebuilt from {applied} events, identical: {after['acct-ada']}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
