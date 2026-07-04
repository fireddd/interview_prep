"""
Exercise — Day 16b: Optimistic vs Pessimistic Concurrency Control

Asked (in various forms) at: DE Shaw, Uber, Amazon, Stripe, Google.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the optimistic version-column pattern and the strategy decision:
  1. cas_update(table, acct, expected_version, new_balance) -> bool
     Optimistic compare-and-swap on an in-memory "table"
     {acct: {"balance": int, "version": int}}. Apply ONLY if the row's version
     equals expected_version; on success set the balance and bump version by 1.
     Return True if applied, False on version mismatch (a conflict).
  2. deposit_with_retry(table, acct, amount, interfere=None, max_retries=5) -> int
     Full optimistic loop: read (balance, version) -> compute -> cas_update ->
     on conflict re-read and retry. `interfere` (optional callable) fires once,
     right after the first read, to force a conflict. Return the retry count
     (0 = succeeded first try).
  3. pick_strategy(contention, can_hold_txn, retry_expensive) -> "optimistic"/"pessimistic"
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What anomaly do optimistic and pessimistic locking both prevent?
Q2. How does the optimistic version-column pattern DETECT a conflict?
Q3. What does `SELECT ... FOR UPDATE` do, and what's its cost?
Q4. Give two situations where optimistic is the better choice.
Q5. Why does optimistic degrade under high contention?

--- ANSWERS ---
A1. The LOST UPDATE: two read-modify-write transactions race on one row and one
    silently overwrites the other's change.
A2. It remembers the version it read and writes `UPDATE ... WHERE id=? AND
    version=?`; if 0 rows are affected, someone else committed first -> conflict
    -> re-read and retry.
A3. Takes an exclusive row lock so other writers BLOCK until you commit; it
    prevents the conflict but holds locks (less concurrency, deadlock risk, and
    you must keep a transaction open across the critical section).
A4. Rare conflicts (web/REST CRUD), and stateless request/response services that
    can't hold a DB transaction across user think-time.
A5. Conflicts become common, so writers keep losing the CAS and retrying — wasted
    work, and retries can pile up / starve.

=============================================================================
YOUR TASK — implement the three functions below.
=============================================================================
"""

from __future__ import annotations


def cas_update(table: dict, acct: int, expected_version: int,
               new_balance: int) -> bool:
    # TODO(you)
    raise NotImplementedError


def deposit_with_retry(table: dict, acct: int, amount: int,
                       interfere=None, max_retries: int = 5) -> int:
    # TODO(you)
    raise NotImplementedError


def pick_strategy(contention: str, can_hold_txn: bool,
                  retry_expensive: bool) -> str:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_cas_update(table, acct, expected_version, new_balance):
    row = table[acct]
    if row["version"] != expected_version:
        return False                       # conflict: version moved
    row["balance"] = new_balance
    row["version"] += 1
    return True


def _ref_deposit_with_retry(table, acct, amount, interfere=None, max_retries=5):
    fired = False
    for attempt in range(max_retries):
        row = table[acct]
        balance, version = row["balance"], row["version"]
        if interfere is not None and not fired:
            interfere()                    # a concurrent committer sneaks in
            fired = True
        if _ref_cas_update(table, acct, version, balance + amount):
            return attempt
    raise RuntimeError("optimistic write kept losing — contention too high")


def _ref_pick_strategy(contention, can_hold_txn, retry_expensive):
    # High contention or expensive retries -> pessimistic; else optimistic.
    # (A stateless service that CANNOT hold a txn pushes toward optimistic.)
    if contention == "high" or retry_expensive:
        return "pessimistic"
    return "optimistic"


# =============================================================================
# TESTS
# =============================================================================

def _tbl():
    return {1: {"balance": 100, "version": 0}}


def _run(cas_fn, retry_fn, pick_fn) -> None:
    # CAS succeeds on matching version, fails on stale version.
    t = _tbl()
    assert cas_fn(t, 1, 0, 150) is True and t[1] == {"balance": 150, "version": 1}
    assert cas_fn(t, 1, 0, 999) is False            # version now 1, expected 0
    assert t[1]["balance"] == 150                    # unchanged on conflict

    # Retry loop: an interferer commits +50 after our first read -> exactly 1 retry.
    t = _tbl()
    def interfere():
        r = t[1]; _ref_cas_update(t, 1, r["version"], r["balance"] + 50)
    retries = retry_fn(t, 1, 50, interfere=interfere)
    assert retries == 1 and t[1]["balance"] == 200   # both +50 applied, none lost
    assert t[1]["version"] == 2

    # No interference -> succeeds first try.
    t = _tbl()
    assert retry_fn(t, 1, 50) == 0 and t[1]["balance"] == 150

    # Strategy decision.
    assert pick_fn("low", can_hold_txn=False, retry_expensive=False) == "optimistic"
    assert pick_fn("high", can_hold_txn=True, retry_expensive=False) == "pessimistic"
    assert pick_fn("low", can_hold_txn=True, retry_expensive=True) == "pessimistic"


def tests() -> None:
    _run(_ref_cas_update, _ref_deposit_with_retry, _ref_pick_strategy)
    try:
        _run(cas_update, deposit_with_retry, pick_strategy)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
