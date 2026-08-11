"""Extension 2 (Senior) — Hierarchical quotas with all-or-nothing accounting.

A request from `acme/eng/alice` must fit inside Alice's quota, her team's quota and the whole
organisation's quota at once. `TieredRateLimiter` already composes limiters, but its docstring is
explicit that a denial at tier two has already consumed budget at tier one, and it says the fix —
a two-phase check-then-commit — is not worth paying for. For a paid quota it *is*: an
organisation whose users each hammer past their own per-user limit would otherwise watch their
paid-for organisation budget evaporate on requests nobody was ever served.

The hard part is that the base contract forbids the obvious fix. `try_acquire` is documented as
"the record of an action already taken... there is no release, refund or commit step", and the
four strategies keep their state private. So rather than reach into a strategy and un-spend a
token, this holds the compensation one level up: a rolled-back level gets a **credit** with a
TTL, and the next request at that level spends the credit instead of touching the limiter. Two
consequences fall out and both are deliberate — an unclaimed credit expires, which can only make
the limiter stricter, never looser; and the arithmetic `grants = raw_hits_kept + credits_spent`
with `credits_spent <= raw_hits_rolled_back` means total grants can never exceed a level's limit.

Client contract delta:
  * `try_acquire(path, cost)` returns `(denying level | None, Decision)` like the tiered limiter,
    but **adds** the guarantee the tiered limiter disclaims: a denied request consumes budget at
    no level at all.
  * `RateLimiter.usage(key)` on a level now **over-reports** by the outstanding credit at that
    level; `effective_usage(level, path)` is the number to trust, and the gap is observable via
    `outstanding_credit`.
  * The rollback is not atomic with respect to concurrent requests: another thread may observe
    the transient over-count and be denied spuriously. Stricter, never looser — which is the same
    one-sided error the base contract already accepts for a backwards clock.

    python3 problems/rate-limiter/extension_2_hierarchical_quotas.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Sequence

from solution import (
    Decision,
    FakeClock,
    InvalidLimitError,
    RateLimiter,
    SlidingWindowLogStrategy,
    StrategyFactory,
    TokenBucketStrategy,
)


@dataclass(frozen=True, slots=True)
class QuotaLevel:
    """One rung of the hierarchy: a name, and how to build a fresh budget for a key on it."""

    name: str
    factory: StrategyFactory


class _CreditLedger:
    """Compensating credits, per (level, key), each valid until an expiry.

    A credit is the receipt for budget that was taken from a level and then not used because a
    deeper level refused the request. It is deliberately *not* a token given back to the
    strategy: the strategies own their state, and prising it open per algorithm would mean four
    refund implementations and a private-attribute dependency in every one of them.
    """

    __slots__ = ("_ttl", "_entries", "_lock")

    def __init__(self, ttl: float) -> None:
        if ttl <= 0:
            raise InvalidLimitError("credit ttl must be positive")
        self._ttl = ttl
        self._entries: dict[tuple[str, str], list[list[float]]] = {}  # -> [[expires_at, amount]]
        self._lock = threading.Lock()

    def _expire(self, slot: tuple[str, str], now: float) -> list[list[float]]:
        live = [e for e in self._entries.get(slot, []) if e[0] > now]
        if live:
            self._entries[slot] = live
        else:
            self._entries.pop(slot, None)
        return live

    def spend(self, level: str, key: str, cost: int, now: float) -> bool:
        """All-or-nothing: partial credit is left alone, which errs towards charging the limiter."""
        slot = (level, key)
        with self._lock:
            live = self._expire(slot, now)
            if sum(e[1] for e in live) < cost:
                return False
            owed = float(cost)
            for entry in live:
                take = min(owed, entry[1])
                entry[1] -= take
                owed -= take
                if owed <= 0:
                    break
            self._entries[slot] = [e for e in live if e[1] > 0]
            if not self._entries[slot]:
                del self._entries[slot]
            return True

    def credit(self, level: str, key: str, cost: int, now: float) -> None:
        slot = (level, key)
        with self._lock:
            live = self._expire(slot, now)
            self._entries[slot] = [*live, [now + self._ttl, float(cost)]]

    def outstanding(self, level: str, key: str, now: float) -> float:
        with self._lock:
            return sum(e[1] for e in self._expire((level, key), now))

    def total_outstanding(self, now: float) -> float:
        with self._lock:
            return sum(sum(e[1] for e in self._expire(slot, now)) for slot in list(self._entries))


class HierarchicalRateLimiter:
    """One `RateLimiter` per level, checked broadest-first, rolled back on the first refusal.

    Broadest-first is not arbitrary. It is a fixed total order over the levels, which is what
    makes the multi-level operation deadlock-free — no two levels' locks are ever held at once,
    and every caller walks the rungs in the same direction. It also means the level named in a
    denial is the outermost one that bound, which is the one whose retry-after the caller should
    honour.
    """

    def __init__(
        self,
        levels: Sequence[QuotaLevel],
        clock: Callable[[], float],
        credit_ttl: float = 60.0,
        separator: str = "/",
    ) -> None:
        if not levels:
            raise InvalidLimitError("a hierarchy needs at least one level")
        self._levels = tuple(levels)
        self._separator = separator
        self._clock = clock
        self._limiters = {lvl.name: RateLimiter(lvl.factory, clock) for lvl in self._levels}
        # One throwaway probe per level, purely to learn the configured limit for `Decision`.
        self._limits = {lvl.name: lvl.factory().limit for lvl in self._levels}
        self._ledger = _CreditLedger(credit_ttl)

    def _rungs(self, path: str) -> list[tuple[str, str]]:
        parts = [p for p in path.split(self._separator) if p]
        if len(parts) != len(self._levels):
            raise InvalidLimitError(
                f"{path!r} has {len(parts)} segment(s); this hierarchy has "
                f"{len(self._levels)}: {[lvl.name for lvl in self._levels]}"
            )
        return [
            (lvl.name, self._separator.join(parts[: depth + 1]))
            for depth, lvl in enumerate(self._levels)
        ]

    def try_acquire(self, path: str, cost: int = 1) -> tuple[str | None, Decision]:
        now = self._clock()
        rungs = self._rungs(path)
        taken: list[tuple[str, str]] = []
        last = Decision(True, 0.0)
        for level, key in rungs:
            if self._ledger.spend(level, key, cost, now):
                taken.append((level, key))
                last = Decision(True, self._remaining(level, key, now), limit=self._limits[level])
                continue
            decision = self._limiters[level].try_acquire(key, cost)
            if not decision.allowed:
                for spent_level, spent_key in taken:
                    self._ledger.credit(spent_level, spent_key, cost, now)
                return level, decision
            taken.append((level, key))
            last = decision
        return None, last

    def _remaining(self, level: str, key: str, now: float) -> float:
        return max(0.0, self._limits[level] - self.effective_usage(level, key))

    def effective_usage(self, level: str, key: str) -> float:
        """Raw usage minus outstanding credit — what the level has actually committed."""
        now = self._clock()
        raw = self._limiters[level].usage(key)
        return max(0.0, raw - self._ledger.outstanding(level, key, now))

    def raw_usage(self, level: str, key: str) -> float:
        return self._limiters[level].usage(key)

    def outstanding_credit(self) -> float:
        return self._ledger.total_outstanding(self._clock())


Acquire = Callable[[str], "tuple[str | None, Decision]"]


def _drive(acquire: Acquire, paths: list[str], attempts: int) -> tuple[int, list[str]]:
    """Drive either limiter shape with identical traffic; return (grants, denial levels)."""
    grants = 0
    denials: list[str] = []
    for path in paths:
        for _ in range(attempts):
            level, _decision = acquire(path)
            if level is None:
                grants += 1
            else:
                denials.append(level)
    return grants, denials


def main() -> None:
    org_limit, user_limit, attempts = 10, 3, 4
    people = ["acme/alice", "acme/bob", "acme/carol", "acme/dave"]

    # --- 1. the failure the extension exists to fix ------------------------------
    # `TieredRateLimiter` cannot express this at all: it passes the *same* key to every tier,
    # and a hierarchy is precisely a different key per rung. Written out longhand, it is the
    # obvious composition — and it charges the org for requests the user tier then refuses.
    naive_clock = FakeClock()
    naive_org = RateLimiter(lambda: SlidingWindowLogStrategy(org_limit, 60.0), naive_clock)
    naive_user = RateLimiter(lambda: SlidingWindowLogStrategy(user_limit, 60.0), naive_clock)

    def naive(path: str) -> tuple[str | None, Decision]:
        decision = naive_org.try_acquire(path.split("/")[0])
        if not decision.allowed:
            return "org", decision
        decision = naive_user.try_acquire(path)
        if not decision.allowed:
            return "user", decision
        return None, decision

    naive_grants, naive_denials = _drive(naive, people, attempts)

    # --- 2. the same traffic, all-or-nothing -------------------------------------
    clock = FakeClock()
    quota = HierarchicalRateLimiter(
        [
            QuotaLevel("org", lambda: SlidingWindowLogStrategy(org_limit, 60.0)),
            QuotaLevel("user", lambda: SlidingWindowLogStrategy(user_limit, 60.0)),
        ],
        clock=clock,
        credit_ttl=60.0,
    )
    grants, denials = _drive(quota.try_acquire, people, attempts)

    assert naive_grants == 8, naive_grants
    assert grants == 10, grants
    assert grants == org_limit, "the org must be able to spend every unit it paid for"
    print(f"{len(people)} users x {attempts} attempts against org={org_limit}, user={user_limit}")
    print(f"  naive tiering:  {naive_grants} served — {org_limit - naive_grants} units of org "
          f"budget were burned on requests that were then refused at the user level")
    print(f"  all-or-nothing: {grants} served, exactly the org limit")
    print(f"  denials by level: naive {sorted(set(naive_denials))}, "
          f"hierarchical {sorted(set(denials))}")

    # --- 3. the credit is visible, and it is why usage() must be read carefully ---
    raw = quota.raw_usage("org", "acme")
    effective = quota.effective_usage("org", "acme")
    assert raw == 10.0 and effective == 10.0, (raw, effective)
    single = FakeClock()
    small = HierarchicalRateLimiter(
        [QuotaLevel("org", lambda: SlidingWindowLogStrategy(5, 60.0)),
         QuotaLevel("user", lambda: SlidingWindowLogStrategy(1, 60.0))],
        clock=single, credit_ttl=30.0,
    )
    assert small.try_acquire("acme/zoe")[0] is None
    assert small.try_acquire("acme/zoe")[0] == "user", "zoe's own quota is 1"
    assert small.raw_usage("org", "acme") == 2.0, small.raw_usage("org", "acme")
    assert small.effective_usage("org", "acme") == 1.0, small.effective_usage("org", "acme")
    assert small.outstanding_credit() == 1.0
    print(f"\nafter one rollback: org raw usage {small.raw_usage('org', 'acme'):.0f}, "
          f"effective {small.effective_usage('org', 'acme'):.0f}, "
          f"credit outstanding {small.outstanding_credit():.0f}")

    # --- 4. an unclaimed credit expires, and expiry is one-sided -----------------
    single.advance(31.0)
    assert small.outstanding_credit() == 0.0, "the credit lapsed"
    assert small.effective_usage("org", "acme") == 2.0, "so the raw hit is now charged for good"
    print("credit ttl lapsed: the compensation is lost and the limiter is stricter, never looser")

    # --- 5. the leaf quota is what stops one user eating the organisation --------
    greedy_clock = FakeClock()
    greedy = HierarchicalRateLimiter(
        [QuotaLevel("org", lambda: SlidingWindowLogStrategy(50, 60.0)),
         QuotaLevel("user", lambda: SlidingWindowLogStrategy(3, 60.0))],
        clock=greedy_clock,
    )
    hogged = sum(1 for _ in range(100) if greedy.try_acquire("acme/alice")[0] is None)
    assert hogged == 3, hogged
    assert greedy.effective_usage("org", "acme") == 3.0
    others = sum(1 for _ in range(3) if greedy.try_acquire("acme/bob")[0] is None)
    assert others == 3, others
    print(f"\n100 attempts by one user against a 50-unit org budget: {hogged} served — the leaf "
          f"quota caps her, and bob still gets his {others}")

    # --- 6. atomicity under contention: no level over-admits ---------------------
    frozen = FakeClock()  # frozen, so no refill can mask a lost update
    contended = HierarchicalRateLimiter(
        [QuotaLevel("org", lambda: TokenBucketStrategy(capacity=50, refill_per_second=1.0)),
         QuotaLevel("user", lambda: TokenBucketStrategy(capacity=30, refill_per_second=1.0))],
        clock=frozen,
    )
    per_user: dict[str, int] = {}
    collect = threading.Lock()

    def hammer(user: str) -> None:
        won = sum(1 for _ in range(30) if contended.try_acquire(f"acme/{user}")[0] is None)
        with collect:
            per_user[user] = won

    users = [f"u{i}" for i in range(8)]
    threads = [threading.Thread(target=hammer, args=(u,)) for u in users]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    total = sum(per_user.values())
    assert total == 50, (total, per_user)
    assert contended.effective_usage("org", "acme") == 50.0
    print(f"8 threads x 30 attempts, org=50 user=30: exactly {total} grants across "
          f"{len(per_user)} users")

    # --- 7. and the leaf cap holds when every thread is the same user ------------
    frozen2 = FakeClock()
    shared_user = HierarchicalRateLimiter(
        [QuotaLevel("org", lambda: TokenBucketStrategy(capacity=100, refill_per_second=1.0)),
         QuotaLevel("user", lambda: TokenBucketStrategy(capacity=12, refill_per_second=1.0))],
        clock=frozen2,
    )
    wins: list[int] = []

    def hammer_same() -> None:
        won = sum(1 for _ in range(30) if shared_user.try_acquire("acme/alice")[0] is None)
        with collect:
            wins.append(won)

    racers = [threading.Thread(target=hammer_same) for _ in range(6)]
    for thread in racers:
        thread.start()
    for thread in racers:
        thread.join()
    assert sum(wins) == 12, wins
    assert shared_user.effective_usage("org", "acme") == 12.0, "and the org paid for exactly those"
    print(f"6 threads x 30 attempts as one user (leaf cap 12): exactly {sum(wins)} grants, "
          f"org charged {shared_user.effective_usage('org', 'acme'):.0f}")

    # --- 8. a malformed path is a configuration error, not a denial --------------
    try:
        quota.try_acquire("acme")
        raise AssertionError("a two-level hierarchy needs a two-segment path")
    except InvalidLimitError as exc:
        print(f"\npath validated: {exc}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
