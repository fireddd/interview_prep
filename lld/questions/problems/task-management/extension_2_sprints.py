"""Extension 2 — sprints: a second, time-boxed grouping laid across the existing task tree.

What it adds
------------
`Sprint` (a commitment of leaf tasks with a point capacity and a PLANNING -> ACTIVE -> CLOSED
lifecycle) and `SprintBoard`, which composes a `TaskBoard` and owns sprint membership. Closing a
sprint produces a `SprintReport`: what completed, what carried into the next sprint, what was
dropped back to the backlog, and a *frozen* velocity number.

The interesting part is not the container, it is the four places sprint state collides with
invariants `solution.py` already enforces:

  1. **Epics vs sprints.** An `Epic`'s status is derived from its children, so an epic cannot be
     committed — only leaves can. A sprint is therefore a cross-cutting set over the tree, not a
     second tree. `epic.progress()` and sprint velocity answer different questions and are
     allowed to disagree.
  2. **Dependencies that leave the sprint.** Committing a task whose open blocker is *outside*
     the sprint commits work that provably cannot finish inside it. Default policy refuses;
     `allow_external_blockers=True` permits it and the task is reported `at_risk` instead.
  3. **Rollover is not a status change.** Carrying an unfinished task forward changes only its
     sprint membership. It must not touch `_status` — `IN_REVIEW -> TODO` is not in `_LEGAL`, and
     "the sprint ended" is not a fact about whether code is written. Sprint membership and task
     status are orthogonal axes and stay that way.
  4. **Reopening vs history.** `_LEGAL` permits `DONE -> IN_PROGRESS`. If velocity were derived
     live, reopening a task in September would silently rewrite August's velocity. Velocity is
     therefore snapshotted at close and never recomputed.

Client-contract delta
---------------------
Additive; `solution.py` is imported, never edited.
  * A board used without a `SprintBoard` is completely unchanged — no sprint state exists.
  * New refusals, all subclasses of the existing `TaskError`: `SprintStateError`,
    `SprintCapacityError`, `ExternalBlockerError`, `DoubleCommitError`.
  * New guarantees: a task belongs to at most one non-closed sprint; committed points never
    exceed capacity; a closed sprint is immutable, including its velocity.
  * `SprintBoard` emits `Activity` records through the same `TaskListener` interface, so an
    existing `ActivityLog` picks up sprint events with no changes to either side.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable

from solution import (
    Activity,
    ActivityLog,
    BoardPolicy,
    Epic,
    FakeClock,
    Priority,
    Task,
    TaskBoard,
    TaskError,
    TaskListener,
    TaskStatus,
)

# ---------------------------------------------------------------------------
# Refusals — every one of them a TaskError, so existing handlers still work
# ---------------------------------------------------------------------------


class SprintError(TaskError):
    """Base class for sprint refusals."""


class SprintStateError(SprintError):
    """The sprint lifecycle does not permit this operation."""


class SprintCapacityError(SprintError):
    """Committing this task would overrun the sprint's point capacity."""


class ExternalBlockerError(SprintError):
    """The task is blocked by work that is not in this sprint, so it cannot finish inside it."""

    def __init__(self, task_id: str, sprint_id: str, blockers: list[str]) -> None:
        super().__init__(
            f"{task_id} cannot land in {sprint_id}: blocked by {', '.join(blockers)} "
            f"which {'is' if len(blockers) == 1 else 'are'} outside the sprint"
        )
        self.task_id = task_id
        self.sprint_id = sprint_id
        self.blockers = blockers


class DoubleCommitError(SprintError):
    """The task is already committed to another open sprint."""


# ---------------------------------------------------------------------------
# The sprint
# ---------------------------------------------------------------------------


class SprintState(Enum):
    PLANNING = "PLANNING"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


_SPRINT_LEGAL: dict[SprintState, frozenset[SprintState]] = {
    SprintState.PLANNING: frozenset({SprintState.ACTIVE, SprintState.CLOSED}),
    SprintState.ACTIVE: frozenset({SprintState.CLOSED}),
    SprintState.CLOSED: frozenset(),  # closed is terminal: history does not reopen
}


@dataclass(slots=True)
class Sprint:
    """A commitment, not a container. It holds ids; the tasks themselves live in the board.

    `velocity` is None until close and then frozen forever — see the module docstring.
    """

    id: str
    name: str
    capacity: int
    state: SprintState = SprintState.PLANNING
    committed: list[str] = field(default_factory=list)
    velocity: int | None = None
    committed_points_at_close: int | None = None
    closed_at: float | None = None

    @property
    def is_open(self) -> bool:
        return self.state is not SprintState.CLOSED


@dataclass(frozen=True, slots=True)
class SprintReport:
    """What a close actually did. Every list is sorted, so the report is comparable."""

    sprint_id: str
    committed_points: int
    velocity: int
    completed: list[str]
    cancelled: list[str]
    carried: list[str]
    dropped: list[str]

    def __str__(self) -> str:
        return (
            f"{self.sprint_id}: {self.velocity}/{self.committed_points}pt done, "
            f"completed={self.completed}, carried={self.carried}, dropped={self.dropped}"
        )


@dataclass(slots=True)
class SprintPolicy:
    allow_external_blockers: bool = False
    allow_mid_sprint_scope: bool = True


# ---------------------------------------------------------------------------
# The service: composition over TaskBoard, never a subclass
# ---------------------------------------------------------------------------


class SprintBoard:
    """Owns sprint membership and nothing else. All task facts are read back from the board."""

    def __init__(
        self,
        board: TaskBoard,
        *,
        policy: SprintPolicy | None = None,
        listeners: Iterable[TaskListener] = (),
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self._board = board
        self.policy = policy or SprintPolicy()
        self._sprints: dict[str, Sprint] = {}
        self._membership: dict[str, str] = {}   # task id -> open sprint id
        self._listeners = list(listeners)
        self._clock = clock

    # -- lookup ------------------------------------------------------------
    def sprint(self, sprint_id: str) -> Sprint:
        try:
            return self._sprints[sprint_id]
        except KeyError:
            raise SprintError(f"no sprint {sprint_id!r}") from None

    def sprint_of(self, task_id: str) -> str | None:
        """The open sprint a task is committed to, if any. Closed sprints are history and are
        deliberately not reported here — a task carried forward has exactly one current sprint."""
        return self._membership.get(task_id)

    def committed_points(self, sprint_id: str) -> int:
        sprint = self.sprint(sprint_id)
        return sum(self._board.task(t).estimate for t in sprint.committed)

    def remaining_capacity(self, sprint_id: str) -> int:
        return self.sprint(sprint_id).capacity - self.committed_points(sprint_id)

    # -- lifecycle ---------------------------------------------------------
    def create_sprint(self, sprint_id: str, name: str, *, capacity: int,
                      actor: str = "system") -> Sprint:
        if sprint_id in self._sprints:
            raise SprintError(f"duplicate sprint id {sprint_id!r}")
        if capacity <= 0:
            raise SprintError("a sprint needs positive capacity")
        sprint = Sprint(sprint_id, name, capacity)
        self._sprints[sprint_id] = sprint
        self._emit(actor, sprint_id, "sprint_created", f"{name!r} cap {capacity}pt")
        return sprint

    def _move(self, sprint: Sprint, target: SprintState, actor: str) -> None:
        if target not in _SPRINT_LEGAL[sprint.state]:
            raise SprintStateError(
                f"{sprint.id}: cannot move {sprint.state.name} -> {target.name}"
            )
        previous, sprint.state = sprint.state, target
        self._emit(actor, sprint.id, "sprint_moved", f"{previous.name} -> {target.name}")

    def start(self, sprint_id: str, *, actor: str = "system") -> None:
        self._move(self.sprint(sprint_id), SprintState.ACTIVE, actor)

    # -- membership --------------------------------------------------------
    def commit(self, sprint_id: str, task_id: str, *, actor: str = "system") -> None:
        sprint = self.sprint(sprint_id)
        if not sprint.is_open:
            raise SprintStateError(f"{sprint_id} is closed; its contents are history")
        if sprint.state is SprintState.ACTIVE and not self.policy.allow_mid_sprint_scope:
            raise SprintStateError(f"{sprint_id} is active; mid-sprint scope changes are off")

        node = self._board.node(task_id)
        if isinstance(node, Epic):
            raise SprintError(
                f"{task_id} is an epic; its status is derived, so it cannot be committed. "
                f"Commit its leaves instead."
            )
        task: Task = self._board.task(task_id)

        existing = self._membership.get(task_id)
        if existing == sprint_id:
            return                                    # idempotent, not an error
        if existing is not None:
            raise DoubleCommitError(f"{task_id} is already committed to {existing}")
        if task.status().is_terminal:
            raise SprintError(f"{task_id} is {task.status().name}; there is nothing to commit")

        if task.estimate > self.remaining_capacity(sprint_id):
            raise SprintCapacityError(
                f"{task_id} needs {task.estimate}pt but {sprint_id} has "
                f"{self.remaining_capacity(sprint_id)}pt of {sprint.capacity}pt left"
            )

        outside = self._external_blockers(sprint, task_id)
        if outside and not self.policy.allow_external_blockers:
            raise ExternalBlockerError(task_id, sprint_id, outside)

        sprint.committed.append(task_id)
        self._membership[task_id] = sprint_id
        detail = f"{task_id} ({task.estimate}pt) -> {sprint_id}"
        if sprint.state is SprintState.ACTIVE:
            detail += " [mid-sprint scope]"
        self._emit(actor, task_id, "committed", detail)

    def uncommit(self, sprint_id: str, task_id: str, *, actor: str = "system") -> None:
        sprint = self.sprint(sprint_id)
        if not sprint.is_open:
            raise SprintStateError(f"{sprint_id} is closed; its contents are history")
        if task_id not in sprint.committed:
            raise SprintError(f"{task_id} is not committed to {sprint_id}")
        sprint.committed.remove(task_id)
        self._membership.pop(task_id, None)
        self._emit(actor, task_id, "uncommitted", f"pulled out of {sprint_id}")

    def _external_blockers(self, sprint: Sprint, task_id: str) -> list[str]:
        """Open blockers that are not themselves in this sprint. A blocker inside the sprint is
        fine — the sprint contains its own critical path."""
        inside = set(sprint.committed) | {task_id}
        return [b for b in self._board.open_blockers(task_id) if b not in inside]

    def at_risk(self, sprint_id: str) -> list[str]:
        """Committed tasks that still wait on work outside the sprint. This is the number a
        standup should look at, and it is the reason the external-blocker rule is a policy knob
        rather than a hard law: sometimes you commit anyway, but never by accident."""
        sprint = self.sprint(sprint_id)
        return sorted(t for t in sprint.committed if self._external_blockers(sprint, t))

    # -- close -------------------------------------------------------------
    def close(self, sprint_id: str, *, into: str | None = None,
              actor: str = "system") -> SprintReport:
        """Close the sprint and settle every committed task.

        DONE stays and counts. CANCELLED stays and does not count. Everything still open is
        carried into `into` (highest priority first, until capacity runs out) or dropped back to
        the backlog pool. Neither carrying nor dropping touches task status.
        """
        sprint = self.sprint(sprint_id)
        if not sprint.is_open:
            raise SprintStateError(f"{sprint_id} is already closed")
        if into is not None:
            target = self.sprint(into)
            if target.id == sprint_id:
                raise SprintError("a sprint cannot roll over into itself")
            if target.state is not SprintState.PLANNING:
                raise SprintStateError(
                    f"cannot roll over into {into}: it is {target.state.name}, "
                    f"and only a sprint still in planning can absorb carry-over"
                )

        completed, cancelled, open_tasks = [], [], []
        for tid in sprint.committed:
            status = self._board.task(tid).status()
            if status is TaskStatus.DONE:
                completed.append(tid)
            elif status is TaskStatus.CANCELLED:
                cancelled.append(tid)
            else:
                open_tasks.append(tid)

        velocity = sum(self._board.task(t).estimate for t in completed)
        committed_points = self.committed_points(sprint_id)

        # Membership is released first: carry-over is a *new* commitment to the next sprint and
        # must go through the same capacity check as anything else.
        for tid in sprint.committed:
            self._membership.pop(tid, None)

        carried, dropped = [], []
        ordered = sorted(
            open_tasks,
            key=lambda t: (-int(self._board.task(t).priority), self._board.task(t).id),
        )
        for tid in ordered:
            if into is None:
                dropped.append(tid)
                continue
            try:
                self.commit(into, tid, actor=actor)
            except (SprintCapacityError, ExternalBlockerError):
                dropped.append(tid)
            else:
                carried.append(tid)

        sprint.velocity = velocity
        sprint.committed_points_at_close = committed_points
        sprint.closed_at = self._clock()
        self._move(sprint, SprintState.CLOSED, actor)

        report = SprintReport(
            sprint_id=sprint_id,
            committed_points=committed_points,
            velocity=velocity,
            completed=sorted(completed),
            cancelled=sorted(cancelled),
            carried=sorted(carried),
            dropped=sorted(dropped),
        )
        self._emit(actor, sprint_id, "sprint_closed", str(report))
        return report

    def live_velocity(self, sprint_id: str) -> int:
        """What velocity *would* be if recomputed now. Exists only to make the point that it can
        drift from the recorded number once a shipped task is reopened."""
        sprint = self.sprint(sprint_id)
        return sum(
            self._board.task(t).estimate
            for t in sprint.committed
            if self._board.task(t).status() is TaskStatus.DONE
        )

    # -- observers ---------------------------------------------------------
    def _emit(self, actor: str, subject: str, verb: str, detail: str) -> None:
        activity = Activity(self._clock(), actor, subject, verb, detail)
        for listener in self._listeners:
            listener.on_activity(activity)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    log = ActivityLog()
    board = TaskBoard(BoardPolicy(wip_limit=3), [log], clock)
    sprints = SprintBoard(board, listeners=[log], clock=clock)

    epic = board.create_epic("Checkout revamp", task_id="E-1", priority=Priority.HIGH)
    board.create_task("Design flow", task_id="T-1", parent="E-1", priority=Priority.HIGH,
                      estimate=3, assignee="ana")
    board.create_task("Payments API", task_id="T-2", parent="E-1", priority=Priority.CRITICAL,
                      estimate=8, assignee="ben")
    board.create_task("Checkout UI", task_id="T-3", parent="E-1", priority=Priority.MEDIUM,
                      estimate=5, assignee="ana")
    board.create_task("Update docs", task_id="T-4", priority=Priority.LOW, estimate=2,
                      assignee="carl")
    board.create_task("Analytics", task_id="T-5", priority=Priority.MEDIUM, estimate=3,
                      assignee="carl")
    board.add_dependency("T-1", "T-2")     # design blocks API
    board.add_dependency("T-2", "T-3")     # API blocks UI
    for tid in ("T-1", "T-2", "T-3", "T-4", "T-5"):
        if board.task(tid).status() is TaskStatus.BACKLOG:
            board.transition(tid, TaskStatus.TODO)

    s1 = sprints.create_sprint("S-1", "Sprint 1", capacity=13)
    sprints.create_sprint("S-2", "Sprint 2", capacity=10)

    # --- 1. an epic is not committable: sprints cut across the tree ---------
    try:
        sprints.commit("S-1", "E-1")
        raise AssertionError("an epic's status is derived; it cannot be committed")
    except SprintError as exc:
        print(f"refused: {exc}")
    assert epic.status() is TaskStatus.TODO

    # --- 2. a blocker outside the sprint is refused by default -------------
    try:
        sprints.commit("S-1", "T-2")
        raise AssertionError("T-2 waits on T-1, which is not in S-1 yet")
    except ExternalBlockerError as exc:
        assert exc.blockers == ["T-1"], exc.blockers
        print(f"refused: {exc}")

    sprints.commit("S-1", "T-1", actor="ana")
    sprints.commit("S-1", "T-2", actor="ana")   # now the blocker is inside; allowed
    assert sprints.committed_points("S-1") == 11
    assert sprints.at_risk("S-1") == [], sprints.at_risk("S-1")
    print(f"S-1 committed {s1.committed} = {sprints.committed_points('S-1')}pt "
          f"of {s1.capacity}pt, at_risk={sprints.at_risk('S-1')}")

    # --- 3. capacity is a hard edge ----------------------------------------
    assert sprints.remaining_capacity("S-1") == 2
    try:
        sprints.commit("S-1", "T-5")            # 3pt into 2pt
        raise AssertionError("capacity must refuse")
    except SprintCapacityError as exc:
        print(f"refused: {exc}")
    sprints.commit("S-1", "T-4", actor="carl")  # 2pt fits exactly
    assert sprints.remaining_capacity("S-1") == 0
    assert sprints.sprint_of("T-4") == "S-1"

    # --- 4. one open sprint per task ---------------------------------------
    try:
        sprints.commit("S-2", "T-4")
        raise AssertionError("T-4 is already in S-1")
    except DoubleCommitError as exc:
        print(f"refused: {exc}")
    sprints.commit("S-1", "T-4")                 # re-committing where it already is: a no-op
    assert s1.committed.count("T-4") == 1

    sprints.start("S-1", actor="ana")
    assert s1.state is SprintState.ACTIVE

    # --- 5. the work happens; the sprint does not touch the status machine --
    board.transition("T-1", TaskStatus.IN_PROGRESS, actor="ana")
    board.transition("T-1", TaskStatus.IN_REVIEW, actor="ana")
    board.transition("T-1", TaskStatus.DONE, actor="ana")
    assert board.open_blockers("T-2") == [], "finishing T-1 unblocks T-2 as it always did"
    board.transition("T-2", TaskStatus.IN_PROGRESS, actor="ben")
    board.transition("T-2", TaskStatus.IN_REVIEW, actor="ben")   # not finished when time runs out
    board.transition("T-4", TaskStatus.IN_PROGRESS, actor="carl")
    assert epic.progress() == 3 / 16, epic.progress()

    # --- 6. closing: DONE counts, open work carries, status is untouched ----
    report = sprints.close("S-1", into="S-2", actor="ana")
    assert report.velocity == 3, report.velocity
    assert report.committed_points == 13
    assert report.completed == ["T-1"]
    assert report.carried == ["T-2", "T-4"], report.carried
    assert report.dropped == []
    assert board.task("T-2").status() is TaskStatus.IN_REVIEW, \
        "rollover is a membership change, not a status change (IN_REVIEW -> TODO is not legal)"
    assert board.task("T-4").status() is TaskStatus.IN_PROGRESS
    assert sprints.sprint_of("T-2") == "S-2" and sprints.sprint_of("T-1") is None
    assert sprints.committed_points("S-2") == 10 and sprints.remaining_capacity("S-2") == 0
    print(f"closed {report}")
    print(f"  carried work kept its status: T-2 is still "
          f"{board.task('T-2').status().name}, now in {sprints.sprint_of('T-2')}")

    # --- 7. carry-over that does not fit is dropped, loudly ----------------
    sprints.create_sprint("S-3", "Sprint 3", capacity=4)
    sprints.start("S-2", actor="ana")
    board.transition("T-2", TaskStatus.DONE, actor="ben")
    third = sprints.close("S-2", into="S-3", actor="ana")
    assert third.velocity == 8, third.velocity
    assert third.completed == ["T-2"]
    assert third.carried == ["T-4"], third.carried     # 2pt fits in S-3's 4pt
    assert third.dropped == []
    assert sprints.sprint_of("T-4") == "S-3"
    print(f"closed {third}")

    sprints.create_sprint("S-4", "Sprint 4", capacity=1)
    fourth = sprints.close("S-3", into="S-4", actor="ana")
    assert fourth.velocity == 0 and fourth.carried == []
    assert fourth.dropped == ["T-4"], fourth.dropped
    assert sprints.sprint_of("T-4") is None, "dropped work returns to the unplanned pool"
    assert board.task("T-4").status() is TaskStatus.IN_PROGRESS, "still untouched by all of this"
    print(f"closed {fourth}  <- T-4 (2pt) did not fit in S-4 (1pt): dropped, not silently "
          f"stuffed in")

    # --- 8. a closed sprint is history: immutable, and velocity is frozen ---
    try:
        sprints.commit("S-1", "T-5")
        raise AssertionError("a closed sprint cannot take new work")
    except SprintStateError as exc:
        print(f"refused: {exc}")
    try:
        sprints.close("S-1")
        raise AssertionError("closing twice must refuse")
    except SprintStateError as exc:
        print(f"refused: {exc}")

    board.transition("T-1", TaskStatus.IN_PROGRESS, actor="dana")   # legal: DONE -> IN_PROGRESS
    assert board.task("T-1").status() is TaskStatus.IN_PROGRESS
    assert sprints.live_velocity("S-1") == 8, sprints.live_velocity("S-1")
    assert s1.velocity == 3, "the recorded number does not move; August is August"
    print(f"T-1 reopened -> live recompute of S-1 = {sprints.live_velocity('S-1')}pt "
          f"(it lost T-1 and gained T-2, which shipped in a later sprint), recorded velocity "
          f"still {s1.velocity}pt: history is not rewritten")

    # --- 9. the external-blocker rule as a policy knob, not a law ----------
    loose = SprintBoard(board, policy=SprintPolicy(allow_external_blockers=True),
                        listeners=[log], clock=clock)
    loose.create_sprint("X-1", "Optimistic", capacity=20)
    board.add_dependency("T-5", "T-3")             # analytics now blocks the UI
    loose.commit("X-1", "T-3")
    assert loose.at_risk("X-1") == ["T-3"], loose.at_risk("X-1")
    assert board.task("T-3").status() is TaskStatus.BLOCKED
    print(f"with allow_external_blockers=True: X-1 accepts T-3 but reports "
          f"at_risk={loose.at_risk('X-1')} instead of pretending it is fine")

    # --- 10. sprint events land in the board's own activity log ------------
    verbs = [a.verb for a in log.history("S-1")]
    assert verbs[0] == "sprint_created" and "sprint_closed" in verbs, verbs
    assert [a.verb for a in log.history("T-2")].count("committed") == 2, "committed then carried"
    print(f"one ActivityLog holds both worlds: S-1 history = {verbs}")
    print(f"epic rollup is independent of sprints: E-1 progress "
          f"{epic.progress():.0%}, status {epic.status().name}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
