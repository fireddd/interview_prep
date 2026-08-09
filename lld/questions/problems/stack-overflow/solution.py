"""Stack Overflow — questions, answers, comments, voting, tags and reputation.

Central abstraction: `Votable`, the base for anything that can be voted on, which is where the
reputation rules attach. Voting is the contended write and the place the business rules live
(no self-votes, one vote per user, asymmetric reputation, downvote cost to the voter). Patterns:
Template Method on `Votable`, Strategy for `ReputationRules` and `SearchStrategy`, Observer.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Protocol

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ForumError(Exception):
    """Base class for failures raised by this module."""


class UnknownUserError(ForumError):
    """No user registered under that id."""


class SelfVoteError(ForumError):
    """A user tried to vote on their own post."""


class DuplicateVoteError(ForumError):
    """A user tried to cast the same vote twice."""


class InsufficientReputationError(ForumError):
    """The action requires more reputation than the user has."""


class AnswerAlreadyAcceptedError(ForumError):
    """The question already has an accepted answer."""


class NotQuestionOwnerError(ForumError):
    """Only the asker may accept an answer."""


class InvalidPostError(ForumError):
    """Post content or tag set failed validation."""


# ---------------------------------------------------------------------------
# Users and tags
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class User:
    user_id: str
    name: str
    reputation: int = 1


class Privilege(Enum):
    """Reputation gates, as a closed set. Values are the thresholds."""

    COMMENT = 5
    UPVOTE = 15
    DOWNVOTE = 50
    EDIT_OTHERS = 200


@dataclass(frozen=True, slots=True)
class Tag:
    name: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.#-]{0,24}", self.name):
            raise InvalidPostError(f"invalid tag: {self.name!r}")


# ---------------------------------------------------------------------------
# Voting core
# ---------------------------------------------------------------------------


class VoteType(Enum):
    UP = 1
    DOWN = -1


@dataclass(frozen=True, slots=True)
class Vote:
    voter_id: str
    vote: VoteType
    cast_at: float


class Votable(ABC):
    """Template Method. `cast_vote` is the invariant algorithm — reject self-votes, reject
    duplicates, apply or flip the vote, recompute the score — and subclasses supply only the
    reputation deltas via `reputation_delta`. That is what keeps the rule 'an answer upvote is
    worth 10 but a question upvote is worth 5' out of the voting code.
    """

    def __init__(self, post_id: int, author_id: str, body: str, created_at: float) -> None:
        if not body.strip():
            raise InvalidPostError("body must not be empty")
        self.post_id = post_id
        self.author_id = author_id
        self.body = body
        self.created_at = created_at
        self.comments: list[Comment] = []
        self._votes: dict[str, Vote] = {}
        self._lock = threading.Lock()  # votes are the hot contended write on a popular post

    @property
    def score(self) -> int:
        return sum(v.vote.value for v in self._votes.values())

    @property
    def vote_count(self) -> int:
        return len(self._votes)

    def voted(self, user_id: str) -> VoteType | None:
        existing = self._votes.get(user_id)
        return existing.vote if existing else None

    def cast_vote(self, voter: User, vote: VoteType, now: float) -> None:
        if voter.user_id == self.author_id:
            raise SelfVoteError(f"{voter.user_id} cannot vote on their own post")
        with self._lock:
            existing = self._votes.get(voter.user_id)
            if existing is not None and existing.vote is vote:
                raise DuplicateVoteError(f"{voter.user_id} already cast {vote.name}")
            self._votes[voter.user_id] = Vote(voter.user_id, vote, now)

    @abstractmethod
    def reputation_delta(self, vote: VoteType) -> tuple[int, int]:
        """(author delta, voter delta) for one vote of this type on this kind of post."""

    def add_comment(self, comment: Comment) -> None:
        self.comments.append(comment)


@dataclass(frozen=True, slots=True)
class Comment:
    """Comments are not votable in this model — a deliberate narrowing that removes a whole
    branch of reputation rules without losing anything interesting."""

    comment_id: int
    author_id: str
    body: str
    created_at: float


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------


class Question(Votable):
    def __init__(
        self,
        post_id: int,
        author_id: str,
        title: str,
        body: str,
        tags: Iterable[Tag],
        created_at: float,
    ) -> None:
        super().__init__(post_id, author_id, body, created_at)
        tag_set = frozenset(tags)
        if not 1 <= len(tag_set) <= 5:
            raise InvalidPostError("a question needs between 1 and 5 tags")
        if not title.strip():
            raise InvalidPostError("title must not be empty")
        self.title = title
        self.tags = tag_set
        self.answers: list[Answer] = []
        self.accepted_answer_id: int | None = None
        self.view_count = 0

    def reputation_delta(self, vote: VoteType) -> tuple[int, int]:
        # Question upvotes are worth half an answer's: the site rewards answering.
        return (5, 0) if vote is VoteType.UP else (-2, 0)

    def accept(self, answer: Answer, by_user_id: str) -> None:
        if by_user_id != self.author_id:
            raise NotQuestionOwnerError("only the asker can accept an answer")
        if self.accepted_answer_id is not None:
            raise AnswerAlreadyAcceptedError(f"question {self.post_id} already has an answer")
        if answer.question_id != self.post_id:
            raise InvalidPostError("answer does not belong to this question")
        self.accepted_answer_id = answer.post_id
        answer.accepted = True


class Answer(Votable):
    def __init__(
        self, post_id: int, question_id: int, author_id: str, body: str, created_at: float
    ) -> None:
        super().__init__(post_id, author_id, body, created_at)
        self.question_id = question_id
        self.accepted = False

    def reputation_delta(self, vote: VoteType) -> tuple[int, int]:
        # The asymmetry that defines the site: upvotes are generous, downvotes cost the voter
        # one point so downvoting is never free.
        return (10, 0) if vote is VoteType.UP else (-2, -1)


# ---------------------------------------------------------------------------
# Strategy seam 1: reputation rules
# ---------------------------------------------------------------------------


class ReputationRules(ABC):
    """Where the site's economics live. Communities fork these constantly (a company-internal
    instance usually disables downvote penalties), so they are a policy object, not constants."""

    @abstractmethod
    def on_vote(self, post: Votable, vote: VoteType) -> tuple[int, int]: ...

    @abstractmethod
    def on_accept(self, answer: Answer) -> tuple[int, int]:
        """(answerer delta, asker delta) when an answer is accepted."""

    @abstractmethod
    def privilege_for(self, action: Privilege) -> int: ...


class StandardReputationRules(ReputationRules):
    """Defaults close to the real site."""

    ACCEPT_ANSWERER = 15
    ACCEPT_ASKER = 2

    def on_vote(self, post: Votable, vote: VoteType) -> tuple[int, int]:
        return post.reputation_delta(vote)

    def on_accept(self, answer: Answer) -> tuple[int, int]:
        return self.ACCEPT_ANSWERER, self.ACCEPT_ASKER

    def privilege_for(self, action: Privilege) -> int:
        return action.value


class LenientReputationRules(StandardReputationRules):
    """An internal deployment: no downvote penalty for the voter, no privilege gates. Shows the
    seam — the whole policy change is one small subclass, not edits to the voting path."""

    def on_vote(self, post: Votable, vote: VoteType) -> tuple[int, int]:
        author_delta, _ = post.reputation_delta(vote)
        return author_delta, 0

    def privilege_for(self, action: Privilege) -> int:
        return 0


# ---------------------------------------------------------------------------
# Strategy seam 2: search
# ---------------------------------------------------------------------------


class SearchStrategy(Protocol):
    """The seam a real deployment replaces with Elasticsearch. Keeping it a protocol means the
    service never learns what an index is."""

    def search(self, query: str, questions: Iterable[Question]) -> list[Question]: ...


class TagIndexSearch:
    """Inverted index over tags, maintained on write. Exact, cheap, and what most Stack Overflow
    navigation actually is: [python] [threading] rather than free text."""

    def __init__(self) -> None:
        self._by_tag: dict[str, set[int]] = defaultdict(set)
        self._by_id: dict[int, Question] = {}

    def index(self, question: Question) -> None:
        self._by_id[question.post_id] = question
        for tag in question.tags:
            self._by_tag[tag.name].add(question.post_id)

    def search(self, query: str, questions: Iterable[Question]) -> list[Question]:
        wanted = [t.strip("[]") for t in query.split() if t]
        if not wanted:
            return []
        ids = set(self._by_tag.get(wanted[0], set()))
        for tag in wanted[1:]:
            ids &= self._by_tag.get(tag, set())
        hits = [self._by_id[i] for i in ids]
        hits.sort(key=lambda q: (-q.score, q.post_id))
        return hits


class TitleKeywordSearch:
    """Naive relevance over titles and bodies: term overlap, tie-broken by score. Stands in for
    a real ranker and proves the interface is not shaped around the tag index."""

    def search(self, query: str, questions: Iterable[Question]) -> list[Question]:
        terms = {t.lower() for t in re.findall(r"\w+", query)}
        scored: list[tuple[int, int, Question]] = []
        for question in questions:
            text = {t.lower() for t in re.findall(r"\w+", f"{question.title} {question.body}")}
            overlap = len(terms & text)
            if overlap:
                scored.append((-overlap, -question.score, question))
        scored.sort(key=lambda triple: (triple[0], triple[1], triple[2].post_id))
        return [q for _, _, q in scored]


# ---------------------------------------------------------------------------
# Observer seam
# ---------------------------------------------------------------------------


class ForumObserver(Protocol):
    def on_event(self, event: str, post: Votable, user_id: str) -> None: ...


class ReputationLog:
    def __init__(self) -> None:
        self.events: list[tuple[str, int, str]] = []

    def on_event(self, event: str, post: Votable, user_id: str) -> None:
        self.events.append((event, post.post_id, user_id))


class TagSubscriptionNotifier:
    """Second observer: users watching a tag get pinged when a question carrying it is asked."""

    def __init__(self) -> None:
        self.watchers: dict[str, set[str]] = defaultdict(set)
        self.notifications: list[tuple[str, int]] = []

    def watch(self, user_id: str, tag: str) -> None:
        self.watchers[tag].add(user_id)

    def on_event(self, event: str, post: Votable, user_id: str) -> None:
        if event != "ASKED" or not isinstance(post, Question):
            return
        for tag in sorted(t.name for t in post.tags):
            for watcher in sorted(self.watchers.get(tag, ())):
                self.notifications.append((watcher, post.post_id))


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class ForumService:
    """Facade. Owns users and the post registry; delegates rules, search and notification."""

    def __init__(
        self,
        rules: ReputationRules | None = None,
        search: SearchStrategy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._users: dict[str, User] = {}
        self._questions: dict[int, Question] = {}
        self._posts: dict[int, Votable] = {}
        self._rules = rules or StandardReputationRules()
        self._search = search or TagIndexSearch()
        self._clock = clock
        self._ids = itertools.count(1)
        self._observers: list[ForumObserver] = []
        self._lock = threading.RLock()  # guards reputation, which many votes update at once

    @property
    def questions(self) -> dict[int, Question]:
        return self._questions

    def subscribe(self, observer: ForumObserver) -> None:
        self._observers.append(observer)

    def set_search(self, search: SearchStrategy) -> None:
        self._search = search

    def register(self, user_id: str, name: str, reputation: int = 1) -> User:
        user = User(user_id, name, reputation)
        self._users[user_id] = user
        return user

    def user(self, user_id: str) -> User:
        try:
            return self._users[user_id]
        except KeyError as exc:
            raise UnknownUserError(user_id) from exc

    # -- posting ------------------------------------------------------------

    def ask(self, author_id: str, title: str, body: str, tags: Iterable[str]) -> Question:
        question = Question(
            next(self._ids), author_id, title, body, [Tag(t) for t in tags], self._clock()
        )
        with self._lock:
            self._questions[question.post_id] = question
            self._posts[question.post_id] = question
        if isinstance(self._search, TagIndexSearch):
            self._search.index(question)
        self._emit("ASKED", question, author_id)
        return question

    def answer(self, author_id: str, question: Question, body: str) -> Answer:
        answer = Answer(next(self._ids), question.post_id, author_id, body, self._clock())
        with self._lock:
            question.answers.append(answer)
            self._posts[answer.post_id] = answer
        self._emit("ANSWERED", answer, author_id)
        return answer

    def comment(self, author_id: str, post: Votable, body: str) -> Comment:
        author = self.user(author_id)
        threshold = self._rules.privilege_for(Privilege.COMMENT)
        if author.reputation < threshold:
            raise InsufficientReputationError(
                f"commenting needs {threshold} reputation, {author_id} has {author.reputation}"
            )
        comment = Comment(next(self._ids), author_id, body, self._clock())
        post.add_comment(comment)
        self._emit("COMMENTED", post, author_id)
        return comment

    # -- voting -------------------------------------------------------------

    def vote(self, voter_id: str, post: Votable, vote: VoteType) -> None:
        voter = self.user(voter_id)
        needed = self._rules.privilege_for(
            Privilege.UPVOTE if vote is VoteType.UP else Privilege.DOWNVOTE
        )
        if voter.reputation < needed:
            raise InsufficientReputationError(
                f"{vote.name.lower()}voting needs {needed} reputation, "
                f"{voter_id} has {voter.reputation}"
            )
        previous = post.voted(voter_id)
        post.cast_vote(voter, vote, self._clock())  # raises on self-vote or duplicate
        with self._lock:
            author = self.user(post.author_id)
            if previous is not None:  # a flip: undo the old deltas first
                old_author, old_voter = self._rules.on_vote(post, previous)
                author.reputation -= old_author
                voter.reputation -= old_voter
            author_delta, voter_delta = self._rules.on_vote(post, vote)
            author.reputation = max(1, author.reputation + author_delta)
            voter.reputation = max(1, voter.reputation + voter_delta)
        self._emit(f"VOTE_{vote.name}", post, voter_id)

    def accept_answer(self, asker_id: str, question: Question, answer: Answer) -> None:
        question.accept(answer, asker_id)
        with self._lock:
            answerer_delta, asker_delta = self._rules.on_accept(answer)
            self.user(answer.author_id).reputation += answerer_delta
            self.user(asker_id).reputation += asker_delta
        self._emit("ACCEPTED", answer, asker_id)

    # -- reading ------------------------------------------------------------

    def view(self, question: Question) -> Question:
        with self._lock:
            question.view_count += 1
        return question

    def search(self, query: str) -> list[Question]:
        return self._search.search(query, self._questions.values())

    def answers_ranked(self, question: Question) -> list[Answer]:
        """Accepted answer pinned to the top, then by score, then oldest first — the ordering
        that makes a question page useful rather than a popularity contest."""
        return sorted(
            question.answers, key=lambda a: (not a.accepted, -a.score, a.created_at)
        )

    def _emit(self, event: str, post: Votable, user_id: str) -> None:
        for observer in self._observers:
            observer.on_event(event, post, user_id)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    ticks = iter([float(i) for i in range(1, 500)])
    service = ForumService(StandardReputationRules(), TagIndexSearch(), lambda: next(ticks))
    log, tags = ReputationLog(), TagSubscriptionNotifier()
    service.subscribe(log)
    service.subscribe(tags)

    asker = service.register("asha", "Asha", reputation=60)
    expert = service.register("bala", "Bala", reputation=800)
    helper = service.register("chen", "Chen", reputation=120)
    newbie = service.register("dev", "Dev", reputation=2)
    tags.watch("chen", "python")

    q = service.ask(
        "asha",
        "Why does my GIL-bound loop not speed up with threads?",
        "I spawned eight threads and the runtime is identical. What am I missing?",
        ["python", "threading", "gil"],
    )
    print(f"asked #{q.post_id} with tags {sorted(t.name for t in q.tags)}")
    assert tags.notifications == [("chen", q.post_id)], "tag watcher was notified"

    a1 = service.answer("bala", q, "CPU-bound work needs processes; the GIL serialises bytecode.")
    a2 = service.answer("chen", q, "Try asyncio.")
    print(f"two answers posted: #{a1.post_id} by Bala, #{a2.post_id} by Chen")

    # --- voting and asymmetric reputation -------------------------------------
    before = expert.reputation
    service.vote("asha", a1, VoteType.UP)
    service.vote("chen", a1, VoteType.UP)
    print(f"answer #{a1.post_id} score {a1.score}, Bala's rep {before} -> {expert.reputation}")
    assert a1.score == 2 and expert.reputation == before + 20, "10 per answer upvote"

    q_before = asker.reputation
    service.vote("bala", q, VoteType.UP)
    print(f"question upvote gives the asker {asker.reputation - q_before}, not 10")
    assert asker.reputation == q_before + 5, "questions are worth half an answer"

    # --- downvoting costs the voter too ----------------------------------------
    helper_before, chen_answer_before = helper.reputation, a2.score
    service.vote("bala", a2, VoteType.DOWN)
    print(f"downvote: answer #{a2.post_id} score {chen_answer_before} -> {a2.score}, "
          f"Chen {helper_before} -> {helper.reputation}, Bala pays 1")
    assert a2.score == -1 and helper.reputation == helper_before - 2

    # --- flipping a vote reverses the old deltas -------------------------------
    rep_before = helper.reputation
    service.vote("bala", a2, VoteType.UP)
    print(f"vote flipped to UP: score {a2.score}, Chen's rep {rep_before} -> "
          f"{helper.reputation}")
    assert a2.score == 1 and a2.vote_count == 1, "one vote per user, flipped not doubled"
    assert helper.reputation == rep_before + 12, "undo the -2, apply the +10"

    # --- the rules the design exists to enforce --------------------------------
    for action, err in (
        (lambda: service.vote("asha", a1, VoteType.UP), DuplicateVoteError),
        (lambda: service.vote("bala", a1, VoteType.UP), SelfVoteError),
        (lambda: service.vote("dev", a1, VoteType.UP), InsufficientReputationError),
        (lambda: service.comment("dev", a1, "me too"), InsufficientReputationError),
    ):
        try:
            action()
        except err as exc:
            print(f"rejected: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"expected {err.__name__}")

    # --- accepting an answer ----------------------------------------------------
    bala_before, asha_before = expert.reputation, asker.reputation
    service.accept_answer("asha", q, a1)
    print(f"accepted #{a1.post_id}: Bala +{expert.reputation - bala_before}, "
          f"Asha +{asker.reputation - asha_before}")
    assert a1.accepted and q.accepted_answer_id == a1.post_id
    assert service.answers_ranked(q)[0] is a1, "accepted answer pins to the top"

    for action, err in (
        (lambda: service.accept_answer("asha", q, a2), AnswerAlreadyAcceptedError),
        (lambda: service.accept_answer("chen", q, a2), NotQuestionOwnerError),
    ):
        try:
            action()
        except err as exc:
            print(f"rejected: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"expected {err.__name__}")

    # --- search: two strategies over the same corpus ----------------------------
    service.ask("bala", "Threading vs multiprocessing in Python", "When to use each?",
                ["python", "threading"])
    service.ask("chen", "How does the Rust borrow checker work?", "Lifetimes confuse me.",
                ["rust"])
    hits = service.search("python threading")
    print(f"tag search [python][threading] -> {[h.post_id for h in hits]}")
    assert len(hits) == 2, "intersection of two tag postings lists"

    service.set_search(TitleKeywordSearch())
    keyword = service.search("borrow checker")
    print(f"keyword search 'borrow checker' -> {[h.title[:20] for h in keyword]}")
    assert len(keyword) == 1 and "Rust" in keyword[0].title

    # --- a lenient community swaps the whole economics --------------------------
    lenient = ForumService(LenientReputationRules(), TagIndexSearch(), lambda: next(ticks))
    lenient.register("x", "X", reputation=1)
    lenient.register("y", "Y", reputation=1)
    lq = lenient.ask("x", "internal question", "body", ["infra"])
    la = lenient.answer("x", lq, "self answer")
    lenient.vote("y", la, VoteType.DOWN)  # would need 50 rep on the standard rules
    print(f"lenient rules: rep-1 user may downvote; voter keeps {lenient.user('y').reputation}")
    assert lenient.user("y").reputation == 1, "no downvote penalty in this community"

    try:
        service.ask("asha", "no tags", "body", [])
    except InvalidPostError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a question needs at least one tag")

    print(f"reputation log recorded {len(log.events)} events")
    print("all stack-overflow invariants hold")


if __name__ == "__main__":
    demo()
