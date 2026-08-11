"""Extension 2 (Senior) — Daily withdrawal limits, and where the counter must live.

Every card carries a daily cash limit. The naive version is four lines — keep a running total per
card, refuse when the next withdrawal would exceed it — and it is wrong in three specific ways
that only show up once the machine can fail.

**1. The counter must move with the money, not with the request.** `ATM.withdraw` already
compensates: a jam credits the account back, because the customer did not get the cash. If the
daily counter is incremented when the withdrawal is *attempted*, a jammed 5,000 permanently eats
5,000 of the customer's daily allowance for cash they never received. The counter has to be
incremented at the same point the debit becomes final, and rolled back on exactly the paths that
credit the account back — otherwise it is a second ledger that disagrees with the first.

**2. A limit is not a balance, and must not be an oracle.** `InsufficientFundsError` tells an
attacker the account is short. If exceeding the daily limit raised the same error, a stolen card
would leak the balance: withdraw a small amount, and the error you get tells you which side of
the limit you are on. `DailyLimitError` is a distinct type carrying the *remaining* allowance,
which the cardholder already knows and an attacker learns nothing from.

**3. The day boundary is a property of the bank, not of the process.** Rolling over on
`clock() // 86400` rolls over at midnight UTC, which is 05:30 in the timezone this machine's
currency is denominated in. The window is injected.

**Contract delta.** `withdraw` may now raise `DailyLimitError`. Successful withdrawals are
unchanged, and a jam still leaves the customer exactly as they were — including their remaining
allowance, which is the whole point of (1).

    python3 problems/atm/extension_2_daily_limits.py
"""
from __future__ import annotations

from collections.abc import Callable

from solution import (
    ATM,
    ATMError,
    Card,
    CashVault,
    HardwareError,
    JammingDispenser,
    LargestFirstDispenser,
    MechanicalDispenser,
    Money,
    Cassette,
    InMemoryBank,
    BankAccount,
    Transaction,
    TxStatus,
)


class DailyLimitError(ATMError):
    """The withdrawal would exceed the card's daily allowance.

    Deliberately NOT InsufficientFundsError: conflating them would let a stolen card probe the
    account balance by reading which error came back.
    """

    def __init__(self, remaining: Money) -> None:
        super().__init__(f"daily limit reached; {remaining} remaining today")
        self.remaining = remaining


def day_index(epoch_seconds: float, offset_seconds: int = 0) -> int:
    """Which banking day this instant falls in. Offset makes the boundary local, not UTC."""
    return int((epoch_seconds + offset_seconds) // 86_400)


class LimitedATM(ATM):
    """ATM plus a per-card daily allowance.

    Subclasses rather than wraps because the counter must be adjusted *inside* the same critical
    section as the debit — a wrapper only sees the call boundary, by which time a jam has already
    been compensated and the two ledgers have diverged.
    """

    def __init__(self, *args, daily_limit: Money, day_offset_seconds: int = 0, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.daily_limit = daily_limit
        self._day_offset = day_offset_seconds
        self._spent: dict[tuple[str, int], int] = {}

    # -- allowance ---------------------------------------------------------
    def _key(self, account_id: str) -> tuple[str, int]:
        return (account_id, day_index(self._clock(), self._day_offset))

    def remaining_today(self, account_id: str) -> Money:
        spent = self._spent.get(self._key(account_id), 0)
        return Money(max(0, self.daily_limit.minor - spent), self.daily_limit.currency)

    # -- override ----------------------------------------------------------
    def withdraw(self, amount: Money) -> Transaction:
        card = self._card
        if card is None:
            return super().withdraw(amount)  # let the base raise the state error

        remaining = self.remaining_today(card.account_id)
        if amount > remaining:
            # Refuse BEFORE the base reserves notes or touches the account, so a refused
            # withdrawal costs nothing and leaves no reservation to release.
            raise DailyLimitError(remaining)

        key = self._key(card.account_id)
        self._spent[key] = self._spent.get(key, 0) + amount.minor
        try:
            txn = super().withdraw(amount)
        except Exception:
            # Any failure that leaves the customer without cash also returns the allowance.
            self._spent[key] -= amount.minor
            raise
        if txn.status is not TxStatus.COMPLETED:
            # The base compensates a jam by crediting the account; the allowance follows the
            # same path, or the two ledgers disagree about what the customer spent today.
            self._spent[key] -= amount.minor
        return txn


def _build(limit: Money, dispenser, balance: int = 10_000_00) -> LimitedATM:
    vault = CashVault(
        [Cassette(Money(500_00), 20), Cassette(Money(200_00), 20), Cassette(Money(100_00), 20)],
        LargestFirstDispenser(),
    )
    bank = InMemoryBank([BankAccount("acc-1", "1234", Money(balance))])
    return LimitedATM(vault, bank, dispenser, daily_limit=limit)


def main() -> None:
    limit = Money(2_000_00)
    atm = _build(limit, MechanicalDispenser())
    card = Card("card-1", "acc-1")

    atm.insert_card(card); atm.enter_pin("1234")
    assert atm.remaining_today("acc-1") == limit

    t1 = atm.withdraw(Money(1_500_00))
    assert t1.status is TxStatus.COMPLETED
    assert atm.remaining_today("acc-1") == Money(500_00)
    print(f"withdrew 1500 -> remaining {atm.remaining_today('acc-1')}")

    # over the limit: distinct error, carries the remaining allowance, costs nothing
    try:
        atm.withdraw(Money(600_00))
        raise AssertionError("must refuse over-limit")
    except DailyLimitError as exc:
        assert exc.remaining == Money(500_00)
        print(f"refused 600: {exc}")
    assert atm.remaining_today("acc-1") == Money(500_00), "a refusal must not consume allowance"

    t2 = atm.withdraw(Money(500_00))
    assert t2.status is TxStatus.COMPLETED
    assert atm.remaining_today("acc-1") == Money(0)
    print("withdrew the last 500 -> remaining 0.00 INR")

    # --- the point of the extension: a jam must not eat the allowance ---
    atm2 = _build(limit, JammingDispenser(jam_on=1))
    atm2.insert_card(card); atm2.enter_pin("1234")
    before = atm2.remaining_today("acc-1")
    try:
        atm2.withdraw(Money(1_000_00))
    except HardwareError as exc:
        print(f"jam: {exc}")
    after = atm2.remaining_today("acc-1")
    assert after == before == limit, (before, after)
    print(f"after a jam the allowance is untouched: {after}")

    # and the account was credited back, so the two ledgers agree
    assert atm2._bank.balance("acc-1") == Money(10_000_00)
    print("account balance also restored — allowance and balance agree")

    # --- day rollover, on the bank's boundary rather than UTC midnight ---
    now = [0.0]
    vault = CashVault([Cassette(Money(500_00), 40)], LargestFirstDispenser())
    bank = InMemoryBank([BankAccount("acc-2", "1111", Money(100_000_00))])
    atm3 = LimitedATM(vault, bank, MechanicalDispenser(), clock=lambda: now[0],
                      daily_limit=Money(1_000_00), day_offset_seconds=5 * 3600 + 1800)
    atm3.insert_card(Card("c2", "acc-2")); atm3.enter_pin("1111")
    atm3.withdraw(Money(1_000_00))
    assert atm3.remaining_today("acc-2") == Money(0)

    now[0] = 18 * 3600            # 18:00 UTC — same banking day locally, still exhausted
    assert atm3.remaining_today("acc-2") == Money(0)
    print("18:00 UTC: still the same banking day, allowance still 0")

    now[0] = 18 * 3600 + 3600 * 1  # 19:00 UTC = 00:30 local next day -> rolled over
    assert atm3.remaining_today("acc-2") == Money(1_000_00)
    print("19:00 UTC = 00:30 local: rolled over, full allowance back")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
