"""
Machine Coding Exercise — Day 80: Deadlock-Free Money Transfer / Bank
Time limit: 90 minutes

Asked (in various forms) at: Optiver, IMC, Jane Street, HRT, Two Sigma, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a thread-safe in-memory Bank. Each Account has an id and a balance.
transfer(src, dst, amount) must move money from src to dst ATOMICALLY (both the
debit and credit, or neither) and reject transfers that lack sufficient funds.

Many threads transfer concurrently. The adversarial case:

    thread 1:  transfer(A, B)     # naive: lock A then B
    thread 2:  transfer(B, A)     # naive: lock B then A

Locking accounts in ARGUMENT order deadlocks: thread 1 holds A waits for B,
thread 2 holds B waits for A — circular wait. Your job is to make this NEVER
deadlock.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. open_account(id, opening_balance); balances are non-negative ints (cents).
2. transfer(src, dst, amount) -> bool: True on success, False on insufficient
   funds (a no-op), ValueError on amount <= 0 or src == dst.
3. balance(id) reads under the account lock (no torn read).
4. total() returns a consistent snapshot of the sum of all balances.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- One lock PER account guards that account's balance; every read/write of a
  balance holds it.
- A transfer holds BOTH account locks for the debit+credit (atomic pair).
- GLOBAL LOCK ORDERING: acquire the two locks in a canonical order (ascending
  id), never in argument order. This denies the circular-wait Coffman condition,
  so the wait-for graph stays acyclic and the system cannot deadlock.
- INVARIANTS: money conserved (sum unchanged by transfers), no balance negative,
  program always terminates.

-----------------------------------------------------------------------------
EXTENSION (after core works)
-----------------------------------------------------------------------------
multi_transfer(moves): apply a batch of (src, dst, amount) all-or-nothing by
locking every involved account once in sorted id order. It must compose with
transfer() without introducing deadlock.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (conserved, no negatives) | no data races (every
balance access locked) | NO DEADLOCK (ordered acquisition, explained) | class
design (Account owns balance+lock; ordering rule in one place) | cleanliness.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Which of the four Coffman conditions does global lock ordering remove, and
    how does that prevent deadlock?
Q2. Why lock BOTH accounts for the whole transfer instead of locking src,
    debiting, unlocking, then locking dst and crediting?
Q3. Why prefer one lock per account over a single global bank lock?
Q4. When computing total(), why must you lock every account rather than sum
    balances one lock at a time?
Q5. You add a registry lock for the id->Account map. Why must you release it
    BEFORE acquiring any account lock?

--- ANSWERS ---
A1. CIRCULAR WAIT. Imposing a total order on locks (by id) and always acquiring
    in that order makes a cycle in the wait-for graph impossible (a cycle would
    need a thread holding a higher-id lock while waiting on a lower-id one,
    which the rule forbids). No cycle => no deadlock. The other three conditions
    (mutual exclusion, hold-and-wait, no preemption) are inherent to locks.
A2. Atomicity. If you release between the debit and the credit, another thread
    (or a reader) can observe a state where the money has left src but not yet
    reached dst — the total looks wrong and conservation is violated mid-flight.
    Holding both locks makes debit+credit a single indivisible step.
A3. Concurrency. A single global lock serializes ALL transfers even between
    disjoint account pairs; per-account locks let transfers on different pairs
    run in parallel while still being correct.
A4. A consistent snapshot. If you sum one lock at a time, a transfer can move
    money from an account you already counted into one you haven't yet counted
    (or vice versa), double-counting or missing it. Holding all locks freezes
    the whole bank so no transfer is caught between its two legs.
A5. To keep a single lock hierarchy. If the registry lock could be held while
    taking an account lock, you'd have two orderings (registry-then-account and
    account-then-account) that could form a cycle. Releasing it first keeps the
    only nested acquisition "account locks in id order," which is acyclic.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import random
import threading


class Account:
    def __init__(self, account_id: int, opening_balance: int = 0):
        # TODO(you): store id, balance (guarded by a per-account Lock), the lock
        raise NotImplementedError


class Bank:
    def __init__(self):
        # TODO(you): registry dict + a registry lock
        raise NotImplementedError

    def open_account(self, account_id: int, opening_balance: int = 0) -> Account:
        raise NotImplementedError

    def transfer(self, src_id: int, dst_id: int, amount: int) -> bool:
        # TODO(you): validate; acquire BOTH account locks in ascending id order;
        # check funds; debit+credit atomically; release in reverse.
        raise NotImplementedError

    def balance(self, account_id: int) -> int:
        raise NotImplementedError

    def total(self) -> int:
        # TODO(you): lock every account (id order) for a consistent snapshot
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

from contextlib import contextmanager


class _RefAccount:
    def __init__(self, account_id: int, opening_balance: int = 0):
        if opening_balance < 0:
            raise ValueError("opening balance must be non-negative")
        self.id = account_id
        self.balance = opening_balance      # guarded by self.lock
        self.lock = threading.Lock()        # guards self.balance


@contextmanager
def _locked(accounts):
    """Acquire locks in ascending id order, release in reverse. The ordering
    rule lives here so no call site can reintroduce a circular wait."""
    ordered = sorted(set(accounts), key=lambda a: a.id)
    acquired = []
    try:
        for acc in ordered:
            acc.lock.acquire()
            acquired.append(acc)
        yield
    finally:
        for acc in reversed(acquired):
            acc.lock.release()


class _RefBank:
    def __init__(self):
        self._accounts: dict[int, _RefAccount] = {}     # guarded by _reg_lock
        self._reg_lock = threading.Lock()               # guards the registry

    def open_account(self, account_id, opening_balance=0):
        with self._reg_lock:
            if account_id in self._accounts:
                raise ValueError(f"account {account_id} exists")
            acc = _RefAccount(account_id, opening_balance)
            self._accounts[account_id] = acc
            return acc

    def _get(self, account_id):
        with self._reg_lock:                # released before any account lock
            try:
                return self._accounts[account_id]
            except KeyError:
                raise KeyError(f"no such account {account_id}") from None

    def transfer(self, src_id, dst_id, amount):
        if amount <= 0:
            raise ValueError("amount must be positive")
        if src_id == dst_id:
            raise ValueError("cannot transfer to same account")
        src, dst = self._get(src_id), self._get(dst_id)
        with _locked((src, dst)):           # ascending id order, not arg order
            if src.balance < amount:
                return False                # insufficient funds: no-op
            src.balance -= amount
            dst.balance += amount
            return True

    def balance(self, account_id):
        acc = self._get(account_id)
        with _locked((acc,)):
            return acc.balance

    def total(self):
        with self._reg_lock:
            accounts = list(self._accounts.values())
        with _locked(accounts):             # freeze whole bank for a snapshot
            return sum(a.balance for a in accounts)

    def multi_transfer(self, moves):
        involved = {}
        for src_id, dst_id, amount in moves:
            if amount <= 0 or src_id == dst_id:
                raise ValueError("invalid move")
            involved.setdefault(src_id, self._get(src_id))
            involved.setdefault(dst_id, self._get(dst_id))
        with _locked(involved.values()):
            scratch = {aid: acc.balance for aid, acc in involved.items()}
            for src_id, dst_id, amount in moves:
                if scratch[src_id] < amount:
                    return False
                scratch[src_id] -= amount
                scratch[dst_id] += amount
            for aid, acc in involved.items():
                acc.balance = scratch[aid]
            return True


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    bank = _RefBank()
    n, per = 5, 1000
    for i in range(n):
        bank.open_account(i, per)
    start = bank.total()
    assert start == n * per

    # Storm of bidirectional transfers (includes A->B racing B->A).
    num_threads, per_thread = 8, 2000
    barrier = threading.Barrier(num_threads)

    def worker(seed):
        rng = random.Random(seed)
        barrier.wait()
        for _ in range(per_thread):
            a, b = rng.randrange(n), rng.randrange(n)
            if a == b:
                continue
            bank.transfer(a, b, rng.randint(1, 50))

    ts = [threading.Thread(target=worker, args=(s,)) for s in range(num_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()                    # would hang if lock ordering were wrong

    assert bank.total() == start, "money not conserved"
    for i in range(n):
        assert bank.balance(i) >= 0, f"account {i} negative"

    # Insufficient funds is a rejecting no-op.
    p = _RefBank()
    p.open_account(1, 10)
    p.open_account(2, 0)
    assert p.transfer(1, 2, 100) is False
    assert p.balance(1) == 10 and p.balance(2) == 0
    assert p.transfer(1, 2, 10) is True
    assert p.balance(1) == 0 and p.balance(2) == 10

    # Invalid transfers raise.
    for bad in (lambda: p.transfer(1, 1, 5), lambda: p.transfer(1, 2, 0),
                lambda: p.transfer(1, 2, -1)):
        try:
            bad()
            assert False
        except ValueError:
            pass

    # EXTENSION: atomic multi-account transfer.
    mb = _RefBank()
    for i in range(4):
        mb.open_account(i, 100)
    before = mb.total()
    assert mb.multi_transfer([(0, 1, 30), (1, 2, 30), (2, 3, 30), (3, 0, 30)])
    assert mb.total() == before
    assert all(mb.balance(i) == 100 for i in range(4))
    assert mb.multi_transfer([(0, 1, 30), (0, 2, 90)]) is False  # can't fund
    assert all(mb.balance(i) == 100 for i in range(4))

    # Extension under contention: transfer + multi_transfer racing.
    mix = _RefBank()
    for i in range(6):
        mix.open_account(i, 500)
    mstart = mix.total()
    mbar = threading.Barrier(6)

    def mixed(seed):
        rng = random.Random(seed)
        mbar.wait()
        for _ in range(1000):
            if rng.random() < 0.5:
                a, b = rng.sample(range(6), 2)
                mix.transfer(a, b, rng.randint(1, 20))
            else:
                a, b, c = rng.sample(range(6), 3)
                mix.multi_transfer([(a, b, rng.randint(1, 20)),
                                    (b, c, rng.randint(1, 20))])

    mts = [threading.Thread(target=mixed, args=(s,)) for s in range(6)]
    for t in mts:
        t.start()
    for t in mts:
        t.join()
    assert mix.total() == mstart
    assert all(mix.balance(i) >= 0 for i in range(6))


if __name__ == "__main__":
    tests()
    print("All tests passed.")
