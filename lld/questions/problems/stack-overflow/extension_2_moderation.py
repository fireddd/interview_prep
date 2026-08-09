"""Extension 2 — closing, reopening and duplicate-marking questions.

What it adds
------------
A `ModerationService` that wraps `ForumService` and gives a question a *lifecycle state*
(OPEN / CLOSED / REOPENED) plus a close reason, one of which is DUPLICATE and carries the id of
the canonical question. Closing is a community action: close votes accumulate from distinct
users with enough reputation, and the question closes when the quorum is reached.

The interesting part is what a closed question still is. A closed question is frozen for *new*
contribution but not retroactively invalidated:

  * new answers are refused (`QuestionClosedError`) — that is the whole point of closing;
  * existing answers keep their scores, their votes, and their accepted flag;
  * voting on the question and on its existing answers still works, because a vote is a
    statement about whether a post was useful, and closing does not make a past answer less
    useful. Reputation already earned is never clawed back;
  * the asker may still accept one of the existing answers — a closed-as-duplicate question with
    a good answer is still a landing page someone arrived at from search;
  * a duplicate chain is walked to its canonical head, and cycles are refused.

Client-contract delta
---------------------
`solution.py` is untouched. Callers who want moderation route *writes* through the wrapper:

* `mod.answer(author_id, question, body)` — same signature as `ForumService.answer`, raises
  `QuestionClosedError` if the question is not open. `ForumService.answer` still accepts
  everything; the wrapper is the enforcement point, so the constraint is opt-in per deployment.
* `mod.close_vote(voter_id, question, reason, duplicate_of=None) -> QuestionState`
* `mod.reopen_vote(voter_id, question) -> QuestionState`
* `mod.state_of(question) -> ModerationRecord`
* `mod.canonical(question) -> Question` — follows the duplicate chain to its head.
* `OpenQuestionsOnly(inner, mod)` — a `SearchStrategy` decorator hiding closed questions.
* New errors: `QuestionClosedError`, `AlreadyVotedToCloseError`, `DuplicateChainError`.

New invariants: one close vote per user per question; a user's close vote is cleared when the
question reopens, so the same user may vote to close it again after new evidence; a question can
only be marked duplicate of a question that does not (transitively) point back at it.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable

from solution import (
    Answer,
    ForumError,
    ForumService,
    InsufficientReputationError,
    Question,
    SearchStrategy,
    StandardReputationRules,
    TagIndexSearch,
    Votable,
    VoteType,
)

# ---------------------------------------------------------------------------
# Errors and state
# ---------------------------------------------------------------------------


class QuestionClosedError(ForumError):
    """The question is closed to new contributions."""


class AlreadyVotedToCloseError(ForumError):
    """This user has already cast a close (or reopen) vote on this question."""


class DuplicateChainError(ForumError):
    """The duplicate target is missing, is the question itself, or would form a cycle."""


class QuestionState(Enum):
    OPEN = "open"
    CLOSED = "closed"
    REOPENED = "reopened"  # was closed, community reversed it; open for writes again

    @property
    def accepts_answers(self) -> bool:
        return self is not QuestionState.CLOSED


class CloseReason(Enum):
    DUPLICATE = "duplicate"
    OFF_TOPIC = "off-topic"
    NEEDS_DETAIL = "needs detail or clarity"
    OPINION_BASED = "opinion-based"


@dataclass(slots=True)
class ModerationRecord:
    """Per-question moderation state. Kept beside the question, not inside it — the wrapper owns
    the lifecycle, so a deployment without moderation carries no extra field."""

    state: QuestionState = QuestionState.OPEN
    reason: CloseReason | None = None
    duplicate_of: int | None = None
    closed_at: float | None = None
    close_votes: dict[str, CloseReason] = field(default_factory=dict)
    reopen_votes: set[str] = field(default_factory=set)
    history: list[tuple[str, str]] = field(default_factory=list)  # (action, detail)


# ---------------------------------------------------------------------------
# The wrapper
# ---------------------------------------------------------------------------


class ModerationService:
    """Composition over `ForumService`: it holds one, it does not subclass it.

    Reads that need no policy (`vote`, `accept_answer`, `search`, `user`) are delegated verbatim,
    which is the honest statement that closing does not change them.
    """

    def __init__(
        self,
        service: ForumService,
        quorum: int = 3,
        close_vote_reputation: int = 500,
    ) -> None:
        self._service = service
        self._quorum = quorum
        self._needed_rep = close_vote_reputation
        self._records: dict[int, ModerationRecord] = {}
        self._lock = threading.RLock()

    # -- delegation ---------------------------------------------------------

    def __getattr__(self, name: str):  # ask, comment, vote, accept_answer, user, search, ...
        return getattr(self._service, name)

    @property
    def service(self) -> ForumService:
        return self._service

    # -- state --------------------------------------------------------------

    def state_of(self, question: Question) -> ModerationRecord:
        with self._lock:
            return self._records.setdefault(question.post_id, ModerationRecord())

    def is_open(self, question: Question) -> bool:
        return self.state_of(question).state.accepts_answers

    # -- the one write that changes ----------------------------------------

    def answer(self, author_id: str, question: Question, body: str) -> Answer:
        record = self.state_of(question)
        if not record.state.accepts_answers:
            detail = f" (duplicate of #{record.duplicate_of})" if record.duplicate_of else ""
            raise QuestionClosedError(
                f"question {question.post_id} is closed as {record.reason.value}{detail}"
            )
        return self._service.answer(author_id, question, body)

    # -- close / reopen -----------------------------------------------------

    def close_vote(
        self,
        voter_id: str,
        question: Question,
        reason: CloseReason,
        duplicate_of: Question | None = None,
    ) -> QuestionState:
        voter = self._service.user(voter_id)
        if voter.reputation < self._needed_rep:
            raise InsufficientReputationError(
                f"close voting needs {self._needed_rep} reputation, "
                f"{voter_id} has {voter.reputation}"
            )
        if reason is CloseReason.DUPLICATE:
            if duplicate_of is None:
                raise DuplicateChainError("closing as duplicate needs a target question")
            self._check_chain(question, duplicate_of)
        with self._lock:
            record = self.state_of(question)
            if not record.state.accepts_answers:
                raise QuestionClosedError(f"question {question.post_id} is already closed")
            if voter_id in record.close_votes:
                raise AlreadyVotedToCloseError(f"{voter_id} already voted to close")
            record.close_votes[voter_id] = reason
            record.history.append(("close_vote", f"{voter_id}:{reason.value}"))
            if len(record.close_votes) >= self._quorum:
                record.state = QuestionState.CLOSED
                record.reason = self._majority_reason(record)
                record.closed_at = self._service._clock()
                if record.reason is CloseReason.DUPLICATE and duplicate_of is not None:
                    record.duplicate_of = duplicate_of.post_id
                record.reopen_votes.clear()
                record.history.append(("closed", record.reason.value))
            return record.state

    def reopen_vote(self, voter_id: str, question: Question) -> QuestionState:
        voter = self._service.user(voter_id)
        if voter.reputation < self._needed_rep:
            raise InsufficientReputationError(
                f"reopen voting needs {self._needed_rep} reputation, "
                f"{voter_id} has {voter.reputation}"
            )
        with self._lock:
            record = self.state_of(question)
            if record.state.accepts_answers:
                raise QuestionClosedError(f"question {question.post_id} is not closed")
            if voter_id in record.reopen_votes:
                raise AlreadyVotedToCloseError(f"{voter_id} already voted to reopen")
            record.reopen_votes.add(voter_id)
            record.history.append(("reopen_vote", voter_id))
            if len(record.reopen_votes) >= self._quorum:
                record.state = QuestionState.REOPENED
                record.reason = None
                record.duplicate_of = None
                record.closed_at = None
                # Cleared so the same users may close it again if it stays bad.
                record.close_votes.clear()
                record.history.append(("reopened", ""))
            return record.state

    # -- duplicate chains ---------------------------------------------------

    def canonical(self, question: Question) -> Question:
        """Follow duplicate_of to the head of the chain. Terminates: cycles are refused on write."""
        seen: set[int] = set()
        current = question
        while True:
            record = self.state_of(current)
            target = record.duplicate_of
            if target is None:
                return current
            if target in seen:  # pragma: no cover - prevented by _check_chain
                raise DuplicateChainError(f"duplicate cycle at question {target}")
            seen.add(target)
            current = self._service.questions[target]

    def _check_chain(self, question: Question, target: Question) -> None:
        if target.post_id == question.post_id:
            raise DuplicateChainError("a question cannot duplicate itself")
        if target.post_id not in self._service.questions:
            raise DuplicateChainError(f"no such question {target.post_id}")
        walker = target
        seen = {question.post_id}
        while True:
            if walker.post_id in seen:
                raise DuplicateChainError(
                    f"marking {question.post_id} as a duplicate of {target.post_id} "
                    f"would form a cycle"
                )
            seen.add(walker.post_id)
            nxt = self.state_of(walker).duplicate_of
            if nxt is None:
                return
            walker = self._service.questions[nxt]

    @staticmethod
    def _majority_reason(record: ModerationRecord) -> CloseReason:
        tally: dict[CloseReason, int] = {}
        for reason in record.close_votes.values():
            tally[reason] = tally.get(reason, 0) + 1
        return max(tally.items(), key=lambda kv: (kv[1], -list(CloseReason).index(kv[0])))[0]


# ---------------------------------------------------------------------------
# Search decorator: closed questions drop out of navigation, not out of history
# ---------------------------------------------------------------------------


class OpenQuestionsOnly:
    def __init__(self, inner: SearchStrategy, moderation: ModerationService) -> None:
        self._inner = inner
        self._mod = moderation

    def search(self, query: str, questions: Iterable[Question]) -> list[Question]:
        return [q for q in self._inner.search(query, questions) if self._mod.is_open(q)]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 500))
    index = TagIndexSearch()
    service = ForumService(StandardReputationRules(), index, lambda: next(ticks))
    mod = ModerationService(service, quorum=3, close_vote_reputation=500)

    asker = service.register("asha", "Asha", reputation=200)
    answerer = service.register("bala", "Bala", reputation=800)
    for uid, name in (("mo1", "Mod One"), ("mo2", "Mod Two"), ("mo3", "Mod Three")):
        service.register(uid, name, reputation=900)
    service.register("dev", "Dev", reputation=60)

    canonical_q = mod.ask("bala", "What is the GIL?", "the canonical explainer", ["python"])
    q = mod.ask("asha", "Why no speedup with threads?", "eight threads, same time", ["python"])
    a1 = mod.answer("bala", q, "CPU-bound work needs processes.")
    a2 = mod.answer("mo1", q, "Use multiprocessing.")

    mod.vote("mo1", a1, VoteType.UP)
    mod.vote("mo2", a1, VoteType.UP)
    bala_rep_before_close = answerer.reputation
    assert a1.score == 2 and bala_rep_before_close == 800 + 20, answerer.reputation

    # --- close votes accumulate; quorum flips the state ------------------------
    assert mod.close_vote("mo1", q, CloseReason.DUPLICATE, canonical_q) is QuestionState.OPEN
    assert mod.close_vote("mo2", q, CloseReason.DUPLICATE, canonical_q) is QuestionState.OPEN
    assert mod.is_open(q), "two of three votes is not a close"
    state = mod.close_vote("mo3", q, CloseReason.DUPLICATE, canonical_q)
    print(f"question #{q.post_id} -> {state.value} as {mod.state_of(q).reason.value} "
          f"of #{mod.state_of(q).duplicate_of}")
    assert state is QuestionState.CLOSED
    assert mod.state_of(q).duplicate_of == canonical_q.post_id
    assert mod.state_of(q).closed_at == 7.0, mod.state_of(q).closed_at

    # --- what a closed question refuses ----------------------------------------
    for action, err in (
        (lambda: mod.answer("dev", q, "late answer"), QuestionClosedError),
        (lambda: mod.close_vote("mo1", q, CloseReason.OFF_TOPIC), QuestionClosedError),
        (lambda: mod.close_vote("dev", canonical_q, CloseReason.OPINION_BASED),
         InsufficientReputationError),
    ):
        try:
            action()
        except err as exc:
            print(f"rejected: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"expected {err.__name__}")

    # --- what a closed question keeps ------------------------------------------
    assert a1.score == 2 and a2.score == 0, "existing answers keep their scores"
    assert answerer.reputation == bala_rep_before_close, "no reputation clawback on close"

    rep_before = answerer.reputation
    mod.vote("mo3", a1, VoteType.UP)  # voting on an existing answer still works
    print(f"vote on an answer to a closed question: score {a1.score}, "
          f"Bala {rep_before} -> {answerer.reputation}")
    assert a1.score == 3 and answerer.reputation == rep_before + 10

    q_rep_before = asker.reputation
    mod.vote("bala", q, VoteType.DOWN)  # the closed question itself is still votable
    assert q.score == -1 and asker.reputation == q_rep_before - 2, asker.reputation

    # The asker can still accept: a closed page is still a landing page.
    accept_before = answerer.reputation
    mod.accept_answer("asha", q, a1)
    print(f"accepted #{a1.post_id} on a closed question: Bala +"
          f"{answerer.reputation - accept_before}")
    assert q.accepted_answer_id == a1.post_id and a1.accepted is True
    assert answerer.reputation == accept_before + 15
    assert mod.answers_ranked(q)[0] is a1, "ranking is unaffected by closure"

    # --- duplicate chains -------------------------------------------------------
    assert mod.canonical(q) is canonical_q
    assert mod.canonical(canonical_q) is canonical_q, "the head is its own canonical"

    third = mod.ask("dev", "Threads and the GIL again", "same question a third time", ["python"])
    for uid in ("mo1", "mo2", "mo3"):
        mod.close_vote(uid, third, CloseReason.DUPLICATE, q)
    assert mod.state_of(third).duplicate_of == q.post_id
    assert mod.canonical(third) is canonical_q, "the chain resolves to the head"

    try:  # canonical -> q -> canonical would be a cycle
        mod.close_vote("mo1", canonical_q, CloseReason.DUPLICATE, third)
    except DuplicateChainError as exc:
        print(f"rejected: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expected DuplicateChainError")
    assert mod.state_of(canonical_q).close_votes == {}, "a refused close leaves no vote behind"

    try:
        mod.close_vote("mo2", canonical_q, CloseReason.DUPLICATE, canonical_q)
    except DuplicateChainError as exc:
        print(f"rejected: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expected DuplicateChainError")

    # --- search hides closed questions without deleting them --------------------
    plain = [h.post_id for h in mod.search("python")]
    service.set_search(OpenQuestionsOnly(index, mod))
    visible = [h.post_id for h in mod.search("python")]
    print(f"[python] all -> {plain}, open only -> {visible}")
    assert sorted(plain) == [1, 2, 5] and visible == [1], "only the canonical stays visible"

    # --- reopening ---------------------------------------------------------------
    for uid in ("mo1", "mo2"):
        assert mod.reopen_vote(uid, q) is QuestionState.CLOSED
    reopened = mod.reopen_vote("mo3", q)
    print(f"question #{q.post_id} -> {reopened.value}; duplicate_of cleared")
    assert reopened is QuestionState.REOPENED
    assert mod.state_of(q).duplicate_of is None and mod.state_of(q).reason is None
    assert mod.canonical(q) is q, "reopening breaks the duplicate link"
    assert mod.canonical(third) is q, "third still points at q, which is now the head"

    late = mod.answer("dev", q, "a genuinely new answer after reopening")
    assert late in q.answers and len(q.answers) == 3
    assert q.accepted_answer_id == a1.post_id, "reopening does not un-accept"
    assert [h.post_id for h in mod.search("python")] == [1, 2], "reopened rejoins navigation"

    # Close votes were cleared, so the same moderator may vote to close it again. The state stays
    # REOPENED (not OPEN) until a fresh quorum lands — the history of the question is visible in
    # its state, not erased by reopening.
    assert mod.close_vote("mo1", q, CloseReason.NEEDS_DETAIL) is QuestionState.REOPENED
    assert mod.state_of(q).close_votes == {"mo1": CloseReason.NEEDS_DETAIL}

    print(f"moderation history for #{q.post_id}: {[h[0] for h in mod.state_of(q).history]}")
    print("extension 2 ok")


if __name__ == "__main__":
    main()
