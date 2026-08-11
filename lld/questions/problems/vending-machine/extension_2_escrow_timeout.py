"""Extension 2 (Senior) — Abandoned-credit escrow with a timeout.

A customer feeds in a dollar, gets distracted, and walks off. The machine sits in `MoneyInserted`
holding money that belongs to somebody who is no longer there — and, because coins are credited
into the float on insertion, holding it in a way that makes the next customer's change look payable
when it is not really the machine's money to spend. Real machines return abandoned credit after
some seconds of inactivity. Add that.

`EscrowTimeout` wraps the machine rather than modifying it: `refund()` is already public and
already returns *the exact coins that went in*, which is precisely the payout an abandonment sweep
wants. The whole extension is about what the wrapper has to guarantee that the machine does not.

Three things make this Senior rather than a `while` loop with a clock:

1. **"Is it stale?" and "refund it" must be one decision.** `VendingMachine` takes its lock on
   every public call, so each call is atomic — and that buys the sweeper nothing, because the
   sweeper performs *two* calls. Between reading the balance and calling `refund`, a customer can
   insert the coin they were fishing for, and the sweep then returns it before they can spend it.
   The wrapper therefore needs its own lock and must be the only door into the machine. Per-call
   atomicity does not compose into per-operation atomicity; that is the whole lesson.

2. **`CoinBank.withdraw` is not all-or-nothing.** It debits denomination by denomination and
   raises partway if one runs short. If an operator empties the till while credit is in escrow,
   a refund of "one quarter and one dime" can take the quarter, fail on the dime, and leave the
   machine having consumed a coin it never returned while still owing the full balance. So the
   sweeper checks the float can cover the whole payout *before* it asks for any of it, and treats
   an uncoverable escrow as a debt to retry rather than an error to swallow.

3. **A timeout that resets is a timeout that can starve.** Inactivity is the right trigger and it
   is also a hold-open attack: one coin every 29 seconds keeps a 30-second escrow alive forever.
   A second, absolute session cap bounds it, and the two deadlines are deliberately different
   things — one measures neglect, the other measures occupancy.

Client contract delta: the machine's contract is untouched — but the *wrapper's* is stricter than
the machine's, and that is the interesting part. `EscrowTimeout` promises that credit inserted
through it is either spent, refunded on request, or returned by a sweep no later than the
inactivity deadline **provided the float still holds the coins**; if an operator has taken them,
the balance is retained and reported as an outstanding debt until a float reload lets the sweep
complete. It also demands something the machine does not: every customer interaction must go
through the wrapper. A caller that keeps a reference to the machine and inserts coins directly
gets no timeout, and the wrapper cannot detect that.

    python3 problems/vending-machine/extension_2_escrow_timeout.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Mapping

from solution import (
    Coin,
    CoinBank,
    CoinCount,
    ExactChangeStrategy,
    Inventory,
    Product,
    Purchase,
    Slot,
    VendingMachine,
    total_of,
)


class FakeClock:
    """Injected time. The base solution has no clock at all, which is why this arrives with the
    feature that needs one — and why it arrives as a parameter rather than a module import."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def time(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        self._now += seconds
        return self._now


@dataclass(frozen=True, slots=True)
class Sweep:
    """One audit line. `returned` is what actually left the machine, so it can be compared with
    what the sweeper believed it was returning."""

    at: float
    reason: str
    returned: CoinCount

    @property
    def value(self) -> int:
        return total_of(self.returned)


class EscrowTimeout:
    """Sole entry point to a machine, adding an inactivity deadline and a session cap."""

    def __init__(
        self,
        machine: VendingMachine,
        clock: FakeClock,
        *,
        idle_timeout: float,
        max_session: float | None = None,
    ) -> None:
        self._machine = machine
        self._clock = clock
        self._idle = idle_timeout
        self._max_session = max_session
        self._lock = threading.RLock()
        self._escrow: CoinCount = {}      # our own record: the machine's is private
        self._last_activity: float | None = None
        self._session_start: float | None = None
        self.sweeps: list[Sweep] = []
        self.outstanding: int = 0         # credit we owe but could not pay from the float

    # -- customer API, all of it ------------------------------------------
    def insert(self, *coins: Coin) -> None:
        with self._lock:
            for coin in coins:
                self._machine.insert_coin(coin)
                self._escrow[coin] = self._escrow.get(coin, 0) + 1
                now = self._clock.time()
                self._last_activity = now
                if self._session_start is None:
                    self._session_start = now

    def select(self, code: str) -> Purchase:
        with self._lock:
            purchase = self._machine.select(code)
            self._clear()
            return purchase

    def refund(self) -> CoinCount:
        with self._lock:
            coins = self._machine.refund()
            self._clear()
            return coins

    # -- the sweep ---------------------------------------------------------
    def sweep(self, *, _hook: Callable[[], None] | None = None) -> CoinCount:
        """Return abandoned credit. Correct because the whole decision is under one lock."""
        with self._lock:
            reason = self._expired_reason()
            if reason is None:
                return {}
            if _hook is not None:
                _hook()  # test seam: whatever this does cannot interleave, it is inside the lock
            owed = dict(self._escrow)
            if not self._float_covers(owed):
                # Do not start a withdrawal that cannot finish: CoinBank debits as it goes.
                self.outstanding = total_of(owed)
                return {}
            returned = self._machine.refund()
            assert returned == owed, (returned, owed)
            self.sweeps.append(Sweep(self._clock.time(), reason, returned))
            self.outstanding = 0
            self._clear()
            return returned

    def sweep_naive(self, *, _hook: Callable[[], None] | None = None) -> CoinCount:
        """The version that looks right: ask whether it is stale, then refund it.

        Each call it makes is individually atomic. The pair is not, and a cash-handling device is
        exactly where that distinction has teeth.
        """
        reason = self._expired_reason()
        if reason is None:
            return {}
        believed = dict(self._escrow)          # what the audit line will claim
        if _hook is not None:
            _hook()                            # ...and here comes the customer, back from the toilet
        returned = self._machine.refund()
        self.sweeps.append(Sweep(self._clock.time(), reason, believed))
        self._clear()
        return returned

    # -- internals ---------------------------------------------------------
    def _expired_reason(self) -> str | None:
        if not self._escrow or self._last_activity is None:
            return None
        now = self._clock.time()
        if now - self._last_activity >= self._idle:
            return "idle"
        if self._max_session is not None and self._session_start is not None:
            if now - self._session_start >= self._max_session:
                return "session-cap"
        return None

    def _float_covers(self, coins: Mapping[Coin, int]) -> bool:
        held = self._machine.bank.counts()
        return all(held.get(coin, 0) >= count for coin, count in coins.items())

    def _clear(self) -> None:
        self._escrow = {}
        self._last_activity = None
        self._session_start = None

    @property
    def machine(self) -> VendingMachine:
        return self._machine

    @property
    def escrow_value(self) -> int:
        with self._lock:
            return total_of(self._escrow)


# ---------------------------------------------------------------------------


def _build(float_coins: Mapping[Coin, int] | None = None) -> VendingMachine:
    inventory = Inventory([
        Slot("A1", Product("CH-01", "Chips", 70), quantity=5),
        Slot("B1", Product("GM-01", "Gum", 20), quantity=5),
    ])
    bank = CoinBank(ExactChangeStrategy(), dict(float_coins or {Coin.NICKEL: 4, Coin.DIME: 4}))
    return VendingMachine(inventory, bank)


def main() -> None:
    # --- 1. the deadline is exact, and every coin resets it ------------------
    clock = FakeClock()
    machine = _build()
    before_float = machine.bank.counts()
    escrow = EscrowTimeout(machine, clock, idle_timeout=30.0)

    escrow.insert(Coin.QUARTER)
    clock.advance(20)
    escrow.insert(Coin.QUARTER)              # resets the clock at t=20
    clock.advance(29)                        # t=49, only 29s since the last coin
    assert escrow.sweep() == {}, "29s of inactivity is not 30"
    assert machine.balance == 50, machine.balance
    clock.advance(1)                         # t=50, exactly 30s idle
    returned = escrow.sweep()
    assert returned == {Coin.QUARTER: 2}, returned
    assert machine.balance == 0 and machine.state_name == "Idle"
    assert escrow.sweeps[-1].at == 50.0 and escrow.sweeps[-1].reason == "idle"
    print(f"deadline: coin at t=0, coin at t=20, nothing at t=49; swept at t={escrow.sweeps[-1].at:.0f} "
          f"for {escrow.sweeps[-1].value}c")

    # --- 2. the sweep is float-neutral, because it returns the same coins -----
    assert machine.bank.counts() == before_float, (machine.bank.counts(), before_float)
    assert machine.coin_return[-1] == {Coin.QUARTER: 2}
    print(f"float-neutral: {before_float[Coin.NICKEL]} nickels / {before_float[Coin.DIME]} dimes "
          f"before and after -- the customer's own coins went back, not equivalents")

    # --- 3. check-then-refund, done naively, loses the next customer's credit --
    naive_machine = _build()
    naive = EscrowTimeout(naive_machine, FakeClock(100.0), idle_timeout=30.0)
    naive.insert(Coin.DOLLAR)
    naive._clock.advance(40) if False else None  # (clock advanced below, kept explicit)
    naive_clock = naive._clock
    naive_clock.advance(40)
    out = naive.sweep_naive(_hook=lambda: naive_machine.insert_coin(Coin.QUARTER))
    assert out == {Coin.DOLLAR: 1, Coin.QUARTER: 1}, out
    assert naive.sweeps[-1].returned == {Coin.DOLLAR: 1}, naive.sweeps[-1].returned
    assert out != naive.sweeps[-1].returned, "this is the bug: the audit line is a lie"
    assert naive_machine.balance == 0, "the arriving customer's quarter was swept away with it"
    print(f"naive sweep: audit says {naive.sweeps[-1].value}c returned, coin return actually holds "
          f"{total_of(out)}c -- a quarter that arrived after the decision")

    # --- 4. one lock over the whole decision closes it -----------------------
    safe_machine = _build()
    safe_clock = FakeClock(100.0)
    safe = EscrowTimeout(safe_machine, safe_clock, idle_timeout=30.0)
    safe.insert(Coin.DOLLAR)
    safe_clock.advance(40)

    blocked: list[bool] = []

    def latecomer() -> None:
        thread = threading.Thread(target=lambda: safe.insert(Coin.QUARTER), daemon=True)
        thread.start()
        thread.join(timeout=0.05)
        blocked.append(thread.is_alive())     # still waiting on the wrapper's lock
        latecomer.thread = thread             # type: ignore[attr-defined]

    swept = safe.sweep(_hook=latecomer)
    assert blocked == [True], "the insert must not be able to interleave with the sweep"
    latecomer.thread.join(timeout=1.0)        # type: ignore[attr-defined]
    assert swept == {Coin.DOLLAR: 1}, swept
    assert safe.sweeps[-1].returned == swept, "audit line matches reality"
    assert safe_machine.balance == 25, safe_machine.balance
    assert safe.escrow_value == 25, safe.escrow_value
    print(f"locked sweep: returned {total_of(swept)}c, and the latecomer's quarter survived as "
          f"{safe_machine.balance}c of fresh credit in a new session")

    # --- 5. inactivity alone can be held open forever; the cap bounds it ------
    hold_clock = FakeClock()
    holder = EscrowTimeout(_build(), hold_clock, idle_timeout=30.0, max_session=60.0)
    holder.insert(Coin.NICKEL)
    for _ in range(3):
        hold_clock.advance(29)
        if holder.sweep():
            break
        holder.insert(Coin.NICKEL)            # one coin every 29s, forever
    assert holder.sweeps, "the session cap must fire even though the machine is never idle"
    assert holder.sweeps[-1].reason == "session-cap", holder.sweeps[-1].reason
    assert holder.sweeps[-1].at == 58.0 or holder.sweeps[-1].at >= 60.0, holder.sweeps[-1].at
    print(f"starvation: a coin every 29s never trips the idle timer; the 60s session cap fires at "
          f"t={holder.sweeps[-1].at:.0f} for {holder.sweeps[-1].value}c")

    # --- 6. an operator who empties the till mid-escrow ----------------------
    #     CoinBank.withdraw debits as it goes, so a refund it cannot finish still spends coins.
    raw = _build({Coin.QUARTER: 5})
    raw.insert_coin(Coin.QUARTER)
    raw.insert_coin(Coin.DIME)
    assert raw.balance == 35 and raw.bank.counts()[Coin.QUARTER] == 6
    raw.collect_cash()
    raw.load_float({Coin.QUARTER: 6})         # quarters back, the dime is gone
    try:
        raw.refund()
        raise AssertionError("the dime cannot be returned; withdraw must have raised")
    except Exception as exc:                  # ExactChangeError, raised from inside withdraw
        assert "nickel" not in str(exc)
    assert raw.balance == 35, "the machine still owes the full 35c"
    assert raw.bank.counts()[Coin.QUARTER] == 5, raw.bank.counts()
    print(f"unguarded refund: still owes {raw.balance}c and has already spent a quarter "
          f"({raw.bank.counts()[Coin.QUARTER]} left of 6) -- a partial withdrawal")

    guarded_clock = FakeClock()
    guarded_machine = _build({Coin.QUARTER: 5})
    guarded = EscrowTimeout(guarded_machine, guarded_clock, idle_timeout=30.0)
    guarded.insert(Coin.QUARTER, Coin.DIME)
    guarded_machine.collect_cash()
    guarded_machine.load_float({Coin.QUARTER: 6})
    guarded_clock.advance(30)
    assert guarded.sweep() == {}, "must not start a withdrawal it cannot finish"
    assert guarded.outstanding == 35, guarded.outstanding
    assert guarded_machine.bank.counts()[Coin.QUARTER] == 6, "not one coin moved"
    assert guarded_machine.balance == 35
    guarded_machine.load_float({Coin.DIME: 1})   # technician reloads
    paid = guarded.sweep()
    assert paid == {Coin.QUARTER: 1, Coin.DIME: 1}, paid
    assert guarded.outstanding == 0 and guarded_machine.balance == 0
    print(f"guarded sweep: held the debt at {35}c without spending a coin, then paid "
          f"{total_of(paid)}c in full after the float reload")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
