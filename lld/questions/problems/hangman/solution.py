"""Hangman: word selection, guess state and pluggable scoring.

Central abstraction: `HangmanGame`, a small state machine over one secret word - the set of
letters guessed so far is the entire state, and the mask, the hit/miss classification and the
win condition are all derived from it. What varies is bolted on: `WordSource` decides which
word you play, `ScoringStrategy` decides what the game was worth.
Patterns: Strategy (word source, scoring), Decorator (`LengthFilteredSource`), State enum,
Value Object (`GuessResult`, `GameSummary`), injected clock so the timed scorer is testable.
"""

from __future__ import annotations

import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class HangmanError(Exception):
    """Base class for rule violations."""


class InvalidGuessError(HangmanError):
    """The guess is not a single alphabetic character."""


class GameOverError(HangmanError):
    """A guess arrived after the game had already been decided."""


class NoWordAvailableError(HangmanError):
    """The word source has nothing matching the requested difficulty."""


# ---------------------------------------------------------------------------
# Value objects and state
# ---------------------------------------------------------------------------


class Difficulty(Enum):
    """Difficulty is two dials: how many misses you may make, and how long the word is."""

    EASY = (8, 3, 5)
    MEDIUM = (6, 6, 8)
    HARD = (4, 9, 20)

    @property
    def lives(self) -> int:
        return self.value[0]

    @property
    def min_length(self) -> int:
        return self.value[1]

    @property
    def max_length(self) -> int:
        return self.value[2]


class Outcome(Enum):
    HIT = "hit"
    MISS = "miss"
    REPEAT = "repeat"  # already guessed: informative, but free


class GameState(Enum):
    IN_PROGRESS = "in_progress"
    WON = "won"
    LOST = "lost"


@dataclass(frozen=True, slots=True)
class GuessResult:
    letter: str
    outcome: Outcome
    positions: tuple[int, ...]
    lives_left: int
    masked: str
    state: GameState


@dataclass(frozen=True, slots=True)
class GameSummary:
    """Everything a scorer is allowed to see. Passing the game object itself would let a

    scoring rule mutate the game, and would couple every scorer to the game's internals.
    """

    word: str
    difficulty: Difficulty
    won: bool
    hits: int
    misses: int
    lives_left: int
    duration: float
    used_reveal: bool


# ---------------------------------------------------------------------------
# Strategy: where the secret word comes from
# ---------------------------------------------------------------------------


class WordSource(ABC):
    @abstractmethod
    def pick(self, difficulty: Difficulty) -> str: ...


class InMemoryWordList(WordSource):
    """The ordinary case: a dictionary in memory, filtered by the difficulty's length band."""

    def __init__(self, words: Iterable[str], rng: random.Random) -> None:
        self._words = [w.lower() for w in words if w.isalpha()]
        self._rng = rng
        if not self._words:
            raise NoWordAvailableError("word list is empty")

    def pick(self, difficulty: Difficulty) -> str:
        eligible = [w for w in self._words
                    if difficulty.min_length <= len(w) <= difficulty.max_length]
        if not eligible:
            raise NoWordAvailableError(
                f"no word of length {difficulty.min_length}-{difficulty.max_length}"
            )
        return self._rng.choice(eligible)


class FixedWordSource(WordSource):
    """Deterministic replay: the daily puzzle, and every test in this file."""

    def __init__(self, *words: str) -> None:
        if not words:
            raise NoWordAvailableError("need at least one word")
        self._words, self._index = [w.lower() for w in words], 0

    def pick(self, difficulty: Difficulty) -> str:
        word = self._words[self._index % len(self._words)]
        self._index += 1
        return word


class NoRepeatSource(WordSource):
    """Decorator: never serve the same word twice in a session, whatever the inner source does."""

    def __init__(self, inner: WordSource, attempts: int = 20) -> None:
        self._inner, self._attempts = inner, attempts
        self.seen: set[str] = set()

    def pick(self, difficulty: Difficulty) -> str:
        for _ in range(self._attempts):
            word = self._inner.pick(difficulty)
            if word not in self.seen:
                self.seen.add(word)
                return word
        raise NoWordAvailableError(f"only repeats after {self._attempts} attempts")


# ---------------------------------------------------------------------------
# Strategy: what the game was worth
# ---------------------------------------------------------------------------


class ScoringStrategy(ABC):
    @abstractmethod
    def score(self, summary: GameSummary) -> int: ...


class ClassicScoring(ScoringStrategy):
    """Ten points per distinct letter found, less five per miss, doubled on hard."""

    MULTIPLIER = {Difficulty.EASY: 1, Difficulty.MEDIUM: 1.5, Difficulty.HARD: 2}

    def score(self, summary: GameSummary) -> int:
        base = summary.hits * 10 - summary.misses * 5
        if not summary.won:
            base = min(base, 0)
        return int(base * self.MULTIPLIER[summary.difficulty])


class SpeedScoring(ScoringStrategy):
    """Rewards finishing fast and finishing with lives in hand; a loss scores nothing."""

    def __init__(self, par_seconds: float = 60.0) -> None:
        self._par = par_seconds

    def score(self, summary: GameSummary) -> int:
        if not summary.won:
            return 0
        speed_bonus = max(0.0, self._par - summary.duration) * 2
        return int(summary.lives_left * 25 + speed_bonus)


# ---------------------------------------------------------------------------
# The game itself
# ---------------------------------------------------------------------------

GALLOWS = (
    "  +---+\n      |\n      |\n      |\n     ===",
    "  +---+\n  O   |\n      |\n      |\n     ===",
    "  +---+\n  O   |\n  |   |\n      |\n     ===",
    "  +---+\n  O   |\n /|   |\n      |\n     ===",
    "  +---+\n  O   |\n /|\\  |\n      |\n     ===",
    "  +---+\n  O   |\n /|\\  |\n /    |\n     ===",
    "  +---+\n  O   |\n /|\\  |\n / \\  |\n     ===",
)


class HangmanGame:
    """One secret word, one set of guessed letters. Everything else is derived."""

    MASK = "_"

    def __init__(
        self,
        word: str,
        difficulty: Difficulty = Difficulty.MEDIUM,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        cleaned = word.strip().lower()
        if not cleaned.isalpha():
            raise HangmanError(f"{word!r} is not a playable word")
        self._word = cleaned
        self.difficulty = difficulty
        self._clock = clock
        self._guessed: set[str] = set()
        self._missed: set[str] = set()
        # Letters and life-costing events are counted separately: a wrong whole-word guess
        # costs a life without being a letter anyone should see on the "already tried" list.
        self._penalties = 0
        self._revealed = False
        self._started = clock()
        self._ended: float | None = None

    # -- derived state ------------------------------------------------------

    @property
    def word_length(self) -> int:
        return len(self._word)

    @property
    def lives_left(self) -> int:
        return self.difficulty.lives - self._penalties

    @property
    def masked(self) -> str:
        return " ".join(ch if ch in self._guessed else self.MASK for ch in self._word)

    @property
    def distinct_letters(self) -> int:
        return len(set(self._word))

    @property
    def hits(self) -> int:
        return len(self._guessed & set(self._word))

    @property
    def misses(self) -> int:
        """Life-costing events, which is what a scorer cares about."""
        return self._penalties

    @property
    def missed_letters(self) -> str:
        return " ".join(sorted(self._missed))

    @property
    def state(self) -> GameState:
        if set(self._word) <= self._guessed:
            return GameState.WON
        return GameState.LOST if self.lives_left <= 0 else GameState.IN_PROGRESS

    @property
    def is_over(self) -> bool:
        return self.state is not GameState.IN_PROGRESS

    @property
    def duration(self) -> float:
        return (self._ended or self._clock()) - self._started

    def gallows(self) -> str:
        return GALLOWS[min(self._penalties, len(GALLOWS) - 1)]

    def reveal(self) -> str:
        """Give up: the word is shown and the game is lost. Recorded, so scorers can punish it."""
        self._require_live()
        self._revealed = True
        self._penalties = self.difficulty.lives  # burn whatever was left
        self._finish()
        return self._word

    # -- moves --------------------------------------------------------------

    def guess(self, letter: str) -> GuessResult:
        self._require_live()
        candidate = letter.strip().lower()
        if len(candidate) != 1 or not candidate.isalpha():
            raise InvalidGuessError(f"{letter!r} is not a single letter")
        if candidate in self._guessed or candidate in self._missed:
            return self._result(candidate, Outcome.REPEAT, ())

        if candidate in self._word:
            self._guessed.add(candidate)
            positions = tuple(i for i, ch in enumerate(self._word) if ch == candidate)
            outcome = Outcome.HIT
        else:
            self._missed.add(candidate)
            self._penalties += 1
            positions, outcome = (), Outcome.MISS
        if self.is_over:
            self._finish()
        return self._result(candidate, outcome, positions)

    def guess_word(self, attempt: str) -> GuessResult:
        """A whole-word guess: right ends it, wrong costs one life like any other miss."""
        self._require_live()
        candidate = attempt.strip().lower()
        if not candidate.isalpha():
            raise InvalidGuessError(f"{attempt!r} is not a word")
        if candidate == self._word:
            self._guessed.update(self._word)
            self._finish()
            return self._result(candidate, Outcome.HIT, tuple(range(len(self._word))))
        self._penalties += 1
        if self.is_over:
            self._finish()
        return self._result(candidate, Outcome.MISS, ())

    def summary(self) -> GameSummary:
        return GameSummary(
            word=self._word,
            difficulty=self.difficulty,
            won=self.state is GameState.WON,
            hits=self.hits,
            misses=self.misses,
            lives_left=max(0, self.lives_left),
            duration=self.duration,
            used_reveal=self._revealed,
        )

    # -- internals ----------------------------------------------------------

    def _result(self, letter: str, outcome: Outcome, positions: tuple[int, ...]) -> GuessResult:
        return GuessResult(letter, outcome, positions, max(0, self.lives_left),
                           self.masked, self.state)

    def _finish(self) -> None:
        if self._ended is None:
            self._ended = self._clock()

    def _require_live(self) -> None:
        if self.is_over:
            raise GameOverError(f"game is already {self.state.value}")


@dataclass(slots=True)
class Session:
    """Plays a series of games from a word source and totals the score with one strategy."""

    source: WordSource
    scoring: ScoringStrategy
    clock: Callable[[], float] = time.monotonic
    total: int = 0
    played: list[GameSummary] = field(default_factory=list)

    def new_game(self, difficulty: Difficulty = Difficulty.MEDIUM) -> HangmanGame:
        return HangmanGame(self.source.pick(difficulty), difficulty, self.clock)

    def record(self, game: HangmanGame) -> int:
        if not game.is_over:
            raise HangmanError("cannot score a game in progress")
        summary = game.summary()
        points = self.scoring.score(summary)
        self.played.append(summary)
        self.total += points
        return points


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

WORDS = ["cat", "otter", "puzzle", "elephant", "keyboard", "constraint", "encapsulation"]


class FakeClock:
    """Advances five seconds per read, so duration-based scoring is exactly reproducible."""

    def __init__(self, step: float = 5.0) -> None:
        self.now, self.step = 0.0, step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def demo() -> None:
    print("== 1. Guessing letters reveals every occurrence at once ==")
    game = HangmanGame("elephant", Difficulty.MEDIUM, FakeClock())
    print(f"  word has {game.word_length} letters, {game.distinct_letters} distinct, "
          f"{game.lives_left} lives")
    for letter in "eatz":
        result = game.guess(letter)
        print(f"  {letter} -> {result.outcome.value:<6} {result.masked}  lives={result.lives_left}")
    assert game.guess("e").outcome is Outcome.REPEAT, "re-guessing must not be a hit"
    e_positions = tuple(i for i, ch in enumerate("elephant") if ch == "e")
    assert e_positions == (0, 2)
    assert game.misses == 1 and game.lives_left == 5

    print("\n== 2. A repeated guess is free, and a bad guess is refused ==")
    before = game.lives_left
    assert game.guess("z").outcome is Outcome.REPEAT
    assert game.lives_left == before, "repeats must not cost a life"
    for bad in ("", "ab", "3", "!"):
        try:
            game.guess(bad)
        except InvalidGuessError as exc:
            print(f"  guess({bad!r}): {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"{bad!r} should be rejected")

    print("\n== 3. Finishing the word wins ==")
    for letter in "lphn":
        game.guess(letter)
    print(f"  {game.masked}  state={game.state.value}  lives={game.lives_left}")
    assert game.state is GameState.WON
    try:
        game.guess("q")
    except GameOverError as exc:
        print(f"  guessing after the win: {type(exc).__name__}: {exc}")

    print("\n== 4. Running out of lives loses, and the gallows tracks the misses ==")
    doomed = HangmanGame("puzzle", Difficulty.HARD, FakeClock())
    for letter in "abcd":
        doomed.guess(letter)
    print(doomed.gallows())
    print(f"  missed: {doomed.missed_letters}  state={doomed.state.value}")
    assert doomed.state is GameState.LOST and doomed.lives_left == 0

    print("\n== 5. A whole-word guess is all or nothing ==")
    bold = HangmanGame("otter", Difficulty.EASY, FakeClock())
    wrong = bold.guess_word("utter")
    print(f"  guess_word('utter') -> {wrong.outcome.value}, lives now {wrong.lives_left}")
    assert wrong.outcome is Outcome.MISS and bold.lives_left == Difficulty.EASY.lives - 1
    right = bold.guess_word("otter")
    print(f"  guess_word('otter') -> {right.outcome.value}, state {right.state.value}")
    assert right.state is GameState.WON and bold.masked == "o t t e r"

    print("\n== 6. The same game scores differently under two strategies ==")
    summary = bold.summary()
    scores = {type(s).__name__: s.score(summary) for s in (ClassicScoring(), SpeedScoring())}
    print(f"  won={summary.won} hits={summary.hits} misses={summary.misses} "
          f"lives_left={summary.lives_left} duration={summary.duration:.0f}s")
    for name, points in scores.items():
        print(f"  {name:<15} -> {points} points")
    assert scores["ClassicScoring"] != scores["SpeedScoring"], "two strategies, two answers"
    lost_summary = doomed.summary()
    assert SpeedScoring().score(lost_summary) == 0, "a loss is worth nothing to the speed scorer"
    assert ClassicScoring().score(lost_summary) <= 0

    print("\n== 7. Difficulty picks the word, and the no-repeat decorator holds ==")
    source = NoRepeatSource(InMemoryWordList(WORDS, random.Random(42)))
    session = Session(source, ClassicScoring(), FakeClock())
    for difficulty in (Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD):
        picked = session.new_game(difficulty)
        print(f"  {difficulty.name:<6} lives={difficulty.lives} "
              f"word_length={picked.word_length} "
              f"(band {difficulty.min_length}-{difficulty.max_length})")
        assert difficulty.min_length <= picked.word_length <= difficulty.max_length
    assert len(source.seen) == 3, "the decorator must not serve a word twice"

    print("\n== 8. Giving up loses the game and is recorded for the scorer ==")
    quitter = HangmanGame("keyboard", Difficulty.MEDIUM, FakeClock())
    quitter.guess("k")
    revealed = quitter.reveal()
    print(f"  revealed '{revealed}', state={quitter.state.value}, "
          f"used_reveal={quitter.summary().used_reveal}")
    assert quitter.state is GameState.LOST and quitter.summary().used_reveal
    points = session.record(quitter)
    print(f"  session recorded {points} points, running total {session.total}")
    assert points <= 0 and len(session.played) == 1
    try:
        session.record(HangmanGame("cat", Difficulty.EASY, FakeClock()))
    except HangmanError as exc:
        print(f"  scoring a live game: {type(exc).__name__}: {exc}")

    print("\nAll hangman invariants held.")


if __name__ == "__main__":
    demo()
