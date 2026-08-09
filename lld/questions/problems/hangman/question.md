# Hangman

> Model a Hangman game where the set of letters guessed is the whole state, and word selection,
> difficulty and scoring are three separate things that plug in rather than three if-statements.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/hangman)

## Problem


A secret word is hidden behind underscores. The player guesses letters; a correct letter reveals
every position it occupies, a wrong one costs a life, and running out of lives loses. It is the
simplest problem in this archetype and the easiest to over-build, which is what it is really testing.

The design insight is that there is almost no state. A naive implementation keeps a mutable display
string and patches characters into it on every hit, which immediately raises questions - what if the
same letter is guessed twice, what if the display and the word disagree - that do not need to exist.
The set of guessed letters is sufficient: the mask, the hit count, the win condition and the "letters
already tried" display are all derived from it and the word. Storing derived state is how this
problem goes wrong.

What makes it worth asking is the three axes that vary independently. Word selection is one -
in-memory list, database, daily puzzle, never-repeat-within-a-session. Difficulty is another, and
the interesting part is that it is two dials at once (how many lives, and which words are eligible),
so it is data on an enum rather than a subclass. Scoring is the third, and it is the one candidates
usually hard-code: points per letter is one rule, but any real product also has a time bonus, a
streak multiplier and a penalty for giving up. Keeping scoring behind an interface fed by an
immutable summary - rather than handing the scorer the live game - is the difference between a
design that absorbs "add a leaderboard" and one that does not.

## Requirements


### Functional

1. Hide a word behind a mask, revealing every occurrence of a correctly guessed letter at once.
2. Cost a life for a letter that is not in the word; never cost a life for a repeated guess.
3. Reject a guess that is not a single alphabetic character, with a specific error.
4. Support a whole-word guess: correct wins immediately, wrong costs one life.
5. Support giving up, which reveals the word, loses the game, and is recorded so scoring can react.
6. Win when every distinct letter has been guessed; lose when lives reach zero; refuse further
   guesses once decided.
7. Select the word through a pluggable source, filtered by the difficulty's length band, with a
   never-repeat wrapper available.
8. Score a finished game through a pluggable strategy, fed an immutable summary rather than the game.
9. Track elapsed time from construction through an injectable clock, so a timed scorer is testable.
10. Render the gallows for the current number of penalties.

### Non-functional

Deterministic given a seeded word source and an injected clock - the demo asserts exact scores,
which is only possible because neither `random` nor `time` is called inline. State is derived, not
stored, so the game cannot become internally inconsistent. Single-threaded and confined: one game
belongs to one player, and `Session` aggregates games sequentially. No I/O in the engine; the demo
scripts every guess.

### Out of scope

Multiplayer, persistence, a hint system, categories or themed word packs, accented and multi-word
phrases (the input validation deliberately rejects anything non-alphabetic), and any real UI beyond
the ASCII gallows.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `HangmanGame(word, difficulty=MEDIUM, clock=time.monotonic)`
The word is trimmed and lower-cased. **Raises** `HangmanError` for anything non-alphabetic —
deliberately, because spaces and punctuation would need a separate "revealed from the start" alphabet
and a different win condition. The clock is injected and monotonic, so a timed scorer is testable
without sleeping and a duration cannot go negative when NTP steps the system clock.

### `guess(letter) -> GuessResult`
- **Caller must** pass exactly one alphabetic character; case and surrounding whitespace are handled.
- **Guarantees** a hit reveals **every** occurrence at once, and `positions` lists all of their
  indices — "elephant" has two Es and they appear together.
- **Guarantees a repeat is free.** Guessing a letter already tried returns `Outcome.REPEAT`, costs no
  life and changes nothing. Repeating is a normal thing a player does; it deserves feedback, not an
  exception.
- **Raises** `InvalidGuessError` for empty input, two characters, or a digit — input that is not a
  guess at all — and `GameOverError` once the game is decided. Exceptions are for protocol errors;
  outcomes come back as values.

### `guess_word(attempt) -> GuessResult`
- **Guarantees** a correct word ends the game as a win immediately, with every letter revealed. A
  wrong one costs exactly one life, like any other miss.
- **Guarantees it does not pollute the tried-letters list.** A wrong word guess is a life-costing
  event but not a letter, so `misses` counts it and `missed_letters` does not. **Do not derive lives
  from `missed_letters`** — the two are different counters on purpose.
- **Raises** `InvalidGuessError` on a non-alphabetic attempt; `GameOverError` after the game ends.

### `reveal() -> str`
Give up. **Guarantees** the word is returned, every remaining life is burned, and the game ends as a
loss — and that the surrender is recorded, so a scorer can distinguish it from an ordinary loss.
**Raises** `GameOverError` if the game is already decided.

### `summary() -> GameSummary`
- **Guarantees** a frozen snapshot — word, difficulty, won, hits, misses, lives left, duration and
  whether the player gave up. It is what a scorer is given **instead of** the game, so a scoring rule
  physically cannot mutate what it is scoring, and a stored summary can be re-scored later when the
  rules change.
- Legal to call mid-game; `won` is then simply `False`. `duration` freezes once the game ends.

### `Session.new_game(difficulty=MEDIUM)` / `Session.record(game) -> int`
`new_game` **raises** `NoWordAvailableError` when the difficulty's length band matches nothing in the
source, or when a no-repeat wrapper has exhausted the eligible pool — a bounded failure, not a
retry loop that spins. `record` scores a finished game, adds the points to the running total and
returns them; it **raises** `HangmanError` on a game still in progress.

### Read-only views
`masked` (space-separated, `_` per unrevealed letter), `lives_left` (never reported below zero),
`word_length`, `distinct_letters`, `hits`, `misses`, `missed_letters`, `state`, `is_over`,
`duration`, `gallows()`.
- **All derived, none stored.** There is no display string being patched, so the mask and the guessed
  set cannot disagree. Winning is over **distinct** letters, not characters — a word with a repeated
  letter needs fewer correct guesses than it is long.
- The secret word is not exposed except through `reveal()` and `summary()`, which matters the moment
  the game object lives on a server and clients see only masks.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
