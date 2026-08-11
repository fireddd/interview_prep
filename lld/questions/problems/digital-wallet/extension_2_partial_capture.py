"""Extension 2 (Senior) — Holds that expire, and captures that take only part of the hold.

A fuel pump authorises 75.00 and the customer buys 41.37. A hotel holds a deposit for a week and
nobody ever charges it. Both are the same object in this ledger — a hold that must close for less
than it reserved, or close by itself.

Two things get added and one gets renegotiated.

*Partial capture.* The captured part goes to the merchant and the remainder goes back to the owner
**in the same entry** — three postings, still summing to zero. Doing it as two entries would leave
an instant where the money is neither the merchant's nor the customer's, and a crash in that
instant is exactly the state double entry exists to make impossible.

*Expiry.* A hold carries `expires_at` and a sweeper releases what has aged out. The sweeper reuses
`release_hold`, so it introduces no new way for money to move — it only decides *when*.

*The renegotiation.* Once holds expire, "can I capture this hold?" must not depend on whether the
sweeper has run yet. If capture of an expired hold succeeded while the sweeper was late and failed
after it caught up, the same request would have two answers for reasons the caller cannot see. So
expiry is evaluated against the clock at capture time, not against the sweeper's progress: the
moment `now >= expires_at` the hold is uncapturable, swept or not. The sweeper becomes a garbage
collector — it changes the ledger, never the answer.

Client contract delta:
- `place_hold(user, amount, expires_at=None)` — a hold may now carry an expiry.
- `capture_hold(hold_id, recipient, amount=None)` — the contract's "capture moves the full held
  amount. There is no partial capture" is withdrawn. `amount` defaults to the full hold; a smaller
  amount captures that much and releases the rest to the owner in the same entry. `amount` larger
  than the hold raises and writes nothing.
- `capture_hold` on a hold whose `expires_at` has passed raises `HoldExpiredError` (a
  `HoldStateError`), whether or not the sweeper has run.
- `sweep_expired()` releases every active, expired hold and returns the entries it posted.
- Unchanged, and asserted: a hold still closes exactly once, `balance + on_hold` is still invariant
  across `place_hold`, and `trial_balance()` is still exactly zero after every call.

    python3 problems/digital-wallet/extension_2_partial_capture.py
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass

from solution import (
    Hold,
    HoldStateError,
    HoldStatus,
    Ledger,
    LedgerError,
    Money,
    NoFee,
    WalletService,
    credit,
    debit,
)


class HoldExpiredError(HoldStateError):
    """The hold aged out. Distinct from 'already closed' because the caller's fix differs:
    a closed hold means someone else got the money, an expired one means re-authorise."""


@dataclass
class TimedHold(Hold):
    expires_at: float | None = None


class ExpiringWalletService(WalletService):
    """Adds expiry and partial capture. Everything else is inherited untouched."""

    def __init__(self, ledger: Ledger, fees: NoFee, clock, currency: str = "USD") -> None:
        super().__init__(ledger, fees, currency)
        self._clock = clock

    # -- helpers ----------------------------------------------------------
    def _expired(self, hold: Hold) -> bool:
        expires_at = getattr(hold, "expires_at", None)
        return expires_at is not None and self._clock() >= expires_at

    # -- writes -----------------------------------------------------------
    def place_hold(self, user: str, amount: Money, expires_at: float | None = None) -> TimedHold:
        with self._lock:
            entry = self._ledger.post(
                f"hold {amount} on {user}",
                [debit(self.available(user), amount), credit(self.held(user), amount)],
            )
            hold = TimedHold(
                f"hold_{next(self._ids)}", user, amount, entry_ids=[entry.id], expires_at=expires_at
            )
            self._holds[hold.id] = hold
            return hold

    def capture_hold(self, hold_id: str, recipient: str, amount: Money | None = None):
        with self._lock:
            hold = self._require_active(hold_id)
            if self._expired(hold):
                raise HoldExpiredError(f"{hold_id} expired; re-authorise rather than capture")
            captured = hold.amount if amount is None else amount
            if not captured.is_positive:
                raise LedgerError("capture amount must be positive")
            if hold.amount < captured:
                raise HoldStateError(
                    f"{hold_id} holds {hold.amount}; cannot capture {captured}"
                )
            remainder = hold.amount - captured
            # One entry, three legs: the held account empties, the merchant is paid, and the
            # customer gets the difference back. There is no instant where the money is nowhere.
            postings = [
                debit(self.held(hold.owner), hold.amount),
                credit(self.available(recipient), captured),
            ]
            if remainder.is_positive:
                postings.append(credit(self.available(hold.owner), remainder))
            entry = self._ledger.post(
                f"capture {captured} of {hold.id} to {recipient} (returning {remainder})", postings
            )
            hold.status = HoldStatus.CAPTURED
            hold.entry_ids.append(entry.id)
            return entry

    def sweep_expired(self) -> list[str]:
        """Release every active hold past its expiry. Returns the entry ids it posted."""
        with self._lock:
            due = [h.id for h in self._holds.values() if h.status is HoldStatus.ACTIVE and self._expired(h)]
            posted = []
            for hold_id in due:
                try:
                    posted.append(self.release_hold(hold_id).id)
                except HoldStateError:
                    pass  # someone closed it between the scan and the release
            return posted


def main() -> None:
    now = [1_000.0]
    ledger = Ledger(clock=lambda: now[0])
    wallet = ExpiringWalletService(ledger, fees=NoFee(), clock=lambda: now[0])
    for user in ("driver", "pump", "hotel", "guest"):
        wallet.open_wallet(user)
    wallet.deposit("driver", Money(200_00))
    wallet.deposit("guest", Money(500_00))

    print("== partial capture is one balanced entry, not two ==")
    total_before = wallet.balance("driver") + wallet.on_hold("driver")
    hold = wallet.place_hold("driver", Money(75_00))
    assert wallet.balance("driver") + wallet.on_hold("driver") == total_before, "hold moves, never mints"
    entry = wallet.capture_hold(hold.id, "pump", Money(41_37))
    print(f"  {entry.description}")
    for posting in entry.postings:
        print(f"    {posting.direction.value} {posting.account_id:<26} {posting.amount}")
    assert len(entry.postings) == 3
    assert sum(p.signed_minor for p in entry.postings) == 0
    assert wallet.balance("pump") == Money(41_37)
    assert wallet.balance("driver") == Money(200_00) - Money(41_37)
    assert wallet.on_hold("driver") == Money(0)
    assert hold.status is HoldStatus.CAPTURED
    assert ledger.trial_balance() == 0

    print("\n== over-capture writes nothing ==")
    before = len(ledger.entries())
    small = wallet.place_hold("driver", Money(10_00))
    try:
        wallet.capture_hold(small.id, "pump", Money(10_01))
        raise AssertionError("expected an over-capture to be refused")
    except HoldStateError as exc:
        print(f"  refused: {exc}")
    assert len(ledger.entries()) == before + 1, "only the place_hold entry landed"
    assert small.status is HoldStatus.ACTIVE, "a refused capture leaves the hold open"
    wallet.capture_hold(small.id, "pump")  # full capture still means the whole hold
    assert wallet.balance("pump") == Money(51_37)

    print("\n== expiry is decided by the clock, not by the sweeper's schedule ==")
    deposit = wallet.place_hold("guest", Money(300_00), expires_at=now[0] + 60.0)
    now[0] += 61.0
    try:
        wallet.capture_hold(deposit.id, "hotel")
        raise AssertionError("expected the expired hold to refuse capture")
    except HoldExpiredError as exc:
        print(f"  capture before the sweep ran: {exc}")
    assert wallet.on_hold("guest") == Money(300_00), "the money is still held; only capture is barred"

    swept = wallet.sweep_expired()
    print(f"  sweeper released {len(swept)} hold(s): {swept}")
    assert len(swept) == 1
    assert deposit.status is HoldStatus.RELEASED
    assert wallet.on_hold("guest") == Money(0)
    assert wallet.balance("guest") == Money(500_00)
    assert wallet.sweep_expired() == [], "a second sweep has nothing to do"
    assert ledger.trial_balance() == 0

    print("\n== a hold still closes exactly once under a capture/release/sweep storm ==")
    contested = wallet.place_hold("guest", Money(120_00), expires_at=now[0] + 5.0)
    now[0] += 6.0  # expired: the sweeper and the merchant now want the same hold
    entries_before = len(ledger.entries())
    results: list[object] = []
    lock = threading.Lock()

    def attempt(kind: str) -> None:
        try:
            if kind == "capture":
                wallet.capture_hold(contested.id, "hotel", Money(80_00))
                outcome = "captured"
            elif kind == "release":
                wallet.release_hold(contested.id)
                outcome = "released"
            else:
                outcome = f"swept:{len(wallet.sweep_expired())}"
        except HoldStateError as exc:
            outcome = f"refused:{type(exc).__name__}"
        with lock:
            results.append(outcome)

    kinds = ["capture", "release", "sweep"] * 3
    threads = [threading.Thread(target=attempt, args=(k,)) for k in kinds]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    closed = [r for r in results if r in ("released", "captured") or r == "swept:1"]
    assert len(closed) == 1, results
    assert len(ledger.entries()) == entries_before + 1, "exactly one entry closed the hold"
    assert contested.status is not HoldStatus.ACTIVE
    assert wallet.on_hold("guest") == Money(0), "the held account never goes negative or splits"
    assert wallet.balance("guest") + wallet.balance("hotel") == Money(500_00)
    print(f"  9 racing closers, outcomes {sorted(set(results))}, winner: {closed[0]}")

    print("\n== the books still tie out ==")
    for account_id in ledger._accounts:  # noqa: SLF001 - audit sweep over every account
        assert ledger.balance(account_id) == ledger.replay_balance(account_id), account_id
    assert ledger.trial_balance() == 0
    print(f"  {len(ledger.entries())} entries replay to the cache; trial balance {ledger.trial_balance()}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
