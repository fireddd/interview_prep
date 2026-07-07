"""
Phase 5, Problem 4: Snake & Ladder Game
Key Patterns: State, Command, Observer

Design a Snake & Ladder game that:
- Board with snakes and ladders
- Multiple players take turns
- Dice rolling determines movement
- Snakes move you down, ladders move you up
"""

# ============================================================================
# SOLUTION
# ============================================================================
import random
from dataclasses import dataclass, field
from typing import Protocol
from collections import defaultdict


@dataclass
class Player:
    name: str
    position: int = 0


class GameObserver(Protocol):
    def on_event(self, event: str, data: dict) -> None:
        ...


class GameLogger:
    def __init__(self):
        self.events = []

    def on_event(self, event, data):
        self.events.append((event, data))
        if event == "move":
            print(f"  {data['player']} rolled {data['dice']}: {data['from']} → {data['to']}")
        elif event == "snake":
            print(f"  🐍 Snake! {data['player']} slides from {data['from']} to {data['to']}")
        elif event == "ladder":
            print(f"  🪜 Ladder! {data['player']} climbs from {data['from']} to {data['to']}")
        elif event == "win":
            print(f"  🏆 {data['player']} wins!")


class Board:
    def __init__(self, size=100):
        self._size = size
        self._snakes = {}
        self._ladders = {}

    def add_snake(self, head, tail):
        self._snakes[head] = tail

    def add_ladder(self, bottom, top):
        self._ladders[bottom] = top

    def resolve_position(self, position):
        entity = None
        if position in self._snakes:
            entity = "snake"
            position = self._snakes[position]
        elif position in self._ladders:
            entity = "ladder"
            position = self._ladders[position]
        return position, entity

    @property
    def size(self):
        return self._size


class Dice:
    def __init__(self, sides=6):
        self._sides = sides

    def roll(self):
        return random.randint(1, self._sides)


class SnakeLadderGame:
    def __init__(self, board, players):
        self._board = board
        self._players = [Player(name) for name in players]
        self._current_idx = 0
        self._dice = Dice()
        self._observers = []
        self._winner = None

    def add_observer(self, observer):
        self._observers.append(observer)

    def _notify(self, event, data):
        for obs in self._observers:
            obs.on_event(event, data)

    @property
    def is_over(self):
        return self._winner is not None

    def play_turn(self):
        if self.is_over:
            return

        player = self._players[self._current_idx]
        roll = self._dice.roll()
        old_pos = player.position
        new_pos = old_pos + roll

        if new_pos > self._board.size:
            self._current_idx = (self._current_idx + 1) % len(self._players)
            return

        self._notify("move", {"player": player.name, "dice": roll, "from": old_pos, "to": new_pos})

        final_pos, entity = self._board.resolve_position(new_pos)
        if entity:
            self._notify(entity, {"player": player.name, "from": new_pos, "to": final_pos})

        player.position = final_pos

        if final_pos == self._board.size:
            self._winner = player
            self._notify("win", {"player": player.name})
            return

        self._current_idx = (self._current_idx + 1) % len(self._players)

    def play_full_game(self, max_turns=1000):
        turns = 0
        while not self.is_over and turns < max_turns:
            self.play_turn()
            turns += 1
        return self._winner


def _verify():
    """Self-verifying asserts of Snake & Ladder rules vs spec."""
    # Board resolution: snakes move down, ladders move up.
    board = Board(100)
    board.add_snake(99, 54)
    board.add_ladder(6, 25)
    assert board.resolve_position(99) == (54, "snake")
    assert board.resolve_position(6) == (25, "ladder")
    assert board.resolve_position(50) == (50, None)  # plain square

    # A full game produces a winner who lands exactly on the final square.
    random.seed(7)
    b2 = Board(100)
    b2.add_snake(99, 54)
    b2.add_snake(70, 55)
    b2.add_ladder(6, 25)
    b2.add_ladder(46, 90)
    logger = GameLogger()
    game = SnakeLadderGame(b2, ["Alice", "Bob"])
    game.add_observer(logger)
    winner = game.play_full_game()
    assert winner is not None
    assert game.is_over
    assert winner.position == 100, winner.position  # exact finish
    # A win event was emitted for the winner.
    assert ("win", {"player": winner.name}) in logger.events

    # Overshoot rule: a roll past the final square forfeits the move.
    b3 = Board(10)
    g3 = SnakeLadderGame(b3, ["Solo"])
    p = g3._players[0]
    p.position = 8
    g3._dice = type("D", (), {"roll": staticmethod(lambda: 5)})()  # would land on 13 > 10
    g3.play_turn()
    assert p.position == 8, p.position  # stayed put, no move
    assert not g3.is_over

    # Exact roll to the final square wins.
    g3._dice = type("D", (), {"roll": staticmethod(lambda: 2)})()
    g3.play_turn()
    assert p.position == 10
    assert g3.is_over and g3._winner is p


if __name__ == "__main__":
    print("=== Snake & Ladder Game ===\n")
    random.seed(42)

    board = Board(100)
    board.add_snake(99, 54)
    board.add_snake(70, 55)
    board.add_snake(52, 42)
    board.add_snake(25, 2)
    board.add_ladder(6, 25)
    board.add_ladder(11, 40)
    board.add_ladder(46, 90)
    board.add_ladder(60, 85)

    game = SnakeLadderGame(board, ["Alice", "Bob"])
    game.add_observer(GameLogger())

    winner = game.play_full_game()
    print(f"\nGame over! Winner: {winner.name if winner else 'No winner'}")

    _verify()
    print("[OK] exercise_day_38.py verification passed")
