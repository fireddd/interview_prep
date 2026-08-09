"""Extension 1 (SDE-1) — Per-key write routing.

The hierarchy ships three write policies and forces you to pick exactly one for the whole
cache. Real traffic is not that uniform. A nightly bulk import should go *around* the cache —
nobody will read those rows, and filling three tiers with them evicts the working set. Session
scratch data should be write-*back* — it is cheap to regenerate and nobody wants to pay origin
latency for it. Everything else should stay write-*through*, because that is the only mode
where the origin is correct the instant `put` returns.

`WritePolicy` is already the seam, so this is a decorator over the three existing policies with
a predicate in front. Nothing in `MultiLevelCache` changes.

The one trap, and the reason `WritePolicy` has two methods instead of one: `on_final_eviction`
must be routed by the *same* rule as `write`. A session key written under write-back is dirty,
and when it falls off the bottom of L3 the router has to hand it back to `WriteBack` to be
flushed. A router that only forwards `write` compiles, passes a casual test, and silently loses
acknowledged writes — the worst bug in this problem. The demo asserts that path explicitly.

Client contract delta: none. `put` still returns `None` and still guarantees the value is
visible to `get` immediately; what it never promised — that the value reached the origin — is
now a per-key property instead of a per-cache one, which is exactly what the existing wording
already allows for.

    python3 problems/multi-level-cache/extension_1_write_routing.py
"""
from __future__ import annotations

from typing import Callable, Generic, Hashable, Sequence, TypeVar

from solution import (
    FIFOTier,
    InMemoryStore,
    LRUTier,
    MultiLevelCache,
    Record,
    WriteAround,
    WriteBack,
    WritePolicy,
    WriteThrough,
)

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

Rule = tuple[Callable[[K], bool], WritePolicy[K, V]]


class RoutedWrite(WritePolicy[K, V], Generic[K, V]):
    """Dispatch each write to a policy chosen by the key. First matching rule wins.

    Composition rather than a subclass of any one policy, so it routes to whatever ships
    later — a write-behind batcher, a policy that skips L1 for huge values — without knowing
    anything about how those write.
    """

    def __init__(self, rules: Sequence[Rule[K, V]], default: WritePolicy[K, V]) -> None:
        self._rules = list(rules)
        self._default = default
        self.routed: dict[str, int] = {}

    def policy_for(self, key: K) -> WritePolicy[K, V]:
        for predicate, policy in self._rules:
            if predicate(key):
                return policy
        return self._default

    @property
    def name(self) -> str:
        return "routed(" + ",".join(p.name for _, p in self._rules) + f"->{self._default.name})"

    def write(self, cache: MultiLevelCache[K, V], key: K, value: V) -> None:
        policy = self.policy_for(key)
        self.routed[policy.name] = self.routed.get(policy.name, 0) + 1
        policy.write(cache, key, value)

    def on_final_eviction(self, cache: MultiLevelCache[K, V], key: K, rec: Record[V]) -> None:
        # Route the eviction hook too, or every dirty record that falls off L3 is lost.
        self.policy_for(key).on_final_eviction(cache, key, rec)


def build(policy: WritePolicy[str, str]) -> tuple[MultiLevelCache[str, str], InMemoryStore[str, str]]:
    seed = {f"user:{i}": f"v{i}" for i in range(10)}
    store: InMemoryStore[str, str] = InMemoryStore(seed)
    tiers = [
        LRUTier[str, str]("L1", capacity=2, latency=0.001),
        LRUTier[str, str]("L2", capacity=4, latency=0.010),
        FIFOTier[str, str]("L3", capacity=8, latency=0.050),
    ]
    return MultiLevelCache(tiers, store, write_policy=policy), store


def main() -> None:
    router: RoutedWrite[str, str] = RoutedWrite(
        rules=[
            (lambda k: k.startswith("import:"), WriteAround()),
            (lambda k: k.startswith("session:"), WriteBack()),
        ],
        default=WriteThrough(),
    )
    cache, store = build(router)
    print(f"policy: {router.name}")

    print("== A normal key goes through: origin correct, every tier warm ==")
    cache.put("user:1", "edited")
    print(f"  {cache.describe()}  origin={store.peek('user:1')!r} saves={store.saves}")
    assert store.peek("user:1") == "edited", "write-through updates the origin synchronously"
    assert all("user:1" in t for t in cache.tiers), "and fills the inclusive hierarchy"

    print("== A bulk import goes around: origin correct, cache untouched ==")
    cache.get("user:2")  # warm every tier first, so invalidation has something to do
    assert all("user:2" in t for t in cache.tiers)
    saves_before = store.saves
    cache.put("import:2024", "row-dump")
    cache.put("user:2", "should still be routed through")
    print(f"  {cache.describe()}  origin={store.peek('import:2024')!r}")
    assert store.peek("import:2024") == "row-dump", "the origin is the only copy"
    assert all("import:2024" not in t for t in cache.tiers), "no tier is polluted by the import"
    assert store.saves == saves_before + 2, store.saves

    print("== Session data goes back: fast, dirty, invisible to the origin ==")
    cache.put("session:1", "cart-state")
    print(f"  {cache.describe()}  origin={store.peek('session:1')!r}")
    assert store.peek("session:1") is None, "write-back has not paid the origin yet"
    assert cache.get("session:1") == "cart-state", "but the writer reads its own write"
    l1, l3 = cache.tier_named("L1"), cache.tier_named("L3")
    assert "session:1" in l1 and "session:1" not in l3, "write-back touches L1 only"

    print("== Routing counts ==")
    print(f"  {router.routed}")
    assert router.routed == {"write-through": 2, "write-around": 1, "write-back": 1}, router.routed

    print("== The trap: a dirty record falling off L3 must still be routed home ==")
    churn, churn_store = build(router)
    for i in range(20):
        churn.put(f"session:{i}", f"state-{i}")
    resident = sum(len(t) for t in churn.tiers)
    print(
        f"  cached={resident} demotions={churn.stats.demotions} "
        f"flushes={churn.stats.write_back_flushes} origin_saves={churn_store.saves}"
    )
    assert resident == 14, resident  # 2 + 4 + 8 slots, all full
    assert churn.stats.write_back_flushes == 6, churn.stats.write_back_flushes
    assert churn_store.peek("session:0") == "state-0", (
        "the 6 records pushed off L3 were flushed by the routed on_final_eviction hook"
    )
    assert churn_store.peek("session:19") is None, "still-cached writes have not been paid for"

    dirty = [k for t in churn.tiers for k, rec in t.items() if rec.dirty]
    assert len(dirty) == 14, dirty  # every resident record is an unpaid session write
    assert churn.flush() == 14, "flush is the only durability guarantee in the contract"
    assert churn_store.peek("session:19") == "state-19", "flush closes the write-back window"
    print(f"  after flush: origin has session:19 = {churn_store.peek('session:19')!r}")

    # And the whole point of routing: mixed traffic keeps its own semantics in one cache.
    churn.put("user:5", "through")
    churn.put("import:x", "around")
    assert churn_store.peek("user:5") == "through", "still synchronous for normal keys"
    assert churn_store.peek("import:x") == "around"
    assert all("import:x" not in t for t in churn.tiers), "still bypasses the cache"
    print(f"  mixed traffic afterwards: {router.routed}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
