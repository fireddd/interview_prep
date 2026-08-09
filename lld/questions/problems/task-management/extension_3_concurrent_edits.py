"""Extension 3 — several people edit one board at once: which conflicts we resolve, which we surface.

What it adds
------------
`CollaborativeBoard`, a façade over `TaskBoard` that gives every task a version, accepts `Edit`
commands stamped with the version the client last *read*, and classifies the result into five
outcomes: APPLIED, CONVERGED, MERGED, ESCALATED, REFUSED. Everything it cannot resolve without
guessing at human intent lands in a `ConflictInbox` with the losing value preserved verbatim,
where a person picks `KEEP_CURRENT` or `APPLY_MINE`. Deletion becomes archive/restore, because
you cannot merge an edit with something that no longer exists.

The tension
-----------
`TaskBoard` holds one `RLock` and every mutator either succeeds or raises a `TaskError` naming
the rule it broke. That contract is *serializable* — no interleaving corrupts the board — but it
is not *intent-preserving*, because it has no notion of when the caller last looked. Two people
drag the same card from the same column and both calls are individually correct; the second one
silently overwrites the first, and nothing in `_LEGAL`, the DAG or the WIP check notices, because
nothing was violated. Mutual exclusion was never the problem.

Fixing it honestly requires a third outcome that the existing contract cannot express: "your
change was not applied, no rule was broken, and a human has to decide." That is neither the
success path nor a `TaskError`. Expressing it inside `TaskBoard` would mean a `base_version`
parameter on every mutator and a return type every caller must branch on — a tax paid by every
single-user script that has no concurrency at all.

**The resolution**: the core stays a single-writer, exception-based service and the concurrency
contract lives in a façade. `CollaborativeBoard` owns versions, conflicts and archival; it calls
the ordinary `TaskBoard` mutators for every accepted change, so `_LEGAL`, the dependency rules and
the WIP limit still fire — including on a conflict a human resolves as APPLY_MINE, which is
exactly when you most want them to. The admitted cost is two doors into the same board: anyone
who calls `board.transition` directly bypasses the versioning. That is a real weakness and the
right one to accept, because the alternative — versioning every core call — makes the common case
pay for the rare one, and a partial `base_version` sprinkled over some methods would be worse
than either.

What is resolved automatically, and why
---------------------------------------
  * **CONVERGED** — identical intent (both dragged the card to the same column). Nothing is lost
    by treating the second write as a no-op, so nobody is interrupted.
  * **MERGED, disjoint fields** — one changed the assignee, the other a label, both from the same
    stale read. There is no contention; both survive.
  * **MERGED, commutative field** — labels are a grow-only set, so union is order-independent.
    Note the core already chose this: `TaskBoard.label()` adds and never removes.
  * **ESCALATED, same field / different values** — status, assignee, title. First writer wins the
    board; the late value is quarantined intact, never discarded. Text is not three-way merged:
    guessing at prose is how you produce a sentence neither author wrote.
  * **ESCALATED, edit vs archive, in both orders** — no merge exists between "this is gone" and
    "here is my new title for it", so both directions surface.
  * **REFUSED** — the change was current, but the board's own rules rejected it. Not a conflict;
    a `TaskError`, reported as one.

Client-contract delta
---------------------
  * `solution.py` is imported, never edited. A `TaskBoard` used directly is unchanged.
  * New vocabulary: `Edit`, `Outcome`, `OutcomeKind`, `Conflict`, `ConflictInbox`, `Snapshot`.
  * `submit()` returns an `Outcome` instead of raising for a lost write — but still surfaces
    genuine rule violations as `REFUSED` carrying the original `TaskError` message.
  * Deletion is archival: `archive()` / `restore()`. There is no hard delete, on purpose.
  * A task's version increases only when the board actually changed.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable, Iterable

from solution import (
    Activity,
    ActivityLog,
    BoardPolicy,
    FakeClock,
    Priority,
    Task,
    TaskBoard,
    TaskError,
    TaskListener,
    TaskStatus,
    WipLimitExceededError,
)

# ---------------------------------------------------------------------------
# What can be edited, and how each field behaves under concurrency
# ---------------------------------------------------------------------------


class Field(Enum):
    STATUS = "status"
    ASSIGNEE = "assignee"
    TITLE = "title"
    LABELS = "labels"        # grow-only set
    ARCHIVED = "archived"

    @property
    def is_commutative(self) -> bool:
        """True when two concurrent writes can both be kept without asking anyone."""
        return self is Field.LABELS


class OutcomeKind(Enum):
    APPLIED = "APPLIED"        # current write, applied
    CONVERGED = "CONVERGED"    # stale write that asked for what is already true
    MERGED = "MERGED"          # stale write with no contention on its field
    ESCALATED = "ESCALATED"    # stale write that contends; quarantined for a human
    REFUSED = "REFUSED"        # the board's own rules said no


class ConflictKind(Enum):
    FIELD_CONTENTION = "FIELD_CONTENTION"
    EDIT_OF_ARCHIVED = "EDIT_OF_ARCHIVED"
    ARCHIVE_OVER_EDIT = "ARCHIVE_OVER_EDIT"


class Resolution(Enum):
    KEEP_CURRENT = "KEEP_CURRENT"
    APPLY_MINE = "APPLY_MINE"


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What a client read. The version in here is the whole basis of every later decision."""

    task_id: str
    version: int
    status: TaskStatus
    assignee: str | None
    title: str
    labels: frozenset[str]
    archived: bool


@dataclass(frozen=True, slots=True)
class Edit:
    """One intent, stamped with the version its author was looking at."""

    task_id: str
    actor: str
    field: Field
    value: Any
    base_version: int

    def describe(self) -> str:
        return f"{self.actor} set {self.field.value}={_show(self.value)} (from v{self.base_version})"


@dataclass(frozen=True, slots=True)
class Outcome:
    kind: OutcomeKind
    version: int
    detail: str
    conflict_id: str | None = None

    @property
    def accepted(self) -> bool:
        return self.kind in (OutcomeKind.APPLIED, OutcomeKind.MERGED, OutcomeKind.CONVERGED)


@dataclass(frozen=True, slots=True)
class Conflict:
    """A disagreement nobody may resolve on the authors' behalf. Both values are kept."""

    id: str
    kind: ConflictKind
    task_id: str
    field: Field
    base_version: int
    winner_actor: str
    winner_value: Any
    loser_actor: str
    loser_value: Any
    at: float
    resolved_as: Resolution | None = None

    def __str__(self) -> str:
        return (
            f"{self.id} {self.kind.value} on {self.task_id}.{self.field.value} from v"
            f"{self.base_version}: {self.winner_actor} wrote {_show(self.winner_value)}, "
            f"{self.loser_actor} wrote {_show(self.loser_value)} and is waiting"
        )


def _show(value: Any) -> str:
    if isinstance(value, TaskStatus):
        return value.name
    if isinstance(value, (frozenset, set)):
        return "{" + ", ".join(sorted(value)) + "}"
    return repr(value)


@dataclass(slots=True)
class _Journal:
    """Per-task version counter plus what each version changed. Small on purpose: only the last
    writer per field matters for classification, but keeping the entries makes the conflict report
    truthful about who did what."""

    version: int = 0
    entries: list[tuple[int, Field, Any, str]] = field(default_factory=list)

    def record(self, fld: Field, value: Any, actor: str) -> int:
        self.version += 1
        self.entries.append((self.version, fld, value, actor))
        return self.version

    def since(self, base: int) -> list[tuple[int, Field, Any, str]]:
        return [e for e in self.entries if e[0] > base]


# ---------------------------------------------------------------------------
# The inbox
# ---------------------------------------------------------------------------


class ConflictInbox:
    """Where the writes we refuse to guess about wait for a person."""

    def __init__(self) -> None:
        self._conflicts: dict[str, Conflict] = {}
        self._ids = itertools.count(1)

    def open(self) -> list[Conflict]:
        return [c for c in self._conflicts.values() if c.resolved_as is None]

    def get(self, conflict_id: str) -> Conflict:
        try:
            return self._conflicts[conflict_id]
        except KeyError:
            raise TaskError(f"no conflict {conflict_id!r}") from None

    def for_task(self, task_id: str) -> list[Conflict]:
        return [c for c in self.open() if c.task_id == task_id]

    def _add(self, **kwargs: Any) -> Conflict:
        conflict = Conflict(id=f"C-{next(self._ids)}", **kwargs)
        self._conflicts[conflict.id] = conflict
        return conflict

    def _close(self, conflict_id: str, how: Resolution) -> Conflict:
        current = self.get(conflict_id)
        if current.resolved_as is not None:
            raise TaskError(f"{conflict_id} is already resolved as {current.resolved_as.value}")
        closed = replace(current, resolved_as=how)
        self._conflicts[conflict_id] = closed
        return closed

    def __len__(self) -> int:
        return len(self._conflicts)


# ---------------------------------------------------------------------------
# The façade
# ---------------------------------------------------------------------------


class CollaborativeBoard:
    """Versioned, conflict-aware access to a plain `TaskBoard`.

    Composition, not inheritance: the core service keeps its own contract intact and this object
    owns the one it cannot express.
    """

    def __init__(
        self,
        board: TaskBoard,
        *,
        listeners: Iterable[TaskListener] = (),
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self._board = board
        self._journals: dict[str, _Journal] = {}
        self._archived: set[str] = set()
        self._listeners = list(listeners)
        self._clock = clock
        self.inbox = ConflictInbox()

    # -- reads -------------------------------------------------------------
    def _journal(self, task_id: str) -> _Journal:
        self._board.node(task_id)                     # existence check, core's error
        return self._journals.setdefault(task_id, _Journal())

    def read(self, task_id: str) -> Snapshot:
        task: Task = self._board.task(task_id)
        return Snapshot(
            task_id=task_id,
            version=self._journal(task_id).version,
            status=task.status(),
            assignee=task.assignee,
            title=task.title,
            labels=frozenset(task.labels),
            archived=task_id in self._archived,
        )

    def version(self, task_id: str) -> int:
        return self._journal(task_id).version

    def is_archived(self, task_id: str) -> bool:
        return task_id in self._archived

    def visible_tasks(self) -> list[Task]:
        """Archived tasks are hidden from the board view but never destroyed."""
        return [t for t in self._board.all_tasks() if t.id not in self._archived]

    # -- the one write path ------------------------------------------------
    def submit(self, edit: Edit) -> Outcome:
        journal = self._journal(edit.task_id)
        if edit.base_version > journal.version:
            raise TaskError(
                f"{edit.task_id}: base version v{edit.base_version} is ahead of v{journal.version}"
            )

        newer = journal.since(edit.base_version)
        archived = edit.task_id in self._archived

        # -- archival is not mergeable with anything -----------------------
        if archived and edit.field is not Field.ARCHIVED:
            killer = self._last_writer(journal, Field.ARCHIVED)
            conflict = self.inbox._add(
                kind=ConflictKind.EDIT_OF_ARCHIVED, task_id=edit.task_id, field=edit.field,
                base_version=edit.base_version, winner_actor=killer, winner_value=True,
                loser_actor=edit.actor, loser_value=edit.value, at=self._clock(),
            )
            self._emit(edit.actor, edit.task_id, "conflict",
                       f"edit of archived task held: {edit.describe()}")
            return Outcome(OutcomeKind.ESCALATED, journal.version,
                           f"{edit.task_id} was archived by {killer}", conflict.id)

        if edit.field is Field.ARCHIVED and newer:
            other = newer[-1]
            conflict = self.inbox._add(
                kind=ConflictKind.ARCHIVE_OVER_EDIT, task_id=edit.task_id, field=Field.ARCHIVED,
                base_version=edit.base_version, winner_actor=other[3], winner_value=other[2],
                loser_actor=edit.actor, loser_value=True, at=self._clock(),
            )
            self._emit(edit.actor, edit.task_id, "conflict",
                       f"archive over a fresh edit held: {edit.describe()}")
            return Outcome(OutcomeKind.ESCALATED, journal.version,
                           f"{other[3]} edited {edit.task_id} after you last read it",
                           conflict.id)

        # -- current write: the ordinary path ------------------------------
        if not newer:
            return self._apply(edit, journal, OutcomeKind.APPLIED)

        contenders = [e for e in newer if e[1] is edit.field]
        if not contenders:
            return self._apply(edit, journal, OutcomeKind.MERGED)      # disjoint fields
        if edit.field.is_commutative:
            return self._apply(edit, journal, OutcomeKind.MERGED)      # union, order-free
        if self._already_true(edit):
            return Outcome(OutcomeKind.CONVERGED, journal.version,
                           f"{edit.task_id}.{edit.field.value} is already "
                           f"{_show(edit.value)}; nothing to do")

        winner = contenders[-1]
        conflict = self.inbox._add(
            kind=ConflictKind.FIELD_CONTENTION, task_id=edit.task_id, field=edit.field,
            base_version=edit.base_version, winner_actor=winner[3], winner_value=winner[2],
            loser_actor=edit.actor, loser_value=edit.value, at=self._clock(),
        )
        self._emit(edit.actor, edit.task_id, "conflict", str(conflict))
        return Outcome(OutcomeKind.ESCALATED, journal.version,
                       f"{winner[3]} already set {edit.field.value} to {_show(winner[2])}",
                       conflict.id)

    def _already_true(self, edit: Edit) -> bool:
        snap = self.read(edit.task_id)
        return getattr(snap, edit.field.value) == edit.value

    @staticmethod
    def _last_writer(journal: _Journal, fld: Field) -> str:
        for version, entry_field, _value, actor in reversed(journal.entries):
            if entry_field is fld:
                return actor
        return "system"

    def _apply(self, edit: Edit, journal: _Journal, kind: OutcomeKind) -> Outcome:
        """Every accepted change goes through the core's own mutators, so every core rule still
        fires. A rule violation is REFUSED, not a conflict: nobody's work was lost, the move was
        simply illegal."""
        try:
            if edit.field is Field.STATUS:
                self._board.transition(edit.task_id, edit.value, actor=edit.actor)
            elif edit.field is Field.ASSIGNEE:
                self._board.assign(edit.task_id, edit.value, actor=edit.actor)
            elif edit.field is Field.LABELS:
                self._board.label(edit.task_id, *sorted(edit.value), actor=edit.actor)
            elif edit.field is Field.TITLE:
                node = self._board.node(edit.task_id)
                node.title = edit.value
                self._emit(edit.actor, edit.task_id, "retitled", edit.value)
            elif edit.field is Field.ARCHIVED:
                self._archived.add(edit.task_id)
                self._emit(edit.actor, edit.task_id, "archived", "hidden, not destroyed")
        except TaskError as exc:
            return Outcome(OutcomeKind.REFUSED, journal.version, str(exc))

        version = journal.record(edit.field, edit.value, edit.actor)
        return Outcome(kind, version, edit.describe())

    # -- convenience wrappers ---------------------------------------------
    def archive(self, task_id: str, actor: str, base_version: int) -> Outcome:
        return self.submit(Edit(task_id, actor, Field.ARCHIVED, True, base_version))

    def restore(self, task_id: str, actor: str) -> int:
        if task_id not in self._archived:
            raise TaskError(f"{task_id} is not archived")
        self._archived.discard(task_id)
        self._emit(actor, task_id, "restored", "back on the board")
        return self._journal(task_id).record(Field.ARCHIVED, False, actor)

    # -- human resolution --------------------------------------------------
    def resolve(self, conflict_id: str, how: Resolution, *, actor: str = "system") -> Outcome:
        """`KEEP_CURRENT` discards the quarantined value. `APPLY_MINE` replays it against the
        board as it is *now* — which means the status machine, the dependency rules and the WIP
        limit get their say a second time, and may still refuse it."""
        conflict = self.inbox.get(conflict_id)
        if conflict.resolved_as is not None:
            raise TaskError(f"{conflict_id} is already resolved")

        if how is Resolution.KEEP_CURRENT:
            self.inbox._close(conflict_id, how)
            self._emit(actor, conflict.task_id, "resolved",
                       f"{conflict_id}: kept {conflict.winner_actor}'s value, discarded "
                       f"{_show(conflict.loser_value)}")
            return Outcome(OutcomeKind.APPLIED, self.version(conflict.task_id),
                           f"{conflict_id} closed in favour of {conflict.winner_actor}")

        if conflict.kind is ConflictKind.EDIT_OF_ARCHIVED:
            self.restore(conflict.task_id, actor)      # you cannot edit what is not on the board

        replay = Edit(conflict.task_id, conflict.loser_actor, conflict.field,
                      conflict.loser_value, self.version(conflict.task_id))
        outcome = self.submit(replay)
        self.inbox._close(conflict_id, how)
        self._emit(actor, conflict.task_id, "resolved",
                   f"{conflict_id}: replayed {conflict.loser_actor}'s value -> "
                   f"{outcome.kind.value}")
        return outcome

    # -- observers ---------------------------------------------------------
    def _emit(self, actor: str, task_id: str, verb: str, detail: str) -> None:
        activity = Activity(self._clock(), actor, task_id, verb, detail)
        for listener in self._listeners:
            listener.on_activity(activity)


class Client:
    """One person's session: reads snapshots, and every edit it makes is stamped with the version
    that session last saw. This is what makes the demo deterministic — stale reads are the whole
    phenomenon, and they are perfectly reproducible without a single thread."""

    def __init__(self, sync: CollaborativeBoard, actor: str) -> None:
        self._sync = sync
        self.actor = actor
        self._seen: dict[str, int] = {}

    def read(self, task_id: str) -> Snapshot:
        snap = self._sync.read(task_id)
        self._seen[task_id] = snap.version
        return snap

    def edit(self, task_id: str, fld: Field, value: Any) -> Outcome:
        if task_id not in self._seen:
            raise TaskError(f"{self.actor} has not read {task_id} yet")
        return self._sync.submit(Edit(task_id, self.actor, fld, value, self._seen[task_id]))


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock, log = FakeClock(), ActivityLog()
    board = TaskBoard(BoardPolicy(wip_limit=1), [log], clock)
    sync = CollaborativeBoard(board, listeners=[log], clock=clock)

    for tid, title in (("T-1", "Payments API"), ("T-2", "Checkout UI"),
                       ("T-3", "Rate limiter"), ("T-4", "Legacy coupon job"),
                       ("T-5", "Search relevance")):
        board.create_task(title, task_id=tid, priority=Priority.HIGH, estimate=3, assignee="ana")
        board.transition(tid, TaskStatus.TODO)

    ana, ben = Client(sync, "ana"), Client(sync, "ben")

    # --- 1. disjoint fields from the same stale read: both survive ----------
    ana.read("T-1"), ben.read("T-1")
    first = ana.edit("T-1", Field.ASSIGNEE, "ana")
    second = ben.edit("T-1", Field.LABELS, {"urgent"})     # still holding v0
    assert first.kind is OutcomeKind.APPLIED and first.version == 1
    assert second.kind is OutcomeKind.MERGED and second.version == 2, second
    assert board.task("T-1").assignee == "ana"
    assert board.task("T-1").labels == {"urgent"}
    assert sync.inbox.open() == []
    print(f"disjoint fields merged: assignee={board.task('T-1').assignee}, "
          f"labels={sorted(board.task('T-1').labels)}, conflicts={len(sync.inbox.open())}")

    # --- 2. a commutative field: two stale label writes both land ----------
    ana.read("T-1"), ben.read("T-1")
    ana.edit("T-1", Field.LABELS, {"backend"})
    out = ben.edit("T-1", Field.LABELS, {"payments"})
    assert out.kind is OutcomeKind.MERGED
    assert board.task("T-1").labels == {"urgent", "backend", "payments"}, board.task("T-1").labels
    assert sync.inbox.open() == []
    print(f"grow-only labels union without asking anyone: "
          f"{sorted(board.task('T-1').labels)}")

    # --- 3. two people drag the same card to the same column ---------------
    ana.read("T-2"), ben.read("T-2")
    ana.edit("T-2", Field.STATUS, TaskStatus.IN_PROGRESS)
    converged = ben.edit("T-2", Field.STATUS, TaskStatus.IN_PROGRESS)
    assert converged.kind is OutcomeKind.CONVERGED, converged
    assert converged.version == sync.version("T-2"), "a no-op does not bump the version"
    assert board.task("T-2").status() is TaskStatus.IN_PROGRESS
    assert sync.inbox.open() == []
    print(f"same intent -> {converged.kind.value}, nobody interrupted: {converged.detail}")

    # --- 4. two people drag the same card to *different* columns -----------
    ana.read("T-3"), ben.read("T-3")
    ana.edit("T-3", Field.STATUS, TaskStatus.BACKLOG)
    lost = ben.edit("T-3", Field.STATUS, TaskStatus.CANCELLED)
    assert lost.kind is OutcomeKind.ESCALATED, lost
    assert board.task("T-3").status() is TaskStatus.BACKLOG, "first writer keeps the board"
    conflict = sync.inbox.get(lost.conflict_id)
    assert conflict.kind is ConflictKind.FIELD_CONTENTION
    assert conflict.winner_actor == "ana" and conflict.winner_value is TaskStatus.BACKLOG
    assert conflict.loser_actor == "ben" and conflict.loser_value is TaskStatus.CANCELLED
    print(f"escalated instead of last-write-wins: {conflict}")

    # --- 5. a human resolves it, and the core rules still get a vote -------
    outcome = sync.resolve(conflict.id, Resolution.APPLY_MINE, actor="lead")
    assert outcome.kind is OutcomeKind.APPLIED, outcome
    assert board.task("T-3").status() is TaskStatus.CANCELLED
    assert sync.inbox.open() == [], "resolved conflicts leave the inbox"
    assert sync.inbox.get(conflict.id).resolved_as is Resolution.APPLY_MINE
    print(f"resolved APPLY_MINE -> T-3 is {board.task('T-3').status().name}, "
          f"open conflicts {len(sync.inbox.open())}")

    # --- 6. APPLY_MINE is not a bypass: the status machine can still say no -
    board.assign("T-5", "carl", actor="lead")     # keep ana's WIP out of this one
    ana.read("T-5"), ben.read("T-5")
    ana.edit("T-5", Field.STATUS, TaskStatus.IN_PROGRESS)
    stale = ben.edit("T-5", Field.STATUS, TaskStatus.BACKLOG)   # TODO -> BACKLOG was legal at v0
    assert stale.kind is OutcomeKind.ESCALATED
    replayed = sync.resolve(stale.conflict_id, Resolution.APPLY_MINE, actor="lead")
    assert replayed.kind is OutcomeKind.REFUSED, replayed
    assert board.task("T-5").status() is TaskStatus.IN_PROGRESS, "the board did not move"
    print(f"APPLY_MINE replayed against today's board and _LEGAL refused it: "
          f"{replayed.detail}")

    # --- 7. an existing invariant, met through the façade -------------------
    ana.read("T-4")
    refused = ana.edit("T-4", Field.STATUS, TaskStatus.IN_PROGRESS)   # ana is at her WIP limit
    assert refused.kind is OutcomeKind.REFUSED
    assert "limit is 1" in refused.detail, refused.detail
    assert sync.version("T-4") == 0, "a refused write does not bump the version"
    assert len(sync.inbox.open()) == 0, "a rule violation is not a conflict"
    print(f"refused, not escalated: {refused.detail}")
    try:
        board.transition("T-4", TaskStatus.IN_PROGRESS, actor="ana")
        raise AssertionError("the core still raises for direct callers")
    except WipLimitExceededError:
        print("the same rule is still an exception on the core's own door")

    # --- 8. one person edits what another just deleted ---------------------
    ana.read("T-4"), ben.read("T-4")
    archived = ben.edit("T-4", Field.ARCHIVED, True)
    assert archived.kind is OutcomeKind.APPLIED
    assert sync.is_archived("T-4") and "T-4" not in [t.id for t in sync.visible_tasks()]
    assert board.task("T-4").title == "Legacy coupon job", "archive hides, it never destroys"
    orphan = ana.edit("T-4", Field.TITLE, "Coupon expiry backfill (rewritten)")
    assert orphan.kind is OutcomeKind.ESCALATED
    held = sync.inbox.get(orphan.conflict_id)
    assert held.kind is ConflictKind.EDIT_OF_ARCHIVED
    assert held.loser_value == "Coupon expiry backfill (rewritten)", "her text is kept verbatim"
    assert board.task("T-4").title == "Legacy coupon job", "and the board did not change"
    print(f"edit of a deleted card held, not dropped: {held}")

    resolved = sync.resolve(held.id, Resolution.APPLY_MINE, actor="lead")
    assert resolved.accepted, resolved
    assert not sync.is_archived("T-4"), "APPLY_MINE restores first: you cannot edit what is gone"
    assert board.task("T-4").title == "Coupon expiry backfill (rewritten)"
    print(f"resolved by restore+replay: T-4 title is now {board.task('T-4').title!r}, "
          f"archived={sync.is_archived('T-4')}")

    # --- 9. the other order: archiving over someone's fresh edit -----------
    ana.read("T-1"), ben.read("T-1")
    ana.edit("T-1", Field.TITLE, "Payments API v2")
    blocked = ben.edit("T-1", Field.ARCHIVED, True)
    assert blocked.kind is OutcomeKind.ESCALATED
    late = sync.inbox.get(blocked.conflict_id)
    assert late.kind is ConflictKind.ARCHIVE_OVER_EDIT
    assert late.winner_actor == "ana" and late.winner_value == "Payments API v2"
    assert not sync.is_archived("T-1"), "the card stays on the board until a human agrees"
    print(f"archive over a fresh edit held: {late}")
    kept = sync.resolve(late.id, Resolution.KEEP_CURRENT, actor="lead")
    assert kept.kind is OutcomeKind.APPLIED
    assert not sync.is_archived("T-1") and board.task("T-1").title == "Payments API v2"
    assert sync.inbox.open() == []
    print(f"resolved KEEP_CURRENT -> T-1 stays, titled {board.task('T-1').title!r}")

    # --- 10. text is never auto-merged, and the tally --------------------
    ana.read("T-2"), ben.read("T-2")
    ana.edit("T-2", Field.TITLE, "Checkout UI — desktop")
    ben.edit("T-2", Field.TITLE, "Checkout UI (mobile first)")
    prose = sync.inbox.for_task("T-2")
    assert len(prose) == 1 and prose[0].field is Field.TITLE
    assert board.task("T-2").title == "Checkout UI — desktop"
    print(f"two prose edits, zero guessing: {prose[0]}")

    assert len(sync.inbox) == 5, len(sync.inbox)
    assert len(sync.inbox.open()) == 1, sync.inbox.open()
    verbs = [a.verb for a in log.all()]
    assert verbs.count("conflict") == 5 and verbs.count("resolved") == 4, verbs
    print(f"totals: {len(sync.inbox)} conflicts raised, {len(sync.inbox.open())} still open, "
          f"{len(log)} activity entries — every losing write is either replayed, "
          f"explicitly discarded, or still waiting")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
