"""Extension 1 (SDE-1) — An exact doorkeeper, and what the sketch actually costs.

`TinyLFUAdmission` approximates every key's history in a fixed 4x256 grid of counters. This
extension implements the same interface with a plain `Counter`, so you can run one workload
through both and see exactly where the approximation shows up.

Two things fall out, and both are the point of the exercise:

  * A count-min sketch has *one-sided* error. It never undercounts, so `sketch.estimate(k)`
    is always >= the true count. Collisions can only ever make a key look **hotter** than it
    is, which for a doorkeeper means the failure mode is admitting a cold key, never rejecting
    a hot one. That is the right direction to be wrong in, and it is why the sketch is safe to
    ship. (The property holds between decay passes; `_halve()` is what breaks it, so the demo
    disables halving to isolate the effect.)
  * The exact policy's memory grows with the key space; the sketch's does not. That is the
    entire trade, stated in two numbers at the end of the demo.

Client contract delta: none. `AdmissionPolicy` is the seam and `put` still returns `False`
when a newcomer is refused. Nothing in `LFUCache` changes — if you found yourself editing the
cache to add this, the Strategy seam was not being used.

    python3 problems/lfu-cache/extension_1_exact_doorkeeper.py
"""
from __future__ import annotations

from collections import Counter
from typing import Hashable

from solution import AdmissionPolicy, LFUCache, TinyLFUAdmission


class ExactAdmission(AdmissionPolicy):
    """The doorkeeper you would write if memory were free: one counter per key, forever.

    `admit` mirrors `TinyLFUAdmission.admit` deliberately — same rule, ties to the incumbent,
    resident scored as the better of its cached counter and its historical count — so any
    difference in behaviour between the two is attributable to the sketch and nothing else.
    The 15-count cap is dropped here because it is a 4-bit-counter artefact, not a policy.
    """

    name = "exact"

    def __init__(self) -> None:
        self._counts: Counter[Hashable] = Counter()

    def record(self, key: Hashable) -> None:
        self._counts[key] += 1

    def estimate(self, key: Hashable) -> int:
        return self._counts[key]

    def admit(self, candidate: Hashable, victim: Hashable, victim_freq: int) -> bool:
        resident = max(self._counts[victim], victim_freq)
        return self._counts[candidate] > resident

    def __len__(self) -> int:
        """Distinct keys remembered. Also the reason `LFUCache` writes `admission is None`
        rather than `admission or AlwaysAdmit()`: a policy that grows a `__len__` and is
        empty would be falsy, and the truthiness form would silently discard it."""
        return len(self._counts)


def replay(policy: AdmissionPolicy, trace: list[str], capacity: int = 2) -> LFUCache[str, str]:
    """Read-through replay: every miss tries to fill, and may be refused by the doorkeeper."""
    cache: LFUCache[str, str] = LFUCache(capacity, admission=policy)
    for key in trace:
        if cache.get(key) is None:
            cache.put(key, f"value-{key}")
    return cache


def main() -> None:
    # A hot key, then a long tail of one-hit-wonders, then the hot key again.
    trace = ["hot"] * 5 + [f"scan-{i}" for i in range(30)] + ["hot"] * 2

    exact = ExactAdmission()
    # width=16 forces collisions on purpose: 30-odd keys into 16 slots per row. A production
    # sketch is 256 wide and collides far less, but the *direction* of the error is the same.
    # sample_size is huge so no halving runs; halving is what breaks the one-sided guarantee.
    sketch = TinyLFUAdmission(width=16, sample_size=10**9)

    exact_cache = replay(exact, trace)
    sketch_cache = replay(sketch, trace)

    print("== A count-min sketch never undercounts ==")
    observed = sorted(set(trace))
    inflated = [k for k in observed if sketch.estimate(k) > exact.estimate(k)]
    for key in observed:
        assert sketch.estimate(key) >= exact.estimate(key), (
            f"one-sided error violated for {key}: "
            f"sketch={sketch.estimate(key)} exact={exact.estimate(key)}"
        )
    # 7 requests, and the first one was a miss whose read-through `put` was a second
    # observation. The doorkeeper sees the request stream, not the hit stream.
    assert exact.estimate("hot") == 8, exact.estimate("hot")
    assert exact.estimate("scan-0") == 2, exact.estimate("scan-0")  # get miss + put
    print(f"  hot: exact={exact.estimate('hot')} sketch={sketch.estimate('hot')}")
    print(f"  scan-0: exact={exact.estimate('scan-0')} sketch={sketch.estimate('scan-0')}")
    assert len(inflated) >= 10, f"a 16-wide sketch must collide, got {len(inflated)}"
    assert "hot" not in inflated, "the hot key happens to land in clean slots here"
    print(f"  {len(inflated)}/{len(observed)} keys read hotter than they are (collisions)")

    print("== Which means the sketch is the *permissive* one ==")
    print(f"  exact  rejected={exact_cache.stats.rejected} keys={sorted(exact_cache.keys())}")
    print(f"  sketch rejected={sketch_cache.stats.rejected} keys={sorted(sketch_cache.keys())}")
    assert exact_cache.stats.rejected == 29, exact_cache.stats.rejected
    assert sketch_cache.stats.rejected < exact_cache.stats.rejected, (
        "inflated estimates can only let more keys in, never fewer"
    )
    assert "hot" in exact_cache, "an exact doorkeeper never loses the genuinely hot key"

    print("== The trade, in two numbers ==")
    counters = TinyLFUAdmission._ROWS * 16
    assert len(exact) == 31, len(exact)  # 'hot' plus 30 scan keys
    assert counters == 64
    for i in range(5_000):  # a day of traffic over a wide key space
        exact.record(f"tail-{i}")
        sketch.record(f"tail-{i}")
    print(f"  after 5031 distinct keys: exact={len(exact)} counters, sketch={counters} counters")
    assert len(exact) == 5_031, len(exact)
    assert TinyLFUAdmission._ROWS * 16 == 64, "the sketch's footprint does not depend on traffic"

    # Being wrong high costs hit rate, never correctness: whichever doorkeeper is fitted, the
    # cache still holds no more than `capacity` keys and every resident still has a real
    # frequency counter behind it.
    for cache in (exact_cache, sketch_cache):
        assert len(cache) == 2, len(cache)
        assert all(cache.frequency(k) >= 1 for k in cache.keys())
    assert exact_cache.frequency("hot") == 7, exact_cache.frequency("hot")
    print(f"  exact cache: hot has frequency {exact_cache.frequency('hot')} (1 insert + 6 hits)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
