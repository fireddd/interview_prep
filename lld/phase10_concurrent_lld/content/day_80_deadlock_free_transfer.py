"""
=============================================================================
Day 80 — Deadlock-Free Money Transfer / Bank (Thread-Safe LLD)
=============================================================================

Asked (in various forms) at: Optiver, IMC, Jane Street, HRT, Two Sigma, Amazon.

This is a 90-minute concurrency LLD round: you build a thread-safe bank where
the whole point is that concurrent transfers between the SAME two accounts, in
OPPOSITE directions, must never deadlock. The interviewer will hammer it with
threads and watch for a hang. "Design a thread-safe X" where the core challenge
is locking + deadlock avoidance.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build an in-memory Bank of Accounts, each with a balance. transfer(a, b, amt)
must move `amt` from account a to account b ATOMICALLY: either both the debit
and the credit happen, or neither does. It must reject the transfer if a has
insufficient funds. Many threads call transfer concurrently, including the
adversarial pair:

    thread 1:  transfer(A, B, ...)   # wants lock(A) then lock(B)
    thread 2:  transfer(B, A, ...)   # wants lock(B) then lock(A)

A NAIVE implementation that locks accounts in ARGUMENT order deadlocks here:
thread 1 holds A and waits for B; thread 2 holds B and waits for A. Neither
yields — a classic circular wait. (We describe this deadlock; we do NOT ship a
hanging demo of it.)

The fix is GLOBAL LOCK ORDERING: every transfer acquires the two per-account
locks in a single canonical order (here, ascending account id) regardless of
who is source and who is destination. This breaks the circular-wait Coffman
condition, so a cycle in the wait-for graph is impossible and the system
cannot deadlock.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Account has an id and a balance (non-negative integer cents).
2. Bank.open_account(id, opening_balance) registers an account.
3. transfer(src_id, dst_id, amount) -> bool:
     - Locks BOTH accounts, moves money atomically, returns True.
     - Returns False (a no-op) if src has insufficient funds.
     - Rejects amount <= 0 and self-transfer (src == dst) with a ValueError.
4. balance(id) reads an account's balance under its lock (no torn read).
5. total() reads the sum across all accounts as a consistent snapshot.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS  (the heart of the problem)
-----------------------------------------------------------------------------
INVARIANT 1 (conservation): the sum of all balances never changes as a result
  of a transfer — money is only ever moved, never created or destroyed.
INVARIANT 2 (no negative balance): no account balance ever goes below zero; a
  transfer that cannot be fully funded does not partially execute.
INVARIANT 3 (no deadlock): under arbitrarily many concurrent transfers in any
  direction the program always makes progress and terminates.

Shared data and the primitive guarding each:
  - Account.balance  is guarded by Account.lock (a threading.Lock, one per
    account). Every read or write of a balance happens while holding that
    account's lock.
  - A transfer touches TWO balances, so it holds TWO locks for the duration of
    the debit+credit, giving atomicity of the pair.
  - Bank._accounts (the id -> Account registry) is guarded by Bank._registry_lock
    for structural changes (open_account); lookups during transfer read it under
    that lock briefly, then release it before taking account locks.

Deadlock analysis:
  Deadlock needs all four Coffman conditions: mutual exclusion, hold-and-wait,
  no preemption, and CIRCULAR WAIT. Locks give us the first three inherently.
  We deny the fourth by imposing a TOTAL ORDER on locks (by account id) and
  always acquiring in that order. If every thread grabs locks in ascending id,
  the wait-for graph can never contain a cycle (a cycle would require some
  thread holding a higher id while waiting on a lower one, which never happens).
  No cycle => no deadlock. This is the textbook resource-ordering solution.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only (threading). No input().
- Deterministic tests: assert FINAL INVARIANTS after joining every thread.
  Never assert that a race/deadlock "happened"; never sleep for correctness.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- Are balances integers (cents) so we avoid float rounding? (Yes, ints.)
- Is a self-transfer (src == dst) valid? (No — reject; it also collapses the
  two-lock protocol into one and is meaningless.)
- On insufficient funds, do we raise or return False? (Return False — a normal,
  expected outcome, not an error. Bad amount / self-transfer raise.)
- Can accounts be added while transfers run? (Yes — registry has its own lock.)
- Do we need per-account fairness / ordering of transfers? (No — only atomicity,
  conservation, and no deadlock.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: money conserved, no negative balances, after a
  storm of concurrent bidirectional transfers.
- No data races: every balance access holds the account lock; no unguarded read.
- NO DEADLOCK: global lock ordering by id; explained, not merely asserted.
- Class design: Account owns its balance+lock; Bank orchestrates; the ordering
  rule lives in one place (a lock-pair helper / context manager).
- Cleanliness: no dead code, clear names, main() spawns real threads.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Account   — id, balance, and its own threading.Lock. Owns exactly one
              balance; the lock guards that balance.
  Bank      — registry of accounts + the transfer protocol. Owns the ordering
              rule (acquire locks by ascending id) in ONE place.
  _locked   — a small context manager that acquires an ordered list of locks on
              enter and releases them in reverse on exit (RAII-style), so the
              ordering rule cannot be gotten wrong at each call site.

Synchronization strategy & why:
  - One lock PER account (fine-grained) — transfers on disjoint account pairs
    run fully in parallel; a single global bank lock would serialize everything.
  - GLOBAL LOCK ORDERING by account id — the single mechanism that kills
    circular wait and thus deadlock, while still allowing two-lock atomicity.
  - Registry lock separate from account locks and never held while taking an
    account lock — avoids a second lock-order hierarchy that could reintroduce
    a cycle.

TIME BUDGET (90 min):
  10 read/clarify + design (identify the deadlock, pick resource ordering)
  15 Account (balance + lock) and Bank registry
  20 transfer() with ordered two-lock acquisition + insufficient-funds path
  10 _locked context manager (ordering in one place) + balance/total snapshots
  20 main(): thread storm of bidirectional transfers + invariant asserts
  15 live extension: multi-account atomic transfer (lock all N in sorted order)
=============================================================================
"""

from __future__ import annotations

import random
import threading
from contextlib import contextmanager
from typing import Iterable, Iterator


# --- Account ----------------------------------------------------------------

class Account:
    """One account. INVARIANT: `balance` is only read or mutated while `lock`
    is held. The lock guards this one field; there is exactly one lock per
    account so transfers on disjoint accounts don't contend."""

    def __init__(self, account_id: int, opening_balance: int = 0):
        if opening_balance < 0:
            raise ValueError("opening balance must be non-negative")
        self.id = account_id
        self.balance = opening_balance          # guarded by self.lock
        self.lock = threading.Lock()            # guards self.balance


# --- Ordered multi-lock acquisition (the ordering rule, in ONE place) -------

@contextmanager
def _locked(accounts: Iterable[Account]) -> Iterator[None]:
    """Acquire every account's lock in a canonical order (ascending id) and
    release in reverse. Centralizing the ordering here means no call site can
    accidentally lock in argument order and reintroduce a circular wait.

    Sorting by a total order (id) => the wait-for graph is acyclic => no
    deadlock, no matter how many accounts or which direction the transfer runs.
    """
    ordered = sorted(set(accounts), key=lambda a: a.id)
    acquired: list[Account] = []
    try:
        for acc in ordered:
            acc.lock.acquire()
            acquired.append(acc)
        yield
    finally:
        for acc in reversed(acquired):
            acc.lock.release()


# --- Bank -------------------------------------------------------------------

class Bank:
    """Registry of accounts + the transfer protocol. The class owns the single
    rule that all locking goes through `_locked` (ascending id)."""

    def __init__(self):
        self._accounts: dict[int, Account] = {}     # guarded by _registry_lock
        self._registry_lock = threading.Lock()      # guards the registry dict

    def open_account(self, account_id: int, opening_balance: int = 0) -> Account:
        with self._registry_lock:
            if account_id in self._accounts:
                raise ValueError(f"account {account_id} already exists")
            acc = Account(account_id, opening_balance)
            self._accounts[account_id] = acc
            return acc

    def _get(self, account_id: int) -> Account:
        # Read the registry under its own lock; release it BEFORE taking any
        # account lock so the registry lock never sits above an account lock in
        # the order hierarchy (which could create a second cycle opportunity).
        with self._registry_lock:
            try:
                return self._accounts[account_id]
            except KeyError:
                raise KeyError(f"no such account {account_id}") from None

    def transfer(self, src_id: int, dst_id: int, amount: int) -> bool:
        """Move `amount` from src to dst atomically. Returns True on success,
        False on insufficient funds. Raises on invalid amount/self-transfer.

        Locks BOTH accounts via `_locked` (ascending id) so the debit+credit
        are one atomic step and no reverse-direction transfer can deadlock it.
        """
        if amount <= 0:
            raise ValueError("transfer amount must be positive")
        if src_id == dst_id:
            raise ValueError("cannot transfer to the same account")

        src = self._get(src_id)
        dst = self._get(dst_id)

        # Acquire in canonical id order regardless of who is src/dst.
        with _locked((src, dst)):
            if src.balance < amount:            # both balances guarded here
                return False                    # insufficient funds: no-op
            src.balance -= amount
            dst.balance += amount
            return True

    def balance(self, account_id: int) -> int:
        acc = self._get(account_id)
        with _locked((acc,)):                   # no torn read of balance
            return acc.balance

    def total(self) -> int:
        """Consistent snapshot of the sum of all balances. Lock EVERY account
        (in id order) so no transfer can be mid-flight between the two legs and
        make the sum momentarily wrong."""
        with self._registry_lock:
            accounts = list(self._accounts.values())
        with _locked(accounts):
            return sum(a.balance for a in accounts)

    # --- LIVE EXTENSION -----------------------------------------------------
    def multi_transfer(self, moves: list[tuple[int, int, int]]) -> bool:
        """Atomic multi-account transfer: apply a batch of (src, dst, amount)
        moves all-or-nothing. Locks EVERY involved account once, in ascending
        id order (same rule, more locks), so it composes with transfer()
        without deadlock. Returns False (no-op) if any src would go negative."""
        involved: dict[int, Account] = {}
        for src_id, dst_id, amount in moves:
            if amount <= 0 or src_id == dst_id:
                raise ValueError("invalid move")
            involved.setdefault(src_id, self._get(src_id))
            involved.setdefault(dst_id, self._get(dst_id))

        with _locked(involved.values()):
            # Simulate on a scratch copy first, so we commit only if all legs
            # keep every balance non-negative (all-or-nothing).
            scratch = {aid: acc.balance for aid, acc in involved.items()}
            for src_id, dst_id, amount in moves:
                if scratch[src_id] < amount:
                    return False
                scratch[src_id] -= amount
                scratch[dst_id] += amount
            for aid, acc in involved.items():
                acc.balance = scratch[aid]
            return True


# --- Demo -------------------------------------------------------------------

def main() -> None:
    bank = Bank()
    num_accounts = 5
    per_account = 1000
    for i in range(num_accounts):
        bank.open_account(i, per_account)

    starting_total = bank.total()
    assert starting_total == num_accounts * per_account

    # ---- Storm of concurrent bidirectional transfers --------------------
    # Each worker fires many transfers between random account pairs. Crucially
    # this includes transfer(A, B) and transfer(B, A) racing on the same pair,
    # which is exactly the case that deadlocks a naive argument-order lock.
    num_threads = 8
    transfers_per_thread = 2000
    barrier = threading.Barrier(num_threads)  # maximize overlap/contention

    def worker(seed: int) -> None:
        rng = random.Random(seed)
        barrier.wait()
        for _ in range(transfers_per_thread):
            a = rng.randrange(num_accounts)
            b = rng.randrange(num_accounts)
            if a == b:
                continue
            amount = rng.randint(1, 50)
            bank.transfer(a, b, amount)  # may return False (insufficient) — fine

    threads = [threading.Thread(target=worker, args=(s,)) for s in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()  # if lock ordering were wrong, this would hang forever

    # ---- INVARIANTS on final state (hold regardless of scheduling) ------
    end_total = bank.total()
    assert end_total == starting_total, (
        f"money not conserved: {end_total} != {starting_total}")
    for i in range(num_accounts):
        assert bank.balance(i) >= 0, f"account {i} went negative"
    print(f"[ok] {num_threads * transfers_per_thread} concurrent transfers: "
          f"total conserved at {end_total}, no negative balances, no deadlock")

    # ---- Insufficient-funds path is a no-op -----------------------------
    poor = Bank()
    poor.open_account(1, 10)
    poor.open_account(2, 0)
    assert poor.transfer(1, 2, 100) is False   # not enough funds
    assert poor.balance(1) == 10 and poor.balance(2) == 0
    assert poor.transfer(1, 2, 10) is True     # exact funds ok
    assert poor.balance(1) == 0 and poor.balance(2) == 10
    print("[ok] insufficient funds is a rejecting no-op")

    # ---- Invalid transfers raise ----------------------------------------
    for bad in (lambda: poor.transfer(1, 1, 5), lambda: poor.transfer(1, 2, 0),
                lambda: poor.transfer(1, 2, -5)):
        try:
            bad()
            assert False, "expected ValueError"
        except ValueError:
            pass
    print("[ok] self-transfer and non-positive amounts rejected")

    # ---- LIVE EXTENSION: atomic multi-account transfer ------------------
    mb = Bank()
    for i in range(4):
        mb.open_account(i, 100)
    before = mb.total()
    # A ring: 0->1, 1->2, 2->3, 3->0, each 30. Net zero per account, all-or-none.
    ok = mb.multi_transfer([(0, 1, 30), (1, 2, 30), (2, 3, 30), (3, 0, 30)])
    assert ok is True
    assert mb.total() == before
    assert all(mb.balance(i) == 100 for i in range(4))  # ring cancels out
    # One that can't fully fund -> whole batch is a no-op.
    fail = mb.multi_transfer([(0, 1, 30), (0, 2, 90)])  # 0 only has 100
    assert fail is False
    assert all(mb.balance(i) == 100 for i in range(4))  # untouched
    print("[ok] multi-account transfer is atomic and deadlock-free")

    # Concurrency check for the extension: multi_transfer and transfer racing.
    mixbank = Bank()
    for i in range(6):
        mixbank.open_account(i, 500)
    mstart = mixbank.total()
    mbar = threading.Barrier(6)

    def mixed(seed: int) -> None:
        rng = random.Random(seed)
        mbar.wait()
        for _ in range(1000):
            if rng.random() < 0.5:
                a, b = rng.sample(range(6), 2)
                mixbank.transfer(a, b, rng.randint(1, 20))
            else:
                a, b, c = rng.sample(range(6), 3)
                mixbank.multi_transfer([(a, b, rng.randint(1, 20)),
                                        (b, c, rng.randint(1, 20))])

    mts = [threading.Thread(target=mixed, args=(s,)) for s in range(6)]
    for t in mts:
        t.start()
    for t in mts:
        t.join()
    assert mixbank.total() == mstart
    assert all(mixbank.balance(i) >= 0 for i in range(6))
    print("[ok] transfer + multi_transfer mixed under contention: conserved, "
          "no deadlock")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The deadlock is a CIRCULAR WAIT: transfer(A,B) grabs A then B while
#   transfer(B,A) grabs B then A. Each holds what the other needs. Locking in
#   ARGUMENT order is the bug.
# - The fix is GLOBAL LOCK ORDERING (resource ordering): impose a total order on
#   locks (account id) and always acquire in that order. A wait-for cycle then
#   becomes impossible, denying the 4th Coffman condition — so no deadlock.
# - Put the ordering rule in ONE place (the `_locked` context manager) so no
#   call site can get it wrong. It also gives RAII-style release-in-reverse.
# - Fine-grained per-account locks let disjoint transfers run in parallel; a
#   single global bank lock would be correct but serialize everything.
# - Atomicity of a multi-datum operation = hold ALL the relevant locks for the
#   whole operation. For a consistent snapshot (total), lock every account so no
#   transfer is caught between its debit and credit.
# - Test by asserting FINAL INVARIANTS after joining threads (money conserved,
#   no negatives, program terminated) — never by asserting a race occurred.
# - The same ordering rule scales: multi_transfer locks N accounts in sorted id
#   order and composes with transfer() without new deadlock risk.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Dining philosophers problem — the canonical lock-ordering
#   deadlock this transfer problem mirrors —
#   https://en.wikipedia.org/wiki/Dining_philosophers_problem
# - Python docs: Lock objects — acquiring two locks in a consistent global
#   order to avoid deadlock —
#   https://docs.python.org/3/library/threading.html#lock-objects
# =============================================================================
