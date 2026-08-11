"""Extension 3 (Staff) — schema evolution: a 2019 event replayed under a 2024 aggregate.

`MoneyDeposited` has changed shape twice since the log opened:

    2019  MoneyDepositedV1(amount_dollars: float)     money as float dollars, no reference
    2021  MoneyDepositedV2(amount_cents: int, memo)   integer cents, a free-text memo
    2024  MoneyDeposited(amount: int, reference)      today's shape in `solution.py`

The log is append-only, so those 2019 rows are still there, byte for byte, and `BankAccount._apply`
has never heard of them — it raises `EventStoreError` on sight. The fix that does *not* violate the
one rule of an event store is **upcasting**: leave the log alone and translate on read, in a
decorator around the store, so the aggregate, the repository and every projection stay ignorant.

THE TENSION. `solution.py` promises that replaying the log reproduces state exactly, and that a
snapshot is only a cache so losing it costs time and not correctness. Upcasting strains both:

  1. Old events do not carry today's fields. `reference` did not exist in 2019, and no amount of
     replay can recover it — the upcaster has to invent one. So "replay reproduces state exactly"
     is not literally true and cannot be. The honest restatement, and the one this extension
     adopts: *replay is a pure function of (log, upcaster set)*. Reproducibility is preserved by
     making the second argument explicit and versioned, not by pretending it does not exist.
     Corollary the upcasters must obey: total (never raise on a well-formed old event), pure (no
     clock, no I/O, no lookups) and value-preserving where the value exists.
  2. Dollars-as-float cannot always be an exact number of cents, so the v1 -> v2 step is an
     *approximation*. It is bounded and stated: round-half-up to the nearest cent, error strictly
     below half a cent per event, deterministic for a given input. It is also the step where a
     later bugfix is most likely — and that is what makes (3) dangerous.
  3. A snapshot is a fold *under the upcaster set that was installed when it was taken*. Change an
     upcaster and every existing snapshot silently encodes the old interpretation — and nothing
     detects it, because the aggregate version still matches. The cache stops costing time and
     starts costing correctness, which breaks the promise in the base solution's docstring.
     Resolution: stamp the upcaster fingerprint into the snapshot and treat a mismatch as a miss.
     Snapshots become cheap to invalidate on purpose, which is the price of being allowed to
     reinterpret history at all.

Client contract delta: writes are unchanged and always in the current shape. Reads gain a
guarantee and lose one. Gained: any historical shape is readable by today's code. Lost: "the same
log always yields the same state" becomes "the same log *and the same schema version* yield the
same state" — so the schema version is now part of the system's observable state, and snapshots
taken under an older one are discarded rather than trusted.

    python3 problems/event-sourcing/extension_3_schema_evolution.py
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from solution import (
    AccountOpened,
    BalanceProjection,
    BankAccount,
    DomainEvent,
    EventStore,
    EventStoreError,
    InMemoryEventStore,
    MoneyDeposited,
    MoneyWithdrawn,
    RecordedEvent,
    Repository,
    Snapshot,
    SnapshotStore,
    StatementProjection,
)

# ---------------------------------------------------------------------------
# The historical shapes. They live here, never deleted, because the log has rows in them.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MoneyDepositedV1(DomainEvent):
    """2019. Money as float dollars — the original sin, preserved for posterity."""

    amount_dollars: float


@dataclass(frozen=True, slots=True)
class MoneyDepositedV2(DomainEvent):
    """2021. Integer cents, and a memo field that 2024 renamed to `reference`."""

    amount_cents: int
    memo: str = ""


def cents_truncating(dollars: float) -> int:
    """The 2021 migration's rounding: `int(19.99 * 100)` is 1998. Shipped, wrong, in the log."""
    return int(dollars * 100)


def cents_half_up(dollars: float) -> int:
    """The corrected rule. Error strictly below half a cent, and deterministic."""
    return int((Decimal(str(dollars)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class UpcasterRegistry:
    """One step per old shape, chained until the event reaches its current form.

    The fingerprint is the load-bearing part: it is what a snapshot is stamped with, so changing
    any step invalidates every fold taken under the old one.
    """

    def __init__(self) -> None:
        self._steps: dict[str, tuple[str, Callable[[DomainEvent], DomainEvent]]] = {}

    def register(self, kind: str, tag: str,
                 step: Callable[[DomainEvent], DomainEvent]) -> UpcasterRegistry:
        self._steps[kind] = (tag, step)
        return self

    def upcast(self, event: DomainEvent) -> DomainEvent:
        for _ in range(8):  # a chain longer than this is a cycle, not a migration
            entry = self._steps.get(event.kind)
            if entry is None:
                return event
            event = entry[1](event)
        raise EventStoreError(f"upcaster cycle for {event.kind}")

    @property
    def fingerprint(self) -> str:
        material = ";".join(f"{k}->{tag}" for k, (tag, _) in sorted(self._steps.items()))
        return hashlib.sha256(material.encode()).hexdigest()[:12]


def current_registry(to_cents: Callable[[float], int]) -> UpcasterRegistry:
    return (
        UpcasterRegistry()
        # 2019 -> 2021: dollars become cents; `memo` did not exist, so it is invented. This is the
        # information that replay cannot recover and the reason the guarantee is restated.
        .register("MoneyDepositedV1", f"v1->v2:{to_cents.__name__}",
                  lambda e: MoneyDepositedV2(to_cents(e.amount_dollars), "legacy-import"))
        # 2021 -> 2024: pure rename, no loss.
        .register("MoneyDepositedV2", "v2->v3:rename",
                  lambda e: MoneyDeposited(e.amount_cents, e.memo))
    )


class UpcastingEventStore(EventStore):
    """Decorator: writes pass through untouched, reads are translated to the current shape.

    Putting it here rather than in `BankAccount._apply` is the whole design. One translation layer
    serves the aggregate, every projection, and any read model invented next year — and the
    aggregate never grows a `if isinstance(event, MoneyDepositedV1)` branch that would have to be
    duplicated in all of them.
    """

    def __init__(self, inner: InMemoryEventStore, registry: UpcasterRegistry) -> None:
        self._inner = inner
        self._registry = registry

    def _up(self, recorded: RecordedEvent) -> RecordedEvent:
        upcast = self._registry.upcast(recorded.event)
        return recorded if upcast is recorded.event else replace(recorded, event=upcast)

    def append(self, stream_id: str, events: Sequence[DomainEvent],
               expected_version: int) -> list[RecordedEvent]:
        return self._inner.append(stream_id, events, expected_version)

    def read_stream(self, stream_id: str, from_version: int = 0) -> list[RecordedEvent]:
        return [self._up(r) for r in self._inner.read_stream(stream_id, from_version)]

    def read_all(self, from_position: int = 0) -> list[RecordedEvent]:
        return [self._up(r) for r in self._inner.read_all(from_position)]

    def stream_version(self, stream_id: str) -> int:
        return self._inner.stream_version(stream_id)

    def subscribe(self, handler: Callable[[RecordedEvent], None]) -> None:
        self._inner.subscribe(lambda recorded: handler(self._up(recorded)))

    @property
    def size(self) -> int:
        return self._inner.size


class SchemaAwareSnapshotStore(SnapshotStore):
    """A snapshot is only valid under the upcaster set that produced it.

    Subclassed rather than wrapped because `Repository` types this parameter concretely; the two
    overrides are the entire change, and the base class's per-stream locking is inherited intact.
    """

    STAMP = "__schema__"

    def __init__(self, fingerprint: str) -> None:
        super().__init__()
        self._fingerprint = fingerprint
        self.discarded = 0

    def save(self, snapshot: Snapshot) -> None:
        stamped = dict(snapshot.state) | {self.STAMP: self._fingerprint}
        super().save(replace(snapshot, state=stamped))

    def latest(self, stream_id: str) -> Snapshot | None:
        snapshot = super().latest(stream_id)
        if snapshot is None:
            return None
        if snapshot.state.get(self.STAMP) != self._fingerprint:
            self.discarded += 1
            self.drop(stream_id)  # a stale interpretation is worse than no cache at all
            return None
        return snapshot


def snapshot_now(repo: Repository, stream_id: str, snapshots: SnapshotStore) -> Snapshot:
    """Take a snapshot out of band, the way an operator's backfill job would."""
    aggregate = repo.load(stream_id)
    snapshot = Snapshot(stream_id, aggregate.version, aggregate.snapshot_state())
    snapshots.save(snapshot)
    return snapshot


def main() -> None:
    raw = InMemoryEventStore()

    # --- history, written by three different versions of this service --------
    raw.append("acct-2019", [AccountOpened("Ada", 0)], 0)
    raw.append("acct-2019", [MoneyDepositedV1(19.99), MoneyDepositedV1(19.99)], 1)  # 2019
    raw.append("acct-2019", [MoneyDepositedV2(500, "wire")], 3)                     # 2021
    raw.append("acct-2019", [MoneyWithdrawn(96, "fee")], 4)                         # 2024

    # --- today's code cannot read 2019 unaided -------------------------------
    try:
        Repository(raw, BankAccount).load("acct-2019")
    except EventStoreError as exc:
        assert "MoneyDepositedV1" in str(exc), exc
        print(f"raw load fails as it should: {exc}")
    else:
        raise AssertionError("expected the aggregate to reject the 2019 shape")

    # --- the buggy migration, as shipped in 2021 -----------------------------
    buggy = current_registry(cents_truncating)
    plain_snapshots = SnapshotStore()
    repo_buggy = Repository(UpcastingEventStore(raw, buggy), BankAccount,
                            snapshots=plain_snapshots)
    account = repo_buggy.load("acct-2019")
    assert account.balance == 1998 + 1998 + 500 - 96 == 4_400, account.balance
    assert account.version == 5, account.version
    print(f"under the truncating upcaster: balance={account.balance}")

    # An operator snapshots the account under that interpretation.
    stale = snapshot_now(repo_buggy, "acct-2019", plain_snapshots)
    assert stale.version == 5 and stale.state["balance"] == 4_400

    # --- the bugfix, and a new event on top ----------------------------------
    fixed = current_registry(cents_half_up)
    assert fixed.fingerprint != buggy.fingerprint
    raw.append("acct-2019", [MoneyDeposited(100, "interest")], 5)

    # Ground truth: fold the whole log under the corrected upcasters, no snapshot involved.
    truth = Repository(UpcastingEventStore(raw, fixed), BankAccount).load("acct-2019")
    assert truth.balance == 1999 + 1999 + 500 - 96 + 100 == 4_502, truth.balance
    print(f"under the corrected upcaster, full replay: balance={truth.balance}")

    # (3) with a plain SnapshotStore the fix never reaches the account: the snapshot is a fold of
    # the old interpretation, its version is still 5, so the repository trusts it forever.
    poisoned = Repository(UpcastingEventStore(raw, fixed), BankAccount,
                          snapshots=plain_snapshots).load("acct-2019")
    assert poisoned.balance == 4_500, poisoned.balance
    assert poisoned.balance != truth.balance
    print(f"plain snapshot survives the bugfix: balance={poisoned.balance} "
          f"(should be {truth.balance}) — 2 cents wrong, permanently")

    # The resolution: stamp the fingerprint, treat a mismatch as a cache miss.
    schema_snapshots = SchemaAwareSnapshotStore(buggy.fingerprint)
    repo_stamped = Repository(UpcastingEventStore(raw, buggy), BankAccount,
                              snapshots=schema_snapshots)
    snapshot_now(repo_stamped, "acct-2019", schema_snapshots)
    assert schema_snapshots.latest("acct-2019") is not None

    after_fix = SchemaAwareSnapshotStore(fixed.fingerprint)
    after_fix._snapshots = schema_snapshots._snapshots  # same durable rows, new deployment
    repo_fixed = Repository(UpcastingEventStore(raw, fixed), BankAccount, snapshots=after_fix)
    healed = repo_fixed.load("acct-2019")
    assert after_fix.discarded == 1, after_fix.discarded
    assert healed.balance == truth.balance == 4_502, healed.balance
    print(f"stamped snapshot discarded on fingerprint change: balance={healed.balance}")

    # --- (2) the approximation is bounded and stated -------------------------
    for dollars in (19.99, 0.07, 1.005, 123.456, 0.001):
        cents = cents_half_up(dollars)
        assert abs(Decimal(str(dollars)) * 100 - cents) <= Decimal("0.5"), dollars
    assert cents_half_up(1.005) == 101 and cents_truncating(1.005) == 100
    print("v1->v2 rounding bounded by half a cent; 1.005 -> 101 (was 100)")

    # --- (1) what replay cannot give back ------------------------------------
    # The 2019 deposits come back with a reference that nobody ever wrote. Replay reproduces
    # today's interpretation of history, not history's own words — say so out loud.
    upcasting = UpcastingEventStore(raw, fixed)
    statement = StatementProjection()
    balances = BalanceProjection()
    for recorded in upcasting.read_all():
        statement.handle(recorded)
        balances.handle(recorded)
    assert statement.lines["acct-2019"] == [
        "opened by Ada", "+1999 legacy-import", "+1999 legacy-import",
        "+500 wire", "-96 fee", "+100 interest",
    ], statement.lines["acct-2019"]
    assert balances.balances["acct-2019"] == 4_502, balances.balances
    print(f"projections read the old shapes unchanged: {statement.lines['acct-2019'][1]!r}")

    # Same log, different upcaster set, different state — the restated guarantee, demonstrated.
    old_view = BalanceProjection()
    for recorded in UpcastingEventStore(raw, buggy).read_all():
        old_view.handle(recorded)
    assert old_view.balances["acct-2019"] == 4_500, old_view.balances
    print(f"same log under {buggy.fingerprint}: 4500; under {fixed.fingerprint}: 4502")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
