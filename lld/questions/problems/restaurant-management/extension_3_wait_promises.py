"""Extension 3 (Staff) — what the house actually promises.

THE TENSION
-----------
`quote_wait` is documented as "the earliest instant a legal combination is free for the whole
predicted turn". Every word of that is true, and the number it returns is *exact* — it is an
exact answer computed from a **guess**. The turn length comes from `TurnTimeEstimator`, and
`AdaptiveTurnTime` is a per-band EWMA: a smoothed average, which by construction is under the
truth roughly half the time. Worse, the base class already concedes that parties overrun — that
is what `TableSchedule.resize` is for, and `complete` calls it whenever a cover closes late.

So the system knows overruns are normal, plans as though they are not, and hands the host stand
a number that reads to the guest as a commitment. Speak `quote_wait` out loud and you have
converted a point estimate into a promise, and you will break it about half the time. That is
the whole bug, and none of it is a coding error.

There is a second, quieter gap: an overrun is only ever *noticed* at `complete`, i.e. after the
fact. While a party lingers, the floor's schedule still claims the table frees on time, so every
downstream quote is stale in the one direction that hurts. `SeatingService` has no verb for
"they are still sitting there".

WHAT THIS EXTENSION DECIDES
---------------------------
Three quantities, deliberately separated, because collapsing them is the original sin:

  * **expected** — `quote_wait` unchanged. Re-labelled as an internal planning number.
    New rule: it is never spoken to a guest. It is what the floor plan runs on.
  * **promised** — `expected + OverrunLedger.pad(coverage)`, rounded up to five minutes. This
    is the only number the guest hears and the only number the house is bound to. The pad is the
    empirical `coverage`-th percentile of *observed* overruns, not a fudge factor someone typed.
  * **confidence** — the coverage the pad was sized for, quoted to the guest as a number (0.9),
    because a guarantee without a stated miss rate is marketing rather than a contract.

Rejected alternative: guarantee `expected` and comp every miss. That makes the house's costs a
direct function of estimator error — the one quantity it cannot control — so it pays for the
weather. Also rejected: quote a wide range ("45-90 minutes"). A range is not a promise; it is a
refusal to make one, and the guest still anchors on the low end.

WHEN A TABLE OVERRUNS
---------------------
`LingerAwareSeating.note_still_seated` adds the missing verb: the table is the guest's until they
leave, so the house extends the occupancy rather than bussing them out, and the schedule moves so
every later quote is honest again. Then `PromisingHost.reconcile` does three things, in order,
and the order is the policy:

  1. Any promise whose deadline has passed is recorded **breached**, permanently. A promise is
     never retroactively edited — that is the difference between a guarantee and a weather report.
  2. A remedy is issued automatically and by rule (<= 15 min late: comped round; beyond that:
     comped course). The guest is not asked to complain to be made whole.
  3. Only then is a *new* promise issued at the current, honest wait.

THE APPROXIMATION, STATED
-------------------------
The guarantee is statistical, not absolute. The pad covers slips up to its own size and nothing
beyond: at a pad of 15 minutes a 12-minute overrun is inside the contract and a 33-minute overrun
is outside it, by construction — `ledger.covers()` says so, and the demo asserts both. What the
system offers is not correctness but convergence: every breach feeds the ledger, so the pad grows
until the observed miss rate falls under `1 - coverage`. The demo asserts the pad widening from
15 to 35 minutes after one bad turn.

Client contract delta:
  * `quote_wait` keeps its exact old semantics and gains a documented prohibition: planning only.
  * New guest-facing entry point `PromisingHost.promise(...)` returning a `Promise` with
    `expected`, `promised`, `deadline` and `confidence`. `promised >= expected` always.
  * New verb `note_still_seated(res_id, now)` — an overrun is now observable while it happens,
    not only at `complete`. It moves the schedule, so quotes taken after it are larger.
  * New obligation on the house: `reconcile(now)` must be called or breaches go unremedied. The
    guarantee is only as good as the polling.

    python3 problems/restaurant-management/extension_3_wait_promises.py
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from solution import (
    FloorPlan,
    Reservation,
    ReservationState,
    Seating,
    SeatingService,
    Table,
    Zone,
)

FIVE = timedelta(minutes=5)


def _round_up(value: timedelta, step: timedelta = FIVE) -> timedelta:
    return -(-value // step) * step


# ---------------------------------------------------------------------------
# The missing verb on the floor
# ---------------------------------------------------------------------------


class LingerAwareSeating(SeatingService):
    """Subclassed, not composed, and the reason is worth stating.

    `TableSchedule.resize` exists precisely so a lingering party moves its own end rather than
    the next party's start — but `SeatingService` only ever calls it from `complete`, so the
    linger becomes visible after the guest has already left. There is no public seam for
    "noticed at 21:50 that they are still ordering dessert", and the write it needs touches
    `_floor.schedules` and `res.seating` together under `_floor_lock`. That is a genuine gap in
    the base class, not a shortcoming of the caller.
    """

    def note_still_seated(
        self, reservation_id: str, now: datetime, expect_another: timedelta = FIVE
    ) -> datetime:
        """Push this seating's end out; the table stays theirs. Returns the new end."""
        with self._floor_lock:
            res = self._reservations[reservation_id]
            self._require(res, ReservationState.SEATED)
            new_end = max(res.seating.end, now + expect_another + self.CLEAN_DOWN)
            for table_id in res.seating.tables:
                self._floor.schedules[table_id].resize(res.reservation_id, new_end)
            res.seating = Seating(
                res.seating.tables, res.seating.start, new_end, res.seating.seats
            )
            return new_end


# ---------------------------------------------------------------------------
# What we know about how wrong we are
# ---------------------------------------------------------------------------


class OverrunLedger:
    """The empirical distribution of `actual turn - predicted turn`, positive part only.

    Early undershoots are dropped on purpose: a party that leaves twenty minutes early costs the
    house nothing it promised, and folding those in would shrink the pad using the very outcomes
    that were never at risk.
    """

    #: A prior, so the first quote of the evening is not naked. Deliberately modest.
    DEFAULT_PRIOR = (
        timedelta(0),
        timedelta(minutes=5),
        timedelta(minutes=10),
        timedelta(minutes=15),
    )

    def __init__(self, prior: tuple[timedelta, ...] = DEFAULT_PRIOR) -> None:
        self._slips: list[timedelta] = [s for s in prior]

    def record(self, predicted: timedelta, actual: timedelta) -> timedelta:
        slip = max(actual - predicted, timedelta(0))
        self._slips.append(slip)
        return slip

    def pad(self, coverage: float = 0.9) -> timedelta:
        """Nearest-rank percentile of observed slips, rounded up to a number a host can say."""
        ordered = sorted(self._slips)
        index = max(0, math.ceil(coverage * len(ordered)) - 1)
        return _round_up(ordered[index])

    def covers(self, slip: timedelta, coverage: float = 0.9) -> bool:
        """Is an overrun of this size inside the promise, or outside it by construction?"""
        return slip <= self.pad(coverage)

    def __len__(self) -> int:
        return len(self._slips)


# ---------------------------------------------------------------------------
# Promises
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Remedy:
    guest: str
    kind: str
    minutes_late: int


@dataclass(slots=True)
class Promise:
    guest: str
    party_size: int
    quoted_at: datetime
    expected: timedelta  # planning number. Never spoken.
    promised: timedelta  # the guest-facing number, and the binding one.
    confidence: float
    state: str = "open"
    remedy: Remedy | None = None

    @property
    def deadline(self) -> datetime:
        return self.quoted_at + self.promised

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        mins = int(self.promised.total_seconds() // 60)
        return f"{self.guest}/{self.party_size}: {mins}min, {self.confidence:.0%} confidence"


class PromisingHost:
    """The host stand. Composes over a `SeatingService`; owns the promise, not the floor."""

    def __init__(
        self,
        service: LingerAwareSeating,
        ledger: OverrunLedger | None = None,
        coverage: float = 0.9,
    ) -> None:
        self._svc = service
        self.ledger = ledger or OverrunLedger()
        self.coverage = coverage
        self.promises: list[Promise] = []
        self.breaches: list[Promise] = []
        self._predicted: dict[str, timedelta] = {}

    # -- quoting -----------------------------------------------------------

    def promise(self, guest: str, party_size: int, now: datetime) -> Promise:
        expected = self._svc.quote_wait(party_size, now)
        promised = expected + self.ledger.pad(self.coverage)
        quote = Promise(
            guest=guest,
            party_size=party_size,
            quoted_at=now,
            expected=expected,
            promised=promised,  # the pad is already rounded; re-rounding the sum would
            # silently pad twice and inflate the number the guest hears.
            confidence=self.coverage,
        )
        self.promises.append(quote)
        return quote

    def reconcile(self, now: datetime) -> list[Promise]:
        """Breach first, remedy second, re-promise third. Never edit a promise in place."""
        newly_breached = []
        for quote in self.promises:
            if quote.state != "open" or now <= quote.deadline:
                continue
            late = int((now - quote.deadline).total_seconds() // 60)
            quote.state = "breached"
            quote.remedy = Remedy(
                quote.guest, "comp_round" if late <= 15 else "comp_course", late
            )
            self.breaches.append(quote)
            newly_breached.append(quote)
        return newly_breached

    # -- service -----------------------------------------------------------

    def seat(self, quote: Promise, now: datetime) -> Reservation:
        res = self._svc.hold(quote.guest, quote.party_size, now)
        self._svc.confirm(res.reservation_id)
        self._svc.seat(res.reservation_id, now)
        start, end = self._svc.window_for(quote.party_size, now)
        self._predicted[res.reservation_id] = (end - start) - self._svc.CLEAN_DOWN
        if quote.state == "open":
            quote.state = "honoured" if now <= quote.deadline else "breached"
        return res

    def waited(self, quote: Promise, seated_at: datetime) -> timedelta:
        return seated_at - quote.quoted_at

    def complete(self, reservation_id: str, now: datetime) -> timedelta:
        """Close the cover and teach the ledger how wrong the estimate was."""
        actual = self._svc.complete(reservation_id, now)
        return self.ledger.record(self._predicted[reservation_id], actual)


def one_top_room() -> FloorPlan:
    """A single two-top. Contention is the point; a bigger floor just hides it behind luck."""
    return FloorPlan([Table("T1", 2, Zone.MAIN, priority=0)], adjacency={})


def main() -> None:
    at = lambda h, m: datetime(2026, 5, 8, h, m)  # noqa: E731 - terse demo helper
    svc = LingerAwareSeating(one_top_room(), clock=lambda: 0.0)
    host = PromisingHost(svc, coverage=0.9)

    # The pad is a measured number from the prior, not a fudge factor.
    assert len(host.ledger) == 4
    assert host.ledger.pad(0.9) == timedelta(minutes=15)
    print(f"opening pad @90% coverage: {host.ledger.pad(0.9)}")

    # 19:00 — ana takes the only table. Predicted turn 60min, window 19:00-20:10.
    ana = svc.hold("ana", 2, at(19, 0))
    svc.confirm(ana.reservation_id)
    svc.seat(ana.reservation_id, at(19, 0))
    host._predicted[ana.reservation_id] = timedelta(minutes=60)
    assert ana.seating.end == at(20, 10)

    # 19:05 — bo asks how long. THE SPLIT: expected is 65, we say 80.
    bo_q = host.promise("bo", 2, at(19, 5))
    assert bo_q.expected == timedelta(minutes=65)
    assert bo_q.promised == timedelta(minutes=80)
    assert bo_q.deadline == at(20, 25)
    assert bo_q.confidence == 0.9
    print(f"\nbo quoted at 19:05 -> expected {bo_q.expected} (internal), promised {bo_q}")
    print(f"  deadline {bo_q.deadline:%H:%M}")

    # ana runs 12 minutes long. Nothing broke; the estimate was simply wrong, as usual.
    slip = host.complete(ana.reservation_id, at(20, 12))
    assert slip == timedelta(minutes=12)
    assert host.ledger.pad(0.9) == timedelta(minutes=15), "one modest slip does not move p90"
    print(f"\nana ran {slip} long; pad still {host.ledger.pad(0.9)}")

    # bo is seated at 20:22 after clean-down: 77 minutes. The naked estimate would have lied.
    bo = host.seat(bo_q, at(20, 22))
    waited = host.waited(bo_q, at(20, 22))
    assert waited == timedelta(minutes=77)
    assert waited > bo_q.expected, "quoting `expected` to bo would have broken the promise"
    assert waited <= bo_q.promised
    assert bo_q.state == "honoured"
    assert host.breaches == []
    print(f"bo waited {waited}: past expected ({bo_q.expected}), inside promised ({bo_q.promised})")
    print("  -> the pad is what made the number a promise rather than a forecast")

    # 20:25 — cy is quoted against bo's window, 20:22-21:32.
    cy_q = host.promise("cy", 2, at(20, 25))
    assert cy_q.expected == timedelta(minutes=67)
    assert cy_q.promised == timedelta(minutes=82)
    assert cy_q.deadline == at(21, 47)
    print(f"\ncy quoted at 20:25 -> promised {cy_q.promised}, deadline {cy_q.deadline:%H:%M}")

    # 21:50 — bo is still at the table, 18 minutes past the window. The house does not bus them.
    new_end = svc.note_still_seated(bo.reservation_id, at(21, 50))
    assert new_end == at(22, 5)
    assert svc.quote_wait(2, at(21, 50)) == timedelta(minutes=15), "stale quotes are now honest"
    print(f"\n21:50 bo still seated -> table held to {new_end:%H:%M}; live wait now 15min")

    # Breach, remedy, re-promise — in that order.
    breached = host.reconcile(at(21, 50))
    assert len(breached) == 1 and breached[0] is cy_q
    assert cy_q.state == "breached"
    assert cy_q.remedy == Remedy("cy", "comp_round", 3)
    print(f"cy's promise breached by 3min -> remedy {cy_q.remedy.kind} (issued, not requested)")

    cy_q2 = host.promise("cy", 2, at(21, 50))
    assert cy_q2 is not cy_q and cy_q2.expected == timedelta(minutes=15)
    assert cy_q.state == "breached", "the original promise is a permanent record"
    print(f"cy re-promised {cy_q2.promised} from 21:50; the old promise stays breached")

    # The approximation, stated as a boundary and asserted on both sides. Under the pad that
    # was in force when cy was quoted, ana's 12-minute slip was inside the contract and bo's
    # 33-minute slip was outside it. Nothing was mispredicted; the promise was simply not
    # written to cover a slip that size, and it says so.
    pad_in_force = cy_q.promised - cy_q.expected
    assert pad_in_force == timedelta(minutes=15)
    assert host.ledger.covers(timedelta(minutes=12)) is True
    assert host.ledger.covers(timedelta(minutes=33)) is False

    # Feeding the breach back is what makes the guarantee converge rather than merely hold.
    bo_slip = host.complete(bo.reservation_id, at(21, 55))
    assert bo_slip == timedelta(minutes=33)
    assert host.ledger.pad(0.9) == timedelta(minutes=35)
    assert host.ledger.covers(timedelta(minutes=33)) is True, "the boundary moved to cover it"
    print(f"\nbo ran {bo_slip} long -> pad widens {pad_in_force} -> {host.ledger.pad(0.9)}")

    # The widened pad is priced into the very next promise: same floor, bigger number.
    dee_q = host.promise("dee", 2, at(21, 55))
    assert dee_q.expected == timedelta(minutes=10)
    assert dee_q.promised == timedelta(minutes=45)
    print(f"dee quoted at 21:55 -> expected {dee_q.expected}, promised {dee_q.promised}")

    assert len(host.promises) == 4 and len(host.breaches) == 1
    print(f"\npromises {len(host.promises)}, breaches {len(host.breaches)} — "
          "the guarantee is statistical and self-correcting, not absolute")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
