# Stack Overflow

> A question-and-answer site where the interesting design work is not the CRUD but the voting
> rules and the reputation economy they drive.

**Archetype:** Matching / Feed · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/stack-overflow)

## Problem

Design the core of a technical Q&A site. A user asks a question with a title, a body and up to
five tags. Other users post answers and comments. Everyone votes on questions and answers, and
the asker eventually accepts one answer as the one that solved their problem. Content is
discovered by tag or by search.

The CRUD here is genuinely uninteresting, and candidates who spend twenty minutes on it have
misread the question. The interesting part is voting, because voting is where all the rules
live: you cannot vote on your own post; you get one vote per post but you may change it; an
upvote on an answer is worth more reputation than an upvote on a question, because the site wants
answers; a downvote costs the voter a point, so downvoting is never free; and most actions are
gated behind reputation thresholds, which creates a bootstrapping problem the site solves with
starting reputation and question-asking rewards. Every one of those rules has a corresponding bug
that shows up in a naive implementation.

The second design question is where those rules live. They are not universal — an internal
company deployment of the same software typically drops the downvote penalty and the privilege
gates entirely — so hard-coding `reputation += 10` in the vote handler makes the system
un-deployable in half its markets. The rules belong in a policy object. Similarly, search is a
seam: nobody implements real search in an LLD round, but the interface where Elasticsearch would
plug in should be visible, with a tag index behind it as the honest default.

## Requirements

### Functional

1. A user asks a question with a non-empty title, a body, and between one and five valid tags.
2. Users post answers to questions and comments on any post.
3. Users cast one upvote or downvote per post; recasting the same vote is rejected, flipping is
   allowed and correctly reverses the previous reputation effect.
4. Self-voting is rejected.
5. Reputation changes on votes are asymmetric by post type, and downvoting costs the voter.
6. Actions are gated by reputation thresholds (comment, upvote, downvote, edit).
7. The asker, and only the asker, accepts exactly one answer; the accepted answer is pinned to
   the top of the answer list regardless of score.
8. Questions are searchable, with at least a tag index and a keyword fallback behind one
   interface.
9. Posting emits events that subscribers (a reputation audit log, tag-subscription notifications)
   consume.

### Non-functional

Votes are the contended write — a popular answer takes many concurrent votes — and both the vote
set and the reputation counters must be updated without lost updates. Reads (viewing questions,
search) dominate writes by a large factor. Reputation must never go below one, so a user cannot be
locked out permanently by a downvote brigade. The clock is injected so vote timestamps are
deterministic in tests. Everything is in-memory and single-process.

### Out of scope

Persistence and full-text indexing. Editing, revision history, and the review queues. Moderation,
flags, close votes, and duplicate detection. Badges and bounties. Comment voting — deliberately
cut, since it adds a third set of reputation rules and no new structure. Authentication, rate
limiting, and spam defence.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `User` | Identity plus the reputation balance. |
| `Privilege` | Closed set of gated actions and their reputation thresholds. |
| `Tag` | Validated tag name; rejects malformed tags at construction. |
| `VoteType` | Closed set: up or down, carrying its score contribution. |
| `Vote` | Immutable record of who voted which way and when. |
| `Votable` | Abstract base owning the voting algorithm and the vote set. |
| `Question` | Title, tags, answers, accepted answer, and question reputation deltas. |
| `Answer` | Body, parent question, accepted flag, and answer reputation deltas. |
| `Comment` | Immutable non-votable annotation on a post. |
| `ReputationRules` | Interface: reputation deltas on vote and accept, plus privilege gates. |
| `StandardReputationRules` | Defaults close to the public site. |
| `LenientReputationRules` | Internal-deployment variant: no downvote penalty, no gates. |
| `SearchStrategy` | Protocol: find questions matching a query. |
| `TagIndexSearch` | Inverted index over tags, intersected across terms. |
| `TitleKeywordSearch` | Term-overlap relevance over titles and bodies. |
| `ForumObserver` | Protocol for post-event subscribers. |
| `ReputationLog` | Observer recording every reputation-affecting event. |
| `TagSubscriptionNotifier` | Observer notifying users watching a tag. |
| `ForumService` | Facade over users, posts, voting, acceptance and search. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `ForumError` on a miss — `UnknownUserError` for a user. A caller never sees a bare `KeyError`.

### `vote(voter_id, post, vote) -> None`
The method the whole problem is about.
- **Guarantees** one vote per user per post. A *different* vote from the same user is a **flip**,
  not a second vote: the previous reputation effect on both the author and the voter is reversed
  before the new one is applied, so no reputation is ever double-counted or stranded.
- **Guarantees** the post's score always equals the sum of its live vote set. There is no counter
  that can disagree with the votes — a flip cannot leave the score off by one.
- **Guarantees** the deltas are asymmetric by post type and by direction: an upvote on an answer
  is worth more than one on a question, and a downvote costs the *voter* as well as the author.
  The exact numbers are a deployment policy, not part of this contract.
- **Guarantees** reputation never falls below 1, so a user cannot be permanently locked out of
  earning it back by a downvote brigade.
- **Raises** `SelfVoteError`, `DuplicateVoteError` (recasting the *identical* vote — flipping is
  allowed), `InsufficientReputationError` (voting is privilege-gated). Nothing is applied in any
  of these cases.
- **Weak guarantee worth naming:** the reversal on a flip recomputes deltas from the rules **in
  force now**, not the rules in force when the original vote was cast. Change the constants
  between the two and reputation drifts.

### `accept_answer(asker_id, question, answer) -> None`
- **Guarantees** at most one accepted answer per question, forever. Acceptance is not revocable
  through this API.
- **Raises** `NotQuestionOwnerError` (only the asker may accept), `AnswerAlreadyAcceptedError`,
  `InvalidPostError` if the answer belongs to a different question. Distinct because they mean
  three different things to the caller.

### `ask(author_id, title, body, tags) -> Question` / `answer(author_id, question, body) -> Answer`
- **Caller must** supply a non-empty title and between one and five well-formed tags.
- **Guarantees** the question is in the search index before the call returns.
- **Raises** `InvalidPostError` naming the specific violation — bad tag, empty title, empty body,
  wrong tag count. The post is not created.

### `comment(author_id, post, body) -> Comment`
Comments attach to questions and answers alike and are **not votable** — a deliberate cut, not an
omission. **Raises** `InsufficientReputationError`; commenting is reputation-gated.

### `answers_ranked(question) -> list[Answer]`
- **Guarantees** a total, deterministic order: accepted answer pinned first regardless of score,
  then score descending, then oldest first. The tie-break is part of the contract because an
  unstable answer list is what makes a Q&A page untrustworthy.
- **Snapshot.** Scores move under concurrent voting; the list is correct as of the call.

### `search(query) -> list[Question]`
Whatever the configured search returns. **No relevance guarantee crosses this boundary** — the
strategy is where an external engine plugs in, and swapping it legitimately changes both the order
and the result set.

### `view(question) -> Question` / `user(user_id) -> User` / `register(...)`
`view` records the view and returns the question. Both `user` and `view` return **live objects**
whose scores and reputation move underneath the caller.

### `subscribe(observer)` / `set_search(search)`
Post events are delivered **synchronously, in order, on the calling thread** — a slow
tag-subscription notifier stalls question posting. The subscriber receives the post object itself,
not an id, so it can filter without calling back into the service.

### Read-only views
`questions` is a **snapshot** of the registry. Never use it to check a privilege threshold and
then act — reputation is read without a lock, so a user sitting exactly on a gate may briefly pass
a check they should fail. For a 15-point gate that is a deliberate trade, not a bug.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a score counter and an if-chain

Posts carry `score: int`. `upvote` does `post.score += 1` and `author.reputation += 10`; downvote
does the reverse. It is four lines and it demos perfectly.

**What breaks.** Nothing remembers who voted, so one user upvotes an answer forty times and the
author is up four hundred reputation. Add a `voted` set and the next bug appears immediately: a
user who upvoted and then downvotes moves the score from +1 to 0 rather than to -1, because a flip
is a reversal *and* a new vote, and people write only the new vote.

### V2 — the vote set is the score

`Votable` holds `dict[user_id, Vote]` and `score` sums it, so the count cannot disagree with the
votes. `cast_vote` owns the fixed algorithm — reject self-votes, reject an identical recast, record
or flip — and `Question`/`Answer` supply only `reputation_delta`, since an upvote on an answer is
worth more than one on a question everywhere.

**What breaks.** The numbers are still literals in the vote path. An internal company deployment
wants no downvote penalty and no privilege gates at all, and delivering that means forking the
voting code. Meanwhile a brand-new user sits at reputation 1 and is gated out of every action that
would earn them more.

### V3 — rules as a policy object

`ReputationRules` answers "what deltas, what thresholds"; `StandardReputationRules` and
`LenientReputationRules` are two deployments of one binary. `SearchStrategy` is a `Protocol`, not
an ABC, because the real implementation will be an adapter around Elasticsearch that should not
inherit from us.

**What breaks.** A hot answer takes many simultaneous votes. `cast_vote` guards its own vote dict,
but `author.reputation = author.reputation + delta` in the service is a read-modify-write on a
counter two threads share — reputation silently goes missing. And the duplicate-vote check is a
separate step from recording it.

### V4 — two locks, one per level of the invariant

`Votable._lock` makes the vote-set mutation atomic; `ForumService._lock` spans the legality check,
the delta lookup and both reputation writes, with `max(1, ...)` flooring reputation so a brigade
cannot lock someone out permanently. `answers_ranked` sorts on `(not accepted, -score, created_at)`
so acceptance pins regardless of votes.

**What this costs.** `score` is O(V) per read — at a thousand votes on a hot page you would cache
it inside `Votable`, so the invariant stays in one class. Flip reversal also uses today's
constants, so changing the rules between a vote and its flip drifts the balance; recording the
applied delta on the `Vote` is the fix, and would be mandatory if reputation were money.

## Design patterns

**Template Method** is `Votable.cast_vote`. The algorithm — reject self-votes, reject an identical
recast, record or flip the vote, let the score fall out of the vote set — is fixed and lives once
in the base class. Subclasses supply only `reputation_delta`, which is where question and answer
genuinely differ. This is the right use of inheritance: `Question` and `Answer` differ in
*behaviour*, not just in a field value, which is exactly the bar the framework doc sets.

**Strategy** is `ReputationRules`. `ForumService.vote` asks the policy for deltas and thresholds
and never contains a number itself, so switching a deployment to `LenientReputationRules` changes
who can downvote and what it costs without touching the voting path. `SearchStrategy` is the
second strategy, and it is a `Protocol` rather than an ABC because implementations are likely to
be adapters around external systems that should not have to inherit from us.

**Observer** carries post events to consumers the service does not know about. `ReputationLog` is
the audit trail; `TagSubscriptionNotifier` fans a new question out to everyone watching one of
its tags. Passing the post object rather than an id is deliberate — it lets a subscriber filter on
type and content without a lookup back into the service.

**Facade** is `ForumService`. It holds the user registry and the post registry and sequences
everything else. Note what it does *not* do: it does not compute reputation deltas, decide vote
legality, or know how search works.

## Key decisions and trade-offs

I chose to **derive score from the vote set rather than maintain a counter**. `score` sums the
votes, which makes it impossible for the count and the votes to disagree — the single most common
bug in this problem, because a vote flip has to be a -1 and a +1 and people write only the +1. The
cost is O(V) per read on a post with many votes, which is real: at a thousand votes and a hot
question page you would cache the score and invalidate on write. I would make that change with a
maintained counter *inside* `Votable` so the invariant stays in one class.

I chose to **put reputation deltas on the post subclass and the policy on top of it**. Two layers
looks like one too many until you notice they answer different questions: `Question.reputation_delta`
encodes "an answer is worth more than a question", which is a property of the content type and is
true everywhere; `ReputationRules` encodes "this community penalises downvoters", which is a
deployment choice. Collapsing them would mean every new community policy has to re-state the
question-versus-answer asymmetry.

I chose to **make vote flipping explicit rather than delete-and-recast**. `ForumService.vote`
reverses the previous deltas before applying the new ones. Delete-and-recast is simpler to write
and wrong in a subtle way: it loses the fact that the user already voted, which matters for
audit and for rate limits, and it double-counts if the delete fails. The trade-off is that
reversal only works while the rules are unchanged — if reputation constants change between the
original vote and the flip, the reversal uses the new constants and drifts. Recording the applied
delta on the `Vote` would fix that, and is what I would do if reputation were money.

I chose to **floor reputation at one** rather than allowing it to go negative. A user whose
reputation goes negative can never recover, because every action they might take to earn it back
is gated behind a threshold they are now further from. That is a product decision encoded in one
`max(1, ...)`, and it is worth calling out because it is the kind of rule that looks like a bug to
a reviewer who does not know why it is there.

I chose to **make comments non-votable**. It removes a third `reputation_delta` implementation and
a third set of privilege rules while removing no structure — `Comment` is a plain frozen dataclass
hanging off `Votable`. Stating a cut like this out loud, with the reason, is worth more than
implementing it.

## Concurrency and failure modes

There are two contended writes and they are locked at different granularities on purpose. The vote
set lives on the post and takes a per-post lock, because a viral answer takes thousands of
concurrent votes and a global lock would serialise the whole site on one question. Reputation
lives on the user and is updated under the service lock, because one vote touches two users
(author and voter) and both deltas must land together — a partially applied vote where the author
gained but the voter did not pay is a real exploit.

The interesting race is between those two locks: `cast_vote` returns having recorded the vote, and
then the service applies reputation. If the process dies in between, the vote is recorded and the
reputation is not — the score is right and the balance is wrong. That is the correct failure
direction (visible and reconcilable rather than invisible), and the fix in production is to derive
reputation from the vote log rather than storing a balance, which is also how you would rebuild it
after a rule change.

Vote flipping under concurrency has a subtler hazard: two threads flipping the same user's vote on
the same post could interleave between `voted()` and `cast_vote()`, producing a reversal of a
delta that was never applied. The window is small and the current code narrows it but does not
close it; closing it properly means moving the whole read-modify-write of the vote *and* the
reputation under one lock, which reintroduces the global bottleneck. The honest answer in the room
is that this is where you would use a compare-and-swap on a version field per vote.

What still breaks: `_emit` is synchronous, so a slow tag-subscription notifier stalls question
posting. `TagIndexSearch` is updated by the service on write and is not transactional with the
post registry, so a crash between them leaves an unindexed question — rebuildable, but invisible
until then. And privilege checks read reputation without holding the lock, so a user right at a
threshold may briefly pass a check they should fail; for a 15-point gate this is not worth a lock.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A user upvotes an answer and then downvotes it. The score must move by two,
> the author must lose the +10 and take the −2, and the voter must be refunded whatever the
> downvote charged — all from one flip. Naive implementations write the new delta and forget the
> reversal, which is invisible until someone audits reputation.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Questions, answers and comments exist; users vote and the score changes; the asker accepts an answer.
- Vote type and privileges are enums, and posts are classes rather than dicts with a `"type"` string.

### Senior — expected
- A flip reverses the previous reputation effect before applying the new one, and recasting the identical vote is rejected rather than silently re-applied.
- Score is derived from the vote set, so the count and the votes cannot disagree.
- Reputation constants live in a policy object, not inline in the vote handler — an internal deployment drops the downvote penalty without touching the voting path.
- The accepted answer pins to the top regardless of score, and the rest of the ordering has an explicit deterministic tie-break.

### Staff — differentiators
- Notices that reversing a flip with today's constants is wrong if the constants changed since the original vote, and says the fix is recording the applied delta on the vote.
- Explains the reputation floor of 1 as a product decision — a user who goes negative can never earn their way back, because every earning action is gated above them.
- Justifies locking granularity out loud: per-post for votes because a viral answer would serialise the site, service-level for reputation because one vote moves two users' balances and both must land.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing a `score` integer and incrementing it. It works until the first vote flip, and then the
score and the votes disagree forever with no way to tell which is right.

Allowing a user to upvote twice by not keying votes on the voter. A list of votes rather than a
dict keyed by user id is the tell.

Forgetting that a flip must reverse the old reputation effect. Candidates almost always apply the
new delta and not the reversal, so flipping down-to-up on an answer gives the author +10 instead
of +12, and the numbers drift a little on every flip.

Hard-coding the reputation constants in the vote handler. The interviewer's follow-up is "our
enterprise customers want to disable downvote penalties", and the answer should be a subclass.

Letting anyone accept an answer, or letting a question have two accepted answers. Both are
one-line checks, both are almost always missing, and both are the sort of thing the interviewer
probes precisely because they are easy.

Sorting answers purely by score. The accepted answer has to pin to the top regardless — that is
the entire semantic value of accepting — and the tie-break below it should be deterministic.

Building a full-text search engine. It is a seam, not the problem. Show the interface, implement
the tag index, and say where Elasticsearch goes.

## Follow-up questions

1. **How do you keep the score fast on a question with fifty thousand votes?** Maintain the
   counter inside `Votable` alongside the vote set so the invariant stays in one class, and treat
   the vote set as the source of truth for reconciliation.
2. **How would you add bounties?** A `Bounty` holding escrowed reputation with an expiry, plus a
   new method on `ReputationRules` for the award. It is additive, which is the test of whether the
   rules object is factored correctly.
3. **How do you detect and reverse vote fraud?** Because votes are stored individually with voter
   and timestamp, a serial-voting detector is a query over that log, and reversal is replaying the
   deltas backwards — which is the strongest argument for recording the applied delta on the vote.
4. **How would you implement "similar questions" while the user is typing?** Tag overlap plus
   title term overlap as a first pass — both already available — behind the same `SearchStrategy`
   interface, then an embedding index when it justifies itself.
5. **What changes when comments become votable?** `Comment` becomes a `Votable` subclass with its
   own `reputation_delta`. Nothing else moves, which is the point of putting the voting algorithm
   in the base class rather than in the service.
6. **How do you handle a question being closed as a duplicate?** A state machine on `Question`
   (OPEN, CLOSED, DUPLICATE_OF) plus a rule that closed questions accept no new answers. Note that
   this is the first thing in the design that makes a question stateful.
7. **How do you gate privileges without a database read per action?** Cache reputation per user
   with a short TTL and accept that a user may briefly hold a privilege they just lost; the
   thresholds are not security boundaries.
8. **How would you rank a question list — hot, active, votes, newest?** A `RankingStrategy` over
   questions, exactly parallel to the feed problem: score, age, answer count and view count blended
   differently per tab.

## Complexity

Asking is O(T) in the tag count, plus O(T) to index. Answering and commenting are O(1). Voting is
O(1) to record and O(V) to recompute the score on the next read. `answers_ranked` is O(A log A).
Tag search is O(P1 + ... + Pk) over the postings lists it intersects, dominated by the smallest
list if you intersect in the right order. Keyword search is O(Q * L) over all questions and is the
operation that would move to a real index first. Space is O(U + P + V + T) for users, posts,
individual votes and the tag postings.

## Run it

```bash
python3 problems/stack-overflow/solution.py
```

The demo asks a tagged question, notifies a tag watcher, collects two answers, and then walks the
voting rules: an answer upvote worth ten, a question upvote worth five, a downvote that costs both
the author and the voter, and a vote flip that correctly reverses the earlier deltas. It then
rejects a duplicate vote, a self-vote, and two under-reputation actions, accepts an answer and
pins it to the top, refuses a second acceptance and an acceptance by a non-owner, runs the same
corpus through both search strategies, and finally shows a lenient community where a one-reputation
user may downvote for free.
