"""Extension 2 (Senior) — Hot-seat multiplayer on one shared word.

Several players take turns guessing at a single `HangmanGame`. The word, the mask and the lives
are shared; the credit and the blame are not. Every guess is attributed, so per-player statistics
fall out of the same events the game already produces.

The engine does not change. `HotSeatGame` owns the seat rotation and delegates every rule it does
not own to the game underneath, which never learns that more than one person is playing. What
makes this Senior rather than SDE-1 is that turn ownership is a second invariant layered on top of
the game's own, and the two must not be able to disagree:

* A guess from the wrong player must be rejected **before** the game is touched, or an out-of-turn
  guess costs the party a life it never agreed to spend.
* A guess the *game* rejects — malformed input, a letter after the game ended — must not pass the
  seat. The base contract says a refused guess changes nothing; that has to stay true of the
  rotation too, or a player loses their turn by typing a digit.
* `Outcome.REPEAT` is free by contract, so it cannot pass the seat on cost. But a rule where a
  repeat never passes the seat lets one player hold it forever while the others starve. The seat
  therefore carries a bounded stall budget — the same shape as `NoRepeatSource`'s bounded retry
  loop, and for the same reason.

Client contract delta. `guess`/`guess_word` gain a leading `player` argument and a new
`NotYourTurnError`; both still return the game's own `GuessResult`, wrapped in a `TurnResult` that
adds attribution and whether the seat moved. `HangmanGame`'s contract is untouched: it still
counts life-costing events separately from missed letters, and the party's shared life pool is
exactly `lives_left`. New guarantee: after any call that raises, the seat is where it was.

    python3 problems/hangman/extension_2_hot_seat.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    Difficulty,
    FakeClock,
    GameOverError,
    GameState,
    GuessResult,
    HangmanError,
    HangmanGame,
    InvalidGuessError,
    Outcome,
)


class NotYourTurnError(HangmanError):
    """A player guessed while somebody else held the seat."""


class NoPlayersLeftError(HangmanError):
    """Everyone has withdrawn; there is nobody to hold the seat."""


@dataclass(slots=True)
class PlayerStats:
    name: str
    hits: int = 0
    misses: int = 0
    repeats: int = 0
    active: bool = True


@dataclass(frozen=True, slots=True)
class TurnResult:
    """The game's own result, plus the two things only the table knows."""

    player: str
    result: GuessResult
    seat_passed: bool
    next_player: str | None


class HotSeatGame:
    """Seat rotation over one `HangmanGame`. Owns whose turn it is and nothing else."""

    def __init__(
        self,
        game: HangmanGame,
        players: Sequence[str],
        stall_budget: int = 2,
        keep_seat_on_hit: bool = False,
    ) -> None:
        if not players:
            raise HangmanError("a hot seat needs at least one player")
        if len(set(players)) != len(players):
            raise HangmanError("player names must be unique — they are the attribution key")
        if stall_budget < 1:
            raise HangmanError("a stall budget below one would pass the seat on a free guess")
        self._game = game
        self._seats = [PlayerStats(name) for name in players]
        self._turn = 0
        self._stalls = 0
        self.stall_budget = stall_budget
        self.keep_seat_on_hit = keep_seat_on_hit
        self.winner: str | None = None
        self.abandoned = False

    # -- views --------------------------------------------------------------

    @property
    def game(self) -> HangmanGame:
        return self._game

    @property
    def current_player(self) -> str | None:
        if self.abandoned or self._game.is_over or not self._active():
            return None
        return self._seats[self._turn].name

    def scoreboard(self) -> list[PlayerStats]:
        return sorted(self._seats, key=lambda s: (-s.hits, s.misses, s.name))

    def _active(self) -> list[PlayerStats]:
        return [s for s in self._seats if s.active]

    # -- moves --------------------------------------------------------------

    def guess(self, player: str, letter: str) -> TurnResult:
        seat = self._claim_seat(player)
        # If this raises, the game is unchanged by its own contract and the seat is unchanged
        # because nothing below this line has run. That pairing is the whole invariant.
        result = self._game.guess(letter)
        return self._settle(seat, result)

    def guess_word(self, player: str, attempt: str) -> TurnResult:
        seat = self._claim_seat(player)
        result = self._game.guess_word(attempt)
        return self._settle(seat, result)

    def withdraw(self, player: str) -> None:
        """Leaving mid-game. The seat must move on the way out, not on the next guess."""
        seat = self._seat_named(player)
        if not seat.active:
            return
        seat.active = False
        if not self._active():
            self.abandoned = True
            if not self._game.is_over:
                self._game.reveal()  # nobody is left to finish it: record it as a surrender
            return
        if self._seats[self._turn] is seat:
            self._stalls = 0
            self._advance()

    # -- internals ----------------------------------------------------------

    def _seat_named(self, player: str) -> PlayerStats:
        for seat in self._seats:
            if seat.name == player:
                return seat
        raise HangmanError(f"{player!r} is not at this table")

    def _claim_seat(self, player: str) -> PlayerStats:
        if self.abandoned or not self._active():
            raise NoPlayersLeftError("every player has withdrawn")
        if self._game.is_over:
            # The game's terminal state outranks the seat: once it is decided it is nobody's
            # turn, and reporting "not your turn" would send the caller looking for the wrong bug.
            raise GameOverError(f"game is already {self._game.state.value}")
        seat = self._seat_named(player)
        if not seat.active:
            raise NotYourTurnError(f"{player} has withdrawn")
        if self._seats[self._turn] is not seat:
            raise NotYourTurnError(
                f"it is {self._seats[self._turn].name}'s turn, not {player}'s"
            )
        return seat

    def _settle(self, seat: PlayerStats, result: GuessResult) -> TurnResult:
        if result.outcome is Outcome.REPEAT:
            seat.repeats += 1
            self._stalls += 1
            passed = self._stalls >= self.stall_budget
        else:
            self._stalls = 0
            if result.outcome is Outcome.HIT:
                seat.hits += 1
            else:
                seat.misses += 1
            passed = not (self.keep_seat_on_hit and result.outcome is Outcome.HIT)

        if result.state is GameState.WON:
            self.winner = seat.name
        if self._game.is_over:
            return TurnResult(seat.name, result, False, None)
        if passed:
            self._stalls = 0
            self._advance()
        return TurnResult(seat.name, result, passed, self.current_player)

    def _advance(self) -> None:
        for step in range(1, len(self._seats) + 1):
            candidate = (self._turn + step) % len(self._seats)
            if self._seats[candidate].active:
                self._turn = candidate
                return


def main() -> None:
    game = HangmanGame("elephant", Difficulty.MEDIUM, FakeClock())
    table = HotSeatGame(game, ["Ada", "Grace", "Alan"])
    print(f"party of {len(table.scoreboard())}, {game.lives_left} shared lives, "
          f"seat: {table.current_player}")
    assert table.current_player == "Ada"

    print("\n== an out-of-turn guess never reaches the game ==")
    before = (game.lives_left, game.masked, table.current_player)
    try:
        table.guess("Alan", "e")
    except NotYourTurnError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("Alan must not be able to spend the party's lives")
    assert (game.lives_left, game.masked, table.current_player) == before, "nothing may have moved"

    print("\n== a guess the game refuses does not cost the seat either ==")
    try:
        table.guess("Ada", "42")
    except InvalidGuessError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    assert table.current_player == "Ada", "a typo is not a turn"

    print("\n== play round-robin; credit and blame are attributed per guess ==")
    script = [("Ada", "e"), ("Grace", "z"), ("Alan", "l"), ("Ada", "q"), ("Grace", "p")]
    for player, letter in script:
        turn = table.guess(player, letter)
        print(f"  {turn.player:<6} {letter} -> {turn.result.outcome.value:<6} "
              f"{turn.result.masked}  lives={turn.result.lives_left}  next={turn.next_player}")
        assert turn.seat_passed and turn.player == player
    assert game.lives_left == 4 and game.misses == 2, (game.lives_left, game.misses)
    assert table.current_player == "Alan"

    print("\n== a repeat is free, so it cannot pass the seat — until the stall budget runs out ==")
    lives_before = game.lives_left
    first = table.guess("Alan", "e")
    print(f"  Alan repeats 'e' -> {first.result.outcome.value}, seat_passed={first.seat_passed}")
    assert first.result.outcome is Outcome.REPEAT and not first.seat_passed
    assert table.current_player == "Alan"
    second = table.guess("Alan", "z")
    print(f"  Alan repeats 'z' -> {second.result.outcome.value}, "
          f"seat_passed={second.seat_passed}, next={second.next_player}")
    assert second.result.outcome is Outcome.REPEAT and second.seat_passed
    assert second.next_player == "Ada" and table.current_player == "Ada"
    assert game.lives_left == lives_before, "two stalls, no lives spent"
    assert table._seats[2].repeats == 2

    print("\n== a player leaving moves the seat on the way out ==")
    table.guess("Ada", "h")
    assert table.current_player == "Grace"
    table.withdraw("Grace")
    print(f"  Grace withdraws mid-game; seat is now {table.current_player}")
    assert table.current_player == "Alan", "rotation must skip the withdrawn player"
    try:
        table.guess("Grace", "a")
    except NotYourTurnError as exc:
        print(f"  Grace tries anyway: {type(exc).__name__}: {exc}")

    print("\n== the last letter attributes the win, and the stats reconcile ==")
    assert table.guess("Alan", "a").next_player == "Ada", "the rotation skips Grace"
    assert table.guess("Ada", "n").next_player == "Alan"
    winning = table.guess("Alan", "t")
    assert winning.result.state is GameState.WON, winning.result.masked
    print(f"  {winning.player} lands the last letter: {winning.result.masked}")
    assert table.winner == "Alan" and table.current_player is None
    for stats in table.scoreboard():
        print(f"  {stats.name:<6} hits={stats.hits} misses={stats.misses} "
              f"repeats={stats.repeats} active={stats.active}")
    assert sum(s.hits for s in table.scoreboard()) == game.hits == 7
    assert sum(s.misses for s in table.scoreboard()) == game.misses == 2
    try:
        table.guess("Ada", "x")
    except GameOverError as exc:
        print(f"  guessing after the win: {type(exc).__name__}: {exc}")

    print("\n== the alternative policy: a hit keeps the seat ==")
    streak = HotSeatGame(HangmanGame("otter", Difficulty.EASY, FakeClock()),
                         ["Ada", "Grace"], keep_seat_on_hit=True)
    hit = streak.guess("Ada", "t")
    print(f"  Ada hits 't' -> seat_passed={hit.seat_passed}, still {streak.current_player}")
    assert not hit.seat_passed and streak.current_player == "Ada"
    miss = streak.guess("Ada", "z")
    assert miss.seat_passed and streak.current_player == "Grace"
    print("  Ada misses 'z' -> seat passes to Grace")

    print("\n== a wrong whole-word guess costs a life without joining the tried list ==")
    bold = HotSeatGame(HangmanGame("otter", Difficulty.EASY, FakeClock()), ["Ada", "Grace"])
    wrong = bold.guess_word("Ada", "utter")
    assert wrong.result.outcome is Outcome.MISS and bold.game.missed_letters == ""
    assert bold.game.lives_left == Difficulty.EASY.lives - 1
    right = bold.guess_word("Grace", "otter")
    print(f"  Ada guessed 'utter' (-1 life), Grace guessed 'otter' -> "
          f"winner={bold.winner}")
    assert right.result.state is GameState.WON and bold.winner == "Grace"

    print("\n== everybody leaving ends the game as a surrender, not a dangling table ==")
    empty = HotSeatGame(HangmanGame("keyboard", Difficulty.MEDIUM, FakeClock()), ["Ada", "Alan"])
    empty.guess("Ada", "k")
    empty.withdraw("Ada")
    empty.withdraw("Alan")
    summary = empty.game.summary()
    print(f"  state={empty.game.state.value} used_reveal={summary.used_reveal} "
          f"seat={empty.current_player}")
    assert empty.game.state is GameState.LOST and summary.used_reveal and empty.abandoned
    try:
        empty.guess("Ada", "e")
    except NoPlayersLeftError as exc:
        print(f"  {type(exc).__name__}: {exc}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
