"""Extension 1 (SDE-1) — Difficulty by letter entropy instead of word length.

`Difficulty` is two dials: how many lives you get, and which words are eligible. The second dial
is currently word length, which is a poor proxy — "banana" and "rhythm" are both six letters and
only one of them is hard. This extension re-points that dial at how much a typical guess reveals,
and leaves the lives dial exactly where it is.

The whole point is that it costs you nothing in `HangmanGame`. `WordSource` is already the seam:
ranking words by information content is a source that partitions its pool into terciles and serves
the one matching the requested difficulty. If you found yourself adding a `difficulty_score` to
the game, or an `if difficulty is HARD` inside `pick`'s caller, the Strategy seam was not being
used.

Client contract delta: none at the API level — `pick(difficulty)` still returns a word and
`Session.new_game` still raises `NoWordAvailableError` on an empty tier. One *convention* does
change, deliberately: a word served for `Difficulty.HARD` is no longer guaranteed to sit in that
difficulty's length band, because "hard" now means hard rather than long. The length band on the
enum is simply unused by this source; the lives band is not.

    python3 problems/hangman/extension_1_entropy_difficulty.py
"""
from __future__ import annotations

import random
from typing import Iterable, Sequence

from solution import (
    ClassicScoring,
    Difficulty,
    FakeClock,
    GameState,
    NoRepeatSource,
    NoWordAvailableError,
    Session,
    WordSource,
)

# English letter frequency, most common first. Only the head of it is load-bearing.
FREQ_ORDER = "etaoinshrdlcumwfgypbvkjxqz"
COMMON = frozenset(FREQ_ORDER[:8])  # e t a o i n s h


def guess_difficulty(word: str) -> float:
    """How hard this word is to *guess*, in [0, 1]. Higher is harder.

    Two effects, weighted. First, how much of the word the eight commonest letters give away:
    "banana" hands over five of its six positions to `a` and `n`, "rhythm" hands over three.
    Second, how many distinct letters must be found at all: a word that repeats letters needs
    fewer correct guesses than it has characters.

    This is a heuristic, not an information-theoretic entropy — a real one would condition on the
    remaining candidate set, which is the same computation "evil Hangman" needs. It is a property
    of the word, so it lives in the word source and nowhere near the game.
    """
    cleaned = word.lower()
    if not cleaned.isalpha():
        raise NoWordAvailableError(f"{word!r} cannot be rated")
    coverage = sum(1 for ch in cleaned if ch in COMMON) / len(cleaned)
    distinct_load = len(set(cleaned)) / len(cleaned)
    return round(0.75 * (1.0 - coverage) + 0.25 * distinct_load, 4)


class EntropyRankedSource(WordSource):
    """A `WordSource` that partitions its pool by `guess_difficulty` rather than by length.

    The pool is sorted once at construction and split into terciles, so `pick` is O(1) rather
    than the O(W) filter `InMemoryWordList` does on every call. That is a side benefit of ranking
    up front, not the reason for it.
    """

    TIERS = (Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD)

    def __init__(self, words: Iterable[str], rng: random.Random) -> None:
        pool = sorted({w.lower() for w in words if w.isalpha()},
                      key=lambda w: (guess_difficulty(w), w))
        if len(pool) < 3:
            raise NoWordAvailableError("need at least three words to form terciles")
        self._rng = rng
        cut = len(pool) // 3
        # The remainder goes to the middle tier: the extremes should stay unambiguous.
        self._tiers: dict[Difficulty, list[str]] = {
            Difficulty.EASY: pool[:cut],
            Difficulty.MEDIUM: pool[cut:len(pool) - cut],
            Difficulty.HARD: pool[len(pool) - cut:],
        }

    def words_for(self, difficulty: Difficulty) -> tuple[str, ...]:
        return tuple(self._tiers[difficulty])

    def band(self, difficulty: Difficulty) -> tuple[float, float]:
        words = self._tiers[difficulty]
        return guess_difficulty(words[0]), guess_difficulty(words[-1])

    def pick(self, difficulty: Difficulty) -> str:
        eligible = self._tiers[difficulty]
        if not eligible:
            raise NoWordAvailableError(f"no word rated {difficulty.name}")
        return self._rng.choice(eligible)


WORDS: Sequence[str] = (
    "banana", "rhythm", "jazz", "elephant", "otter", "puzzle", "keyboard", "constraint",
    "encapsulation", "syzygy", "buzzword", "onion", "attention", "quixotic", "lull",
    "internet", "sentinel", "awkward", "vacuum", "flux", "notation", "wizard", "psalm",
    "retention", "haiku", "jukebox", "essential", "nonsense", "crypt", "gizmo",
)


def main() -> None:
    print("== the metric agrees with the intuition the README states ==")
    for word in ("banana", "rhythm", "jazz", "sentinel"):
        print(f"  {word:<10} {guess_difficulty(word):.4f}")
    assert guess_difficulty("rhythm") > guess_difficulty("banana"), "same length, not same job"
    assert guess_difficulty("jazz") > guess_difficulty("rhythm")
    assert guess_difficulty("banana") == 0.25, guess_difficulty("banana")
    assert guess_difficulty("rhythm") == 0.5833, guess_difficulty("rhythm")

    source = EntropyRankedSource(WORDS, random.Random(7))
    print("\n== terciles are a total order, so the tiers cannot overlap ==")
    for tier in EntropyRankedSource.TIERS:
        low, high = source.band(tier)
        print(f"  {tier.name:<6} {low:.3f}-{high:.3f}  {', '.join(source.words_for(tier)[:4])} ...")
    easy_max = source.band(Difficulty.EASY)[1]
    hard_min = source.band(Difficulty.HARD)[0]
    assert easy_max <= source.band(Difficulty.MEDIUM)[0] <= source.band(Difficulty.MEDIUM)[1]
    assert source.band(Difficulty.MEDIUM)[1] <= hard_min
    assert easy_max < hard_min, "the extremes must be strictly separated"

    print("\n== the delta: a hard word need not be a long one ==")
    short_and_hard = [w for w in source.words_for(Difficulty.HARD)
                      if len(w) < Difficulty.HARD.min_length]
    print(f"  rated HARD but shorter than the old band of {Difficulty.HARD.min_length}: "
          f"{', '.join(short_and_hard)}")
    assert "jazz" in short_and_hard, "four letters, three of them rare"
    long_and_easy = [w for w in source.words_for(Difficulty.EASY)
                     if len(w) > Difficulty.EASY.max_length]
    assert long_and_easy, "and a long word can be easy"
    print(f"  rated EASY but longer than the old band of {Difficulty.EASY.max_length}: "
          f"{', '.join(long_and_easy)}")

    print("\n== the lives dial is untouched, and the decorators still compose ==")
    session = Session(NoRepeatSource(EntropyRankedSource(WORDS, random.Random(7))),
                      ClassicScoring(), FakeClock())
    games = [session.new_game(d) for d in EntropyRankedSource.TIERS]
    for difficulty, game in zip(EntropyRankedSource.TIERS, games):
        print(f"  {difficulty.name:<6} lives={game.lives_left} "
              f"rating={guess_difficulty(game.summary().word):.3f}")
        assert game.lives_left == difficulty.lives, "lives still come from the enum"
    ratings = [guess_difficulty(g.summary().word) for g in games]
    assert ratings[0] < ratings[2], "the easy game really is the easier word"
    assert len({g.summary().word for g in games}) == 3, "NoRepeatSource still wraps it"

    print("\n== and it is deterministic, which is why the demo can assert a word ==")
    picks = [EntropyRankedSource(WORDS, random.Random(7)).pick(Difficulty.HARD)
             for _ in range(2)]
    print(f"  two sources seeded alike both picked {picks[0]!r}")
    assert picks[0] == picks[1] == "vacuum", picks

    game = session.new_game(Difficulty.EASY)
    word = game.summary().word
    for letter in sorted(set(word)):
        game.guess(letter)
    assert game.state is GameState.WON and game.misses == 0
    print(f"  played {word!r} out cleanly: {game.masked}")

    try:
        EntropyRankedSource(("only", "two"), random.Random(1))
    except NoWordAvailableError as exc:
        print(f"  a pool too small to rank raises: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a two-word pool cannot form terciles")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
