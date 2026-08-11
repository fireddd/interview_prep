"""LinkedIn — a professional network built around an undirected connection graph.

Central abstraction: `ConnectionGraph`, an adjacency-set graph whose defining query is degree of
separation, answered with bidirectional BFS so a 3rd-degree lookup expands sqrt of the frontier a
one-directional search would. On top sit `Profile`s, an invitation state machine, and a pluggable
`RecommendationScorer` for people-you-may-know. Patterns: Strategy, Observer, Facade.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Protocol

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class NetworkError(Exception):
    """Base class for failures raised by this module."""


class UnknownMemberError(NetworkError):
    """Referenced a member id that was never registered."""


class UnknownInvitationError(NetworkError):
    """Referenced an invitation id that does not exist."""


class SelfConnectionError(NetworkError):
    """A member tried to invite themselves."""


class AlreadyConnectedError(NetworkError):
    """Invitation sent to somebody who is already a first-degree connection."""


class DuplicateInvitationError(NetworkError):
    """A pending invitation between these two members already exists."""


class InvitationLimitError(NetworkError):
    """Sender has exceeded the outstanding-invitation cap."""


class IllegalInvitationTransitionError(NetworkError):
    """Accept or ignore called on an invitation that is no longer pending."""


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Position:
    title: str
    company: str
    start_year: int
    end_year: int | None = None

    @property
    def is_current(self) -> bool:
        return self.end_year is None


@dataclass(slots=True)
class Profile:
    """The member's public surface. Skills and positions are the features the recommender scores
    on, which is why they live here rather than in a separate document store."""

    member_id: str
    name: str
    headline: str = ""
    location: str = ""
    skills: set[str] = field(default_factory=set)
    positions: list[Position] = field(default_factory=list)

    @property
    def companies(self) -> set[str]:
        return {p.company for p in self.positions}

    @property
    def current_company(self) -> str | None:
        for position in self.positions:
            if position.is_current:
                return position.company
        return None

    def add_position(self, position: Position) -> None:
        self.positions.append(position)


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------


class InvitationState(Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    IGNORED = "IGNORED"
    WITHDRAWN = "WITHDRAWN"


_LEGAL: dict[InvitationState, frozenset[InvitationState]] = {
    InvitationState.PENDING: frozenset(
        {InvitationState.ACCEPTED, InvitationState.IGNORED, InvitationState.WITHDRAWN}
    ),
    InvitationState.ACCEPTED: frozenset(),
    InvitationState.IGNORED: frozenset(),
    InvitationState.WITHDRAWN: frozenset(),
}


@dataclass(slots=True)
class Invitation:
    invitation_id: int
    sender_id: str
    recipient_id: str
    note: str
    sent_at: float
    state: InvitationState = InvitationState.PENDING

    def transition_to(self, target: InvitationState) -> None:
        if target not in _LEGAL[self.state]:
            raise IllegalInvitationTransitionError(
                f"invitation {self.invitation_id}: {self.state.value} -> {target.value}"
            )
        self.state = target


# ---------------------------------------------------------------------------
# The graph
# ---------------------------------------------------------------------------

UNREACHABLE = -1


class ConnectionGraph:
    """Undirected adjacency sets plus the degree-of-separation query.

    Connections are symmetric, so every edge is stored twice and both writes happen under one
    lock — a half-written edge would make A a connection of B but not vice versa, and every
    degree computation downstream would disagree with itself.
    """

    def __init__(self) -> None:
        self._adj: dict[str, set[str]] = defaultdict(set)
        self._lock = threading.RLock()

    def add_member(self, member_id: str) -> None:
        with self._lock:
            self._adj.setdefault(member_id, set())

    def connect(self, a: str, b: str) -> None:
        with self._lock:
            self._adj[a].add(b)
            self._adj[b].add(a)

    def disconnect(self, a: str, b: str) -> None:
        with self._lock:
            self._adj[a].discard(b)
            self._adj[b].discard(a)

    def neighbours(self, member_id: str) -> frozenset[str]:
        with self._lock:
            return frozenset(self._adj.get(member_id, ()))

    def are_connected(self, a: str, b: str) -> bool:
        return b in self.neighbours(a)

    def degree_count(self, member_id: str) -> int:
        return len(self.neighbours(member_id))

    def degree_of_separation(self, source: str, target: str, max_degree: int = 3) -> int:
        """Bidirectional BFS. Expanding from both ends meets in the middle, so the frontier is
        O(b^(d/2)) instead of O(b^d) — on a network with average degree 500, third-degree drops
        from 125M nodes to about 250k. Returns UNREACHABLE past `max_degree`.
        """
        if source == target:
            return 0
        with self._lock:
            if source not in self._adj or target not in self._adj:
                raise UnknownMemberError(f"{source} or {target} is not a member")
            front_a: set[str] = {source}
            front_b: set[str] = {target}
            seen_a: set[str] = {source}
            seen_b: set[str] = {target}
            degree = 0
            while front_a and front_b and degree < max_degree:
                # Always expand the smaller frontier: that is what keeps the search balanced.
                if len(front_b) < len(front_a):
                    front_a, front_b = front_b, front_a
                    seen_a, seen_b = seen_b, seen_a
                degree += 1
                nxt: set[str] = set()
                for node in front_a:
                    for neighbour in self._adj[node]:
                        if neighbour in seen_b:
                            return degree
                        if neighbour not in seen_a:
                            seen_a.add(neighbour)
                            nxt.add(neighbour)
                front_a = nxt
            return UNREACHABLE

    def shortest_path(self, source: str, target: str, max_degree: int = 3) -> list[str]:
        """The 'how you are connected' string the product actually shows. Plain BFS with parent
        pointers: reconstructing a path through a bidirectional search costs more code than it
        saves at this depth, and this call is far rarer than `degree_of_separation`."""
        if source == target:
            return [source]
        with self._lock:
            parents: dict[str, str] = {source: source}
            frontier = deque([(source, 0)])
            while frontier:
                node, depth = frontier.popleft()
                if depth >= max_degree:
                    continue
                for neighbour in self._adj[node]:
                    if neighbour in parents:
                        continue
                    parents[neighbour] = node
                    if neighbour == target:
                        path = [target]
                        while path[-1] != source:
                            path.append(parents[path[-1]])
                        return path[::-1]
                    frontier.append((neighbour, depth + 1))
            return []

    def mutual_connections(self, a: str, b: str) -> frozenset[str]:
        return self.neighbours(a) & self.neighbours(b)


# ---------------------------------------------------------------------------
# Strategy seam: people you may know
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Suggestion:
    member_id: str
    score: float
    reason: str


class RecommendationScorer(ABC):
    """Scores a candidate for a viewer. Candidate generation (friends-of-friends) is separate and
    shared; only the scoring varies, which is exactly the shape that makes a strategy worth it."""

    @abstractmethod
    def score(self, viewer: Profile, candidate: Profile, mutuals: frozenset[str]) -> Suggestion: ...


class MutualConnectionScorer(RecommendationScorer):
    """The workhorse signal: number of shared connections. Simple, strong, and the thing users
    can see and verify, which matters for a feature people distrust."""

    def score(self, viewer: Profile, candidate: Profile, mutuals: frozenset[str]) -> Suggestion:
        n = len(mutuals)
        return Suggestion(candidate.member_id, float(n), f"{n} mutual connections")


class ProfileAffinityScorer(RecommendationScorer):
    """Weighs shared employers, shared skills and co-location on top of mutuals. Weights are
    constructor arguments because tuning them is a product decision, not a code change."""

    def __init__(
        self,
        mutual_weight: float = 1.0,
        company_weight: float = 3.0,
        skill_weight: float = 0.5,
        location_weight: float = 1.0,
    ) -> None:
        self.mutual_weight = mutual_weight
        self.company_weight = company_weight
        self.skill_weight = skill_weight
        self.location_weight = location_weight

    def score(self, viewer: Profile, candidate: Profile, mutuals: frozenset[str]) -> Suggestion:
        shared_companies = viewer.companies & candidate.companies
        shared_skills = viewer.skills & candidate.skills
        same_city = viewer.location and viewer.location == candidate.location
        total = (
            self.mutual_weight * len(mutuals)
            + self.company_weight * len(shared_companies)
            + self.skill_weight * len(shared_skills)
            + self.location_weight * (1.0 if same_city else 0.0)
        )
        reasons = [f"{len(mutuals)} mutual"]
        if shared_companies:
            reasons.append(f"worked at {sorted(shared_companies)[0]}")
        if shared_skills:
            reasons.append(f"shares {len(shared_skills)} skills")
        if same_city:
            reasons.append(f"in {candidate.location}")
        return Suggestion(candidate.member_id, round(total, 2), ", ".join(reasons))


# ---------------------------------------------------------------------------
# Observer seam
# ---------------------------------------------------------------------------


class NetworkObserver(Protocol):
    def on_event(self, event: str, subject: str, other: str) -> None: ...


class ActivityLog:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, str]] = []

    def on_event(self, event: str, subject: str, other: str) -> None:
        self.events.append((event, subject, other))


class InvitationInbox:
    """Second observer: what the recipient sees as a badge count."""

    def __init__(self) -> None:
        self.pending: dict[str, int] = defaultdict(int)

    def on_event(self, event: str, subject: str, other: str) -> None:
        if event == "INVITED":
            self.pending[other] += 1
        elif event in {"ACCEPTED", "IGNORED", "WITHDRAWN"}:
            self.pending[subject] = max(0, self.pending[subject] - 1)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class LinkedInService:
    """Facade over profiles, the graph, invitations and recommendations."""

    MAX_OUTSTANDING_INVITATIONS = 3

    def __init__(
        self,
        scorer: RecommendationScorer | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._profiles: dict[str, Profile] = {}
        self.graph = ConnectionGraph()
        self._invitations: dict[int, Invitation] = {}
        self._pending_by_pair: dict[frozenset[str], int] = {}
        self._scorer = scorer or MutualConnectionScorer()
        self._clock = clock
        self._ids = itertools.count(1)
        self._observers: list[NetworkObserver] = []
        self._lock = threading.RLock()

    def subscribe(self, observer: NetworkObserver) -> None:
        self._observers.append(observer)

    def set_scorer(self, scorer: RecommendationScorer) -> None:
        self._scorer = scorer

    def join(
        self,
        member_id: str,
        name: str,
        headline: str = "",
        location: str = "",
        skills: Iterable[str] = (),
    ) -> Profile:
        with self._lock:
            profile = Profile(member_id, name, headline, location, set(skills))
            self._profiles[member_id] = profile
            self.graph.add_member(member_id)
            return profile

    def profile(self, member_id: str) -> Profile:
        try:
            return self._profiles[member_id]
        except KeyError:
            raise UnknownMemberError(member_id) from None

    # -- invitations --------------------------------------------------------

    def invite(self, sender_id: str, recipient_id: str, note: str = "") -> Invitation:
        if sender_id == recipient_id:
            raise SelfConnectionError(f"{sender_id} cannot invite themselves")
        self.profile(sender_id), self.profile(recipient_id)
        pair = frozenset({sender_id, recipient_id})
        # Everything from here to registration must be atomic: two simultaneous invites between
        # the same pair would otherwise both pass the duplicate check.
        with self._lock:
            if self.graph.are_connected(sender_id, recipient_id):
                raise AlreadyConnectedError(f"{sender_id} and {recipient_id} already connected")
            if pair in self._pending_by_pair:
                raise DuplicateInvitationError(f"invitation already pending for {sorted(pair)}")
            outstanding = sum(
                1
                for inv in self._invitations.values()
                if inv.sender_id == sender_id and inv.state is InvitationState.PENDING
            )
            if outstanding >= self.MAX_OUTSTANDING_INVITATIONS:
                raise InvitationLimitError(
                    f"{sender_id} already has {outstanding} invitations outstanding"
                )
            invitation = Invitation(
                next(self._ids), sender_id, recipient_id, note, self._clock()
            )
            self._invitations[invitation.invitation_id] = invitation
            self._pending_by_pair[pair] = invitation.invitation_id
        self._emit("INVITED", sender_id, recipient_id)
        return invitation

    def _require_invitation(self, invitation_id: int) -> Invitation:
        """Caller holds the lock. A miss is a client error, not a dict miss."""
        try:
            return self._invitations[invitation_id]
        except KeyError as exc:
            raise UnknownInvitationError(str(invitation_id)) from exc

    def accept(self, invitation_id: int) -> None:
        with self._lock:
            invitation = self._require_invitation(invitation_id)
            invitation.transition_to(InvitationState.ACCEPTED)
            self._pending_by_pair.pop(
                frozenset({invitation.sender_id, invitation.recipient_id}), None
            )
            self.graph.connect(invitation.sender_id, invitation.recipient_id)
        self._emit("ACCEPTED", invitation.recipient_id, invitation.sender_id)

    def ignore(self, invitation_id: int) -> None:
        with self._lock:
            invitation = self._require_invitation(invitation_id)
            invitation.transition_to(InvitationState.IGNORED)
            self._pending_by_pair.pop(
                frozenset({invitation.sender_id, invitation.recipient_id}), None
            )
        self._emit("IGNORED", invitation.recipient_id, invitation.sender_id)

    def withdraw(self, invitation_id: int) -> None:
        with self._lock:
            invitation = self._require_invitation(invitation_id)
            invitation.transition_to(InvitationState.WITHDRAWN)
            self._pending_by_pair.pop(
                frozenset({invitation.sender_id, invitation.recipient_id}), None
            )
        self._emit("WITHDRAWN", invitation.recipient_id, invitation.sender_id)

    # -- queries ------------------------------------------------------------

    def degree(self, viewer_id: str, other_id: str) -> int:
        return self.graph.degree_of_separation(viewer_id, other_id)

    def how_you_are_connected(self, viewer_id: str, other_id: str) -> list[str]:
        return [self.profile(m).name for m in self.graph.shortest_path(viewer_id, other_id)]

    def people_you_may_know(self, viewer_id: str, limit: int = 5) -> list[Suggestion]:
        """Candidates are friends-of-friends only — second degree is where the signal is, and it
        bounds the candidate set to something scorable. Scoring is the pluggable part."""
        viewer = self.profile(viewer_id)
        direct = self.graph.neighbours(viewer_id)
        candidates: set[str] = set()
        for connection in direct:
            candidates |= self.graph.neighbours(connection)
        candidates -= direct | {viewer_id}
        candidates -= {
            other
            for pair in self._pending_by_pair
            for other in pair - {viewer_id}
            if viewer_id in pair
        }
        scored = [
            self._scorer.score(
                viewer, self.profile(cid), self.graph.mutual_connections(viewer_id, cid)
            )
            for cid in candidates
        ]
        scored.sort(key=lambda s: (-s.score, s.member_id))
        return scored[:limit]

    def search(
        self, viewer_id: str, *, skill: str | None = None, company: str | None = None
    ) -> list[tuple[str, int]]:
        """Search results ordered by network proximity — the whole reason people search here
        rather than on a job board. Returns (member_id, degree) pairs."""
        results: list[tuple[str, int]] = []
        for member_id, profile in self._profiles.items():
            if member_id == viewer_id:
                continue
            if skill and skill not in profile.skills:
                continue
            if company and company not in profile.companies:
                continue
            degree = self.graph.degree_of_separation(viewer_id, member_id)
            if degree != UNREACHABLE:
                results.append((member_id, degree))
        results.sort(key=lambda pair: (pair[1], pair[0]))
        return results

    def _emit(self, event: str, subject: str, other: str) -> None:
        for observer in self._observers:
            observer.on_event(event, subject, other)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    ticks = iter([float(i) for i in range(1, 500)])
    service = LinkedInService(MutualConnectionScorer(), clock=lambda: next(ticks))
    log, inbox = ActivityLog(), InvitationInbox()
    service.subscribe(log)
    service.subscribe(inbox)

    asha = service.join("asha", "Asha Rao", location="Bengaluru", skills={"python", "kafka"})
    bala = service.join("bala", "Bala Iyer", location="Bengaluru", skills={"python", "sql"})
    chen = service.join("chen", "Chen Wu", location="Singapore", skills={"go", "kafka"})
    dev = service.join("dev", "Dev Menon", location="Bengaluru", skills={"python", "kafka"})
    eve = service.join("eve", "Eve Park", location="Seoul", skills={"rust"})
    far = service.join("far", "Farah Aziz", location="Dubai", skills={"python"})

    asha.add_position(Position("SRE", "Northwind", 2019, 2022))
    dev.add_position(Position("SRE", "Northwind", 2020))
    bala.add_position(Position("Analyst", "Contoso", 2021))

    # Build: asha - bala - chen - eve, and asha - bala - dev. far is unreachable.
    for sender, recipient in [("asha", "bala"), ("bala", "chen"), ("bala", "dev"),
                              ("chen", "eve")]:
        inv = service.invite(sender, recipient, note="let's connect")
        service.accept(inv.invitation_id)
    print(f"network built: asha has {service.graph.degree_count('asha')} first-degree connection")

    # --- degrees of separation via bidirectional BFS --------------------------
    assert service.degree("asha", "bala") == 1
    assert service.degree("asha", "chen") == 2
    assert service.degree("asha", "eve") == 3
    print(f"asha -> chen is {service.degree('asha', 'chen')}nd degree, "
          f"asha -> eve is {service.degree('asha', 'eve')}rd degree")

    assert service.degree("asha", "far") == UNREACHABLE, "no path inside 3 hops"
    print(f"asha -> farah: out of network ({service.degree('asha', 'far')})")

    path = service.how_you_are_connected("asha", "eve")
    print(f"how asha knows eve: {' -> '.join(path)}")
    assert path == ["Asha Rao", "Bala Iyer", "Chen Wu", "Eve Park"]

    # --- people you may know, two scorers on the same candidate set -----------
    by_mutuals = service.people_you_may_know("asha", limit=3)
    print(f"PYMK (mutuals): {[(s.member_id, s.score) for s in by_mutuals]}")
    assert {s.member_id for s in by_mutuals} == {"chen", "dev"}, "second degree only"
    assert by_mutuals[0].score == by_mutuals[1].score == 1.0, "one mutual each — a flat ranking"

    service.set_scorer(ProfileAffinityScorer())
    by_affinity = service.people_you_may_know("asha", limit=3)
    print(f"PYMK (affinity): {[(s.member_id, s.score) for s in by_affinity]}")
    assert by_affinity[0].member_id == "dev", "shared employer, city and skills break the tie"
    print(f"  reason for dev: {by_affinity[0].reason}")

    # --- search ranked by network proximity -----------------------------------
    hits = service.search("asha", skill="kafka")
    print(f"search 'kafka' from asha: {hits}")
    assert hits == [("dev", 2), ("chen", 2)] or hits == [("chen", 2), ("dev", 2)]

    # --- invitation rules ------------------------------------------------------
    pending = service.invite("asha", "chen", note="hi Chen")
    assert inbox.pending["chen"] == 1, "recipient badge count comes from the observer"
    try:
        service.invite("asha", "chen")
    except DuplicateInvitationError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("duplicate invitation must be refused")

    assert service.people_you_may_know("asha") and all(
        s.member_id != "chen" for s in service.people_you_may_know("asha")
    ), "pending invitees drop out of PYMK"

    service.ignore(pending.invitation_id)
    assert inbox.pending["chen"] == 0
    try:
        service.accept(pending.invitation_id)
    except IllegalInvitationTransitionError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an ignored invitation cannot later be accepted")

    try:
        service.invite("asha", "bala")
    except AlreadyConnectedError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("cannot invite an existing connection")

    # --- outstanding-invitation cap -------------------------------------------
    for target in ("chen", "eve", "far"):
        service.invite("asha", target)
    grace = service.join("grace", "Grace Lin")
    try:
        service.invite("asha", "grace")
    except InvitationLimitError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("fourth outstanding invitation must be refused")

    try:
        service.invite("asha", "asha")
    except SelfConnectionError as exc:
        print(f"rejected: {exc}")

    try:
        service.degree("asha", "nobody")
    except UnknownMemberError as exc:
        print(f"rejected: unknown member {exc}")

    print(f"activity log recorded {len(log.events)} network events for "
          f"{len(service.graph.neighbours('bala'))} of bala's connections")
    assert grace.member_id == "grace" and service.graph.degree_count("grace") == 0
    print("all linkedin invariants hold")


if __name__ == "__main__":
    demo()
