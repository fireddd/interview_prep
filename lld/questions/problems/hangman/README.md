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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Difficulty` | Enum carrying two dials at once: lives allowed and the eligible word-length band |
| `Outcome` | Enum for what a guess was: hit, miss, or a free repeat |
| `GameState` | Enum for the lifecycle: in progress, won, lost |
| `GuessResult` | Frozen record returned by every guess: outcome, revealed positions, lives, mask, state |
| `GameSummary` | Frozen view of a finished game - the only thing a scorer is allowed to see |
| `WordSource` | Abstract word selection, told the difficulty |
| `InMemoryWordList` | Filters a word list by the difficulty band and samples with an injected RNG |
| `FixedWordSource` | Deterministic cycle through given words, for tests and daily puzzles |
| `NoRepeatSource` | Decorator that refuses to serve the same word twice in a session |
| `ScoringStrategy` | Abstract scoring rule over a `GameSummary` |
| `ClassicScoring` | Points per distinct letter found, penalty per miss, multiplied by difficulty |
| `SpeedScoring` | Rewards lives in hand and finishing under par; a loss is worth zero |
| `HangmanGame` | One word, one guessed set; derives mask, lives, state, and enforces the rules |
| `Session` | Plays a series of games from one source and totals them with one scoring strategy |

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

## Design evolution

### V1 — fill in a mask, decrement a counter

`masked` is a list of underscores. A hit overwrites the matching positions, a miss does
`lives -= 1`, and you win when no underscore is left.

**What breaks.** The player types `e` twice. Filling the positions again changes nothing, so the
game either charges a life for revealing what it already revealed, or grows an "already tried"
list — two records of one fact, free to disagree.

### V2 — the guessed letters *are* the state

Keep `_guessed` and `_missed` as sets and derive the rest: `masked` rebuilds from the word and the
win condition is `set(word) <= _guessed`. A repeat costs nothing by construction.

**What breaks.** `guess_word("utter")` against "otter". It must cost a life but it is not a
letter: put it in `_missed` and the "already tried" row shows a word, leave it out and `lives` no
longer follows from the sets. `reveal()` burns every life without a guess at all.

### V3 — count life-costing events, not letters

`_penalties` becomes its own integer and `lives_left` is `difficulty.lives - _penalties`. A wrong
letter, a wrong word and giving up are one event to the counter and three to the display, so
`_missed` stays letters-only.

**What breaks.** Scoring. A rule needs the word, difficulty, outcome, hits, misses, lives, elapsed
time and whether they quit — and passing the `HangmanGame` lets a scorer mutate the game it is
scoring.

### V4 — a frozen summary and an injected clock

`GameSummary` is the entire scorer-visible surface, so `ClassicScoring` and `SpeedScoring` read
the same eight fields and disagree honestly about what a game was worth. The clock is a callable,
which makes a time-based rule a unit test.

**What it costs.** The summary duplicates state the game already holds, so a new scorable field is
added twice — and it is a snapshot, so a scorer can never watch a live game.

## Design patterns

**Strategy** on two axes. `WordSource` decouples the game from where words live, which is the
difference between a unit test that plays "elephant" every time and one that hopes the RNG
cooperates. `ScoringStrategy` decouples the game from what it is worth; the demo scores the *same
finished game* under both rules and gets 35 and 285, which is the cleanest possible demonstration
that the seam is real rather than decorative.

**Decorator** for `NoRepeatSource`. It wraps any `WordSource` and adds a session-scoped constraint
without either the game or the inner source knowing. This composes: a database-backed source, a
length filter and a no-repeat wrapper stack in any order, whereas a `no_repeat` flag on each source
implementation would be duplicated logic that a new source can forget.

**State** as a derived enum. `GameState` is computed from the guessed set and the penalty count on
every read rather than assigned by the code paths that mutate. There is no `self._won = True` to
forget, and the "refuse input after the game ends" guard is a single check in `_require_live`.

**Value Object** for `GuessResult` and `GameSummary`. Returning a frozen result from `guess` instead
of a bool means a UI can render the whole turn - which positions lit up, how many lives are left,
whether the game just ended - without asking the game five follow-up questions and racing with
another player's turn. `GameSummary` is the stronger case: it exists so a scoring rule physically
cannot mutate the game it is scoring, and so adding a scorer never adds a coupling to the game's
internals.

## Key decisions and trade-offs

I chose to derive the mask from the guessed set rather than maintain a display string. Deriving is
O(word length) per call, which is nothing, and it makes an inconsistent display impossible. I would
only cache if the mask were rendered in a hot loop, and then I would invalidate on guess rather than
patch in place.

I chose to count life-costing events separately from missed letters. They start out looking like the
same thing, and then a wrong whole-word guess arrives - it costs a life but is not a letter that
belongs on the "already tried" list - and a `set` of letters can no longer be the source of truth
for lives. Merging them forces sentinel values into the set, which I tried and removed; two fields
with clear names beat one clever field.

I chose to let a repeated guess return `Outcome.REPEAT` rather than raise. Repeating a letter is a
normal thing a player does, and it deserves feedback, not an exception - exceptions are for input
that is not a guess at all (empty, two characters, a digit) and for guessing after the game is
decided. Drawing that line explicitly is worth stating: exceptions for programmer or protocol
errors, return values for game outcomes.

I chose to pass `GameSummary` to scorers instead of the game. It costs one small class and it buys
two things: scoring rules cannot accidentally mutate a game, and a summary can be persisted and
re-scored later when the scoring rules change, which is exactly what happens the first time a
leaderboard is rebalanced.

I chose an injected clock over `time.time()` inline. Monotonic rather than wall-clock, because a
duration that goes negative when NTP steps the clock is a real bug in timed scoring, and injectable
because `SpeedScoring` is otherwise untestable without sleeping.

I chose to put difficulty on an enum carrying `(lives, min_length, max_length)` rather than build a
`Difficulty` class hierarchy. The three levels differ in data, not behaviour, and the moment they
differ in behaviour - a hard mode where the host may change the word, which is a genuinely different
algorithm - I would promote it to a strategy rather than bolt a flag on.

## Concurrency and failure modes

A `HangmanGame` is owned by one player and mutated from one place, so there is no contention and no
lock. The interesting concurrency question in this problem is not the game, it is the `Session`
and anything above it: a shared leaderboard accumulating scores from many sessions is contended, and
that counter needs a lock or an atomic update. Saying "the game is confined, the aggregate is
shared" is the right decomposition and the answer the question is fishing for.

The failure modes are mostly about the word source. `InMemoryWordList` raises
`NoWordAvailableError` when the difficulty band matches nothing, which is a configuration error that
would otherwise surface as an `IndexError` deep inside `random.choice`. `NoRepeatSource` gives up
after a bounded number of attempts rather than looping forever once the eligible pool is exhausted -
the same liveness trap as any retry loop, and the fix is the same: bound it and raise. A source
backed by a database adds a real failure mode the in-memory one does not have, latency and
unavailability, which argues for a fallback word list rather than for the game handling the
exception.

Within the game, the guard that matters is `_require_live`. Without it, a client that keeps sending
guesses after a loss would keep decrementing lives past zero, and `lives_left` would go negative and
break the gallows index. The demo asserts the guard on both `guess` and `reveal`, and `Session`
refuses to score a game that is not over, which is the same invariant one level up.

## Expectations by level

Target level: **SDE-1**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A wrong whole-word guess. It costs a life but is not a letter, so the moment it
> exists the set of missed letters stops being the source of truth for lives — and any design that
> computed `lives = allowance - len(missed)` is now wrong in a way that only shows up in the one
> feature nobody demos. The sibling trap is the win condition: it is over **distinct** letters, so
> comparing guess count to word length silently never wins on "elephant".
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Letters are guessed, every occurrence of a hit is revealed at once, a miss costs a life, and the
  game ends on a win or at zero lives.
- The guessed set is the state and the mask is derived from it — no display string patched in place —
  and outcomes are an enum rather than a bool or a magic return code.

### Senior — expected
- A repeated guess is free and returns a distinct outcome; malformed input raises. The line between
  "game outcome, return a value" and "protocol error, raise" is drawn deliberately and held.
- Life-costing events are counted separately from missed letters, so a wrong word guess costs a life
  without appearing on the tried list.
- Difficulty is data on an enum carrying two dials at once — lives and the eligible length band — not
  a class hierarchy over three constants.
- Scoring receives an immutable summary rather than the live game, so a scorer cannot mutate what it
  scores and a stored summary can be re-scored when the rules change.

### Staff — differentiators
- Puts the concurrency boundary in the right place unprompted: the game is confined to one player, the
  *aggregate* — a shared leaderboard — is the contended thing that needs an atomic update.
- Spots that a no-repeat word source is a retry loop and must be bounded, and that a database-backed
  source adds latency and unavailability that argue for a fallback list rather than for the game
  catching exceptions.
- Says that "evil Hangman" — the host swapping the word to avoid revealing — is a genuinely different
  algorithm over a candidate set, so it is a second implementation behind the interface rather than a
  flag on this one.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing the masked string and patching it. It duplicates state that the guessed set already implies
and it is the source of every "the display shows a letter that was never guessed" bug.

Charging a life for a repeated wrong guess. Players do it constantly and it feels broken; the fix is
to check membership before classifying the guess.

Revealing only the first occurrence of a letter. "Elephant" has two Es and they appear together.

Handing the live game to the scoring function. It works, and then someone writes a scorer that calls
`guess` to see what would happen, and the abstraction is gone.

Making difficulty a subclass hierarchy. Three constants and a length band do not need polymorphism.

Forgetting that winning is about *distinct* letters. A word with a repeated letter needs fewer
correct guesses than it has characters, and comparing guess count to word length gets it wrong.

Calling `input()` inside the game loop. The engine becomes untestable and the demo becomes
impossible; the loop belongs in the UI, and the engine should expose one `guess` call.

Treating "gave up" as just a loss. It is a loss the scorer wants to distinguish, which is why
`used_reveal` is on the summary.

## Follow-up questions

1. **How would you add a hint that reveals one letter?** It is a move like any other: pick an
   unguessed letter of the word, apply it as a hit, and record the hint count on the summary so
   scorers can charge for it. The design question is whether a hint costs a life or points, and that
   is a policy the scorer should own.
2. **How would you support multiplayer, taking turns on one word?** The game gains a player rotation
   and each `GuessResult` gains an attribution, so per-player statistics come out of the same event.
   The word must be hidden from clients, which means the game object lives on the server and clients
   see only masks.
3. **How would you implement "evil Hangman", where the host changes the word to avoid revealing?**
   Keep a candidate set rather than a word; on each guess, partition the candidates by the pattern
   the letter would produce and keep the largest partition. That is a genuinely different algorithm,
   so it is a second `HangmanGame` implementation behind a common interface rather than a flag.
4. **How do you rate difficulty better than by word length?** Score words by letter-frequency
   entropy - how much information an average guess reveals - so "rhythm" is hard and "banana" is not,
   despite similar lengths. That is a property of the word source, not of the game.
5. **How would you persist a game in progress?** The word, the guessed set, the penalty count and
   the start time are the whole state, and everything else is derived. That is a four-field row, and
   it is the practical payoff of not storing the mask.
6. **How would you build a leaderboard?** Persist `GameSummary` rows and compute rankings from them,
   which lets you re-score history when the rules change. The aggregate counter is the contended
   resource and needs a lock or an atomic increment; the games do not.
7. **How would you support phrases with spaces and punctuation?** Separate the alphabet of guessable
   characters from the display: non-letters are revealed from the start and excluded from the win
   condition. The validation on the constructor is currently what blocks this, deliberately.
8. **The word list is a million words in a database - what changes?** `WordSource` gains an
   implementation that queries by length band with a random offset, plus a cache. Nothing else moves,
   which is the test of whether the seam was in the right place.

## Complexity

Let n be the length of the word and d its distinct letters. `guess` is O(n) - a membership test plus
the position scan on a hit - and `masked` is O(n) per render. `state`, `hits` and `lives_left` are
O(d) or O(1) on small sets. A whole game is O(n * guesses), bounded by the 26 letters of the
alphabet plus the lives. `InMemoryWordList.pick` is O(W) in the size of the word list because it
filters on every call; a production version indexes words by length once and makes the pick O(1).
`NoRepeatSource.pick` is O(attempts) worst case. Space is O(d) for the guessed and missed sets, plus
O(W) for the word list.

## Run it

```bash
python3 problems/hangman/solution.py
```

The demo plays "elephant" letter by letter and shows both Es revealing together, proves a repeat is
free and rejects four kinds of malformed guess, wins the word and refuses a further guess, loses a
hard game and prints the gallows, plays a whole-word guess wrong then right, scores that one game
under two different strategies to get two different answers, walks the three difficulties confirming
word lengths fall in their bands with no repeats, and finishes by giving up on a game and recording
the negative score in a session.
