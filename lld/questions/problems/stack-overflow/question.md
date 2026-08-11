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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
