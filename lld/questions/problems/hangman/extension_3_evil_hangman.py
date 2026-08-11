"""Extension 3 (Staff) — Evil Hangman, and what it does to the promise "the word".

The host does not pick a word. It keeps every word of the chosen length as a live candidate, and
on each guess partitions the candidates by the pattern that letter would produce, keeping the
largest family. The player is never lied to about a *past* answer, but there is no secret word
until the game is nearly over.

The tension. Three things the client contract currently promises cannot all survive.

1. `HangmanGame(word)` says a word is fixed at construction, and `summary().word` is the word that
   was played — the field that makes a stored summary re-scorable later.
2. `guess_word` guarantees a correct whole-word guess **wins immediately**.
3. Every answer already given stays true: a hit reveals *every* occurrence, and the mask never
   contradicts itself.

An adversarial host can hold (1) and (3) or (2) and (3), never all three: if the word is not
chosen yet, a "correct" guess is not a defined notion, and the host can always deny it by dropping
that word from the candidate set.

The resolution. (3) is absolute — it is the only reason the game is playable at all, and the one
guarantee whose violation is indistinguishable from cheating. (1) is weakened from "the word was
chosen at the start" to "**a** word consistent with every answer given exists, and `summary().word`
is it"; `word_length` is still fixed up front, because a mask that changed length would break (3)
immediately. (2) is weakened explicitly: a whole-word guess wins only when it names the sole
surviving candidate; otherwise it costs a life *and* eliminates that word. That weakening is
announced to the player before the game starts, because a silently denied correct guess is not a
hard mode, it is fraud.

What replaces the lost guarantee is a stronger, checkable one: `audit()` proves that replaying the
whole transcript against an honest game holding the final word produces **byte-identical** results.
The demo asserts exactly that. "You could not tell from the inside" is the promise a casino makes
about a shuffle, and it is the right shape of promise here.

This is a subclass rather than a wrapper, deliberately: `masked`, `state`, `hits` and `lives_left`
are all derived from `_word` and the guessed set, and by keeping `_word` pointing at a member of
the surviving family every one of them stays correct for free. A wrapper would have had to
reimplement all of them.

    python3 problems/hangman/extension_3_evil_hangman.py
"""
from __future__ import annotations

import time
from typing import Callable, Sequence

from solution import (
    ClassicScoring,
    Difficulty,
    FakeClock,
    GameState,
    GuessResult,
    HangmanError,
    HangmanGame,
    InvalidGuessError,
    Outcome,
)

Pattern = tuple[int, ...]


class EvilHangmanGame(HangmanGame):
    """A host with a candidate set instead of a word. Same public surface, weaker `guess_word`."""

    def __init__(
        self,
        candidates: Sequence[str],
        difficulty: Difficulty = Difficulty.MEDIUM,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        pool = sorted({w.strip().lower() for w in candidates})
        if not pool:
            raise HangmanError("an evil host needs at least one candidate")
        if any(not w.isalpha() for w in pool):
            raise HangmanError("every candidate must be a playable word")
        if len({len(w) for w in pool}) != 1:
            # The mask's length is visible from move zero. Candidates of mixed length would mean
            # a mask that changes shape, which contradicts every answer already given.
            raise HangmanError("all candidates must be the same length")
        super().__init__(pool[0], difficulty, clock)
        self._candidates: list[str] = pool
        self.transcript: list[tuple[str, str]] = []
        self.answers: list[tuple[str, Pattern]] = []
        # Per guess: the letter, and every family size it could have chosen, largest first.
        self.family_sizes: list[tuple[str, tuple[int, ...]]] = []
        self.denied_words: list[str] = []

    # -- views --------------------------------------------------------------

    @property
    def candidates(self) -> tuple[str, ...]:
        return tuple(self._candidates)

    @property
    def committed(self) -> bool:
        """True once exactly one candidate survives — the first moment a word really exists."""
        return len(self._candidates) == 1

    # -- moves --------------------------------------------------------------

    def guess(self, letter: str) -> GuessResult:
        self._require_live()
        candidate = letter.strip().lower()
        if len(candidate) != 1 or not candidate.isalpha():
            raise InvalidGuessError(f"{letter!r} is not a single letter")
        if candidate in self._guessed or candidate in self._missed:
            return super().guess(letter)  # a repeat is free and reveals nothing to partition on

        families: dict[Pattern, list[str]] = {}
        for word in self._candidates:
            pattern = tuple(i for i, ch in enumerate(word) if ch == candidate)
            families.setdefault(pattern, []).append(word)
        # Largest family wins; ties go to the family revealing fewest letters, then to the
        # lexicographically smallest pattern so the host is reproducible and therefore testable.
        chosen = max(families, key=lambda p: (len(families[p]), -len(p), tuple(-x for x in p)))
        self.family_sizes.append(
            (candidate, tuple(sorted((len(f) for f in families.values()), reverse=True)))
        )
        self._commit_to(families[chosen])

        result = super().guess(letter)
        self.transcript.append(("letter", candidate))
        self.answers.append((candidate, chosen))
        return result

    def guess_word(self, attempt: str) -> GuessResult:
        self._require_live()
        candidate = attempt.strip().lower()
        if not candidate.isalpha():
            raise InvalidGuessError(f"{attempt!r} is not a word")
        if self.committed and candidate == self._candidates[0]:
            self.transcript.append(("word", candidate))
            return super().guess_word(attempt)  # the honest win: there is nothing left to deny
        if candidate in self._candidates:
            self.denied_words.append(candidate)
            self._commit_to([w for w in self._candidates if w != candidate])
        self.transcript.append(("word", candidate))
        return super().guess_word(attempt)  # now provably a miss, and scored as one

    # -- audit --------------------------------------------------------------

    def audit(self) -> bool:
        """Is the final word consistent with every answer this host ever gave?"""
        word = self._word
        return all(
            tuple(i for i, ch in enumerate(word) if ch == letter) == positions
            for letter, positions in self.answers
        )

    def replay_honestly(self) -> HangmanGame:
        """An ordinary `HangmanGame` on the final word, fed the identical transcript."""
        honest = HangmanGame(self._word, self.difficulty, FakeClock())
        for kind, value in self.transcript:
            if honest.is_over:
                break
            honest.guess(value) if kind == "letter" else honest.guess_word(value)
        return honest

    # -- internals ----------------------------------------------------------

    def _commit_to(self, survivors: list[str]) -> None:
        if not survivors:  # pragma: no cover - defensive: families are never empty
            raise HangmanError("the candidate set may never become empty")
        self._candidates = survivors
        self._word = survivors[0]


FIVE_LETTER = (
    "bland", "brand", "brass", "cheap", "cheat", "chest", "chill", "climb", "cloth", "crisp",
    "dwell", "flint", "frost", "ghost", "grump", "knoll", "plumb", "proud", "scoff", "shrub",
    "slant", "spurn", "stomp", "swift", "thump", "trust", "twirl", "wrist",
)


def main() -> None:
    print("== the host announces the weakening before the first ball ==")
    print("   'a whole-word guess wins only if it is the last candidate standing'")
    evil = EvilHangmanGame(FIVE_LETTER, Difficulty.EASY, FakeClock())
    print(f"  {len(evil.candidates)} candidates, all {evil.word_length} letters, "
          f"{evil.lives_left} lives")
    assert evil.word_length == 5 and len(evil.candidates) == 28
    assert not evil.committed, "there is no word yet, and that is the point"

    print("\n== the host dodges by keeping the largest family, and concedes only when forced ==")
    for letter in "eaoi":
        result = evil.guess(letter)
        _, sizes = evil.family_sizes[-1]
        print(f"  {letter} -> {result.outcome.value:<4} {result.masked}  "
              f"lives={result.lives_left}  families={sizes}  survivors={len(evil.candidates)}")
    assert [sizes for _, sizes in evil.family_sizes] == \
        [(24, 4), (20, 4), (13, 7), (7, 6)], evil.family_sizes
    assert all(not positions for _, positions in evil.answers[:3]), "three vowels, nothing shown"
    assert evil.answers[3] == ("i", (2,)), evil.answers[3]
    print("  'i' is the tell: the family that would have hidden it held 6 words and the family")
    print("  that shows it held 7, so the host gave up a letter to keep its options open.")
    assert evil.masked == "_ _ i _ _" and evil.lives_left == 5 and evil.misses == 3

    print("\n== a whole-word guess at a live candidate is denied, and that word dies ==")
    target = evil.candidates[0]
    assert target == "chill", target
    denied = evil.guess_word(target)
    print(f"  guess_word({target!r}) -> {denied.outcome.value}; "
          f"{target!r} still a candidate: {target in evil.candidates}")
    assert denied.outcome is Outcome.MISS and target not in evil.candidates
    assert evil.denied_words == ["chill"] and len(evil.candidates) == 6
    assert evil.lives_left == 4, "denial is not free — it costs the host a candidate"

    print("\n== cornered: the candidate set collapses and a word finally exists ==")
    for letter in "lst":
        result = evil.guess(letter)
        print(f"  {letter} -> {result.outcome.value:<4} {result.masked}  "
              f"lives={result.lives_left}  candidates={len(evil.candidates)}  "
              f"committed={evil.committed}")
    assert evil.committed and evil.candidates == ("crisp",)
    won = evil.guess_word("crisp")
    print(f"  guess_word('crisp') -> {won.outcome.value}, state={won.state.value}")
    assert won.state is GameState.WON, "the weakened promise is honoured the moment it can be"

    print("\n== the audit: the final word is consistent with every answer ever given ==")
    assert evil.audit(), "an inconsistent transcript would be indistinguishable from cheating"
    honest = evil.replay_honestly()
    print(f"  honest replay of {evil.summary().word!r}: masked={honest.masked!r} "
          f"lives={honest.lives_left} state={honest.state.value} "
          f"missed={honest.missed_letters!r}")
    assert (honest.masked, honest.lives_left, honest.state) == \
        (evil.masked, evil.lives_left, evil.state), "the transcript must be indistinguishable"
    assert honest.hits == evil.hits == 5 and honest.misses == evil.misses == 6
    assert honest.missed_letters == evil.missed_letters == "a e l o t"
    print("  byte-identical: from inside the game there is no way to tell the host was evil")

    print("\n== scoring did not notice any of this ==")
    summary = evil.summary()
    points = ClassicScoring().score(summary)
    print(f"  summary(word={summary.word!r} won={summary.won} hits={summary.hits} "
          f"misses={summary.misses}) -> {points} points")
    assert points == 20 and summary.won and not summary.used_reveal

    print("\n== when one candidate is left, the honest win is honoured ==")
    duel = EvilHangmanGame(("brass", "brand"), Difficulty.EASY, FakeClock())
    duel.guess("s")  # partitions {brass: (3,4)} vs {brand: ()} — the larger family is a tie of one
    print(f"  after 's': candidates={duel.candidates} committed={duel.committed}")
    assert duel.committed, "two candidates, one letter, one survivor"
    won = duel.guess_word(duel.candidates[0])
    print(f"  guess_word({duel.summary().word!r}) -> {won.outcome.value}, "
          f"state={won.state.value}")
    assert won.state is GameState.WON and duel.audit()

    print("\n== the shape the mask must never change ==")
    try:
        EvilHangmanGame(("cat", "otter"), Difficulty.EASY, FakeClock())
    except HangmanError as exc:
        print(f"  mixed lengths: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a mask that changes length contradicts every answer given")
    try:
        evil.guess("z")
    except HangmanError as exc:
        print(f"  guessing after the win: {type(exc).__name__}: {exc}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
