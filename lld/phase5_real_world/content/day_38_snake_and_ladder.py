"""
=============================================================================
PROBLEM 4: Snake & Ladder Game — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Board with configurable size (default 100)
  - Configurable snakes and ladders
  - 2+ players take turns rolling a die
  - Snakes move player down, ladders move player up
  - First player to reach/exceed final square wins
  - No snake at the start of a ladder and vice versa

=============================================================================
KEY CLASSES
=============================================================================

  Game (Controller/Facade)
    ├── Board → cells, snakes, ladders
    ├── Player[] → name, position
    ├── Dice → roll()
    └── Rules → move validation

=============================================================================
KEY DESIGN DECISIONS — read this BEFORE the code
=============================================================================

1. WHY store snakes/ladders as flat dicts, not a 2D grid?
   The board is logically a 1..N number line (the zig-zag 10x10 layout is just
   how it's *drawn* — it doesn't change the math). A snake or ladder is nothing
   more than "if you land on X, you're teleported to Y." That's a map lookup.
   So `head → tail` and `bottom → top` dicts give O(1) "where does this square
   send me?" with no grid, no coordinates. `get_final_position` is one dict hit.

2. WHY the invariant "no snake head where a ladder sits" (and vice versa)?
   A single square can only teleport you to ONE place. If a square were both a
   snake head AND a ladder bottom, `get_final_position` would be ambiguous.
   `add_snake`/`add_ladder` reject the overlap at construction time so the lookup
   later is unconditional — push the validation to the edge, keep the hot path clean.

3. THE TWO SUBTLE RULES everyone gets wrong — the overshoot rule and the
   exact-win rule. They're linked:

     - OVERSHOOT: if your roll would take you PAST the final square
       (`new_pos > size`), you do NOT move at all — you stay put and forfeit
       the turn. You can't "bounce back."
     - EXACT WIN: because of overshoot, the only way `position` ever reaches
       `size` is by landing EXACTLY on it. In the code, the win check
       `position >= size` lives inside the `else` branch (the "did move" path),
       where `new_pos` is already guaranteed `<= size` — so in practice you win
       only by landing precisely on the last square. (Some rule variants let you
       bounce back off the end instead; this file implements the stay-put variant.)

   Miss either half and the game either never ends (players stuck one square
   short can never roll the exact number... which IS the real behavior here — a
   known way S&L games stall, hence the 1000-turn safety cap in `play_game`).

4. WHY rotate turns with `(idx + 1) % len(players)`?
   Modulo wraps the index back to 0 after the last player — the standard
   circular-turn idiom, works for any number of players with no branching.
"""

from dataclasses import dataclass, field
import random
from typing import Optional


@dataclass
class Snake:
    head: int
    tail: int

    def __post_init__(self):
        if self.head <= self.tail:
            raise ValueError(f"Snake head ({self.head}) must be above tail ({self.tail})")


@dataclass
class Ladder:
    bottom: int
    top: int

    def __post_init__(self):
        if self.bottom >= self.top:
            raise ValueError(f"Ladder bottom ({self.bottom}) must be below top ({self.top})")


class Dice:
    def __init__(self, faces: int = 6):
        self._faces = faces

    def roll(self) -> int:
        return random.randint(1, self._faces)


@dataclass
class Player:
    name: str
    position: int = 0


class Board:
    def __init__(self, size: int = 100):
        self.size = size
        self._snakes: dict[int, int] = {}   # head → tail
        self._ladders: dict[int, int] = {}  # bottom → top

    def add_snake(self, snake: Snake):
        if snake.head in self._ladders:
            raise ValueError(f"Position {snake.head} already has a ladder")
        self._snakes[snake.head] = snake.tail

    def add_ladder(self, ladder: Ladder):
        if ladder.bottom in self._snakes:
            raise ValueError(f"Position {ladder.bottom} already has a snake")
        self._ladders[ladder.bottom] = ladder.top

    def get_final_position(self, position: int) -> tuple[int, str]:
        """Returns (final_position, event_description)."""
        if position in self._snakes:
            return self._snakes[position], f"🐍 Snake! {position} → {self._snakes[position]}"
        elif position in self._ladders:
            return self._ladders[position], f"🪜 Ladder! {position} → {self._ladders[position]}"
        return position, ""


class SnakeLadderGame:
    def __init__(self, board: Board, players: list[Player], dice: Dice = None):
        self._board = board
        self._players = players
        self._dice = dice or Dice()
        self._current_player_idx = 0
        self._winner: Optional[Player] = None

    @property
    def is_over(self):
        return self._winner is not None

    @property
    def current_player(self):
        return self._players[self._current_player_idx]

    def play_turn(self) -> str:
        if self.is_over:
            return f"Game over! Winner: {self._winner.name}"

        player = self.current_player
        roll = self._dice.roll()
        new_pos = player.position + roll
        result = f"  {player.name} rolled {roll}"

        if new_pos > self._board.size:
            # OVERSHOOT RULE: rolling past the last square wastes the turn — no move.
            result += f" → stays at {player.position} (would exceed {self._board.size})"
        else:
            # new_pos is guaranteed <= size here, so a snake/ladder may still relocate us.
            final_pos, event = self._board.get_final_position(new_pos)
            player.position = final_pos
            result += f" → moved to {new_pos}"
            if event:
                result += f" {event}"

            # EXACT-WIN RULE: reachable only by landing on `size` (see design note #3).
            if player.position >= self._board.size:
                self._winner = player
                result += f" 🏆 {player.name} WINS!"

        self._current_player_idx = (self._current_player_idx + 1) % len(self._players)
        return result

    def play_game(self) -> Player:
        turn = 0
        while not self.is_over:
            turn += 1
            print(self.play_turn())
            if turn > 1000:
                print("  Game exceeded 1000 turns!")
                break
        return self._winner


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Strategy    → Dice (could have weighted/loaded dice)
  Facade      → SnakeLadderGame hides Board + Player + Dice interaction
  State       → player position and game state (playing/won)
  Template    → play_turn follows a fixed sequence

=============================================================================
EXTENSIONS
=============================================================================
  - Special squares (bonus turn, skip turn)
  - Multiple dice
  - Custom board generation
  - Network multiplayer
  - Undo last move
"""

if __name__ == "__main__":
    board = Board(100)

    for head, tail in [(99, 2), (70, 30), (52, 11), (25, 5)]:
        board.add_snake(Snake(head, tail))

    for bottom, top in [(3, 38), (20, 59), (44, 77), (63, 95)]:
        board.add_ladder(Ladder(bottom, top))

    players = [Player("Alice"), Player("Bob")]
    game = SnakeLadderGame(board, players)

    print("=== Snake & Ladder Game ===\n")
    winner = game.play_game()
    if winner:
        print(f"\n🎉 {winner.name} wins!")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: make the die pluggable (fair vs
#   loaded/weighted) without changing the game loop
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru -- State: model player/game state (playing, won)
#   https://refactoring.guru/design-patterns/state
# =============================================================================
