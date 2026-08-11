"""Extension 1 — badges awarded from the existing observer stream.

What it adds
------------
A `BadgeEngine` that subscribes to `ForumService` as a `ForumObserver` and awards badges
(Student, Teacher, Critic, Nice Answer, Popular Question, Commentator) when the event stream plus
current post state says the criterion is met. Badge criteria are small policy objects
(`BadgeRule`), so adding a badge is adding one object, not editing the engine.

It also adds one `SearchStrategy`, `BadgedAuthorSearch`, which decorates another strategy and
keeps only questions whose author holds a named badge — the "answers from people who have earned
something" filter, expressed at the seam the service already exposes via `set_search`.

Client-contract delta
---------------------
Nothing in `solution.py` changes. New surface only:

* `BadgeEngine.subscribe_to(service)` — registers itself via the public `ForumService.subscribe`.
* `BadgeEngine.badges_of(user_id) -> frozenset[str]` and `.awards` (ordered award log).
* `BadgedAuthorSearch(inner, engine, badge)` — a `SearchStrategy` you can hand to `set_search`.

Constraints preserved: badges are awarded at most once per (user, badge); the engine never
mutates reputation, posts, or votes; it only reads. Because `on_event` fires after the service has
applied its state change, criteria may inspect `post.score`, `post.view_count`, etc. and see the
post-change value.

Seam used: the `ForumObserver` protocol and the `SearchStrategy` protocol. Zero core changes.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Iterable, Protocol

from solution import (
    Answer,
    ForumService,
    Question,
    SearchStrategy,
    StandardReputationRules,
    TagIndexSearch,
    TitleKeywordSearch,
    Votable,
    VoteType,
)

# ---------------------------------------------------------------------------
# Badge rules
# ---------------------------------------------------------------------------


class BadgeRule(Protocol):
    """One badge. `name` identifies it; `earned_by` returns the user ids that just qualified."""

    name: str

    def earned_by(self, event: str, post: Votable, actor_id: str) -> Iterable[str]: ...


@dataclass(frozen=True, slots=True)
class ActorEventBadge:
    """Awarded to the actor when a named event fires and an optional predicate holds.

    Covers Critic (first downvote cast), Commentator (a comment posted), Teacher (posted an
    answer that reached score 1).
    """

    name: str
    event: str
    predicate: Callable[[Votable], bool] = lambda post: True

    def earned_by(self, event: str, post: Votable, actor_id: str) -> Iterable[str]:
        if event == self.event and self.predicate(post):
            return (actor_id,)
        return ()


@dataclass(frozen=True, slots=True)
class AuthorScoreBadge:
    """Awarded to the *author* of the post once its score crosses a threshold.

    Nice Answer (answer at +2), Good Question (question at +2). The actor is the voter, not the
    person who earns it — which is exactly why the rule interface returns ids rather than assuming
    the actor.
    """

    name: str
    threshold: int
    kind: type[Votable] = Votable

    def earned_by(self, event: str, post: Votable, actor_id: str) -> Iterable[str]:
        if not event.startswith("VOTE_") or not isinstance(post, self.kind):
            return ()
        return (post.author_id,) if post.score >= self.threshold else ()


@dataclass(frozen=True, slots=True)
class AcceptBadge:
    """Student: the asker accepted an answer. Scholar: the answerer got accepted."""

    name: str
    to_asker: bool

    def earned_by(self, event: str, post: Votable, actor_id: str) -> Iterable[str]:
        if event != "ACCEPTED" or not isinstance(post, Answer):
            return ()
        return (actor_id,) if self.to_asker else (post.author_id,)


def default_rules() -> list[BadgeRule]:
    return [
        AcceptBadge("Student", to_asker=True),
        AcceptBadge("Scholar", to_asker=False),
        ActorEventBadge("Critic", "VOTE_DOWN"),
        ActorEventBadge("Commentator", "COMMENTED"),
        ActorEventBadge("Teacher", "ANSWERED"),
        AuthorScoreBadge("Nice Answer", 2, Answer),
        AuthorScoreBadge("Good Question", 2, Question),
    ]


# ---------------------------------------------------------------------------
# The engine — a ForumObserver
# ---------------------------------------------------------------------------


class BadgeEngine:
    """Reads the event stream, writes nothing back. Idempotent per (user, badge)."""

    def __init__(self, rules: Iterable[BadgeRule] | None = None) -> None:
        self._rules: list[BadgeRule] = list(rules) if rules is not None else default_rules()
        self._held: dict[str, set[str]] = defaultdict(set)
        self.awards: list[tuple[str, str, int]] = []  # (user_id, badge, post_id)

    def subscribe_to(self, service: ForumService) -> BadgeEngine:
        service.subscribe(self)
        return self

    def on_event(self, event: str, post: Votable, user_id: str) -> None:
        for rule in self._rules:
            for earner in rule.earned_by(event, post, user_id):
                if rule.name not in self._held[earner]:
                    self._held[earner].add(rule.name)
                    self.awards.append((earner, rule.name, post.post_id))

    def badges_of(self, user_id: str) -> frozenset[str]:
        return frozenset(self._held.get(user_id, ()))

    def holders(self, badge: str) -> frozenset[str]:
        return frozenset(u for u, badges in self._held.items() if badge in badges)


# ---------------------------------------------------------------------------
# A search filter behind the existing strategy seam
# ---------------------------------------------------------------------------


class BadgedAuthorSearch:
    """Decorator over any `SearchStrategy`: keep only hits whose author holds `badge`.

    Composition, not inheritance — it works over the tag index and the keyword ranker alike, and
    preserves whatever ordering the inner strategy produced.
    """

    def __init__(self, inner: SearchStrategy, engine: BadgeEngine, badge: str) -> None:
        self._inner = inner
        self._engine = engine
        self._badge = badge

    def search(self, query: str, questions: Iterable[Question]) -> list[Question]:
        hits = self._inner.search(query, questions)
        return [q for q in hits if self._badge in self._engine.badges_of(q.author_id)]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 500))
    index = TagIndexSearch()
    service = ForumService(StandardReputationRules(), index, lambda: next(ticks))
    badges = BadgeEngine().subscribe_to(service)

    service.register("asha", "Asha", reputation=200)
    service.register("bala", "Bala", reputation=800)
    service.register("chen", "Chen", reputation=120)

    q = service.ask("asha", "Why is my GIL loop slow?", "eight threads, same runtime", ["python"])
    a = service.answer("bala", q, "CPU-bound work needs processes.")
    assert badges.badges_of("bala") == frozenset({"Teacher"}), badges.badges_of("bala")
    assert badges.badges_of("asha") == frozenset(), "asking is not a badge"

    # One upvote is not enough; two crosses the Nice Answer threshold.
    service.vote("asha", a, VoteType.UP)
    assert badges.badges_of("bala") == frozenset({"Teacher"}), "score 1 is below threshold"
    service.vote("chen", a, VoteType.UP)
    assert a.score == 2, a.score
    assert badges.badges_of("bala") == frozenset({"Teacher", "Nice Answer"})

    # Re-crossing the threshold does not re-award: awards are unique per (user, badge).
    weak = service.answer("bala", q, "also try multiprocessing.Pool")
    service.vote("asha", weak, VoteType.UP)
    service.vote("chen", weak, VoteType.UP)
    assert [aw for aw in badges.awards if aw[1] == "Nice Answer"] == [("bala", "Nice Answer", 2)]

    # Downvoting earns Critic — for the voter, on a post they do not own.
    service.vote("bala", q, VoteType.DOWN)
    assert badges.badges_of("bala") == frozenset({"Teacher", "Nice Answer", "Critic"})

    # Accepting splits two ways: Student to the asker, Scholar to the answerer.
    service.accept_answer("asha", q, a)
    assert badges.badges_of("asha") == frozenset({"Student"}), badges.badges_of("asha")
    assert "Scholar" in badges.badges_of("bala")

    service.comment("chen", a, "this matches the docs")
    assert badges.badges_of("chen") == frozenset({"Commentator"})

    print(f"awards in order: {badges.awards}")
    assert badges.awards == [
        ("bala", "Teacher", 2),
        ("bala", "Nice Answer", 2),
        ("bala", "Critic", 1),
        ("asha", "Student", 2),
        ("bala", "Scholar", 2),
        ("chen", "Commentator", 2),
    ], badges.awards

    # -- the search filter, over both strategies --------------------------------
    service.ask("chen", "How does the Rust borrow checker work?", "lifetimes", ["rust"])
    service.ask("bala", "Threading vs multiprocessing", "python choice", ["python"])
    plain = service.search("python")
    print(f"tag search [python] -> {[h.post_id for h in plain]}")
    assert [h.post_id for h in plain] == [6, 1], [h.post_id for h in plain]

    service.set_search(BadgedAuthorSearch(index, badges, "Scholar"))
    scholarly = service.search("python")
    print(f"[python] authored by a Scholar -> {[h.post_id for h in scholarly]}")
    assert [h.post_id for h in scholarly] == [6], "only Bala holds Scholar"

    service.set_search(BadgedAuthorSearch(TitleKeywordSearch(), badges, "Commentator"))
    by_keyword = service.search("borrow checker")
    print(f"keyword 'borrow checker' by a Commentator -> {[h.post_id for h in by_keyword]}")
    assert [h.post_id for h in by_keyword] == [5], "Chen wrote the Rust question and comments"

    service.set_search(BadgedAuthorSearch(TitleKeywordSearch(), badges, "Student"))
    assert service.search("borrow checker") == [], "Chen is not a Student"

    print("extension 1 ok")


if __name__ == "__main__":
    main()
