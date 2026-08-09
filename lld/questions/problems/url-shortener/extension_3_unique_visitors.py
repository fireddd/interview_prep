"""Extension 3 (Staff) — Unique visitors, and admitting they cannot be exact.

"1.2 million clicks" is the number nobody trusts, because one person refreshing a page two hundred
times is two hundred clicks. Every customer eventually asks for unique visitors instead, and for a
week, and for the whole campaign.

THE TENSION. `resolve` guarantees "the click is counted exactly once, atomically with the lookup",
and `stats` returns exact totals. A uniques feature arriving next to those numbers inherits the
same expectation — and it cannot honour it. Exactness here means keeping the set of visitor
identifiers per link, and that is two different problems at once:

* **Cost.** One 40-byte identifier per visitor per link, kept for the retention window. A single
  viral link is gigabytes, and the memory grows with *traffic* — the one thing a shortener has a
  lot of. The click counter, by contrast, is 8 bytes no matter what.
* **Privacy.** A set of visitor ids answers "was this particular person on this link", which the
  click counter never could. That is a behavioural record about individuals, and it is
  breachable, subpoenable and regulated. Building it to satisfy a dashboard is a bad trade made
  by accident.

THE RESOLUTION. Uniques are approximate, loudly and by construction — a HyperLogLog sketch of
2048 six-bit registers, 2 KB per link per day whatever the traffic, holding no identifier and
supporting no membership query. Three commitments make that honest rather than a cop-out:

1. **The API cannot be mistaken for a count.** `unique_visitors()` returns a `UniqueEstimate`
   carrying its relative error and an interval, not a bare int. `stats()` and `peek().clicks` are
   untouched and stay exact, so the exact number remains available for the things that need it
   (billing, abuse thresholds).
2. **The estimator was chosen for mergeability, not for cuteness.** Daily unique counts do not
   add — a visitor who came Monday and Tuesday is one unique for the week and two in the sum.
   Sketches union losslessly, so "this week" and "this campaign" are answerable at all. An exact
   per-day count, however exact, cannot answer them. This is the argument that decides it.
3. **The stated error is the smaller error.** The sketch is 1.04/sqrt(2048) ~ 2.3% standard error.
   The identity feeding it — cookie, hashed IP plus user agent — is wrong far more often than
   that: a cleared cookie is a new person, a shared NAT is one. So the number is reported as an
   estimate of *distinct visitor identifiers*, never as an estimate of people, because the second
   claim would be false by much more than 2.3%.

This follows the precedent already in the codebase rather than inventing one: `ClickReport` has an
`estimated` flag precisely because `SamplingAnalytics` disagrees with the exact counter, and the
answer there was to make the approximation visible instead of hiding it.

Client contract delta: `resolve` gains a keyword-only `visitor` (defaulting to `"anonymous"`,
which is honestly one visitor and reports as such). New `unique_visitors(code, *, days=None) ->
UniqueEstimate`, explicitly approximate and never exact. Click counting, resolve semantics,
expiry, errors and the `stats` report are unchanged.

    python3 problems/url-shortener/extension_3_unique_visitors.py
"""
from __future__ import annotations

import hashlib
import math
import threading
from dataclasses import dataclass

from solution import (
    AnalyticsSink,
    ClickEvent,
    ClickReport,
    FakeClock,
    InMemoryAnalytics,
    UrlShortener,
)

DAY = 86_400


class HyperLogLog:
    """Cardinality of a stream in constant space, using the position of the leading 1-bit.

    Intuition: hash each item to a uniform bit string. Seeing a hash with 10 leading zeros is
    evidence you have seen roughly 2^10 distinct items. One such observation is worthless, so
    keep 2^p of them — the low p bits pick the register — and take the harmonic mean, which is
    what tames the outliers. Space is `2^p` bytes, forever, for any cardinality.
    """

    __slots__ = ("p", "m", "registers")

    def __init__(self, p: int = 11) -> None:
        self.p = p
        self.m = 1 << p
        self.registers = bytearray(self.m)  # no identifiers here, only ranks

    @property
    def relative_error(self) -> float:
        return 1.04 / math.sqrt(self.m)

    def add(self, item: str) -> None:
        # A stable, uniform 64-bit hash. Not a secret: the sketch is not reversible anyway,
        # because a rank is 6 bits of "how many leading zeros", not the identifier.
        h = int.from_bytes(hashlib.blake2b(item.encode(), digest_size=8).digest(), "big")
        index = h & (self.m - 1)
        remainder = h >> self.p
        width = 64 - self.p
        rank = width - remainder.bit_length() + 1 if remainder else width + 1
        if rank > self.registers[index]:
            self.registers[index] = rank

    def estimate(self) -> float:
        alpha = 0.7213 / (1 + 1.079 / self.m)
        harmonic = sum(2.0**-rank for rank in self.registers)
        raw = alpha * self.m * self.m / harmonic
        empty = self.registers.count(0)
        if raw <= 2.5 * self.m and empty:
            return self.m * math.log(self.m / empty)  # linear counting, for small cardinalities
        return raw

    @classmethod
    def union(cls, sketches: list["HyperLogLog"], p: int = 11) -> "HyperLogLog":
        """The property that decides the design: sketches merge, counts do not."""
        merged = cls(p)
        for sketch in sketches:
            merged.registers = bytearray(
                max(a, b) for a, b in zip(merged.registers, sketch.registers)
            )
        return merged


@dataclass(frozen=True, slots=True)
class UniqueEstimate:
    """Deliberately not an `int`. A caller has to unpack it, and unpacking it means seeing
    `relative_error`."""

    estimate: int
    relative_error: float
    days_merged: int
    sketch_bytes: int
    estimated: bool = True

    @property
    def bounds(self) -> tuple[int, int]:
        """Two standard errors either side — the interval a dashboard should render."""
        margin = 2 * self.relative_error
        return int(self.estimate * (1 - margin)), int(math.ceil(self.estimate * (1 + margin)))

    def summary(self) -> str:
        low, high = self.bounds
        return f"~{self.estimate} unique ({low}-{high}, +/-{self.relative_error * 100:.1f}%)"


class UniqueVisitorAnalytics(AnalyticsSink):
    """Decorator: forwards every click to the real sink, and keeps one sketch per link per day.

    Per *day* rather than per link, because retention and range queries both work on days, and
    because a merged answer is only possible if the raw material is partitioned by something you
    might want to merge over.
    """

    name = "uniques"

    def __init__(self, inner: AnalyticsSink | None = None, *, p: int = 11) -> None:
        self._inner = inner or InMemoryAnalytics()
        self._p = p
        self._sketches: dict[tuple[str, int], HyperLogLog] = {}
        self._lock = threading.Lock()  # its own lock; the service lock is not involved

    def record(self, event: ClickEvent) -> None:
        self._inner.record(event)

    def report(self, code: str) -> ClickReport:
        return self._inner.report(code)

    def note_visitor(self, code: str, visitor: str, day: int) -> None:
        with self._lock:
            sketch = self._sketches.get((code, day))
            if sketch is None:
                sketch = self._sketches[(code, day)] = HyperLogLog(self._p)
        # Salted per link: the same visitor lands in different registers on different links, so
        # two sketches cannot be intersected to ask where somebody has been.
        sketch.add(f"{code}\x00{visitor}")

    def uniques(self, code: str, *, days: range | None = None) -> UniqueEstimate:
        with self._lock:
            selected = [
                sketch
                for (link_code, day), sketch in self._sketches.items()
                if link_code == code and (days is None or day in days)
            ]
        if not selected:
            return UniqueEstimate(0, 0.0, 0, 0)
        merged = selected[0] if len(selected) == 1 else HyperLogLog.union(selected, self._p)
        return UniqueEstimate(
            estimate=int(round(merged.estimate())),
            relative_error=merged.relative_error,
            days_merged=len(selected),
            sketch_bytes=len(merged.registers) * len(selected),
        )


class VisitorAwareShortener(UrlShortener):
    """Subclass: `resolve`'s signature has to widen to carry the visitor, and there is no seam
    for that — `ClickEvent` is frozen and does not model identity, which is itself the right
    default. Everything else is delegation."""

    def __init__(self, *, uniques: UniqueVisitorAnalytics | None = None, **kwargs) -> None:
        self._uniques = uniques or UniqueVisitorAnalytics()
        super().__init__(analytics=self._uniques, **kwargs)

    def resolve(self, code: str, *, visitor: str = "anonymous", **kwargs) -> str:
        target = super().resolve(code, **kwargs)
        # Outside the service lock, like the click event, and after the redirect target is
        # decided: a sketch update must never be able to fail a redirect.
        self._uniques.note_visitor(code, visitor, int(self._clock() // DAY))
        return target

    def unique_visitors(self, code: str, *, days: range | None = None) -> UniqueEstimate:
        return self._uniques.uniques(code, days=days)


def main() -> None:
    clock = FakeClock(start=0.0)
    svc = VisitorAwareShortener(clock=clock)
    link = svc.shorten("https://example.com/campaign", owner="marketing")

    # -- small cardinalities are not fudged ----------------------------------------------
    tiny = svc.shorten("https://example.com/internal", owner="marketing")
    for visitor in ("ana", "ben", "cara", "dan", "eve"):
        svc.resolve(tiny.code, visitor=visitor)
        svc.resolve(tiny.code, visitor=visitor)
    small = svc.unique_visitors(tiny.code)
    assert small.estimate == 5, small
    assert svc.peek(tiny.code).clicks == 10, "clicks stay exact and stay separate"
    print(f"10 clicks from 5 visitors -> {small.summary()}, exact clicks=10")

    # -- a big day: the estimate is bounded, the clicks are exact -------------------------
    for i in range(5_000):
        for _ in range(4):
            svc.resolve(link.code, visitor=f"cookie-{i}", referrer="tiktok")
    big = svc.unique_visitors(link.code)
    error = abs(big.estimate - 5_000) / 5_000
    assert svc.peek(link.code).clicks == 20_000, svc.peek(link.code).clicks
    assert svc.stats(link.code).total == 20_000, "the exact sink is untouched by the sketch"
    assert error <= 2 * big.relative_error, f"error {error:.3%} exceeded the stated bound"
    assert big.bounds[0] <= 5_000 <= big.bounds[1], (big.bounds, "the truth is inside the interval")
    print(
        f"20000 clicks from 5000 visitors -> {big.summary()}; "
        f"observed error {error:.2%} vs stated {big.relative_error:.2%}"
    )

    # -- what it cost: constant space, and no identifiers --------------------------------
    sketch = svc._uniques._sketches[(link.code, 0)]
    assert len(sketch.registers) == 2048, len(sketch.registers)
    assert max(sketch.registers) < 64, "a register is a 6-bit rank, not an identifier"
    exact_bytes = 5_000 * 40  # one 40-byte cookie id per visitor, the exact alternative
    assert big.sketch_bytes == 2048, big.sketch_bytes
    print(
        f"space: {big.sketch_bytes} bytes fixed vs ~{exact_bytes // 1024} KB of visitor ids "
        f"({exact_bytes // big.sketch_bytes}x), and the sketch cannot answer 'was ana here?'"
    )

    # -- the argument that decides the design: daily uniques do not add ------------------
    weekly = svc.shorten("https://example.com/weekly", owner="marketing")
    clock.now = 10 * DAY
    for i in range(3_000):  # Monday: visitors 0..2999
        svc.resolve(weekly.code, visitor=f"v{i}")
    monday = svc.unique_visitors(weekly.code, days=range(10, 11))
    clock.now = 11 * DAY
    for i in range(2_000, 6_000):  # Tuesday: visitors 2000..5999, so 1000 came back
        svc.resolve(weekly.code, visitor=f"v{i}")
    tuesday = svc.unique_visitors(weekly.code, days=range(11, 12))
    week = svc.unique_visitors(weekly.code, days=range(10, 17))

    naive_sum = monday.estimate + tuesday.estimate
    assert monday.days_merged == 1 and tuesday.days_merged == 1
    assert week.days_merged == 2, week
    assert abs(week.estimate - 6_000) / 6_000 <= 2 * week.relative_error, week
    assert naive_sum > week.estimate * 1.10, (naive_sum, week.estimate)
    assert svc.peek(weekly.code).clicks == 7_000, "7000 clicks, 6000 people"
    print(
        f"Monday ~{monday.estimate} + Tuesday ~{tuesday.estimate} = {naive_sum}, "
        f"but the merged week is {week.summary()} (truth 6000) — counts do not add, sketches do"
    )

    # -- links do not leak into each other -----------------------------------------------
    other = svc.shorten("https://example.com/other", owner="marketing")
    svc.resolve(other.code, visitor="cookie-1")  # a visitor the campaign link already saw
    assert svc.unique_visitors(other.code).estimate == 1, svc.unique_visitors(other.code)
    assert svc.unique_visitors(link.code).estimate == big.estimate, "unchanged by another link"
    print("per-link salting: a shared visitor shows up as 1 on the new link, not 5001")

    # -- the estimator holds its bound across magnitudes ---------------------------------
    checks: list[str] = []
    for magnitude, count in ((2, 100), (3, 1_000), (4, 10_000)):
        probe = svc.shorten(f"https://example.com/scale/{magnitude}", owner="marketing")
        for i in range(count):
            svc.resolve(probe.code, visitor=f"u{magnitude}-{i}")
        got = svc.unique_visitors(probe.code)
        err = abs(got.estimate - count) / count
        assert err <= 2 * got.relative_error, (count, got.estimate, err)
        checks.append(f"{count}->{got.estimate} ({err:.2%})")
    print(f"bounded across magnitudes: {', '.join(checks)} — all inside +/-4.6%")

    # -- and the redirect never depends on any of it -------------------------------------
    assert svc.resolve(link.code, visitor="cookie-0") == "https://example.com/campaign"
    print("redirect unchanged; clicks still exact, uniques still labelled an estimate")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
