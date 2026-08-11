"""Extension 1 (SDE-1) — a forgiving fine rule and a digest notifier, both dropped into existing seams.

What this adds
--------------
1. ``GraceAndCeilingFinePolicy``: a ``FinePolicy`` that *wraps* another ``FinePolicy``. It forgives
   the first N late days outright, charges the wrapped policy for the remainder, and refuses to let
   any single loan bill more than a ceiling. Composition, not a rewrite: the escalating policy and
   the flat policy are both valid inner policies, and the wrapper does not know which it holds.
2. ``DigestNotifier``: a ``Notifier`` that buffers messages instead of delivering them one by one,
   then emits at most one combined message per member on ``flush()``. Same Observer seam the
   library already fans out to.

Client-contract delta
---------------------
None. ``Library.__init__`` already takes ``fine_policy: FinePolicy``, and ``Library.subscribe``
already takes any ``Notifier``. Every existing call site keeps working, the meaning of
``Loan.fine_charged`` and ``Member.fines_due`` is unchanged, and no core file is touched.
The only *behavioural* delta is that the number the library charges is now the wrapped number —
which is exactly what the Strategy seam exists to let callers choose.
"""

from __future__ import annotations

from solution import (
    Catalog,
    CountingNotifier,
    EscalatingFinePolicy,
    FakeClock,
    FinePolicy,
    FlatDailyFinePolicy,
    Library,
    Member,
    Notifier,
    Title,
    DAY,
)

# ---------------------------------------------------------------------------
# A fine rule built by composition
# ---------------------------------------------------------------------------


class GraceAndCeilingFinePolicy(FinePolicy):
    """Forgive the first ``grace_days``, delegate the rest, then clamp to ``ceiling``.

    Wrapping rather than subclassing keeps the two decisions independent: "how harsh is a late
    day" stays with the inner policy, "how much slack and how much mercy" lives here.
    """

    def __init__(self, inner: FinePolicy, grace_days: int = 2, ceiling: float = 60.0) -> None:
        if grace_days < 0:
            raise ValueError("grace_days must not be negative")
        if ceiling < 0:
            raise ValueError("ceiling must not be negative")
        self.inner = inner
        self.grace_days = grace_days
        self.ceiling = ceiling

    def fine_for(self, days_late: int) -> float:
        chargeable = max(0, days_late - self.grace_days)
        return min(self.ceiling, self.inner.fine_for(chargeable))

    @property
    def block_threshold(self) -> float:
        # Mercy on the per-loan bill does not mean mercy on the running balance; defer to the inner
        # policy so a member who racks up many forgiven-then-charged loans still gets blocked.
        return self.inner.block_threshold


# ---------------------------------------------------------------------------
# A notifier built by buffering
# ---------------------------------------------------------------------------


class DigestNotifier(Notifier):
    """Collects notifications and hands back one joined message per member on flush.

    The library announces synchronously under its lock, so a notifier must never do real I/O
    inline. Buffering here is the cheap, honest version of "batch it and mail it later".
    """

    def __init__(self, separator: str = " | ") -> None:
        self._pending: dict[str, list[str]] = {}
        self._separator = separator
        self.flush_count = 0

    def notify(self, member_id: str, message: str) -> None:
        self._pending.setdefault(member_id, []).append(message)

    def pending_for(self, member_id: str) -> list[str]:
        return list(self._pending.get(member_id, ()))

    def flush(self) -> list[tuple[str, str]]:
        """Return ``(member_id, joined_message)`` in first-seen order, then clear the buffer."""
        digest = [(who, self._separator.join(msgs)) for who, msgs in self._pending.items()]
        self._pending.clear()
        self.flush_count += 1
        return digest


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    # --- the policy in isolation: exact numbers, not "it returned something" -----------------
    flat = FlatDailyFinePolicy(per_day=5.0, cap=200.0, block_threshold=100.0)
    forgiving = GraceAndCeilingFinePolicy(flat, grace_days=2, ceiling=60.0)

    assert flat.fine_for(2) == 10.0, flat.fine_for(2)
    assert forgiving.fine_for(2) == 0.0, forgiving.fine_for(2)
    assert forgiving.fine_for(6) == 20.0, forgiving.fine_for(6)      # 4 chargeable days * 5.00
    assert forgiving.fine_for(30) == 60.0, forgiving.fine_for(30)    # 28 * 5.00 = 140.00, clamped
    assert forgiving.block_threshold == 100.0, forgiving.block_threshold
    print(f"grace wrapper: 2 days late costs {forgiving.fine_for(2):.2f} vs {flat.fine_for(2):.2f} bare")

    # The wrapper is indifferent to what it wraps.
    over_escalating = GraceAndCeilingFinePolicy(EscalatingFinePolicy(), grace_days=2, ceiling=60.0)
    assert EscalatingFinePolicy().fine_for(6) == 66.0, EscalatingFinePolicy().fine_for(6)
    assert over_escalating.fine_for(6) == 26.0, over_escalating.fine_for(6)    # 4 chargeable -> 6 + 20
    assert over_escalating.fine_for(12) == 60.0, over_escalating.fine_for(12)  # 10 chargeable -> 146, clamped
    assert over_escalating.block_threshold == 150.0, over_escalating.block_threshold
    print(f"same wrapper over EscalatingFinePolicy: 12 days late clamps to {over_escalating.fine_for(12):.2f}")

    # --- the policy inside the library ------------------------------------------------------
    clock = FakeClock()
    catalog = Catalog()
    catalog.add_title(Title("978-0", "Designing Data-Intensive Applications", "Kleppmann"))
    catalog.add_copy("978-0", "DDIA-A")
    catalog.add_copy("978-0", "DDIA-B")

    library = Library(catalog, fine_policy=forgiving, clock=clock)
    digest, counter = DigestNotifier(), CountingNotifier()
    library.subscribe(digest)
    library.subscribe(counter)
    library.register(Member("M-1", "Asha"))
    library.register(Member("M-2", "Ravi"))

    slightly_late = library.borrow("M-1", "978-0")
    assert slightly_late.due_at == 14 * DAY, slightly_late.due_at

    clock.advance_days(16)
    assert library.send_overdue_notices() == 1, "Asha's loan is two days late"
    loan, fine = library.return_copy(slightly_late.loan_id)
    assert loan.days_late(clock()) == 2, loan.days_late(clock())
    assert fine == 0.0 and loan.fine_charged == 0.0, (fine, loan.fine_charged)
    assert library.member("M-1").fines_due == 0.0, library.member("M-1").fines_due
    print(f"Asha was {loan.days_late(clock()):.0f} day(s) late and owes {fine:.2f} — inside the grace window")

    really_late = library.borrow("M-2", "978-0")
    assert really_late.due_at == 30 * DAY, really_late.due_at
    clock.advance_days(20)
    assert library.send_overdue_notices() == 1, "only Ravi's loan is still open"
    ravi_loan, ravi_fine = library.return_copy(really_late.loan_id)
    assert ravi_loan.days_late(clock()) == 6, ravi_loan.days_late(clock())
    assert ravi_fine == 20.0, ravi_fine
    assert library.member("M-2").fines_due == 20.0, library.member("M-2").fines_due
    print(f"Ravi was {ravi_loan.days_late(clock()):.0f} day(s) late and owes {ravi_fine:.2f} — 2 forgiven, 4 charged")

    # --- the digest ------------------------------------------------------------------------
    # Asha got one overdue notice and no fine notice; Ravi got one overdue notice and one fine.
    assert digest.pending_for("M-1") == ["loan LN-0001 is 2 day(s) overdue"], digest.pending_for("M-1")
    assert len(digest.pending_for("M-2")) == 2, digest.pending_for("M-2")
    assert "6 day(s) overdue" in digest.pending_for("M-2")[0], digest.pending_for("M-2")
    assert "fine of 20.00" in digest.pending_for("M-2")[1], digest.pending_for("M-2")

    mail = digest.flush()
    assert [who for who, _ in mail] == ["M-1", "M-2"], mail
    assert digest.flush() == [], "flush drains the buffer"
    assert digest.flush_count == 2, digest.flush_count
    assert counter.count == 3, counter.count  # 2 overdue notices + 1 fine notice, same fan-out
    print(f"digest folded {counter.count} raw notifications into {len(mail)} member message(s)")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
