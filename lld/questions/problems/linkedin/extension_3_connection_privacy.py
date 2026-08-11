"""Extension 3 — who is allowed to know that A and B are connected? *(Staff)*

Every viewer-facing number in `solution.py` — `degree_of_separation`, `mutual_connections`,
`shortest_path`, the "3 mutual connections" reason string on every PYMK card — is computed from
the raw adjacency sets. The graph has no notion of who is asking. That is fine right up until a
member says "do not show my connections", because a connection is not a possession: the edge
A—B is a fact about A *and* about B, and either of them can be the one who wants it hidden.

`mutual_connections(V, C)` is the sharp instance. It never names anyone, it only returns a count,
and it still tells V exactly which of V's own connections C knows — V knows their own edges, so
the count is a direct read of C's connection list, filtered through a set V already has.

This extension adds `ConnectionVisibility`, a per-member setting, and `PrivateNetworkView`, a
read-side facade that answers the same questions over only the edges the viewer is *entitled* to
see. It also implements the mitigation that looks reasonable and is not — a minimum-count
threshold — and defeats it with a differencing probe in nine lines.

Client-contract delta (`solution.py` is untouched, but what callers may safely call changes):
1. `ConnectionGraph.mutual_connections`, `degree_of_separation` and `shortest_path` are demoted
   to **trusted-context** calls: a member's own view, internal analytics, abuse tooling. Rendering
   any of them to a third party is now a privacy bug. `LinkedInService.search`,
   `people_you_may_know` and `how_you_are_connected` all render them today, so all three get a
   viewer-aware replacement here.
2. `visible_degree()` returns `UNREACHABLE` both for "further than 3 hops" and for "reachable
   only through edges you may not see", and the caller cannot tell which. That collapse is the
   feature, not an omission: a distinguishable "hidden" answer is the leak again with an extra
   step.
3. Visible mutual counts are a lower bound on true mutuals. `0` no longer means "you have nobody
   in common"; callers must stop writing copy that says so.
4. A member's own connection list is no longer fully theirs to publish. A PUBLIC member with a
   PRIVATE connection cannot show that connection to anybody — the quieter of the two endpoints
   wins, always.
"""

from __future__ import annotations

from collections import deque
from enum import Enum
from typing import Callable

from solution import (
    UNREACHABLE,
    LinkedInService,
    MutualConnectionScorer,
    RecommendationScorer,
    Suggestion,
)

# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


class ConnectionVisibility(Enum):
    """Who may learn that this member is connected to somebody."""

    PUBLIC = "PUBLIC"
    CONNECTIONS_ONLY = "CONNECTIONS_ONLY"
    PRIVATE = "PRIVATE"


class VisibilityDirectory:
    """Per-member settings, defaulting to PUBLIC so an unconfigured network behaves as before."""

    def __init__(self, default: ConnectionVisibility = ConnectionVisibility.PUBLIC) -> None:
        self._default = default
        self._settings: dict[str, ConnectionVisibility] = {}

    def set(self, member_id: str, visibility: ConnectionVisibility) -> None:
        self._settings[member_id] = visibility

    def get(self, member_id: str) -> ConnectionVisibility:
        return self._settings.get(member_id, self._default)


# ---------------------------------------------------------------------------
# The read-side facade
# ---------------------------------------------------------------------------


class PrivateNetworkView:
    """Answers the network questions from a named viewer's seat.

    Composition over `LinkedInService`, deliberately not a subclass and not a change to
    `ConnectionGraph`: the graph's job is to be the true adjacency, and truth is exactly what the
    trusted callers still need. Filtering belongs on the read path, once, where the viewer is
    known.
    """

    def __init__(
        self,
        service: LinkedInService,
        directory: VisibilityDirectory,
        max_degree: int = 3,
    ) -> None:
        self._service = service
        self._directory = directory
        self._max_degree = max_degree

    # -- the joint predicate ------------------------------------------------

    def _endpoint_permits(self, viewer_id: str, owner_id: str, other_id: str) -> bool:
        if viewer_id == owner_id or viewer_id == other_id:
            return True  # you always know your own edges
        setting = self._directory.get(owner_id)
        if setting is ConnectionVisibility.PUBLIC:
            return True
        if setting is ConnectionVisibility.CONNECTIONS_ONLY:
            # Evaluated on the *true* graph on purpose: whether the viewer is connected to the
            # owner is a fact the viewer already holds, so reading it leaks nothing new.
            return self._service.graph.are_connected(viewer_id, owner_id)
        return False

    def can_see_edge(self, viewer_id: str, a: str, b: str) -> bool:
        """**Both** endpoints must permit the viewer. This one `and` is the whole design."""
        return self._endpoint_permits(viewer_id, a, b) and self._endpoint_permits(viewer_id, b, a)

    # -- filtered reads -----------------------------------------------------

    def visible_neighbours(self, viewer_id: str, member_id: str) -> frozenset[str]:
        return frozenset(
            n for n in self._service.graph.neighbours(member_id)
            if self.can_see_edge(viewer_id, member_id, n)
        )

    def visible_mutuals(self, viewer_id: str, other_id: str) -> frozenset[str]:
        return self._service.graph.neighbours(viewer_id) & self.visible_neighbours(viewer_id, other_id)

    def visible_degree(self, viewer_id: str, other_id: str) -> int:
        """BFS over the visible subgraph only.

        Not bidirectional like the core: expanding from the far end would traverse edges from a
        seat that is not the viewer's, and the meeting point would be reachable through an edge
        the viewer may not see. A search that has to respect a per-viewer edge filter can only
        run from that viewer.
        """
        if viewer_id == other_id:
            return 0
        seen = {viewer_id}
        frontier = deque([(viewer_id, 0)])
        while frontier:
            node, depth = frontier.popleft()
            if depth >= self._max_degree:
                continue
            for neighbour in self.visible_neighbours(viewer_id, node):
                if neighbour in seen:
                    continue
                if neighbour == other_id:
                    return depth + 1
                seen.add(neighbour)
                frontier.append((neighbour, depth + 1))
        return UNREACHABLE

    def visible_path(self, viewer_id: str, other_id: str) -> list[str]:
        if viewer_id == other_id:
            return [viewer_id]
        parents = {viewer_id: viewer_id}
        frontier = deque([(viewer_id, 0)])
        while frontier:
            node, depth = frontier.popleft()
            if depth >= self._max_degree:
                continue
            for neighbour in self.visible_neighbours(viewer_id, node):
                if neighbour in parents:
                    continue
                parents[neighbour] = node
                if neighbour == other_id:
                    path = [other_id]
                    while path[-1] != viewer_id:
                        path.append(parents[path[-1]])
                    return path[::-1]
                frontier.append((neighbour, depth + 1))
        return []

    def people_you_may_know(
        self, viewer_id: str, scorer: RecommendationScorer, limit: int = 5
    ) -> list[Suggestion]:
        """PYMK rebuilt on the visible subgraph.

        The core's `RecommendationScorer` seam survives untouched — scorers still take
        `(viewer, candidate, mutuals)` — but the fix could not live *in* it. A scorer is handed
        the mutual set already computed; by then the leak has happened. The seam the core
        offers is the wrong seam for this problem, and recognising that is most of the work.
        """
        viewer = self._service.profile(viewer_id)
        direct = self._service.graph.neighbours(viewer_id)
        candidates: set[str] = set()
        for connection in direct:
            candidates |= self.visible_neighbours(viewer_id, connection)
        candidates -= direct | {viewer_id}
        scored = [
            scorer.score(viewer, self._service.profile(cid), self.visible_mutuals(viewer_id, cid))
            for cid in candidates
        ]
        scored.sort(key=lambda s: (-s.score, s.member_id))
        return scored[:limit]


# ---------------------------------------------------------------------------
# The mitigation that does not work
# ---------------------------------------------------------------------------


def threshold_mutual_count(service: LinkedInService, viewer_id: str, other_id: str, floor: int = 3) -> int:
    """"Only show the count when it is big enough to be anonymous."

    k-anonymity applied to a number that the viewer can move. Kept here because it is the
    answer most people reach for first, and because the probe below needs something to break.
    """
    n = len(service.graph.mutual_connections(viewer_id, other_id))
    return n if n >= floor else 0


def differencing_probe(
    counter: Callable[[], int], make_edge: Callable[[], None], undo: Callable[[], None]
) -> tuple[int, int]:
    """Read the counter, add one known edge, read it again, put the graph back.

    The attacker controls exactly one variable — their own connection to X — and reads one
    number. Any counter whose value depends on edges the attacker may not see will move.
    """
    before = counter()
    make_edge()
    after = counter()
    undo()
    return before, after


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 500))
    service = LinkedInService(MutualConnectionScorer(), clock=lambda: next(ticks))
    directory = VisibilityDirectory()
    view = PrivateNetworkView(service, directory)

    for member_id, name in [
        ("vik", "Vik Shah"), ("ana", "Ana Diaz"), ("bob", "Bob Ncube"),
        ("cara", "Cara Lin"), ("dan", "Dan Okafor"), ("mia", "Mia Ferreira"),
    ]:
        service.join(member_id, name, location="Lisbon", skills={"python"})

    for sender, recipient in [
        ("vik", "ana"), ("vik", "bob"), ("cara", "ana"), ("cara", "bob"),
        ("cara", "dan"), ("dan", "mia"),
    ]:
        service.accept(service.invite(sender, recipient).invitation_id)

    directory.set("cara", ConnectionVisibility.PRIVATE)
    directory.set("dan", ConnectionVisibility.CONNECTIONS_ONLY)
    print("network built; cara = PRIVATE, dan = CONNECTIONS_ONLY, everyone else PUBLIC")

    # --- what the core tells a stranger about cara ---------------------------
    assert service.graph.mutual_connections("vik", "cara") == frozenset({"ana", "bob"})
    assert service.degree("vik", "cara") == 2
    leaky = service.people_you_may_know("vik")
    print(f"core PYMK for vik: {[(s.member_id, s.score, s.reason) for s in leaky]}")
    assert [(s.member_id, s.score, s.reason) for s in leaky] == [("cara", 2.0, "2 mutual connections")]
    assert service.how_you_are_connected("vik", "cara") in (
        ["Vik Shah", "Ana Diaz", "Cara Lin"], ["Vik Shah", "Bob Ncube", "Cara Lin"]
    ), "and the path names the intermediary outright"

    # --- the same questions, from vik's seat, under the joint predicate ------
    assert view.visible_mutuals("vik", "cara") == frozenset(), "cara's edges are cara's to disclose"
    assert view.visible_degree("vik", "cara") == UNREACHABLE
    assert view.visible_path("vik", "cara") == []
    assert view.people_you_may_know("vik", MutualConnectionScorer()) == [], "the card is gone entirely"
    print("private view for vik: 0 mutuals, no degree, no path, no PYMK card")

    # --- the cost, stated as an assertion ------------------------------------
    assert service.degree("vik", "dan") == 3, "dan really is three hops away, through cara"
    assert view.visible_degree("vik", "dan") == UNREACHABLE, "and vik may not learn that"
    assert view.visible_degree("vik", "mia") == UNREACHABLE

    # --- a member cannot publish their own connection list -------------------
    assert service.graph.neighbours("ana") == frozenset({"vik", "cara"})
    assert directory.get("ana") is ConnectionVisibility.PUBLIC
    assert view.visible_neighbours("bob", "ana") == frozenset({"vik"}), (
        "ana is PUBLIC and still cannot show bob the cara edge — the quieter endpoint wins"
    )
    assert view.visible_neighbours("ana", "ana") == frozenset({"vik", "cara"}), "ana sees her own"
    assert view.visible_neighbours("bob", "cara") == frozenset({"bob"}), (
        "bob knows his own edge to cara and learns nothing else about her"
    )

    # --- the threshold mitigation, and the probe that ends it ----------------
    def connect_vik_dan() -> None:
        service.accept(service.invite("vik", "dan").invitation_id)

    def undo() -> None:
        service.graph.disconnect("vik", "dan")

    naive = differencing_probe(
        lambda: len(service.graph.mutual_connections("vik", "cara")), connect_vik_dan, undo
    )
    thresholded = differencing_probe(
        lambda: threshold_mutual_count(service, "vik", "cara", floor=3), connect_vik_dan, undo
    )
    private = differencing_probe(
        lambda: len(view.visible_mutuals("vik", "cara")), connect_vik_dan, undo
    )
    print(f"probe 'does cara know dan?'  naive {naive}  threshold {thresholded}  private {private}")
    assert naive == (2, 3), "the raw count moves by exactly the one bit the attacker wanted"
    assert thresholded == (0, 3), (
        "suppression below 3 hides nothing: the attacker walks the count across the floor and "
        "the only new edge is the one they just made"
    )
    assert private == (0, 0), "a count over disclosable edges cannot answer a question about others"
    assert thresholded[1] - thresholded[0] > naive[1] - naive[0], (
        "the mitigation is worse than useless here — crossing the floor leaks a larger delta"
    )

    # --- CONNECTIONS_ONLY: the middle setting still works --------------------
    connect_vik_dan()
    assert view.visible_neighbours("vik", "dan") == frozenset({"vik", "mia"}), (
        "vik is now a connection of dan, so dan's PUBLIC-side edges open up"
    )
    assert view.visible_degree("vik", "mia") == 2
    assert view.visible_neighbours("bob", "dan") == frozenset(), "bob is not connected to dan"
    assert view.visible_neighbours("vik", "cara") == frozenset(), "cara stays shut to everyone"
    assert service.graph.neighbours("dan") == frozenset({"cara", "mia", "vik"}), (
        "the true graph never changed — only who is allowed to read it"
    )
    suggestions = view.people_you_may_know("vik", MutualConnectionScorer())
    print(f"private PYMK for vik after connecting to dan: "
          f"{[(s.member_id, s.score, s.reason) for s in suggestions]}")
    assert [(s.member_id, s.score) for s in suggestions] == [("mia", 1.0)], (
        "mia surfaces through dan, whose consent the connection now carries"
    )

    print("extension 3 ok")


if __name__ == "__main__":
    main()
