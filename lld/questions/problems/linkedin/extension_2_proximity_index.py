"""Extension 2 — a versioned proximity index: one consistent walk instead of many racing ones. *(Senior)*

`LinkedInService.search` answers "who matches, ordered by how far away they are" by calling
`degree_of_separation` once per matching member. Each of those calls takes the graph lock on its
own, so the loop as a whole is **not** atomic: an invitation accepted while the loop is running
lands between two rows, and the list that comes back describes no graph that ever existed — one
row computed before the new edge, the next computed after it. Nothing raises. The rows just
disagree.

This extension adds `ProximityIndex`, an observer-fed mirror of the connection graph that is
copy-on-write and versioned:

* every accepted invitation replaces the adjacency mapping rather than mutating it, so a reader
  holding a `Snapshot` keeps walking the graph as it was when the walk began, even while writers
  keep committing;
* one layered BFS from the viewer, bounded to `max_degree`, labels every member in range —
  replacing N independent bidirectional searches with a single walk;
* every result carries the `version` it was computed against, so a caller can say which graph an
  answer belongs to.

Client-contract delta (all additive; `solution.py` is untouched and its `search` still works):
1. `ProximityIndex(service)` must be `subscribe`d **before** the first invitation is accepted, or
   seeded with `resync()` afterwards — the service publishes edge events but never member events,
   which is also why membership must be declared through `register()`.
2. `search_within()` returns a `SearchResult` (version + rows + visit count), not a bare list of
   tuples. `result.rows` holds the same `(member_id, degree)` pairs in the same order.
3. The index assumes edges are only ever added. `ConnectionGraph.disconnect` exists but no service
   method reaches it; if one is ever added it must emit an event, and until then `verify()` is the
   guard that says so out loud.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

from solution import (
    UNREACHABLE,
    ActivityLog,
    ConnectionGraph,
    LinkedInService,
    Position,
)

# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Snapshot:
    """An immutable view of the network at one version.

    `adj` is never mutated after publication — writers build a new mapping — so holding this
    object is a stable read with no lock, no copy of the whole graph, and no risk of a walk
    observing half of somebody else's write.
    """

    version: int
    adj: Mapping[str, frozenset[str]]

    def neighbours(self, member_id: str) -> frozenset[str]:
        return self.adj.get(member_id, frozenset())


@dataclass(frozen=True, slots=True)
class SearchResult:
    version: int
    rows: tuple[tuple[str, int], ...]
    visited: int

    def degree_of(self, member_id: str) -> int:
        for candidate, degree in self.rows:
            if candidate == member_id:
                return degree
        return UNREACHABLE


class IndexDriftError(Exception):
    """The mirror and the real graph disagree — an edge was created behind the event stream."""


# ---------------------------------------------------------------------------
# The index
# ---------------------------------------------------------------------------


class ProximityIndex:
    """Observer-fed, copy-on-write mirror of `service.graph`, plus the bounded-hop search.

    Composition over the service, not a subclass: the index is one of several possible readers,
    and the service is not supposed to know it exists.
    """

    def __init__(self, service: LinkedInService, max_degree: int = 3) -> None:
        self._service = service
        self._max_degree = max_degree
        self._adj: dict[str, frozenset[str]] = {}
        self._version = 0
        self._members: list[str] = []

    # -- membership ---------------------------------------------------------

    def register(self, member_id: str) -> None:
        """Declare a member. `join` emits no event, so this cannot be inferred."""
        if member_id in self._adj:
            return
        self._adj = {**self._adj, member_id: frozenset()}
        self._members.append(member_id)
        self._version += 1

    def register_all(self, member_ids: Iterable[str]) -> None:
        for member_id in member_ids:
            self.register(member_id)

    def resync(self, graph: ConnectionGraph) -> None:
        """Rebuild from the live graph — the escape hatch for an index attached late, and the
        only supported way to recover from drift."""
        rebuilt = {m: graph.neighbours(m) for m in self._members}
        self._adj = rebuilt
        self._version += 1

    # -- writes -------------------------------------------------------------

    def on_event(self, event: str, subject: str, other: str) -> None:
        # ACCEPTED is the *only* event that changes the graph. INVITED, IGNORED and WITHDRAWN
        # move an invitation, not an edge, so the version must not move for them either — a
        # bumped version would invalidate every cached result for nothing.
        if event != "ACCEPTED":
            return
        self._add_edge(subject, other)

    def _add_edge(self, a: str, b: str) -> None:
        """Copy-on-write: publish a new mapping in one assignment.

        The core graph writes both halves of the edge under a lock so no reader sees a one-way
        connection. The same invariant here is bought differently — the two halves are written
        into a mapping nobody can see yet, and the single rebind at the end is what makes them
        visible together.
        """
        updated = dict(self._adj)
        updated[a] = updated.get(a, frozenset()) | {b}
        updated[b] = updated.get(b, frozenset()) | {a}
        self._adj = updated
        self._version += 1

    # -- reads --------------------------------------------------------------

    def snapshot(self) -> Snapshot:
        return Snapshot(self._version, self._adj)

    def verify(self, graph: ConnectionGraph) -> None:
        """Assert the mirror still equals the real graph. Cheap enough to run in tests and after
        any suspicious operation; the point is that drift becomes an exception rather than a
        wrong number in a ranked list."""
        for member_id in self._members:
            mine, theirs = self._adj.get(member_id, frozenset()), graph.neighbours(member_id)
            if mine != theirs:
                raise IndexDriftError(f"{member_id}: index {sorted(mine)} != graph {sorted(theirs)}")

    def degrees_from(self, viewer_id: str, snapshot: Snapshot | None = None) -> tuple[dict[str, int], int]:
        """One layered BFS out to `max_degree`. Returns (member -> degree, nodes visited).

        The core answers each candidate separately with bidirectional BFS, which is the right
        call for a *single* pair. For a search that needs the degree of every match at once,
        those searches redo the same first two layers over and over; walking outward once from
        the viewer pays for the whole result set.
        """
        view = snapshot or self.snapshot()
        degrees: dict[str, int] = {viewer_id: 0}
        frontier = deque([(viewer_id, 0)])
        visited = 1
        while frontier:
            node, depth = frontier.popleft()
            if depth >= self._max_degree:
                continue
            for neighbour in view.neighbours(node):
                if neighbour in degrees:
                    continue
                degrees[neighbour] = depth + 1
                visited += 1
                frontier.append((neighbour, depth + 1))
        return degrees, visited

    def search_within(
        self,
        viewer_id: str,
        *,
        skill: str | None = None,
        company: str | None = None,
        open_to: str | None = None,
        snapshot: Snapshot | None = None,
    ) -> SearchResult:
        """Same ordering contract as `LinkedInService.search` — (degree, member_id) ascending,
        unreachable members omitted — computed against exactly one version of the graph."""
        view = snapshot or self.snapshot()
        degrees, visited = self.degrees_from(viewer_id, view)
        rows: list[tuple[str, int]] = []
        for member_id, degree in degrees.items():
            if member_id == viewer_id:
                continue
            profile = self._service.profile(member_id)
            if skill and skill not in profile.skills:
                continue
            if company and company not in profile.companies:
                continue
            if open_to and open_to not in {p.title for p in profile.positions if p.is_current}:
                continue
            rows.append((member_id, degree))
        rows.sort(key=lambda pair: (pair[1], pair[0]))
        return SearchResult(view.version, tuple(rows), visited)


# ---------------------------------------------------------------------------
# A probe: make the race in `service.search` happen on purpose
# ---------------------------------------------------------------------------


class InterleavingGraph:
    """Wraps a real `ConnectionGraph` and fires a callback before the nth degree query.

    `service.graph` is a public attribute, so swapping in a delegating wrapper turns a timing
    race into a scripted, reproducible one — no threads, no sleeps, no flakiness. Everything
    other than `degree_of_separation` passes straight through.
    """

    def __init__(self, inner: ConnectionGraph, fire_before_call: int, action: Callable[[], None]) -> None:
        self._inner = inner
        self._fire_before_call = fire_before_call
        self._action = action
        self.calls = 0

    def degree_of_separation(self, source: str, target: str, max_degree: int = 3) -> int:
        self.calls += 1
        if self.calls == self._fire_before_call:
            self._action()
        return self._inner.degree_of_separation(source, target, max_degree)

    def __getattr__(self, name: str):  # every other member of the graph API
        return getattr(self._inner, name)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 500))
    service = LinkedInService(clock=lambda: next(ticks))
    index = ProximityIndex(service, max_degree=3)
    log = ActivityLog()
    service.subscribe(log)
    service.subscribe(index)

    people = [
        ("asha", "Asha Rao", {"python", "kafka"}),
        ("bala", "Bala Iyer", {"python"}),
        ("chen", "Chen Wu", {"python", "go"}),
        ("eve", "Eve Park", {"python"}),
        ("far", "Farah Aziz", {"python"}),
    ]
    for member_id, name, skills in people:
        service.join(member_id, name, location="Bengaluru", skills=skills)
        index.register(member_id)
    service.profile("chen").add_position(Position("SRE", "Northwind", 2020))

    # asha - bala - chen - eve. far is registered but unconnected.
    for sender, recipient in [("asha", "bala"), ("bala", "chen"), ("chen", "eve")]:
        service.accept(service.invite(sender, recipient).invitation_id)
    index.verify(service.graph)
    print(f"network built at index version {index.snapshot().version}")

    # --- the index agrees with the core, when nothing is moving ---------------
    quiet = index.search_within("asha", skill="python")
    assert quiet.rows == tuple(service.search("asha", skill="python")) == (("bala", 1), ("chen", 2), ("eve", 3))
    assert quiet.visited == 4, "one walk touched asha + 3 reachable members; far is out of range"
    print(f"quiet search v{quiet.version}: {list(quiet.rows)} ({quiet.visited} nodes walked)")

    # --- the tear: mutate the graph in the middle of `service.search` ---------
    snap_before = index.snapshot()
    pending = service.invite("asha", "chen", note="hi Chen")
    real_graph = service.graph
    probe = InterleavingGraph(
        real_graph,
        fire_before_call=3,           # after chen's degree is computed, before eve's
        action=lambda: service.accept(pending.invitation_id),
    )
    service.graph = probe             # type: ignore[assignment]
    torn = tuple(service.search("asha", skill="python"))
    service.graph = real_graph        # type: ignore[assignment]
    index.verify(service.graph)
    print(f"torn result from service.search: {list(torn)}")

    before = index.search_within("asha", skill="python", snapshot=snap_before)
    after = index.search_within("asha", skill="python")
    print(f"  graph as of v{before.version}: {list(before.rows)}")
    print(f"  graph as of v{after.version}:  {list(after.rows)}")

    assert before.rows == (("bala", 1), ("chen", 2), ("eve", 3))
    assert after.rows == (("bala", 1), ("chen", 1), ("eve", 2)), "the new asha-chen edge pulls eve in"
    assert torn == (("bala", 1), ("chen", 2), ("eve", 2)), "chen priced before the edge, eve after"
    assert torn != before.rows and torn != after.rows, "the torn list matches no version of the graph"
    assert torn[1][1] == 2 and torn[2][1] == 2, "chen and eve tie — and one of the two is a lie"
    assert probe.calls == 4, "one degree query per matching member: bala, chen, eve, far"

    # --- a held snapshot keeps its answer while writers commit ----------------
    held = index.snapshot()
    walk_start = index.search_within("asha", skill="python", snapshot=held)
    service.accept(service.invite("asha", "far").invitation_id)
    walk_end = index.search_within("asha", skill="python", snapshot=held)
    assert walk_start.rows == walk_end.rows == after.rows, "the snapshot did not move under the walk"
    assert walk_end.version == held.version == after.version
    assert index.snapshot().version == held.version + 1, "the writer did advance the live version"
    fresh = index.search_within("asha", skill="python")
    assert fresh.rows == (("bala", 1), ("chen", 1), ("far", 1), ("eve", 2))
    print(f"held v{held.version}: {list(walk_end.rows)}")
    print(f"fresh v{fresh.version}: {list(fresh.rows)}")

    # --- non-edge events must not burn a version -----------------------------
    quiet_version = index.snapshot().version
    ignored = service.invite("bala", "far")
    service.ignore(ignored.invitation_id)
    withdrawn = service.invite("bala", "eve")
    service.withdraw(withdrawn.invitation_id)
    assert index.snapshot().version == quiet_version, "INVITED/IGNORED/WITHDRAWN move no edges"
    index.verify(service.graph)

    # --- the invariant the index depends on, stated as a failure -------------
    service.graph.disconnect("asha", "far")   # no service method does this; simulate one that did
    try:
        index.verify(service.graph)
    except IndexDriftError as exc:
        print(f"drift detected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an unpublished edge change must be caught, not ranked on")
    index.resync(service.graph)
    index.verify(service.graph)
    assert index.search_within("asha", skill="python").rows == (("bala", 1), ("chen", 1), ("eve", 2))

    # --- the new filter rides the same walk ----------------------------------
    current_sres = index.search_within("asha", open_to="SRE")
    assert current_sres.rows == (("chen", 1),), "chen is the only current SRE in range"
    assert len(log.events) == 14, "the core observer stream is unchanged by any of this"

    print("extension 2 ok")


if __name__ == "__main__":
    main()
