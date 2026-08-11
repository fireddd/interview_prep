"""Extension 3 — what reputation certifies once people optimise against it.

What it adds
------------
Reputation in `solution.py` is one integer meaning two incompatible things: a *score* (how much
the community liked what you wrote) and a *capability* (what buttons you may press). That is fine
until someone games it. Three attacks live inside the existing model, and every step of each one
is legal under the current rules:

1. **Vote rings.** Two accounts upvote each other's every post. Different users, no self-votes,
   no duplicates — `Votable.cast_vote` cannot see anything wrong, because the pattern only exists
   at the *pair* level, across posts.
2. **Self-answering.** Ask, answer yourself, accept your own answer. `Question.accept` checks only
   that the asker is the one accepting, and answering your own question is allowed, so this mints
   15 + 2 reputation with no outside endorsement at all.
3. **Post-hoc edits.** A question is answered, then edited into a different question. The answer's
   score was a statement about the *old* text; it now sits under text nobody voted on.

This extension adds `TrustLedger` — an append-only record of every reputation-affecting event with
its cause — plus `AuditedReputationRules`, a `ReputationRules` decorator that consults a set of
`TrustPolicy` objects and can *withhold* reputation at the moment it would be granted.
`RevisionLog` versions post bodies and separates "score" from "endorsement of this text".

The decision this forces
------------------------
Reputation stops certifying "this person is good" and starts certifying exactly one thing:

    this account's contributions have been endorsed by accounts that look independent of it,
    and nothing found since has withdrawn that endorsement.

Everything else the number used to imply — expertise, trustworthiness, that it will never move
down — the system explicitly refuses to promise. The refusal is encoded, not documented: trust is
withdrawn in two distinct ways, and they are not the same operation.

* **Escrow** — reputation that was *never paid*. `user.reputation` never saw it, so nothing is
  taken away from anyone; it sits in the ledger until a finding is cleared, then it is paid.
* **Sanction** — reputation that *was* paid and is later reclassified. Raw reputation is left
  alone (history is not rewritten) and the amount is subtracted from `effective` reputation, which
  is what privileges are actually gated on.

Client-contract delta
---------------------
`solution.py` is untouched, but two client-visible meanings change under audited rules:

* "An answer upvote is worth exactly +10 to the author" — asserted by `solution.py`'s own demo —
  is no longer true. `AuditedReputationRules.on_vote` may return `(0, voter_delta)`. It still holds
  under `StandardReputationRules`; the weakening is opt-in and visible in the constructor.
* Privileges gate on `TrustedForumService.effective(user_id)`, not `user.reputation`. A user with
  59 raw reputation and a 10-point sanction can no longer downvote, and gets the *new*
  `ReputationWithheldError` — distinguishable from `InsufficientReputationError`, so the UI can
  say "suspended pending review" rather than "earn more points", which are different sentences.
* `AuditedReputationRules` needs to know *who* is acting, which the `ReputationRules` interface
  deliberately does not carry. `TrustedForumService` supplies it via `reviewing`/`accepting`
  immediately before delegating — the honest cost of not changing the core interface.

New surface: `TrustLedger` (`record`, `sanction`, `effective`, `withheld`, `release`,
`entries_for`, `explain`), `TrustPolicy` with `VoteRingPolicy`, `SelfAnswerAcceptPolicy`,
`FreshAccountPolicy`; `AuditedReputationRules`; `RevisionLog`; `TrustedForumService`; errors
`ReputationWithheldError`, `StaleVoteError`.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Protocol

from solution import (
    Answer,
    ForumError,
    ForumService,
    InsufficientReputationError,
    Privilege,
    Question,
    ReputationRules,
    StandardReputationRules,
    TagIndexSearch,
    Votable,
    VoteType,
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ReputationWithheldError(InsufficientReputationError):
    """The user has the raw reputation but some of it is suspended pending review.

    Deliberately a *subclass*: old code catching `InsufficientReputationError` keeps working, and
    new code can tell "you have not earned this yet" apart from "we are not counting some of what
    you earned".
    """


class StaleVoteError(ForumError):
    """A vote was cast against a revision of the post that no longer exists."""


# ---------------------------------------------------------------------------
# The ledger: reputation as a history, not a counter
# ---------------------------------------------------------------------------


class Finding(Enum):
    """Why reputation was withheld. Named, because an unexplained drop is the single most
    corrosive thing a reputation system can do to the people it is trying to keep."""

    VOTE_RING = "reciprocal voting between a small closed group"
    SELF_ACCEPT = "accepted your own answer to your own question"
    FRESH_ACCOUNT = "voter account too new to count as independent"
    STALE_VOTE = "vote predates a substantive edit of the post"


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    at: float
    user_id: str
    amount: int
    cause: str
    post_id: int | None = None
    finding: Finding | None = None
    paid: bool = True  # was this amount ever added to user.reputation?
    released: bool = False


class TrustLedger:
    """Append-only. Nothing is deleted: a release appends a new entry naming the finding it
    clears, so an audit can always reconstruct why a number is what it is.
    """

    def __init__(self, floor: int = 1) -> None:
        self._entries: list[LedgerEntry] = []
        self._floor = floor
        self._lock = threading.RLock()

    # -- writes -------------------------------------------------------------

    def record(
        self,
        at: float,
        user_id: str,
        amount: int,
        cause: str,
        post_id: int | None = None,
        finding: Finding | None = None,
    ) -> LedgerEntry:
        """A grant (finding None, already paid) or an escrow hold (finding set, never paid)."""
        entry = LedgerEntry(at, user_id, amount, cause, post_id, finding, paid=finding is None)
        with self._lock:
            self._entries.append(entry)
        return entry

    def sanction(
        self, at: float, user_id: str, amount: int, cause: str, finding: Finding, post_id: int
    ) -> LedgerEntry:
        """Reclassify reputation that was already paid. Raw reputation is untouched; the amount
        stops counting towards `effective`."""
        entry = LedgerEntry(at, user_id, amount, cause, post_id, finding, paid=True)
        with self._lock:
            self._entries.append(entry)
        return entry

    def release(self, at: float, user_id: str, finding: Finding) -> int:
        """Clear a finding. Returns the *escrowed* amount the caller must now pay out; sanctioned
        amounts simply stop being subtracted."""
        with self._lock:
            matching = [
                e
                for e in self._entries
                if e.user_id == user_id and e.finding is finding and not e.released
            ]
            if not matching:
                return 0
            payout = sum(e.amount for e in matching if not e.paid)
            matched = set(map(id, matching))
            self._entries = [
                LedgerEntry(
                    e.at, e.user_id, e.amount, e.cause, e.post_id, e.finding, e.paid, True
                )
                if id(e) in matched
                else e
                for e in self._entries
            ]
            self._entries.append(
                LedgerEntry(at, user_id, payout, f"released:{finding.name}", None, None, True)
            )
            return payout

    # -- reads --------------------------------------------------------------

    def entries_for(self, user_id: str) -> list[LedgerEntry]:
        return [e for e in self._entries if e.user_id == user_id]

    def withheld(self, user_id: str) -> int:
        """Escrowed plus sanctioned, i.e. everything currently being held back."""
        return sum(
            e.amount
            for e in self._entries
            if e.user_id == user_id and e.finding is not None and not e.released
        )

    def sanctioned(self, user_id: str) -> int:
        return sum(
            e.amount
            for e in self._entries
            if e.user_id == user_id and e.finding is not None and e.paid and not e.released
        )

    def effective(self, user_id: str, raw: int) -> int:
        """Spendable reputation: what the service granted, less what is under sanction."""
        return max(self._floor, raw - self.sanctioned(user_id))

    def explain(self, user_id: str) -> list[str]:
        lines = []
        for e in self.entries_for(user_id):
            tag = ""
            if e.finding is not None:
                tag = f" [{e.finding.name}{'/released' if e.released else ''}]"
            lines.append(f"{e.amount:+d} {e.cause}{tag}")
        return lines


# ---------------------------------------------------------------------------
# Policies: the patterns a single vote cannot see
# ---------------------------------------------------------------------------


class TrustPolicy(Protocol):
    """Returns a `Finding` if this vote/accept should be withheld, else None."""

    def review_vote(self, voter_id: str, post: Votable, vote: VoteType) -> Finding | None: ...

    def review_accept(self, asker_id: str, answer: Answer) -> Finding | None: ...


class _NullReview:
    """Default hooks, so each policy writes only the one it cares about."""

    def review_vote(self, voter_id: str, post: Votable, vote: VoteType) -> Finding | None:
        return None

    def review_accept(self, asker_id: str, answer: Answer) -> Finding | None:
        return None


class VoteRingPolicy(_NullReview):
    """Reciprocity detector. One upvote is signal; a sustained *mutual* upvote history between the
    same two accounts is not independent endorsement.

    Rule: once A has upvoted B at least `threshold` times *and* B has upvoted A at least
    `threshold` times, further upvotes between them are escrowed. Earlier ones stand — this is
    forward-looking, not a purge, because retroactive sweeps punish the many honest pairs who
    simply work the same tag.
    """

    def __init__(self, threshold: int = 2) -> None:
        self.threshold = threshold
        self._upvotes: dict[tuple[str, str], int] = defaultdict(int)

    def review_vote(self, voter_id: str, post: Votable, vote: VoteType) -> Finding | None:
        if vote is not VoteType.UP:
            return None
        author = post.author_id
        forward = self._upvotes[(voter_id, author)] + 1
        backward = self._upvotes[(author, voter_id)]
        self._upvotes[(voter_id, author)] = forward
        if forward >= self.threshold and backward >= self.threshold:
            return Finding.VOTE_RING
        return None


class SelfAnswerAcceptPolicy(_NullReview):
    """Answering your own question is legitimate and encouraged. *Accepting* it is a self-issued
    certificate: nobody else endorsed it. The answer keeps its votes and its accepted flag — the
    page still shows readers which answer the asker used — but the reputation is escrowed until
    somebody else upvotes it, at which point the endorsement is real and can be released.
    """

    def review_accept(self, asker_id: str, answer: Answer) -> Finding | None:
        return Finding.SELF_ACCEPT if answer.author_id == asker_id else None


class FreshAccountPolicy(_NullReview):
    """A brand-new account's vote is the cheapest thing on the site to manufacture, so it is not
    independent evidence. Its votes still count towards *score* — the reader-facing signal is not
    the place to fight fraud — but not towards reputation."""

    def __init__(self, ledger: TrustLedger, min_reputation: int = 30) -> None:
        self._ledger = ledger
        self._min = min_reputation
        self._reputation_of: Callable[[str], int] = lambda _uid: 0

    def bind(self, reputation_of: Callable[[str], int]) -> None:
        self._reputation_of = reputation_of

    def review_vote(self, voter_id: str, post: Votable, vote: VoteType) -> Finding | None:
        if vote is not VoteType.UP:
            return None
        standing = self._ledger.effective(voter_id, self._reputation_of(voter_id))
        return Finding.FRESH_ACCOUNT if standing < self._min else None


# ---------------------------------------------------------------------------
# The decorator that can withhold
# ---------------------------------------------------------------------------


class AuditedReputationRules(ReputationRules):
    """Wraps any `ReputationRules`. The inner rules still decide *how much*; policies decide only
    *whether*. Keeping those apart is what stops the anti-abuse code from quietly becoming the
    site's economics.
    """

    def __init__(
        self,
        inner: ReputationRules,
        ledger: TrustLedger,
        policies: Iterable[TrustPolicy] = (),
    ) -> None:
        self._inner = inner
        self._ledger = ledger
        self.policies = list(policies)
        self._voter_id: str | None = None
        self._asker_id: str | None = None
        self._now: float = 0.0

    def reviewing(self, voter_id: str, now: float) -> None:
        self._voter_id, self._now = voter_id, now

    def accepting(self, asker_id: str, now: float) -> None:
        self._asker_id, self._now = asker_id, now

    def on_vote(self, post: Votable, vote: VoteType) -> tuple[int, int]:
        author_delta, voter_delta = self._inner.on_vote(post, vote)
        voter_id = self._voter_id
        if voter_id is None or author_delta <= 0:
            # Penalties are never withheld: refusing to apply a downvote's cost would make abuse
            # cheaper, not more expensive.
            return author_delta, voter_delta
        for policy in self.policies:
            finding = policy.review_vote(voter_id, post, vote)
            if finding is not None:
                self._ledger.record(
                    self._now,
                    post.author_id,
                    author_delta,
                    f"upvote from {voter_id}",
                    post.post_id,
                    finding,
                )
                return 0, voter_delta
        self._ledger.record(
            self._now, post.author_id, author_delta, f"vote from {voter_id}", post.post_id
        )
        return author_delta, voter_delta

    def on_accept(self, answer: Answer) -> tuple[int, int]:
        answerer_delta, asker_delta = self._inner.on_accept(answer)
        asker_id = self._asker_id
        if asker_id is None:
            return answerer_delta, asker_delta
        for policy in self.policies:
            finding = policy.review_accept(asker_id, answer)
            if finding is not None:
                self._ledger.record(
                    self._now,
                    answer.author_id,
                    answerer_delta + asker_delta,
                    "self-accepted answer",
                    answer.post_id,
                    finding,
                )
                return 0, 0
        self._ledger.record(
            self._now, answer.author_id, answerer_delta, "accepted answer", answer.post_id
        )
        return answerer_delta, asker_delta

    def privilege_for(self, action: Privilege) -> int:
        return self._inner.privilege_for(action)


# ---------------------------------------------------------------------------
# Edits: a vote is a statement about a specific revision
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Revision:
    version: int
    body: str
    at: float
    substantive: bool


class RevisionLog:
    """Versions post bodies. A *substantive* edit marks every earlier vote stale.

    Stale votes still count towards `score` — the community's opinion is not deleted by an edit,
    and silently rewriting a number readers already saw is its own dishonesty — but they are
    excluded from `endorsement_score`, which answers the different question "was *this text*
    endorsed?". Two numbers, because one number cannot honestly answer both.
    """

    SIMILARITY_FLOOR = 0.6

    def __init__(self) -> None:
        self._revisions: dict[int, list[Revision]] = {}
        self._invalidated_at: dict[int, float] = {}

    def register(self, post: Votable) -> None:
        self._revisions[post.post_id] = [Revision(1, post.body, post.created_at, False)]

    def edit(self, post: Votable, new_body: str, at: float, substantive: bool | None = None) -> int:
        history = self._revisions.setdefault(
            post.post_id, [Revision(1, post.body, post.created_at, False)]
        )
        if substantive is None:  # the editor may declare it; otherwise we infer
            substantive = self._similarity(history[-1].body, new_body) < self.SIMILARITY_FLOOR
        version = len(history) + 1
        history.append(Revision(version, new_body, at, substantive))
        post.body = new_body
        if substantive:
            self._invalidated_at[post.post_id] = at
        return version

    def history(self, post: Votable) -> list[Revision]:
        return list(self._revisions.get(post.post_id, ()))

    def stale_votes(self, post: Votable) -> list[str]:
        cutoff = self._invalidated_at.get(post.post_id)
        if cutoff is None:
            return []
        return sorted(v.voter_id for v in self._votes_of(post) if v.cast_at < cutoff)

    def endorsement_score(self, post: Votable) -> int:
        cutoff = self._invalidated_at.get(post.post_id, float("-inf"))
        return sum(v.vote.value for v in self._votes_of(post) if v.cast_at >= cutoff)

    def check_fresh(self, post: Votable, voter_id: str) -> None:
        """Raise if this user's vote predates the current revision — for callers that want to
        prompt 'this question changed, re-read it' rather than silently discount the vote."""
        if voter_id in self.stale_votes(post):
            raise StaleVoteError(
                f"{voter_id}'s vote on post {post.post_id} predates revision "
                f"{len(self.history(post))}"
            )

    @staticmethod
    def _votes_of(post: Votable):
        return post._votes.values()  # noqa: SLF001 - the model exposes no vote iterator

    @staticmethod
    def _similarity(old: str, new: str) -> float:
        a, b = set(old.lower().split()), set(new.lower().split())
        return len(a & b) / len(a | b) if (a | b) else 1.0


# ---------------------------------------------------------------------------
# The service wrapper: privileges gate on effective, not raw, reputation
# ---------------------------------------------------------------------------


class TrustedForumService:
    def __init__(
        self,
        service: ForumService,
        ledger: TrustLedger,
        rules: AuditedReputationRules,
        revisions: RevisionLog | None = None,
    ) -> None:
        self._service = service
        self._ledger = ledger
        self._rules = rules
        self.revisions = revisions or RevisionLog()
        for policy in rules.policies:
            bind = getattr(policy, "bind", None)
            if bind is not None:
                bind(lambda uid: self._service.user(uid).reputation)

    def __getattr__(self, name: str):  # comment, search, user, answers_ranked, ...
        return getattr(self._service, name)

    # -- posting: register every body with the revision log ------------------

    def ask(self, author_id: str, title: str, body: str, tags: Iterable[str]) -> Question:
        question = self._service.ask(author_id, title, body, tags)
        self.revisions.register(question)
        return question

    def answer(self, author_id: str, question: Question, body: str) -> Answer:
        answer = self._service.answer(author_id, question, body)
        self.revisions.register(answer)
        return answer

    # -- trust ---------------------------------------------------------------

    def effective(self, user_id: str) -> int:
        return self._ledger.effective(user_id, self._service.user(user_id).reputation)

    def vote(self, voter_id: str, post: Votable, vote: VoteType) -> None:
        needed = self._rules.privilege_for(
            Privilege.UPVOTE if vote is VoteType.UP else Privilege.DOWNVOTE
        )
        raw = self._service.user(voter_id).reputation
        spendable = self.effective(voter_id)
        if spendable < needed <= raw:
            raise ReputationWithheldError(
                f"{vote.name.lower()}voting needs {needed} effective reputation; {voter_id} has "
                f"{raw} raw but only {spendable} effective "
                f"({self._ledger.sanctioned(voter_id)} under review)"
            )
        self._rules.reviewing(voter_id, self._service._clock())  # noqa: SLF001
        self._service.vote(voter_id, post, vote)

    def accept_answer(self, asker_id: str, question: Question, answer: Answer) -> None:
        self._rules.accepting(asker_id, self._service._clock())  # noqa: SLF001
        self._service.accept_answer(asker_id, question, answer)

    def release(self, user_id: str, finding: Finding) -> int:
        """Clear a finding and pay out anything that was escrowed."""
        payout = self._ledger.release(self._service._clock(), user_id, finding)  # noqa: SLF001
        if payout:
            self._service.user(user_id).reputation += payout
        return payout


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 900))
    ledger = TrustLedger()
    ring = VoteRingPolicy(threshold=2)
    fresh = FreshAccountPolicy(ledger, min_reputation=30)
    rules = AuditedReputationRules(
        StandardReputationRules(), ledger, [ring, fresh, SelfAnswerAcceptPolicy()]
    )
    site = TrustedForumService(
        ForumService(rules, TagIndexSearch(), lambda: next(ticks)), ledger, rules
    )

    eve = site.register("eve", "Eve", reputation=100)
    mal = site.register("mal", "Mal", reputation=100)
    honest = site.register("hon", "Honest", reputation=100)
    newcomer = site.register("new", "Newcomer", reputation=20)  # may upvote, is not yet trusted
    victim = site.register("vic", "Victim", reputation=100)
    gamer = site.register("gam", "Gamer", reputation=40)

    # --- attack 1: the vote ring ------------------------------------------------
    q = site.ask("hon", "How do I pin a thread to a core?", "affinity on linux", ["linux"])
    ring_posts: list[Answer] = []
    for i in range(3):
        ring_posts.append(site.answer("eve", q, f"eve answer {i}"))
        ring_posts.append(site.answer("mal", q, f"mal answer {i}"))

    eve_start, mal_start = eve.reputation, mal.reputation
    for i in range(3):
        site.vote("mal", ring_posts[2 * i], VoteType.UP)  # mal upvotes eve
        site.vote("eve", ring_posts[2 * i + 1], VoteType.UP)  # eve upvotes mal

    print(f"vote ring: Eve {eve_start} -> {eve.reputation}, Mal {mal_start} -> {mal.reputation}")
    # The first exchanges land; by the time reciprocity is established the rest is escrowed.
    assert eve.reputation == 120, eve.reputation
    assert mal.reputation == 110, mal.reputation
    assert ledger.withheld("eve") == 10 and ledger.withheld("mal") == 20, (
        ledger.withheld("eve"),
        ledger.withheld("mal"),
    )
    assert all(p.score == 1 for p in ring_posts), "scores untouched — the votes were real clicks"
    # Escrowed reputation was never paid, so effective still equals raw: nothing was taken away.
    assert site.effective("eve") == 120 and ledger.sanctioned("eve") == 0

    # An outsider's upvote is not caught: no reciprocal history exists.
    eve_before = eve.reputation
    site.vote("hon", ring_posts[0], VoteType.UP)
    assert eve.reputation == eve_before + 10, "independent endorsement still pays in full"

    # --- attack 2: the manufactured voter ---------------------------------------
    hon_answer = site.answer("hon", q, "use os.sched_setaffinity")
    hon_before = honest.reputation
    site.vote("new", hon_answer, VoteType.UP)
    print(f"fresh-account upvote: answer score {hon_answer.score}, "
          f"Honest rep stays {honest.reputation}")
    assert hon_answer.score == 1, "the vote counts towards score"
    assert honest.reputation == hon_before == 100, "but not towards reputation"
    assert ledger.withheld("hon") == 10

    # The newcomer earns standing from real users, so the hold is cleared and paid out.
    newcomer_q = site.ask("new", "What is CPU affinity?", "asking as a beginner", ["linux"])
    site.vote("hon", newcomer_q, VoteType.UP)
    site.vote("mal", newcomer_q, VoteType.UP)
    assert newcomer.reputation == 30 and site.effective("new") == 30, newcomer.reputation
    payout = site.release("hon", Finding.FRESH_ACCOUNT)
    print(f"finding cleared: paid Honest {payout}, now {honest.reputation}")
    assert payout == 10 and honest.reputation == 110 and ledger.withheld("hon") == 0

    # --- attack 3: self-answer, self-accept -------------------------------------
    solo = site.ask("eve", "Obscure question only I care about", "body", ["linux"])
    solo_answer = site.answer("eve", solo, "and here is my own answer")
    eve_before = eve.reputation
    site.accept_answer("eve", solo, solo_answer)
    print(f"self-accept: Eve stays at {eve.reputation}, {ledger.withheld('eve')} withheld")
    assert eve.reputation == eve_before == 130, eve.reputation
    assert solo_answer.accepted is True and solo.accepted_answer_id == solo_answer.post_id
    assert ledger.withheld("eve") == 10 + 17, ledger.withheld("eve")

    site.vote("hon", solo_answer, VoteType.UP)  # a third party endorses it after all
    payout = site.release("eve", Finding.SELF_ACCEPT)
    print(f"outsider endorsed the self-answer: released {payout}, Eve now {eve.reputation}")
    assert payout == 17 and eve.reputation == 157, eve.reputation
    assert ledger.withheld("eve") == 10, "the ring finding is still open"

    # --- sanctioned reputation is not spendable ---------------------------------
    vq = site.ask("vic", "Genuine question about epoll", "edge triggered mode", ["linux"])
    va = site.answer("vic", vq, "use EPOLLET carefully")
    boost = site.answer("gam", vq, "just use select")
    site.vote("vic", boost, VoteType.UP)
    site.vote("hon", boost, VoteType.UP)
    assert gamer.reputation == 60 and site.effective("gam") == 60

    site.vote("gam", va, VoteType.DOWN)  # legitimately earned the 50-point downvote privilege
    print(f"gamer downvoted: answer score {va.score}, Victim {victim.reputation}, "
          f"Gamer pays 1 -> {gamer.reputation}")
    assert va.score == -1 and victim.reputation == 98 and gamer.reputation == 59

    # One of those upvotes is later reclassified. Raw reputation is left alone.
    ledger.sanction(
        99.0, "gam", 10, "reclassified as ring vote", Finding.VOTE_RING, boost.post_id
    )
    assert gamer.reputation == 59, "history is not rewritten"
    assert site.effective("gam") == 49, site.effective("gam")
    try:
        site.vote("gam", vq, VoteType.DOWN)
    except ReputationWithheldError as exc:
        print(f"rejected: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expected ReputationWithheldError")

    # A user who simply never earned it gets the ordinary error, not the new one.
    site.register("poor", "Poor", reputation=3)
    try:
        site.vote("poor", va, VoteType.UP)
    except InsufficientReputationError as exc:
        assert not isinstance(exc, ReputationWithheldError), "different sentence, different class"
        print(f"rejected: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expected InsufficientReputationError")

    # --- attack 4: editing a question out from under its answers ----------------
    edited_q = site.ask("hon", "Why is my mmap slow?", "reading a 2GB file with mmap", ["linux"])
    edited_a = site.answer("mal", edited_q, "madvise(MADV_SEQUENTIAL)")
    site.vote("vic", edited_a, VoteType.UP)
    site.vote("vic", edited_q, VoteType.UP)
    assert edited_q.score == 1 and site.revisions.endorsement_score(edited_q) == 1

    version = site.revisions.edit(
        edited_q, "Actually my question is about io_uring throughput", at=200.0
    )
    print(f"question #{edited_q.post_id} -> v{version}: score still {edited_q.score}, "
          f"endorsement of the new text {site.revisions.endorsement_score(edited_q)}")
    assert version == 2 and site.revisions.history(edited_q)[-1].substantive is True
    assert edited_q.score == 1, "an edit does not delete the community's votes"
    assert site.revisions.endorsement_score(edited_q) == 0, "but nobody endorsed this text"
    assert site.revisions.stale_votes(edited_q) == ["vic"]
    try:
        site.revisions.check_fresh(edited_q, "vic")
    except StaleVoteError as exc:
        print(f"flagged: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover
        raise AssertionError("expected StaleVoteError")

    # A typo fix is not substantive and invalidates nothing.
    typo_q = site.ask("hon", "Why is my mmap slow?", "reading a 2GB file with mmap", ["linux"])
    site.vote("vic", typo_q, VoteType.UP)
    site.revisions.edit(typo_q, "reading a 2GB file with mmap()", at=300.0)
    assert site.revisions.history(typo_q)[-1].substantive is False
    assert site.revisions.stale_votes(typo_q) == []
    assert site.revisions.endorsement_score(typo_q) == 1

    # --- what the ledger says when someone asks why -----------------------------
    print("eve's ledger:")
    for line in ledger.explain("eve"):
        print(f"  {line}")
    assert any("VOTE_RING" in line for line in ledger.explain("eve"))
    assert len(ledger.entries_for("eve")) == 7, len(ledger.entries_for("eve"))

    print("extension 3 ok")


if __name__ == "__main__":
    main()
