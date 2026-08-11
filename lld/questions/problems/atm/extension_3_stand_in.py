"""Extension 3 (Staff) — Stand-in processing, and giving up "never overdraws".

**The tension.** `ATM.withdraw` debits before it dispenses, precisely so that "a crash after the
notes are out never leaves free money". That ordering makes one guarantee possible: the machine
never hands out cash the account cannot cover, because the bank said yes first.

Now the leased line to the switch goes down for forty minutes. `BankService` is a *remote* call —
`authenticate`, `balance` and `debit` all are — so with the bank unreachable there are exactly two
honest options and no third:

1. **Refuse everyone.** The guarantee survives intact and the machine is useless during the
   outage. This is a real, defensible choice, and it is what a machine inside a bank branch does.
2. **Authorise offline against information you no longer have.** The machine keeps working and
   the no-overdraft guarantee is gone — not weakened, *gone*, because you cannot know the balance.

A remote ATM in a petrol station takes option 2, and the interesting work is not the queue of
deferred debits. It is deciding what to promise *instead*, since "never overdraws" is no longer
available and pretending otherwise is how you end up with unbounded exposure.

**What we promise instead.** Three replacements, each checkable:

- **Bounded loss.** A card may draw at most `offline_floor` while the bank is unreachable, so the
  most any one customer can take beyond their balance is that floor. Not zero — bounded, stated.

  Note what the base forces here: `InMemoryBank.debit` *refuses* to overdraw. So the shortfall
  cannot be booked as a negative balance at all — the bank's own API has no way to represent it.
  Replay therefore splits in two: advances the account can cover become real debits, and the rest
  become an explicit **unrecovered** ledger. That is not a workaround, it is what stand-in really
  produces: a collections problem. A design that quietly forced the balance negative would be
  inventing an account state the bank does not have.
- **Bounded institutional exposure.** Total money at risk across an outage is at most
  `offline_floor x (cards served)`, and the machine reports it live. An operator can decide to
  stop rather than discover the number afterwards.
- **Exactly-once replay.** Every offline advance is journalled and applied exactly once on
  reconnect. Replaying twice would be worse than the overdraft it was meant to survive.

**And what we refuse.** A card the machine has never successfully authenticated online is refused
outright, because the PIN can only be checked against the bank. Stand-in is for customers we have
already seen; it is not a way to accept unknown cards.

**Contract delta.**
- `withdraw` may raise `BankUnavailableError` when offline and the card is not eligible.
- `balance()` is a *cached* figure during an outage, labelled by `is_stale`.
- `reconcile()` is new, must be called on reconnect, is idempotent, and returns
  `(applied, unrecovered)` — the second list is money owed that the bank could not take.

    python3 problems/atm/extension_3_stand_in.py
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from solution import (
    ATM,
    ATMError,
    BankAccount,
    BankService,
    Card,
    Cassette,
    CashVault,
    InMemoryBank,
    InsufficientFundsError,
    LargestFirstDispenser,
    MechanicalDispenser,
    Money,
    Transaction,
    TxStatus,
)


class BankUnavailableError(ATMError):
    """The switch is unreachable and this card is not eligible for stand-in."""


@dataclass
class Advance:
    """One offline authorisation, owed to the bank until replayed."""

    account_id: str
    amount: Money
    applied: bool = False


class PartitionedBank(BankService):
    """Wraps a real bank and simulates the leased line going down.

    A decorator rather than a flag on InMemoryBank: the ATM must handle *any* BankService
    failing, not a special test double, and writing it this way proves that.
    """

    def __init__(self, inner: BankService) -> None:
        self._inner = inner
        self.online = True
        self.calls_while_down = 0

    def _check(self) -> None:
        if not self.online:
            self.calls_while_down += 1
            raise BankUnavailableError("switch unreachable")

    def authenticate(self, account_id: str, pin: str) -> bool:
        self._check(); return self._inner.authenticate(account_id, pin)

    def balance(self, account_id: str) -> Money:
        self._check(); return self._inner.balance(account_id)

    def debit(self, account_id: str, amount: Money) -> None:
        self._check(); self._inner.debit(account_id, amount)

    def credit(self, account_id: str, amount: Money) -> None:
        self._check(); self._inner.credit(account_id, amount)


class StandInBank(BankService):
    """Serves cached answers while the switch is down, journalling every debit it defers.

    This is the whole design: the ATM is untouched and still believes it is talking to a bank.
    Stand-in is a BankService, which is only possible because the base made the bank an interface
    rather than a concrete dependency.
    """

    def __init__(self, upstream: PartitionedBank, offline_floor: Money) -> None:
        self._up = upstream
        self.offline_floor = offline_floor
        self._pins: dict[str, str] = {}          # accounts authenticated online at least once
        self._cached: dict[str, Money] = {}
        self._advances: list[Advance] = []
        self.unrecovered: list[Advance] = []
        self.is_stale = False

    # -- exposure reporting ------------------------------------------------
    def drawn_offline(self, account_id: str) -> Money:
        total = sum(a.amount.minor for a in self._advances
                    if a.account_id == account_id and not a.applied)
        return Money(total, self.offline_floor.currency)

    def exposure(self) -> Money:
        total = sum(a.amount.minor for a in self._advances if not a.applied)
        return Money(total, self.offline_floor.currency)

    def max_exposure(self) -> Money:
        """Ceiling an operator can reason about before the outage, not after."""
        cards = {a.account_id for a in self._advances} | set(self._pins)
        return Money(self.offline_floor.minor * len(cards), self.offline_floor.currency)

    # -- BankService -------------------------------------------------------
    def authenticate(self, account_id: str, pin: str) -> bool:
        try:
            ok = self._up.authenticate(account_id, pin)
            self.is_stale = False
            if ok:
                self._pins[account_id] = pin      # remembered for stand-in eligibility
            return ok
        except BankUnavailableError:
            self.is_stale = True
            known = self._pins.get(account_id)
            if known is None:
                raise BankUnavailableError(
                    "card not seen before this outage; cannot verify PIN offline"
                ) from None
            return known == pin

    def balance(self, account_id: str) -> Money:
        try:
            live = self._up.balance(account_id)
            self._cached[account_id] = live
            self.is_stale = False
            return live
        except BankUnavailableError:
            self.is_stale = True
            cached = self._cached.get(account_id)
            if cached is None:
                raise BankUnavailableError("no cached balance for this card") from None
            return cached - self.drawn_offline(account_id)

    def debit(self, account_id: str, amount: Money) -> None:
        try:
            self._up.debit(account_id, amount)
            self.is_stale = False
        except BankUnavailableError:
            self.is_stale = True
            # NOTE — these decline as InsufficientFundsError, not BankUnavailableError, and
            # that is deliberate. `ATM.withdraw` compensates only CannotDispenseError,
            # InsufficientFundsError and HardwareError; any other exception escapes with the
            # machine left in DISPENSING and the reservation still held. A stand-in refusal IS
            # semantically "the bank declined", so it must arrive as a decline the state machine
            # already knows how to unwind. (Worth noting as a robustness gap in the base: a
            # novel BankService exception wedges the ATM.)
            if account_id not in self._pins:
                raise InsufficientFundsError("card not eligible for stand-in") from None
            if (self.drawn_offline(account_id) + amount) > self.offline_floor:
                raise InsufficientFundsError(
                    f"offline floor of {self.offline_floor} reached for this card"
                ) from None
            self._advances.append(Advance(account_id, amount))

    def credit(self, account_id: str, amount: Money) -> None:
        try:
            self._up.credit(account_id, amount)
        except BankUnavailableError:
            # A compensating credit while offline cancels the newest matching advance.
            for adv in reversed(self._advances):
                if adv.account_id == account_id and not adv.applied and adv.amount == amount:
                    self._advances.remove(adv)
                    return
            raise

    # -- reconnect ---------------------------------------------------------
    def reconcile(self) -> tuple[list[Advance], list[Advance]]:
        """Apply every deferred debit exactly once.

        Returns (applied, unrecovered). An advance the account cannot cover is NOT retried and
        NOT forced through — the bank refuses to overdraw, and pretending otherwise would
        fabricate a balance the bank does not support. It is marked applied (so replay stays
        exactly-once) and reported as unrecovered for collections.

        Idempotent: calling it again applies nothing and reports nothing new.
        """
        applied: list[Advance] = []
        unrecovered: list[Advance] = []
        for adv in self._advances:
            if adv.applied:
                continue
            try:
                self._up.debit(adv.account_id, adv.amount)
                applied.append(adv)
            except InsufficientFundsError:
                unrecovered.append(adv)
                self.unrecovered.append(adv)
            adv.applied = True
        self.is_stale = False
        return applied, unrecovered


def _build(offline_floor: Money, balance: int):
    inner = InMemoryBank([BankAccount("acc-1", "1234", Money(balance))])
    line = PartitionedBank(inner)
    stand_in = StandInBank(line, offline_floor)
    vault = CashVault(
        [Cassette(Money(500_00), 40), Cassette(Money(100_00), 40)], LargestFirstDispenser()
    )
    return ATM(vault, stand_in, MechanicalDispenser()), line, stand_in, inner


def main() -> None:
    floor = Money(1_000_00)
    atm, line, stand_in, inner = _build(floor, balance=1_200_00)
    card = Card("card-1", "acc-1")

    # --- online: ordinary behaviour, and the machine learns this card ---
    atm.insert_card(card); atm.enter_pin("1234")
    t = atm.withdraw(Money(500_00))
    assert t.status is TxStatus.COMPLETED
    assert inner.balance("acc-1") == Money(700_00)
    assert stand_in.is_stale is False
    print(f"online: withdrew 500, bank balance {inner.balance('acc-1')}")
    atm.eject_card()

    # --- the line drops ---
    line.online = False
    atm.insert_card(card); atm.enter_pin("1234")     # PIN verified from the cached credential
    assert stand_in.is_stale is True
    print("switch down; card recognised from an earlier online session")

    t = atm.withdraw(Money(500_00))
    assert t.status is TxStatus.COMPLETED
    assert inner.balance("acc-1") == Money(700_00), "bank must NOT have moved yet"
    assert stand_in.exposure() == Money(500_00)
    print(f"offline: dispensed 500, exposure now {stand_in.exposure()}")

    # the account really does go negative — bounded, not prevented
    t = atm.withdraw(Money(500_00))
    assert t.status is TxStatus.COMPLETED
    assert stand_in.exposure() == Money(1_000_00)
    print(f"offline: dispensed another 500, exposure {stand_in.exposure()}")

    # floor reached: refused, and nothing consumed
    before_vault = stand_in.exposure()
    try:
        atm.withdraw(Money(100_00))
        raise AssertionError("must refuse past the offline floor")
    except ATMError as exc:
        print(f"refused past floor: {exc}")
    assert stand_in.exposure() == before_vault
    atm.eject_card()

    # --- an unknown card gets nothing, because the PIN cannot be checked ---
    stranger = Card("card-9", "acc-9")
    atm.insert_card(stranger)
    try:
        atm.enter_pin("0000")
        raise AssertionError("unknown card must be refused offline")
    except BankUnavailableError as exc:
        print(f"unknown card refused: {exc}")
    atm.eject_card()

    # --- reconnect ---
    print(f"\nmax exposure ceiling for this outage: {stand_in.max_exposure()}")
    line.online = True
    applied, unrecovered = stand_in.reconcile()
    assert len(applied) == 1 and len(unrecovered) == 1, (applied, unrecovered)
    assert inner.balance("acc-1") == Money(200_00), inner.balance("acc-1")
    print(f"reconciled: {len(applied)} applied, {len(unrecovered)} unrecoverable")
    print(f"bank balance {inner.balance('acc-1')} — the bank refused to go negative")

    # the loss is real, and bounded by the floor
    loss = Money(sum(a.amount.minor for a in unrecovered))
    assert loss <= floor, (loss, floor)
    print(f"unrecovered {loss} <= floor {floor}  (bounded, not prevented)")

    # replay is exactly-once
    again_applied, again_unrec = stand_in.reconcile()
    assert again_applied == [] and again_unrec == []
    assert inner.balance("acc-1") == Money(200_00)
    assert stand_in.exposure() == Money(0)
    print("second reconcile applied nothing — exactly-once holds")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
