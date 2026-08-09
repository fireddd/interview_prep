"""Extension 1 — due dates and an overdue view, dropped into the existing filter/strategy seams.

What it adds
------------
A `due_at` deadline on a task (stored out-of-band in a `DueDateRegistry`, so `Task.__slots__`
stays untouched), two new `TaskFilter` specifications (`ByDueBefore`, `IsOverdue`) and one new
`WorkQueueStrategy` (`EarliestDueDateStrategy`, the classic EDD scheduling rule, with a
priority tiebreak). Plus `DueDateReport`, a small read-model that buckets the board into
overdue / due-soon / later using the same injected clock the board already uses.

Client-contract delta
---------------------
Purely additive; zero changes to `solution.py`.
  * `TaskBoard`, `Task`, `TaskStatus`, `_LEGAL` and every existing call signature are unchanged.
  * A board with no `DueDateRegistry` behaves exactly as before. Tasks with no due date are
    never overdue, and sort *after* every dated task under `EarliestDueDateStrategy` — an
    undated task is not "due now", it is "unscheduled".
  * `IsOverdue` deliberately treats terminal tasks (DONE / CANCELLED) as not overdue: a shipped
    task cannot be late, and a cancelled one is nobody's problem. Overdue is a property of open
    work only.
  * The clock is injected, exactly as `TaskBoard` injects it, so "overdue" is a pure function of
    (registry, clock) and the demo is deterministic.

Why this is a tier-1 change: the solution already carved out `TaskFilter` and
`WorkQueueStrategy` as extension points. A deadline is a new fact about a task and two new
predicates over it; nothing about the status machine, the tree or the DAG has to move.
"""

from __future__ import annotations

from typing import Callable, Iterable

from solution import (
    ActivityLog,
    BoardPolicy,
    ByAssignee,
    ByMinPriority,
    FakeClock,
    Priority,
    PriorityFirstStrategy,
    Task,
    TaskBoard,
    TaskError,
    TaskFilter,
    TaskStatus,
    WorkQueueStrategy,
)

# ---------------------------------------------------------------------------
# The new fact: a deadline, held beside the task rather than inside it
# ---------------------------------------------------------------------------


class DueDateRegistry:
    """Side table of task id -> deadline.

    Kept out of `Task` on purpose. `Task` has `__slots__`, so bolting a field on would mean
    editing the core; and a deadline is scheduling metadata, not part of what makes a task a
    task. A side table is also the honest model of how this arrives in a real tracker: a custom
    field somebody added later.
    """

    def __init__(self) -> None:
        self._due: dict[str, float] = {}

    def set(self, task_id: str, due_at: float) -> None:
        if due_at < 0:
            raise TaskError("a due date cannot be negative")
        self._due[task_id] = due_at

    def clear(self, task_id: str) -> None:
        self._due.pop(task_id, None)

    def get(self, task_id: str) -> float | None:
        return self._due.get(task_id)

    def dated(self) -> dict[str, float]:
        return dict(self._due)

    def __len__(self) -> int:
        return len(self._due)


# ---------------------------------------------------------------------------
# Two new specifications, slotting into the existing & / ~ combinators
# ---------------------------------------------------------------------------


class ByDueBefore(TaskFilter):
    """Matches tasks with a deadline strictly earlier than `cutoff`. Undated tasks never match."""

    def __init__(self, registry: DueDateRegistry, cutoff: float) -> None:
        self._registry = registry
        self.cutoff = cutoff

    def matches(self, task: Task) -> bool:
        due = self._registry.get(task.id)
        return due is not None and due < self.cutoff


class IsOverdue(TaskFilter):
    """Open, dated, and past its deadline. Terminal tasks are excluded by definition."""

    def __init__(self, registry: DueDateRegistry, clock: Callable[[], float]) -> None:
        self._registry = registry
        self._clock = clock

    def matches(self, task: Task) -> bool:
        if task.status().is_terminal:
            return False
        due = self._registry.get(task.id)
        return due is not None and due < self._clock()


# ---------------------------------------------------------------------------
# One new ordering, slotting into the existing Strategy seam
# ---------------------------------------------------------------------------


class EarliestDueDateStrategy(WorkQueueStrategy):
    """EDD: soonest deadline first, then priority, then id.

    Undated work sorts last via a sentinel of `+inf` rather than being dropped — a queue that
    silently hides unscheduled tasks is how backlogs rot.
    """

    def __init__(self, registry: DueDateRegistry) -> None:
        self._registry = registry

    def order(self, tasks: list[Task], board: TaskBoard) -> list[Task]:
        def key(task: Task) -> tuple[float, int, str]:
            due = self._registry.get(task.id)
            return (float("inf") if due is None else due, -int(task.priority), task.id)

        return sorted(tasks, key=key)


# ---------------------------------------------------------------------------
# A read-model over the two of them
# ---------------------------------------------------------------------------


class DueDateReport:
    """Buckets open work into overdue / due-soon / later. Composition over the board: it holds a
    board, it does not subclass one, and it mutates nothing."""

    def __init__(
        self,
        board: TaskBoard,
        registry: DueDateRegistry,
        clock: Callable[[], float],
        *,
        soon_window: float = 5.0,
    ) -> None:
        self._board = board
        self._registry = registry
        self._clock = clock
        self.soon_window = soon_window

    def _open_dated(self) -> list[tuple[Task, float]]:
        pairs = [
            (t, self._registry.get(t.id))
            for t in self._board.all_tasks()
            if t.status().is_open
        ]
        return sorted(
            ((t, d) for t, d in pairs if d is not None),
            key=lambda pair: (pair[1], pair[0].id),
        )

    def buckets(self) -> dict[str, list[str]]:
        now = self._clock()
        overdue: list[str] = []
        soon: list[str] = []
        later: list[str] = []
        for task, due in self._open_dated():
            if due < now:
                overdue.append(task.id)
            elif due <= now + self.soon_window:
                soon.append(task.id)
            else:
                later.append(task.id)
        return {"overdue": overdue, "soon": soon, "later": later}

    def lateness(self, task_id: str) -> float:
        """How far past the deadline, in clock units. Negative means slack remains."""
        due = self._registry.get(task_id)
        if due is None:
            raise TaskError(f"{task_id} has no due date")
        return self._clock() - due


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FrozenClock:
    """A clock that does not advance unless told to — the board's `FakeClock` ticks on every read,
    which is right for timestamps and wrong for 'what time is it now'."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, delta: float) -> None:
        self.now += delta


def _ids(tasks: Iterable[Task]) -> list[str]:
    return [t.id for t in tasks]


def main() -> None:
    stamp_clock = FakeClock()          # monotonic, for activity timestamps
    wall = FrozenClock(10.0)           # "now", controlled by the demo
    log = ActivityLog()
    board = TaskBoard(BoardPolicy(wip_limit=3), [log], stamp_clock)
    due = DueDateRegistry()

    board.create_task("Ship invoices", task_id="T-1", priority=Priority.MEDIUM,
                      estimate=5, assignee="ana")
    board.create_task("Patch CVE", task_id="T-2", priority=Priority.CRITICAL,
                      estimate=2, assignee="ben")
    board.create_task("Rename columns", task_id="T-3", priority=Priority.HIGH,
                      estimate=3, assignee="ana")
    board.create_task("Someday: rewrite CSS", task_id="T-4", priority=Priority.LOW, estimate=8)
    for tid in ("T-1", "T-2", "T-3", "T-4"):
        board.transition(tid, TaskStatus.TODO)

    due.set("T-1", 8.0)    # already late at now=10
    due.set("T-2", 12.0)   # inside the 5-unit "soon" window
    due.set("T-3", 40.0)   # far out
    # T-4 intentionally undated.
    assert len(due) == 3

    # --- 1. the new specifications compose with the existing combinators ----
    overdue = IsOverdue(due, wall)
    assert _ids(board.find(overdue)) == ["T-1"], _ids(board.find(overdue))
    assert _ids(board.find(ByDueBefore(due, 13.0))) == ["T-1", "T-2"]
    ana_late = board.find(ByAssignee("ana") & overdue)
    assert _ids(ana_late) == ["T-1"]
    not_late_high = board.find(ByMinPriority(Priority.HIGH) & ~overdue)
    assert _ids(not_late_high) == ["T-2", "T-3"], _ids(not_late_high)
    print(f"now={wall.now:.0f}: overdue={_ids(board.find(overdue))}, "
          f"ana's late work={_ids(ana_late)}, high+ and on time={_ids(not_late_high)}")

    # --- 2. the report buckets open work -----------------------------------
    report = DueDateReport(board, due, wall, soon_window=5.0)
    assert report.buckets() == {"overdue": ["T-1"], "soon": ["T-2"], "later": ["T-3"]}
    assert report.lateness("T-1") == 2.0
    assert report.lateness("T-3") == -30.0
    print(f"buckets at now=10: {report.buckets()}, T-1 is {report.lateness('T-1'):.0f} late")

    # --- 3. a new ordering behind the existing strategy seam ----------------
    edd = EarliestDueDateStrategy(due)
    by_priority = _ids(board.next_up(strategy=PriorityFirstStrategy()))
    by_due = _ids(board.next_up(strategy=edd))
    assert by_priority == ["T-2", "T-3", "T-1", "T-4"], by_priority
    assert by_due == ["T-1", "T-2", "T-3", "T-4"], by_due
    assert by_priority != by_due, "the two rules must disagree or the seam proves nothing"
    assert by_due[-1] == "T-4", "undated work sorts last, it is not treated as due now"
    print(f"PriorityFirst -> {by_priority}")
    print(f"EarliestDueDate -> {by_due}  (undated T-4 last, not first)")

    # --- 4. finishing work removes it from 'overdue', it does not linger ----
    board.transition("T-1", TaskStatus.IN_PROGRESS, actor="ana")
    board.transition("T-1", TaskStatus.IN_REVIEW, actor="ana")
    board.transition("T-1", TaskStatus.DONE, actor="ana")
    assert board.task("T-1").status() is TaskStatus.DONE
    assert _ids(board.find(overdue)) == [], "a shipped task cannot be late"
    assert report.buckets()["overdue"] == []
    print(f"T-1 shipped -> overdue={_ids(board.find(overdue))} "
          f"(terminal tasks are excluded by definition)")

    # --- 5. time passing is the only thing that creates new overdue work ----
    wall.advance(20.0)
    assert wall.now == 30.0
    late_now = _ids(board.find(overdue))
    assert late_now == ["T-2"], late_now
    assert report.buckets() == {"overdue": ["T-2"], "soon": [], "later": ["T-3"]}
    assert report.lateness("T-2") == 18.0
    print(f"advanced to now=30 with no board mutation -> overdue={late_now}, "
          f"buckets={report.buckets()}")

    # --- 6. clearing a date is not the same as meeting it -------------------
    due.clear("T-2")
    assert due.get("T-2") is None
    assert _ids(board.find(overdue)) == [], "undated work is unscheduled, never late"
    assert _ids(board.next_up(strategy=edd)) == ["T-3", "T-2", "T-4"], \
        _ids(board.next_up(strategy=edd))
    try:
        report.lateness("T-2")
        raise AssertionError("lateness of an undated task must refuse, not return 0")
    except TaskError as exc:
        print(f"refused: {exc}")

    # --- 7. the core is untouched ------------------------------------------
    assert not hasattr(board.task("T-3"), "due_at"), "the deadline lives in the side table"
    assert len(log) > 0 and log.history("T-1")[0].verb == "created"
    print(f"core untouched: Task has no due field, activity log still records "
          f"{len(log)} entries")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
