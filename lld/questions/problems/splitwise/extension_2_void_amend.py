"""Extension 2 (Senior) — Voiding and amending an expense that is already in the graph.

Somebody typed 455.55 when the hotel was 445.55, and three people have already paid against it.
The product needs an edit button. The ledger needs the log to stay append-only.

The move is the one a ledger makes: never mutate, append the compensating entry. `void_expense`
appends a mirror of the original and applies the inverse to the balance graph; `amend_expense` is a
void plus a replacement, and the interesting requirement is that it is **atomic**. The naive
implementation — call void, then call add_expense — deletes the expense and *then* discovers the
new split does not sum to 100%, leaving the group with neither the old expense nor the new one. So
the replacement is built and validated in full before the void touches a single edge.

Reversing is also not as simple as negating each participant's share, because a multi-payer expense
was attributed across payers by `allocate`. The reversal has to undo *that* attribution, not an
even one, or the edges do not return to where they started. Reusing the same allocator with the
same weights is what makes this exact rather than approximately exact.

Client contract delta:
- `void_expense(expense_id, reason="")` appends a reversing entry and returns it. Each expense can
  be voided at most once; a second attempt raises `AlreadyVoidedError`. Settlements cannot be
  voided — a settlement is a statement that cash moved, and un-saying it is a new settlement in the
  other direction.
- `amend_expense(expense_id, ...)` is void-plus-replace under one lock: either both land or
  neither does. A replacement that fails validation leaves the original *fully intact*, edges and
  all.
- `history()` grows on a void; it never shrinks and never rewrites. `reversal_of(entry_id)` and
  `amended_to(entry_id)` expose the links. (`EntryKind` gains no member — an `Enum` cannot be
  extended — so reversals are `EXPENSE` entries indexed on the side. In a real implementation this
  is an enum member plus a `reverses` field on `Expense`, exactly as the ledger problem does it.)
- **Unchanged and asserted:** `sum(balances().values()) == 0` after every void and every amend.
- **Deliberately not changed:** voiding an expense that has already been settled does not claw the
  settlement back. The graph simply flips — the person who paid is now owed. That is honest: the
  cash really did move, and the contract already says a settlement is a record of fact rather than
  an instruction. Silently deleting the settlement would make the log lie about money that changed
  hands.

    python3 problems/splitwise/extension_2_void_amend.py
"""
from __future__ import annotations

import itertools
from typing import Mapping, Sequence

from solution import (
    EntryKind,
    EqualSplit,
    Expense,
    Group,
    InvalidSplitError,
    Money,
    PercentageSplit,
    ShareSplit,
    SplitError,
    SplitStrategy,
    allocate,
)


class AlreadyVoidedError(SplitError):
    """The entry has already been reversed once."""


class NotVoidableError(SplitError):
    """Settlements and reversals are not themselves voidable."""


class AmendableGroup(Group):
    """Adds compensating-entry void and atomic amend. The log stays append-only."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._reverses: dict[str, str] = {}  # reversal id -> original id
        self._voided: dict[str, str] = {}  # original id -> reversal id
        self._amended: dict[str, str] = {}  # original id -> replacement id

    # -- reads ------------------------------------------------------------
    def reversal_of(self, entry_id: str) -> str | None:
        with self._lock:
            return self._voided.get(entry_id)

    def amended_to(self, entry_id: str) -> str | None:
        with self._lock:
            return self._amended.get(entry_id)

    def _find(self, entry_id: str) -> Expense:
        for entry in self._log:
            if entry.id == entry_id:
                return entry
        raise SplitError(f"no entry {entry_id}")

    # -- the inverse of Group._apply --------------------------------------
    def _unapply(self, expense: Expense) -> None:
        """Undo exactly the edges `_apply` created — including the payer attribution."""
        payer_weights = {who: money.minor for who, money in expense.paid_by.items()}
        for participant, share in expense.owed_by.items():
            if not share.is_positive:
                continue
            for payer, portion in allocate(share, payer_weights).items():
                if portion.is_positive:
                    self._graph.add_debt(payer, participant, portion)  # direction flipped

    def _void_locked(self, original: Expense, reason: str) -> Expense:
        if original.kind is not EntryKind.EXPENSE:
            raise NotVoidableError(f"{original.id} is a {original.kind.value}, not an expense")
        if original.id in self._voided:
            raise AlreadyVoidedError(f"{original.id} was already voided by {self._voided[original.id]}")
        if original.id in self._reverses:
            raise NotVoidableError(f"{original.id} is itself a reversal")
        reversal = Expense(
            f"void_{next(self._ids)}",
            reason or f"reversal of {original.id}: {original.description}",
            original.amount,
            original.paid_by,
            original.owed_by,
            self._clock(),
        )
        self._log.append(reversal)
        self._unapply(original)
        self._voided[original.id] = reversal.id
        self._reverses[reversal.id] = original.id
        return reversal

    # -- writes -----------------------------------------------------------
    def void_expense(self, expense_id: str, reason: str = "") -> Expense:
        with self._lock:
            return self._void_locked(self._find(expense_id), reason)

    def amend_expense(
        self,
        expense_id: str,
        description: str,
        amount: Money,
        paid_by: Mapping[str, Money] | str,
        participants: Sequence[str],
        strategy: SplitStrategy,
    ) -> Expense:
        """Void the original and record the corrected expense, all or nothing."""
        if not amount.is_positive:
            raise InvalidSplitError("an expense must be positive")
        payers = {paid_by: amount} if isinstance(paid_by, str) else dict(paid_by)
        with self._lock:
            original = self._find(expense_id)
            if original.id in self._voided:
                raise AlreadyVoidedError(f"{original.id} was already voided")
            # Build and validate the replacement *first*. Everything below this line is
            # arithmetic that has already succeeded, so the void cannot strand the group.
            self._check_members(list(payers) + list(participants))
            owed = strategy.divide(amount, participants)
            replacement = Expense(
                f"exp_{next(self._ids)}", description, amount, payers, owed, self._clock()
            )

            self._void_locked(original, f"amended by {replacement.id}")
            self._log.append(replacement)
            self._apply(replacement)
            self._amended[original.id] = replacement.id
            return replacement


def main() -> None:
    ticks = itertools.count(1.0)
    everyone = ["alice", "bob", "carol", "dave"]
    group = AmendableGroup("Goa trip", everyone, clock=lambda: next(ticks))

    print("== a multi-payer expense, then its exact reversal ==")
    group.add_expense("dinner", Money(100_00), "alice", everyone, EqualSplit())
    before = group.balances()
    villa = group.add_expense(
        "villa rooms",
        Money(300_00),
        {"dave": Money(200_00), "alice": Money(100_00)},  # attributed proportionally
        everyone,
        ShareSplit({"alice": 3, "bob": 2, "carol": 2, "dave": 1}),
    )
    print("  after the villa: " + ", ".join(f"{w} {m}" for w, m in group.balances().items()))
    reversal = group.void_expense(villa.id, "booked to the wrong trip")
    after = group.balances()
    print(f"  {reversal.id} reverses {villa.id}")
    print("  after the void:  " + ", ".join(f"{w} {m}" for w, m in after.items()))
    assert after == before, (after, before)
    assert sum(m.minor for m in after.values()) == 0
    assert group.reversal_of(villa.id) == reversal.id
    assert len(group.history()) == 3, "the void appended; nothing was deleted"
    assert group._find(villa.id) is villa, "the original entry object is untouched"

    print("\n== a void happens once ==")
    try:
        group.void_expense(villa.id)
        raise AssertionError("expected the second void to be refused")
    except AlreadyVoidedError as exc:
        print(f"  refused: {exc}")
    try:
        group.void_expense(reversal.id)
        raise AssertionError("expected a reversal to be un-voidable")
    except NotVoidableError as exc:
        print(f"  refused: {exc}")

    print("\n== an amend that fails validation leaves the original intact ==")
    hotel = group.add_expense(
        "hotel",
        Money(455_55),
        "carol",
        everyone,
        PercentageSplit({w: 2_500 for w in everyone}),
    )
    snapshot = group.balances()
    entries_before = len(group.history())
    try:
        group.amend_expense(
            hotel.id,
            "hotel",
            Money(445_55),
            "carol",
            everyone,
            PercentageSplit({w: 2_250 for w in everyone}),  # sums to 90%
        )
        raise AssertionError("expected the bad split to be refused")
    except InvalidSplitError as exc:
        print(f"  refused: {exc}")
    assert group.balances() == snapshot, "the void must not have happened"
    assert len(group.history()) == entries_before, "nothing was appended"
    assert group.reversal_of(hotel.id) is None, "the original is still live"

    print("\n== the amend that does work ==")
    fixed = group.amend_expense(
        hotel.id, "hotel (corrected)", Money(445_55), "carol", everyone,
        PercentageSplit({w: 2_500 for w in everyone}),
    )
    assert group.reversal_of(hotel.id) is not None and group.amended_to(hotel.id) == fixed.id
    # Carol fronted 10.00 less than before — but she is also a participant, so her own 25% share
    # of that 10.00 shrank with it. Her claim on the group therefore falls by 10.00 - 2.50 = 7.50,
    # not by the full correction. Getting this wrong is the classic amend bug: refunding the payer
    # the whole delta and quietly leaving the group 2.50 out of balance.
    assert group.balances()["carol"] == snapshot["carol"] - Money(7_50), group.balances()["carol"]
    assert group.balances()["dave"] == snapshot["dave"] + Money(2_50), group.balances()["dave"]
    assert sum(m.minor for m in group.balances().values()) == 0
    assert len(group.history()) == entries_before + 2, "one void plus one replacement"
    print(f"  {hotel.id} -> {fixed.id}; carol now {group.balances()['carol']}")
    print(f"  history is {len(group.history())} entries and has never shrunk")

    print("\n== voiding after a settlement flips the debt rather than erasing the cash ==")
    dave_pre_cab = group.balances().get("dave", Money(0))
    cab = group.add_expense("cab", Money(60_00), "bob", ["bob", "dave"], EqualSplit())
    owed_by_dave = Money(30_00)
    dave_before = group.balances().get("dave", Money(0))
    assert dave_before == dave_pre_cab - owed_by_dave, "the cab put dave 30.00 in the hole"
    group.settle("dave", "bob", owed_by_dave)  # dave really did hand over the cash
    dave_settled = group.balances().get("dave", Money(0))
    assert dave_settled == dave_before + owed_by_dave
    group.void_expense(cab.id, "bob was reimbursed by the office")
    dave_after = group.balances().get("dave", Money(0))
    print(f"  dave: {dave_before} -> paid 30.00 -> {dave_settled} -> void -> {dave_after}")
    assert dave_after == dave_settled + owed_by_dave, "the void gives dave back a claim, not the cash"
    # Net effect of cab + settlement + void: dave is up exactly the cash he handed over, which is
    # now a claim on bob rather than a refund. The reversal undid the debt, not the payment.
    assert dave_after == dave_pre_cab + owed_by_dave, (dave_after, dave_pre_cab)
    assert sum(m.minor for m in group.balances().values()) == 0, "still zero sum"
    print("  the settlement stands; the void creates a debt in the other direction")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
