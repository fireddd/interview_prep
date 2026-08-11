# Extensions — Stack Overflow

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **A vote is the only place
reputation moves** — `Votable.cast_vote` is the template method, and `ReputationRules` is the
policy object it consults, so every economic question ends up at that pair. And **a score is a
count of clicks, not a judgement** — `score` is derived from `_votes`, so anything that wants to
say something *other* than "how many people clicked" has to be a second number, not an adjustment
to this one.

## Extension 1 — Badges, and a search filter that uses them *(SDE-1)*

**Ask.** Award badges — Student, Scholar, Teacher, Critic, Commentator, Nice Answer — without the
service learning what a badge is. Then add a search filter: "[python] questions asked by someone
who holds Scholar".

**Requirements.**
1. `BadgeEngine` is a `ForumObserver`. It subscribes through the existing public `subscribe()` and
   reads only; it never touches reputation, votes, or posts.
2. Badges are unique per (user, badge). Re-crossing a threshold awards nothing.
3. A badge criterion is one small object, so a new badge is a new object rather than an `elif`.
4. The filter goes in behind `SearchStrategy` and works over *both* shipped strategies.

**Contract delta.** None. `BadgeEngine.subscribe_to(service)`, `.badges_of(user_id)`,
`.awards`, and `BadgedAuthorSearch(inner, engine, badge)` are all new surface; nothing in
`solution.py` changes, and a deployment that never constructs a `BadgeEngine` behaves identically.

**Why this tier.** Both seams are already there and both hold. The one thing worth noticing is
that `ForumObserver.on_event(event, post, user_id)` names the *actor*, and half the badges belong
to somebody else: Nice Answer is earned by `post.author_id` when a *voter* pushes the score to 2,
and accepting an answer awards Student to the actor and Scholar to the answerer. So `BadgeRule`
returns an iterable of user ids rather than a bool — the interface has to admit that the person
who acted and the person who earned something are different people. Everything else is free,
including the fact that `on_event` fires *after* the service applied the change, which is why a
score threshold can be read straight off `post.score`.

Solution: [`extension_1_badges.py`](extension_1_badges.py)

## Extension 2 — Closing, reopening, and duplicate chains *(Senior)*

**Ask.** Give a question a lifecycle. Close votes accumulate from distinct high-reputation users
and close the question at quorum; one close reason is DUPLICATE and names a canonical question.
Closed questions can be reopened. Decide, and encode, what a closed question still *is*.

**Requirements.**
1. One close vote per user per question; quorum flips the state; the reason is the majority reason.
2. A closed question refuses new answers and refuses further close votes.
3. A duplicate chain resolves to its head, and a cycle is refused *before* any vote is recorded.
4. Reopening clears the duplicate link and the accumulated close votes, so the same moderators may
   close it again on new evidence — but does not un-accept an accepted answer.
5. Closed questions drop out of search without being deleted.

**Contract delta.** `solution.py` is untouched; the new state lives in a `ModerationService`
wrapper that holds a `ForumService` and delegates everything it does not police. Writes that need
policing route through the wrapper: `mod.answer(...)` has `ForumService.answer`'s exact signature
and adds `QuestionClosedError`. New: `close_vote`, `reopen_vote`, `state_of`, `canonical`,
`is_open`, `OpenQuestionsOnly`, and the errors `QuestionClosedError`,
`AlreadyVotedToCloseError`, `DuplicateChainError`. `ForumService.answer` still accepts everything,
so the constraint is opt-in per deployment rather than baked into the core.

**Why this tier.** The state is easy; the interaction with the existing invariants is the work.
Every question about a closed question is a question about whether closing is retroactive, and the
answer has to be given one field at a time:

- Existing answers keep their scores and their votes. Closing says "stop adding", not "what
  happened here was wrong."
- Reputation already earned is never clawed back, and the demo asserts the author's number across
  the close.
- Voting still works — on the existing answers *and* on the closed question itself. A vote is a
  statement about whether a post was useful, and a question being a duplicate does not make a good
  answer to it less useful.
- The asker may still accept. A closed-as-duplicate question with a good answer is still a landing
  page someone arrived at from a search engine, and the accepted answer is the most useful thing
  on it.
- Ranking is untouched: `answers_ranked` still pins the accepted answer, because closure was never
  a statement about the answers.

The trap is the duplicate graph. `duplicate_of` is an edge, and edges make cycles: close A as a
duplicate of B, then B as a duplicate of A, and `canonical()` never returns. The check has to run
*before* the vote is recorded, or a refused close leaves a phantom vote behind that counts towards
the next quorum — the demo asserts `close_votes == {}` after a rejection. And reopening exposes a
second-order question: `REOPENED` is deliberately not `OPEN`. Both accept answers, but the state
still says the question was once closed, because erasing that would erase the reason the next
close vote is being cast.

Solution: [`extension_2_moderation.py`](extension_2_moderation.py)

## Extension 3 — What does reputation actually certify? *(Staff)*

**Ask.** Three attacks, all of them legal under the current rules: a two-account vote ring, a
self-answered and self-accepted question, and a question edited into a different question after it
was answered. Decide what reputation certifies, and what the system must refuse to promise.

**Requirements.**
1. Detect a pattern that no single vote can see, without breaking the honest pair who happen to
   work the same tag.
2. Withhold reputation in a way that is explainable, reversible, and does not lie about history.
3. Keep `score` meaning what readers already think it means.
4. Make "you have not earned this yet" and "some of what you earned is suspended" different
   sentences, and distinguishable in code.

**The tension.** `user.reputation` is one integer doing two jobs. It is a **score** — the community
said your posts were good — and it is a **capability** — you may downvote, you may edit others'
posts. Those jobs disagree the moment reputation is worth acquiring. Every vote in the ring is
individually legal: different voters, no self-vote, no duplicate, so `cast_vote` has no grounds to
refuse any of them, and the abuse only exists at the pair level across posts. `Question.accept`
checks only that the asker is accepting, so self-answering mints 17 points with zero outside
endorsement. And `Votable` has no revision concept at all, so an edit silently repoints every
existing vote at text nobody read.

The obvious fixes are all worse than they look. **Refuse the votes** — `cast_vote` cannot see the
pattern, and a rule that could see it would need cross-post state in the hottest contended write
on the site. **Delete the reputation after the fact** — now a user's number can drop with no
explanation, which is the single most corrosive thing a reputation system can do to the people it
is trying to keep, and it is unfalsifiable from the outside. **Lower the score** — that lies to
readers, who use the score to decide what to read and never asked about fraud.

The resolution: reputation certifies exactly one thing, and it is much narrower than the word
suggests — *this account's contributions have been endorsed by accounts that look independent of
it, and nothing found since has withdrawn that endorsement*. Expertise, correctness,
trustworthiness, and monotonicity are explicitly **not** promised. That refusal is encoded rather
than documented, in three moves.

**Withholding, not taking.** `TrustLedger` distinguishes two operations that a naive design would
conflate. *Escrow* is reputation that was **never paid** — `AuditedReputationRules.on_vote`
returns `(0, voter_delta)` and the amount goes to the ledger instead of the user, so nothing was
taken from anyone and `effective == raw`. *Sanction* is reputation that **was** paid and is later
reclassified; raw reputation is left alone because history is not rewritten, and the amount is
subtracted from `effective`, which is what privileges are gated on. The demo shows a user with 59
raw and 49 effective losing the downvote button — and getting `ReputationWithheldError`, a
*subclass* of `InsufficientReputationError` so old handlers still work and new ones can say
"suspended pending review" instead of "earn more points".

**Score and endorsement are two numbers.** A substantive edit does not touch `score` — the
community's clicks are real and readers already saw that number. It marks the earlier votes stale
and `RevisionLog.endorsement_score` reports the score of the *current text*, which is 0 for a
question edited into a different question. One number could not honestly answer both "how many
people clicked" and "was this text endorsed", so there are two.

**Detection is forward-looking and separable.** `VoteRingPolicy` escrows only once reciprocity is
established in both directions, letting the early exchanges stand: a retroactive sweep would catch
every honest pair who answer each other in the same tag, and the false-positive cost of a
reputation system is paid by exactly the contributors it most needs. `SelfAnswerAcceptPolicy`
leaves the accepted flag alone — the page should still show readers which answer the asker used —
and escrows only the points, releasing them the moment somebody else upvotes the answer. And the
inner `ReputationRules` still decides *how much* while policies decide only *whether*, so the
anti-abuse code never quietly becomes the site's economics.

The honest cost is stated rather than hidden: `ReputationRules` does not carry the actor, so
`TrustedForumService` calls `rules.reviewing(voter_id, now)` immediately before delegating. That is
uglier than threading the voter through the interface — and it is the price of not changing a core
interface that four other implementations depend on.

Solution: [`extension_3_trust.py`](extension_3_trust.py)
