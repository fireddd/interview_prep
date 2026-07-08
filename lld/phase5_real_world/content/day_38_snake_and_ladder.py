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
            result += f" → stays at {player.position} (would exceed {self._board.size})"
        else:
            final_pos, event = self._board.get_final_position(new_pos)
            player.position = final_pos
            result += f" → moved to {new_pos}"
            if event:
                result += f" {event}"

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
