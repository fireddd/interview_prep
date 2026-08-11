"""Extension 1 (SDE-1) — Presale access codes.

The label sends codes to the fan club a week early. A fan holding a valid code should jump the
queue on the morning of the general on-sale — but not take the whole room, because an on-sale
that admits nothing but presale holders is a general on-sale in name only.

The point of this extension is that it costs the seat map *nothing*. `AdmissionPolicy` is already
the seam that decides who leaves the queue, so a presale is a policy that partitions the queue and
delegates the ordering *within* each partition to whatever fairness rule is in force. If you found
yourself editing `WaitingRoom`, `admit_next`, or adding an `if fan in presale` inside
`TicketExchange`, the Strategy seam was not being used.

Client contract delta: none. `admit_next()` already documents that "who gets picked is the
admission policy's decision and callers must not assume queue order" — this extension is exactly
the case that sentence was written for.

    python3 problems/concert-ticket-booking/extension_1_presale_codes.py
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Sequence

from solution import (
    AdmissionPolicy,
    FifoAdmission,
    NotAdmittedError,
    TicketExchange,
    WeightedLotteryAdmission,
    build_venue,
)


class PresaleAdmission(AdmissionPolicy):
    """Decorator: split the queue into code holders and everyone else, then let the inner policy
    order each half.

    Composition rather than a bespoke policy, so presale works on top of FIFO today and on top of
    a seeded lottery tomorrow without knowing how either picks. `share` caps how much of the room
    the presale may take in one admission round; the leftover backfills from the other pool so a
    slot is never wasted just because one pool ran dry.
    """

    def __init__(
        self,
        inner: AdmissionPolicy,
        codes: Mapping[str, str],
        valid_codes: Sequence[str],
        share: float = 0.5,
    ) -> None:
        if not 0.0 <= share <= 1.0:
            raise ValueError("share is a fraction of the admission round")
        self._inner = inner
        self._codes = dict(codes)
        self._valid = set(valid_codes)
        self._share = share

    def eligible(self, fan: str) -> bool:
        return self._codes.get(fan) in self._valid

    def revoke_code(self, code: str) -> None:
        """A leaked code is revoked centrally; nobody presenting it keeps priority."""
        self._valid.discard(code)

    def select(self, queue: Sequence[str], slots: int) -> list[str]:
        presale = [fan for fan in queue if self.eligible(fan)]
        general = [fan for fan in queue if not self.eligible(fan)]

        cap = min(slots, round(slots * self._share))
        picked = self._inner.select(presale, cap)
        picked += self._inner.select(general, slots - len(picked))
        if len(picked) < slots:  # one pool ran dry — do not leave the room half empty
            chosen = set(picked)
            leftovers = [fan for fan in queue if fan not in chosen]
            picked += self._inner.select(leftovers, slots - len(picked))
        return picked[:slots]


def main() -> None:
    now = [1_000.0]
    clock = lambda: now[0]  # noqa: E731 - injected clock, deterministic demo

    codes = {"di": "FANCLUB", "ed": "FANCLUB", "cy": "EXPIRED-CODE"}
    policy = PresaleAdmission(FifoAdmission(), codes, valid_codes=["FANCLUB"], share=0.5)
    exchange = TicketExchange(build_venue(), clock=clock, room_capacity=2, admission=policy)

    fans = ["ana", "bo", "cy", "di", "ed"]
    for fan in fans:
        exchange.join_queue(fan)

    # Two slots, share=0.5 -> one presale seat and one general seat, each ordered by FIFO.
    admitted = exchange.admit_next()
    assert admitted == ["di", "ana"], admitted
    print(f"queue {fans} -> admitted {admitted} (1 presale, 1 general)")

    # An unrecognised code is not a code: cy is ordered as a general fan, behind bo.
    assert policy.eligible("cy") is False
    assert policy.eligible("di") is True

    # Priority is not a licence to skip the room: an unadmitted code holder still cannot hold.
    try:
        exchange.hold("ed", ["FLOOR-A1"])
    except NotAdmittedError as exc:
        print(f"a presale code is not a seat: {exc}")
    else:  # pragma: no cover
        raise AssertionError("presale priority must not bypass the waiting room")

    # share=1.0: the fan club takes the whole round while any of them are still queued.
    greedy = PresaleAdmission(FifoAdmission(), codes, valid_codes=["FANCLUB"], share=1.0)
    room = TicketExchange(build_venue(), clock=clock, room_capacity=2, admission=greedy)
    for fan in fans:
        room.join_queue(fan)
    assert room.admit_next() == ["di", "ed"], "presale sweeps the round at share=1.0"
    print("share=1.0 -> ['di', 'ed'] admitted first; general on-sale waits")

    # ...and the next round backfills from the general pool rather than idling.
    now[0] += 1_000.0  # sessions lapse, freeing both slots
    assert room.admit_next() == ["ana", "bo"], "no presale left, so no slot goes unused"
    print("presale pool exhausted -> ['ana', 'bo'] backfill, no slot wasted")

    # Revoking a leaked code drops its holders back into the general pool immediately.
    greedy.revoke_code("FANCLUB")
    assert greedy.eligible("di") is False
    print("revoked FANCLUB: code holders lose priority with no seat-map change")

    # Orthogonality check: the same presale wraps a seeded lottery instead of FIFO.
    hybrid = PresaleAdmission(
        WeightedLotteryAdmission(window=5, seed=42), codes, valid_codes=["FANCLUB"], share=0.5
    )
    lot = TicketExchange(build_venue(), clock=clock, room_capacity=2, admission=hybrid)
    for fan in fans:
        lot.join_queue(fan)
    drawn = lot.admit_next()
    assert len(drawn) == 2 and drawn[0] in {"di", "ed"}, drawn
    assert drawn[1] not in {"di", "ed"}, "the general slot still goes to a general fan"
    print(f"same presale over a seeded lottery: {drawn}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
