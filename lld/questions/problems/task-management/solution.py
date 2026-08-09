"""Task Management — a status machine per task, a Composite tree for subtasks, a DAG for blockers.

Central abstraction: `TaskComponent`, implemented by a leaf `Task` and a composite `Epic`, so
rollup (progress, effort, assignees) is one recursive call rather than a special case. Around it
sit an explicit transition table, a cycle-checked dependency graph, and an append-only activity log.

Patterns: Composite (Task/Epic), State machine (TaskStatus._LEGAL), Strategy (WorkQueueStrategy for
"what next"), Observer (TaskListener -> ActivityLog, Notifier), Specification (TaskFilter), and an
injected clock so every timestamp in the demo is deterministic.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Callable, Iterable, Iterator

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class TaskError(Exception):
    """Base class for every refusal in this module."""


class UnknownTaskError(TaskError):
    """No task with that id."""


class IllegalTransitionError(TaskError):
    """The status machine does not permit this move."""

    def __init__(self, task_id: str, current: "TaskStatus", target: "TaskStatus") -> None:
        super().__init__(f"{task_id}: cannot move {current.name} -> {target.name}")
        self.task_id = task_id
        self.current = current
        self.target = target


class CircularDependencyError(TaskError):
    """Adding this edge would make the blocker graph cyclic."""


class DependencyNotMetError(TaskError):
    """The task has open blockers and cannot start."""

    def __init__(self, task_id: str, blockers: list[str]) -> None:
        super().__init__(f"{task_id} is blocked by {', '.join(blockers)}")
        self.task_id = task_id
        self.blockers = blockers


class WipLimitExceededError(TaskError):
    """The assignee already has as many in-progress tasks as policy allows."""


class CompositionError(TaskError):
    """An illegal parent/child arrangement: a cycle in the tree, or re-parenting a live subtask."""


# ---------------------------------------------------------------------------
# Closed sets
# ---------------------------------------------------------------------------


class Priority(IntEnum):
    """Ordered on purpose: sorting a backlog is the most common thing anyone does with this."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class TaskStatus(Enum):
    BACKLOG = "BACKLOG"
    TODO = "TODO"
    IN_PROGRESS = "IN_PROGRESS"
    IN_REVIEW = "IN_REVIEW"
    BLOCKED = "BLOCKED"
    DONE = "DONE"
    CANCELLED = "CANCELLED"

    @property
    def is_terminal(self) -> bool:
        return self in (TaskStatus.DONE, TaskStatus.CANCELLED)

    @property
    def is_open(self) -> bool:
        return not self.is_terminal

    def can_move_to(self, target: "TaskStatus") -> bool:
        return target in _LEGAL[self]


# The transition table lives in one place. Every rule about what may follow what is here, so
# reading this block is reading the entire status policy — there is no second copy in the service.
_LEGAL: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.BACKLOG: frozenset({TaskStatus.TODO, TaskStatus.CANCELLED}),
    TaskStatus.TODO: frozenset({TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED,
                                TaskStatus.BACKLOG, TaskStatus.CANCELLED}),
    TaskStatus.IN_PROGRESS: frozenset({TaskStatus.IN_REVIEW, TaskStatus.BLOCKED,
                                       TaskStatus.TODO, TaskStatus.CANCELLED}),
    TaskStatus.IN_REVIEW: frozenset({TaskStatus.DONE, TaskStatus.IN_PROGRESS,
                                     TaskStatus.BLOCKED, TaskStatus.CANCELLED}),
    TaskStatus.BLOCKED: frozenset({TaskStatus.TODO, TaskStatus.IN_PROGRESS, TaskStatus.CANCELLED}),
    TaskStatus.DONE: frozenset({TaskStatus.IN_PROGRESS}),   # reopening a shipped task is real
    TaskStatus.CANCELLED: frozenset({TaskStatus.BACKLOG}),  # so is un-cancelling one
}


# ---------------------------------------------------------------------------
# Activity — the append-only record every ticket system needs
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Activity:
    at: float
    actor: str
    task_id: str
    verb: str
    detail: str

    def __str__(self) -> str:
        return f"[t={self.at:>5.1f}] {self.actor} {self.verb} {self.task_id}: {self.detail}"


class TaskListener(ABC):
    """Observer over everything that happens to a task. Deliberately one method: subscribers that
    care about only one verb filter for themselves, which keeps the interface from growing a method
    per event type."""

    @abstractmethod
    def on_activity(self, activity: Activity) -> None: ...


class ActivityLog(TaskListener):
    """Append-only, and indexed by task so a ticket's history is a lookup rather than a scan."""

    def __init__(self) -> None:
        self._entries: list[Activity] = []
        self._by_task: dict[str, list[Activity]] = {}
        self._lock = threading.Lock()

    def on_activity(self, activity: Activity) -> None:
        with self._lock:
            self._entries.append(activity)
            self._by_task.setdefault(activity.task_id, []).append(activity)

    def all(self) -> list[Activity]:
        with self._lock:
            return list(self._entries)

    def history(self, task_id: str) -> list[Activity]:
        with self._lock:
            return list(self._by_task.get(task_id, ()))

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


class Notifier(TaskListener):
    """Sends only what an assignee would actually want a ping about. Separate from the log because
    'record everything' and 'interrupt a human' are different policies with different owners."""

    INTERESTING = frozenset({"assigned", "blocked", "mentioned", "reopened"})

    def __init__(self) -> None:
        self.outbox: list[tuple[str, str]] = []

    def on_activity(self, activity: Activity) -> None:
        if activity.verb in self.INTERESTING and activity.detail:
            self.outbox.append((activity.task_id, f"{activity.verb}: {activity.detail}"))


# ---------------------------------------------------------------------------
# Composite — the task tree
# ---------------------------------------------------------------------------


class TaskComponent(ABC):
    """A node in the work breakdown. Leaves are `Task`; branches are `Epic`.

    The Composite pays for itself in the three rollup questions — how much work is here, how much
    of it is done, who is involved — because each is one recursive method instead of a type check
    at every call site.
    """

    def __init__(self, task_id: str, title: str) -> None:
        self.id = task_id
        self.title = title
        self.parent: "Epic | None" = None
        self.labels: set[str] = set()

    # -- rollup ------------------------------------------------------------
    @abstractmethod
    def effort(self) -> int:
        """Total estimate in points beneath and including this node."""

    @abstractmethod
    def completed_effort(self) -> int:
        """Points already finished."""

    @abstractmethod
    def status(self) -> TaskStatus: ...

    @abstractmethod
    def walk(self) -> Iterator["TaskComponent"]:
        """Depth-first, this node first."""

    def progress(self) -> float:
        total = self.effort()
        return 1.0 if total == 0 else self.completed_effort() / total

    def leaves(self) -> Iterator["Task"]:
        return (node for node in self.walk() if isinstance(node, Task))

    def path(self) -> str:
        names = [self.id]
        node = self.parent
        while node is not None:
            names.append(node.id)
            node = node.parent
        return "/".join(reversed(names))

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.id!r}, {self.status().name})"


class Task(TaskComponent):
    """The leaf: the thing a person actually does.

    Status is stored, not derived. `transition` is the only mutator and it consults the table, so
    an invalid move is impossible to perform even from inside the module.
    """

    __slots__ = ("id", "title", "parent", "labels", "assignee", "priority",
                 "estimate", "_status", "created_at")

    def __init__(
        self,
        task_id: str,
        title: str,
        *,
        priority: Priority = Priority.MEDIUM,
        estimate: int = 1,
        assignee: str | None = None,
        created_at: float = 0.0,
    ) -> None:
        super().__init__(task_id, title)
        if estimate < 0:
            raise TaskError("estimate cannot be negative")
        self.assignee = assignee
        self.priority = priority
        self.estimate = estimate
        self.created_at = created_at
        self._status = TaskStatus.BACKLOG

    def status(self) -> TaskStatus:
        return self._status

    def transition(self, target: TaskStatus) -> TaskStatus:
        if not self._status.can_move_to(target):
            raise IllegalTransitionError(self.id, self._status, target)
        previous, self._status = self._status, target
        return previous

    def effort(self) -> int:
        return self.estimate

    def completed_effort(self) -> int:
        return self.estimate if self._status is TaskStatus.DONE else 0

    def walk(self) -> Iterator[TaskComponent]:
        yield self


class Epic(TaskComponent):
    """The branch: a container whose status is *derived* from its children.

    Deriving rather than storing is the decision that makes the composite worth having. An epic
    cannot drift out of sync with its subtasks, and "close the epic" stops being an operation
    somebody can forget — it happens when the last child is done.
    """

    def __init__(self, task_id: str, title: str, *, priority: Priority = Priority.MEDIUM) -> None:
        super().__init__(task_id, title)
        self.priority = priority
        self._children: list[TaskComponent] = []

    # -- structure ---------------------------------------------------------
    def add(self, child: TaskComponent) -> TaskComponent:
        if child is self or self._is_descendant_of(child):
            raise CompositionError(f"{child.id} cannot contain its own ancestor {self.id}")
        if child.parent is not None:
            raise CompositionError(f"{child.id} already belongs to {child.parent.id}")
        child.parent = self
        self._children.append(child)
        return child

    def remove(self, child: TaskComponent) -> None:
        self._children.remove(child)
        child.parent = None

    def _is_descendant_of(self, candidate: TaskComponent) -> bool:
        node: TaskComponent | None = self
        while node is not None:
            if node is candidate:
                return True
            node = node.parent
        return False

    @property
    def children(self) -> list[TaskComponent]:
        return list(self._children)

    # -- rollup ------------------------------------------------------------
    def status(self) -> TaskStatus:
        if not self._children:
            return TaskStatus.BACKLOG
        statuses = [c.status() for c in self._children]
        if all(s is TaskStatus.CANCELLED for s in statuses):
            return TaskStatus.CANCELLED
        live = [s for s in statuses if s is not TaskStatus.CANCELLED]
        if all(s is TaskStatus.DONE for s in live):
            return TaskStatus.DONE
        if any(s is TaskStatus.BLOCKED for s in live):
            return TaskStatus.BLOCKED
        if any(s in (TaskStatus.IN_PROGRESS, TaskStatus.IN_REVIEW, TaskStatus.DONE) for s in live):
            return TaskStatus.IN_PROGRESS
        if any(s is TaskStatus.TODO for s in live):
            return TaskStatus.TODO
        return TaskStatus.BACKLOG

    def effort(self) -> int:
        return sum(c.effort() for c in self._children)

    def completed_effort(self) -> int:
        return sum(c.completed_effort() for c in self._children)

    def walk(self) -> Iterator[TaskComponent]:
        yield self
        for child in self._children:
            yield from child.walk()

    def assignees(self) -> set[str]:
        return {t.assignee for t in self.leaves() if t.assignee}


# ---------------------------------------------------------------------------
# Dependencies — a DAG that is kept acyclic on insert
# ---------------------------------------------------------------------------


class DependencyGraph:
    """`a` blocks `b` means b cannot start until a is done.

    Cycles are rejected at insert time with a reachability check. Doing it here rather than
    detecting a cycle later is the only version that is useful: once A blocks B blocks C blocks A
    exists in the data, nothing can start and there is no correct automatic repair.
    """

    def __init__(self) -> None:
        self._blocks: dict[str, set[str]] = {}     # a -> tasks a blocks
        self._blocked_by: dict[str, set[str]] = {}  # b -> tasks blocking b

    def add(self, blocker: str, blocked: str) -> None:
        if blocker == blocked:
            raise CircularDependencyError(f"{blocker} cannot block itself")
        if blocker in self._reachable_from(blocked):
            path = self._path(blocked, blocker)
            raise CircularDependencyError(
                f"{blocker} -> {blocked} closes a cycle: {' -> '.join(path + [blocked])}"
            )
        self._blocks.setdefault(blocker, set()).add(blocked)
        self._blocked_by.setdefault(blocked, set()).add(blocker)

    def remove(self, blocker: str, blocked: str) -> None:
        self._blocks.get(blocker, set()).discard(blocked)
        self._blocked_by.get(blocked, set()).discard(blocker)

    def blockers_of(self, task_id: str) -> set[str]:
        return set(self._blocked_by.get(task_id, ()))

    def blocked_by_of(self, task_id: str) -> set[str]:
        return set(self._blocks.get(task_id, ()))

    def _reachable_from(self, start: str) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for nxt in self._blocks.get(node, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    def _path(self, start: str, target: str) -> list[str]:
        """Reconstruct one blocker path for the error message. A cycle report without the path is
        useless to whoever has to untangle it."""
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        seen = {start}
        while stack:
            node, trail = stack.pop()
            if node == target:
                return trail
            for nxt in sorted(self._blocks.get(node, ())):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append((nxt, trail + [nxt]))
        return [start]

    def topological_order(self, ids: Iterable[str]) -> list[str]:
        """Kahn over the subgraph induced by `ids`. Used to suggest a safe execution order."""
        wanted = set(ids)
        indegree = {i: len(self._blocked_by.get(i, set()) & wanted) for i in wanted}
        ready = sorted(i for i, d in indegree.items() if d == 0)
        order: list[str] = []
        while ready:
            node = ready.pop(0)
            order.append(node)
            for nxt in sorted(self._blocks.get(node, set()) & wanted):
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    ready.append(nxt)
            ready.sort()
        return order


# ---------------------------------------------------------------------------
# Queries — Specification, kept tiny
# ---------------------------------------------------------------------------


class TaskFilter(ABC):
    """A composable predicate over tasks. Two combinators are enough to build any board view."""

    @abstractmethod
    def matches(self, task: "Task") -> bool: ...

    def __and__(self, other: "TaskFilter") -> "TaskFilter":
        return _AndFilter(self, other)

    def __invert__(self) -> "TaskFilter":
        return _NotFilter(self)


class _AndFilter(TaskFilter):
    def __init__(self, left: TaskFilter, right: TaskFilter) -> None:
        self._left, self._right = left, right

    def matches(self, task: "Task") -> bool:
        return self._left.matches(task) and self._right.matches(task)


class _NotFilter(TaskFilter):
    def __init__(self, inner: TaskFilter) -> None:
        self._inner = inner

    def matches(self, task: "Task") -> bool:
        return not self._inner.matches(task)


class ByAssignee(TaskFilter):
    def __init__(self, who: str | None) -> None:
        self.who = who

    def matches(self, task: "Task") -> bool:
        return task.assignee == self.who


class ByLabel(TaskFilter):
    def __init__(self, label: str) -> None:
        self.label = label

    def matches(self, task: "Task") -> bool:
        return self.label in task.labels


class ByStatus(TaskFilter):
    def __init__(self, *statuses: TaskStatus) -> None:
        self.statuses = frozenset(statuses)

    def matches(self, task: "Task") -> bool:
        return task.status() in self.statuses


class ByMinPriority(TaskFilter):
    def __init__(self, floor: Priority) -> None:
        self.floor = floor

    def matches(self, task: "Task") -> bool:
        return task.priority >= self.floor


# ---------------------------------------------------------------------------
# "What should I work on next" — the Strategy seam
# ---------------------------------------------------------------------------


class WorkQueueStrategy(ABC):
    """Orders the startable tasks. Different teams answer this question differently, and the
    answer changes more often than anything else in a tracker — which is exactly the signal that
    it belongs behind an interface rather than in a `sorted(key=...)` somewhere."""

    @abstractmethod
    def order(self, tasks: list["Task"], board: "TaskBoard") -> list["Task"]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class PriorityFirstStrategy(WorkQueueStrategy):
    """Highest priority, then oldest. The default in most trackers, and it starves small work."""

    def order(self, tasks: list["Task"], board: "TaskBoard") -> list["Task"]:
        return sorted(tasks, key=lambda t: (-int(t.priority), t.created_at, t.id))


class ShortestJobFirstStrategy(WorkQueueStrategy):
    """Smallest estimate first. Maximises throughput and tickets closed; ignores importance."""

    def order(self, tasks: list["Task"], board: "TaskBoard") -> list["Task"]:
        return sorted(tasks, key=lambda t: (t.estimate, -int(t.priority), t.id))


class UnblockingFirstStrategy(WorkQueueStrategy):
    """Prefers tasks that free the most other work, then priority.

    This is the one a scheduler would pick and the one humans never do by hand, which is the whole
    argument for making the ordering pluggable: it needs graph information no individual has.
    """

    def order(self, tasks: list["Task"], board: "TaskBoard") -> list["Task"]:
        return sorted(
            tasks,
            key=lambda t: (-board.downstream_count(t.id), -int(t.priority), t.id),
        )


# ---------------------------------------------------------------------------
# The board
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class BoardPolicy:
    """The knobs a team actually turns, in one place."""

    wip_limit: int = 2
    auto_block_on_dependency: bool = True
    require_assignee_to_start: bool = True


class TaskBoard:
    """The service object: owns the registry, the tree roots, the dependency graph and the lock.

    One `RLock` guards everything. That is the right granularity here because the operations that
    matter — starting a task, adding a dependency, completing one and unblocking its dependents —
    span the registry, the graph and several tasks at once, and there is no read volume that would
    justify anything finer.
    """

    def __init__(
        self,
        policy: BoardPolicy | None = None,
        listeners: Iterable[TaskListener] = (),
        clock: Callable[[], float] = lambda: 0.0,
        strategy: WorkQueueStrategy | None = None,
    ) -> None:
        self.policy = policy or BoardPolicy()
        self.graph = DependencyGraph()
        self._nodes: dict[str, TaskComponent] = {}
        self._roots: list[TaskComponent] = []
        self._listeners = list(listeners)
        self._clock = clock
        self._strategy = strategy or PriorityFirstStrategy()
        self._lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- creation ----------------------------------------------------------
    def create_task(
        self,
        title: str,
        *,
        task_id: str | None = None,
        priority: Priority = Priority.MEDIUM,
        estimate: int = 1,
        assignee: str | None = None,
        labels: Iterable[str] = (),
        parent: str | None = None,
        actor: str = "system",
    ) -> Task:
        with self._lock:
            tid = task_id or f"T-{next(self._ids)}"
            task = Task(tid, title, priority=priority, estimate=estimate,
                        assignee=assignee, created_at=self._clock())
            task.labels.update(labels)
            self._attach(task, parent)
            self._emit(actor, tid, "created", f"{title!r} ({priority.name}, {estimate}pt)")
            if assignee:
                self._emit(actor, tid, "assigned", assignee)
            return task

    def create_epic(
        self,
        title: str,
        *,
        task_id: str | None = None,
        priority: Priority = Priority.MEDIUM,
        parent: str | None = None,
        actor: str = "system",
    ) -> Epic:
        with self._lock:
            tid = task_id or f"E-{next(self._ids)}"
            epic = Epic(tid, title, priority=priority)
            self._attach(epic, parent)
            self._emit(actor, tid, "created", f"epic {title!r}")
            return epic

    def _attach(self, node: TaskComponent, parent: str | None) -> None:
        if node.id in self._nodes:
            raise TaskError(f"duplicate task id {node.id!r}")
        self._nodes[node.id] = node
        if parent is None:
            self._roots.append(node)
            return
        container = self.node(parent)
        if not isinstance(container, Epic):
            raise CompositionError(f"{parent} is a leaf task and cannot hold subtasks")
        container.add(node)

    # -- lookup ------------------------------------------------------------
    def node(self, task_id: str) -> TaskComponent:
        try:
            return self._nodes[task_id]
        except KeyError:
            raise UnknownTaskError(f"no task {task_id!r}") from None

    def task(self, task_id: str) -> Task:
        node = self.node(task_id)
        if not isinstance(node, Task):
            raise TaskError(f"{task_id} is an epic; its status is derived from its children")
        return node

    @property
    def roots(self) -> list[TaskComponent]:
        return list(self._roots)

    def all_tasks(self) -> list[Task]:
        return [n for n in self._nodes.values() if isinstance(n, Task)]

    def find(self, spec: TaskFilter) -> list[Task]:
        return [t for t in self.all_tasks() if spec.matches(t)]

    # -- mutation ----------------------------------------------------------
    def assign(self, task_id: str, who: str | None, *, actor: str = "system") -> None:
        with self._lock:
            task = self.task(task_id)
            if who and task.status() is TaskStatus.IN_PROGRESS:
                self._check_wip(who, exclude=task_id)
            previous, task.assignee = task.assignee, who
            self._emit(actor, task_id, "assigned" if who else "unassigned",
                       f"{previous or 'nobody'} -> {who or 'nobody'}")

    def label(self, task_id: str, *labels: str, actor: str = "system") -> None:
        with self._lock:
            node = self.node(task_id)
            node.labels.update(labels)
            self._emit(actor, task_id, "labelled", ", ".join(sorted(labels)))

    def add_dependency(self, blocker: str, blocked: str, *, actor: str = "system") -> None:
        """`blocker` must finish before `blocked` may start."""
        with self._lock:
            self.node(blocker), self.node(blocked)  # existence check, both directions
            self.graph.add(blocker, blocked)
            self._emit(actor, blocked, "blocked", f"waiting on {blocker}")
            if self.policy.auto_block_on_dependency:
                task = self._nodes[blocked]
                if isinstance(task, Task) and task.status() in (TaskStatus.TODO,
                                                                TaskStatus.IN_PROGRESS):
                    if self.open_blockers(blocked):
                        self._force(task, TaskStatus.BLOCKED, actor, "dependency added")

    def transition(self, task_id: str, target: TaskStatus, *, actor: str = "system") -> TaskStatus:
        """The single mutating path for status. Every rule that is not in `_LEGAL` is here, and
        the two are deliberately separated: `_LEGAL` is shape, this is policy."""
        with self._lock:
            task = self.task(task_id)
            if target is TaskStatus.IN_PROGRESS:
                blockers = self.open_blockers(task_id)
                if blockers:
                    raise DependencyNotMetError(task_id, blockers)
                if self.policy.require_assignee_to_start and not task.assignee:
                    raise TaskError(f"{task_id} needs an assignee before it can start")
                if task.assignee:
                    self._check_wip(task.assignee, exclude=task_id)
            previous = task.transition(target)
            verb = "reopened" if previous is TaskStatus.DONE else "moved"
            self._emit(actor, task_id, verb, f"{previous.name} -> {target.name}")
            if target is TaskStatus.DONE:
                self._unblock_dependents(task_id, actor)
            return previous

    def _force(self, task: Task, target: TaskStatus, actor: str, why: str) -> None:
        """Internal transition that bypasses policy but never the legality table."""
        previous = task.transition(target)
        self._emit(actor, task.id, "moved", f"{previous.name} -> {target.name} ({why})")

    def _unblock_dependents(self, task_id: str, actor: str) -> None:
        for dependent in sorted(self.graph.blocked_by_of(task_id)):
            node = self._nodes.get(dependent)
            if isinstance(node, Task) and node.status() is TaskStatus.BLOCKED:
                if not self.open_blockers(dependent):
                    self._force(node, TaskStatus.TODO, actor, f"{task_id} completed")

    def open_blockers(self, task_id: str) -> list[str]:
        return sorted(
            b for b in self.graph.blockers_of(task_id) if self.node(b).status().is_open
        )

    def downstream_count(self, task_id: str) -> int:
        """How many tasks, transitively, are waiting on this one."""
        return len(self.graph._reachable_from(task_id))  # noqa: SLF001 - same module

    def _check_wip(self, who: str, *, exclude: str) -> None:
        active = [
            t for t in self.all_tasks()
            if t.assignee == who and t.status() is TaskStatus.IN_PROGRESS and t.id != exclude
        ]
        if len(active) >= self.policy.wip_limit:
            raise WipLimitExceededError(
                f"{who} already has {len(active)} in progress "
                f"({', '.join(t.id for t in active)}); limit is {self.policy.wip_limit}"
            )

    # -- planning ----------------------------------------------------------
    def startable(self, assignee: str | None = None) -> list[Task]:
        candidates = [
            t for t in self.all_tasks()
            if t.status() in (TaskStatus.TODO, TaskStatus.BACKLOG) and not self.open_blockers(t.id)
        ]
        if assignee is not None:
            candidates = [t for t in candidates if t.assignee in (assignee, None)]
        return candidates

    def next_up(self, assignee: str | None = None,
                strategy: WorkQueueStrategy | None = None) -> list[Task]:
        return (strategy or self._strategy).order(self.startable(assignee), self)

    def suggested_order(self) -> list[str]:
        return self.graph.topological_order(t.id for t in self.all_tasks())

    # -- observers ---------------------------------------------------------
    def _emit(self, actor: str, task_id: str, verb: str, detail: str) -> None:
        activity = Activity(self._clock(), actor, task_id, verb, detail)
        for listener in self._listeners:
            listener.on_activity(activity)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def demo() -> None:
    clock, log, notifier = FakeClock(), ActivityLog(), Notifier()
    board = TaskBoard(BoardPolicy(wip_limit=2), [log, notifier], clock)

    # --- 1. a tree: an epic with subtasks -----------------------------------
    epic = board.create_epic("Checkout revamp", task_id="E-1", priority=Priority.HIGH)
    design = board.create_task("Design new flow", task_id="T-1", parent="E-1",
                               priority=Priority.HIGH, estimate=3, assignee="ana",
                               labels=["design"])
    api = board.create_task("Payments API", task_id="T-2", parent="E-1",
                            priority=Priority.CRITICAL, estimate=8, assignee="ben",
                            labels=["backend", "payments"])
    ui = board.create_task("Checkout UI", task_id="T-3", parent="E-1",
                           priority=Priority.MEDIUM, estimate=5, assignee="ana",
                           labels=["frontend"])
    board.create_task("Update docs", task_id="T-4", priority=Priority.LOW, estimate=1,
                      labels=["docs"])
    assert epic.effort() == 16 and epic.status() is TaskStatus.BACKLOG
    print(f"epic {epic.id} {epic.title!r}: {len(epic.children)} subtasks, {epic.effort()}pt, "
          f"status {epic.status().name} (derived, not stored)")
    print(f"  {ui.path()} -> priority {ui.priority.name}, labels {sorted(ui.labels)}")

    # --- 2. dependencies, with the cycle rejected --------------------------
    board.add_dependency("T-1", "T-2")   # design blocks API
    board.add_dependency("T-2", "T-3")   # API blocks UI
    try:
        board.add_dependency("T-3", "T-1")
        raise AssertionError("a cycle must be rejected at insert time")
    except CircularDependencyError as exc:
        print(f"cycle prevented: {exc}")
    assert board.open_blockers("T-3") == ["T-2"], board.open_blockers("T-3")

    # --- 3. the status machine refuses illegal moves -----------------------
    try:
        board.transition("T-1", TaskStatus.DONE)
        raise AssertionError("BACKLOG -> DONE is not a legal move")
    except IllegalTransitionError as exc:
        print(f"illegal transition: {exc}")

    board.transition("T-1", TaskStatus.TODO)
    board.transition("T-1", TaskStatus.IN_PROGRESS, actor="ana")
    assert design.status() is TaskStatus.IN_PROGRESS
    assert epic.status() is TaskStatus.IN_PROGRESS, "the epic rolls up from its children"
    print(f"T-1 started -> epic now {epic.status().name}, progress {epic.progress():.0%}")

    # --- 4. a blocked task cannot start ------------------------------------
    board.transition("T-2", TaskStatus.TODO)
    try:
        board.transition("T-2", TaskStatus.IN_PROGRESS, actor="ben")
        raise AssertionError("T-2 is blocked by T-1")
    except DependencyNotMetError as exc:
        print(f"dependency enforced: {exc}")

    # --- 5. finishing a blocker unblocks its dependents automatically ------
    board.transition("T-1", TaskStatus.IN_REVIEW, actor="ana")
    board.transition("T-1", TaskStatus.DONE, actor="carl")
    assert not board.open_blockers("T-2")
    board.transition("T-2", TaskStatus.IN_PROGRESS, actor="ben")
    assert api.status() is TaskStatus.IN_PROGRESS
    print(f"T-1 done -> T-2 unblocked and started; epic progress {epic.progress():.0%} "
          f"({epic.completed_effort()}/{epic.effort()}pt)")

    # --- 6. adding a dependency to a live task blocks it -------------------
    board.transition("T-3", TaskStatus.TODO)
    board.add_dependency("T-4", "T-3")            # docs now blocks the UI too
    assert ui.status() is TaskStatus.BLOCKED, ui.status()
    assert board.open_blockers("T-3") == ["T-2", "T-4"]
    print(f"T-3 auto-blocked when a second dependency landed: waiting on "
          f"{board.open_blockers('T-3')}")
    assert epic.status() is TaskStatus.BLOCKED, "one blocked child blocks the epic"

    # --- 7. WIP limits ------------------------------------------------------
    extra = board.create_task("Hotfix cart badge", task_id="T-5", priority=Priority.HIGH,
                              estimate=1, assignee="ben")
    board.transition("T-5", TaskStatus.TODO)
    board.transition("T-5", TaskStatus.IN_PROGRESS, actor="ben")
    sixth = board.create_task("Refactor coupons", task_id="T-6", estimate=5,
                              priority=Priority.HIGH, assignee="ben")
    board.transition("T-6", TaskStatus.TODO)
    try:
        board.transition("T-6", TaskStatus.IN_PROGRESS, actor="ben")
        raise AssertionError("ben is over his WIP limit")
    except WipLimitExceededError as exc:
        print(f"WIP limit: {exc}")
    assert sixth.status() is TaskStatus.TODO

    # --- 8. one queue, three orderings -------------------------------------
    board.transition("T-4", TaskStatus.TODO)
    board.create_task("Analytics events", task_id="T-8", estimate=2, priority=Priority.MEDIUM)
    board.transition("T-8", TaskStatus.TODO)
    queues: dict[str, list[str]] = {}
    print("the same startable set, three orderings:")
    for strategy in (PriorityFirstStrategy(), ShortestJobFirstStrategy(), UnblockingFirstStrategy()):
        queue = board.next_up(strategy=strategy)
        queues[strategy.name] = [t.id for t in queue]
        print(f"  {strategy.name:<26} {[t.id for t in queue]}")
    assert len({tuple(v) for v in queues.values()}) == 3, queues
    assert queues["PriorityFirstStrategy"][0] == "T-6", "HIGH beats everything"
    assert queues["ShortestJobFirstStrategy"][0] == "T-4", "1pt beats everything"
    assert queues["UnblockingFirstStrategy"][0] == "T-4", \
        "T-4 unblocks the most work even though it is the lowest priority"
    print(f"  topological order over the whole blocker DAG: {board.suggested_order()}")

    # --- 9. label and specification queries ---------------------------------
    board.label("T-3", "frontend", "urgent", actor="ana")
    frontend_open = board.find(ByLabel("frontend") & ~ByStatus(TaskStatus.DONE))
    assert [t.id for t in frontend_open] == ["T-3"]
    bens = board.find(ByAssignee("ben") & ByMinPriority(Priority.HIGH))
    print(f"query: open frontend = {[t.id for t in frontend_open]}, "
          f"ben's high+ = {[t.id for t in bens]}")

    # --- 10. composite rollup after the epic completes ---------------------
    board.assign("T-4", "carl", actor="carl")
    board.transition("T-4", TaskStatus.IN_PROGRESS, actor="carl")
    assert ui.status() is TaskStatus.BLOCKED, "still waiting on T-2 as well"
    board.transition("T-4", TaskStatus.IN_REVIEW, actor="carl")
    board.transition("T-4", TaskStatus.DONE, actor="carl")
    board.transition("T-2", TaskStatus.IN_REVIEW, actor="ben")
    board.transition("T-2", TaskStatus.DONE, actor="ben")
    assert ui.status() is TaskStatus.TODO, "both blockers cleared -> back to TODO automatically"
    board.transition("T-3", TaskStatus.IN_PROGRESS, actor="ana")
    board.transition("T-3", TaskStatus.IN_REVIEW, actor="ana")
    board.transition("T-3", TaskStatus.DONE, actor="ana")
    assert epic.status() is TaskStatus.DONE, epic.status()
    assert epic.progress() == 1.0
    print(f"all subtasks closed -> epic {epic.id} is {epic.status().name} without anyone "
          f"closing it, {epic.completed_effort()}/{epic.effort()}pt")

    # --- 11. reopening is legal, and it reopens the epic -------------------
    board.transition("T-3", TaskStatus.IN_PROGRESS, actor="ana")
    assert epic.status() is TaskStatus.IN_PROGRESS
    print(f"T-3 reopened -> epic back to {epic.status().name}, progress {epic.progress():.0%}")

    # --- 12. the audit trail -----------------------------------------------
    history = log.history("T-3")
    assert history[0].verb == "created"
    assert any(a.verb == "reopened" for a in history), [a.verb for a in history]
    print(f"activity log: {len(log)} entries total, {len(history)} on T-3")
    for entry in history[-3:]:
        print(f"  {entry}")
    print(f"notifier sent {len(notifier.outbox)} pings (assignments and blocks only)")
    print(f"epic rollup: {sorted(epic.assignees())} touched {epic.id}, "
          f"{len(list(epic.leaves()))} leaves under it")

    # --- 13. structural guards ---------------------------------------------
    try:
        epic.add(epic)
        raise AssertionError("an epic cannot contain itself")
    except CompositionError as exc:
        print(f"composition guarded: {exc}")
    try:
        board.create_task("Orphan", task_id="T-7", parent="T-1")
        raise AssertionError("a leaf task cannot hold subtasks")
    except CompositionError as exc:
        print(f"composition guarded: {exc}")

    print("all task management invariants hold")


if __name__ == "__main__":
    demo()
