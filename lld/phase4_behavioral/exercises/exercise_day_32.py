"""
Module 4.9: Memento Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Memento pattern do?
# A) Adds behavior to objects
# B) Captures and restores an object's state without exposing internals
# C) Observes state changes
# D) Creates objects

# Q2: What are the three roles in Memento?
# A) Subject, Observer, Event
# B) Originator (creates memento), Memento (stores state), Caretaker (manages mementos)
# C) Factory, Product, Client
# D) State, Context, Handler

# Q3: Which Python tools help implement Memento?
# A) Only pickle
# B) copy.deepcopy, __dict__, dataclasses
# C) Only metaclasses
# D) Only generators

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Memento captures and restores state
# Q2: B — Originator, Memento, and Caretaker
# Q3: B — deepcopy and __dict__ are common Python tools for mementos


# ============================================================================
# EXERCISE 1: Game Save/Load System
# ============================================================================
# Task: Build a game save system:
#   - GameCharacter with name, health, position, inventory
#   - save() creates a memento (snapshot)
#   - restore(memento) restores the state
#   - SaveManager (Caretaker) manages multiple saves

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
import copy
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class GameMemento:
    name: str
    health: int
    position: tuple
    inventory: tuple
    timestamp: str


class GameCharacter:
    def __init__(self, name, health=100):
        self._name = name
        self._health = health
        self._position = (0, 0)
        self._inventory = []

    def move(self, x, y):
        self._position = (x, y)

    def take_damage(self, amount):
        self._health = max(0, self._health - amount)

    def add_item(self, item):
        self._inventory.append(item)

    def save(self):
        return GameMemento(
            name=self._name,
            health=self._health,
            position=self._position,
            inventory=tuple(self._inventory),
            timestamp=datetime.now().isoformat(),
        )

    def restore(self, memento):
        self._name = memento.name
        self._health = memento.health
        self._position = memento.position
        self._inventory = list(memento.inventory)

    def __repr__(self):
        return (f"Character(name='{self._name}', hp={self._health}, "
                f"pos={self._position}, inv={self._inventory})")


class SaveManager:
    def __init__(self):
        self._saves = {}

    def save(self, slot_name, character):
        self._saves[slot_name] = character.save()
        print(f"[Save] Saved to slot '{slot_name}'")

    def load(self, slot_name, character):
        memento = self._saves.get(slot_name)
        if not memento:
            raise ValueError(f"No save in slot '{slot_name}'")
        character.restore(memento)
        print(f"[Load] Loaded from slot '{slot_name}'")

    def list_saves(self):
        return {name: m.timestamp for name, m in self._saves.items()}


# ============================================================================
# EXERCISE 2: Editor with History (Undo via Memento)
# ============================================================================
# Task: Create an editor that uses Memento for full state undo:
#   - Stores complete snapshots, not just commands
#   - Supports multiple undos

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class EditorMemento:
    def __init__(self, content, cursor_pos, selection):
        self._content = content
        self._cursor_pos = cursor_pos
        self._selection = selection

    @property
    def content(self):
        return self._content

    @property
    def cursor_pos(self):
        return self._cursor_pos

    @property
    def selection(self):
        return self._selection


class TextEditorMemento:
    def __init__(self):
        self._content = ""
        self._cursor = 0
        self._selection = None
        self._history = []

    def type_text(self, text):
        self._save_state()
        self._content = self._content[:self._cursor] + text + self._content[self._cursor:]
        self._cursor += len(text)

    def delete(self, count=1):
        self._save_state()
        self._content = self._content[:self._cursor] + self._content[self._cursor + count:]

    def move_cursor(self, position):
        self._cursor = max(0, min(position, len(self._content)))

    def _save_state(self):
        self._history.append(EditorMemento(self._content, self._cursor, self._selection))

    def undo(self):
        if not self._history:
            print("Nothing to undo")
            return
        memento = self._history.pop()
        self._content = memento.content
        self._cursor = memento.cursor_pos
        self._selection = memento.selection

    @property
    def text(self):
        return self._content

    def __repr__(self):
        return f"Editor('{self._content}', cursor={self._cursor}, history={len(self._history)})"


def _verify():
    # Memento captures full state; caretaker manages named slots
    hero = GameCharacter("Hero", 100)
    hero.move(10, 20)
    hero.add_item("Sword")
    saves = SaveManager()
    saves.save("start", hero)

    hero.take_damage(40)
    hero.move(50, 60)
    hero.add_item("Shield")
    saves.save("mid", hero)

    hero.take_damage(100)          # health floored at 0
    assert "hp=0" in repr(hero)

    saves.load("mid", hero)        # restore intermediate snapshot
    assert "hp=60" in repr(hero)
    assert "pos=(50, 60)" in repr(hero)
    assert "'Shield'" in repr(hero)

    saves.load("start", hero)      # restore earliest snapshot
    assert "hp=100" in repr(hero)
    assert "pos=(10, 20)" in repr(hero)
    assert "'Shield'" not in repr(hero)   # save predates the Shield

    # restored inventory is a copy, independent of the memento
    hero.add_item("Bow")
    saves.load("start", hero)
    assert "'Bow'" not in repr(hero)

    # loading a missing slot raises
    try:
        saves.load("nope", hero)
        assert False, "expected ValueError for missing slot"
    except ValueError:
        pass

    # Editor: full-state undo restores prior snapshots in reverse
    editor = TextEditorMemento()
    editor.type_text("Hello")
    editor.type_text(" World")
    editor.type_text("!")
    assert editor.text == "Hello World!"
    editor.undo()
    assert editor.text == "Hello World"
    editor.undo()
    assert editor.text == "Hello"
    editor.undo()
    assert editor.text == ""


if __name__ == "__main__":
    print("=== Exercise 1: Game Save System ===")
    hero = GameCharacter("Hero", 100)
    saves = SaveManager()

    hero.move(10, 20)
    hero.add_item("Sword")
    saves.save("start", hero)
    print(f"  {hero}")

    hero.take_damage(40)
    hero.move(50, 60)
    hero.add_item("Shield")
    saves.save("mid_game", hero)
    print(f"  {hero}")

    hero.take_damage(60)
    print(f"  After boss: {hero}")

    saves.load("mid_game", hero)
    print(f"  After load: {hero}")

    saves.load("start", hero)
    print(f"  Back to start: {hero}")

    print(f"\n  Available saves: {saves.list_saves()}")

    print("\n=== Exercise 2: Editor with Memento Undo ===")
    editor = TextEditorMemento()
    editor.type_text("Hello")
    print(f"  {editor}")
    editor.type_text(" World")
    print(f"  {editor}")
    editor.type_text("!")
    print(f"  {editor}")

    editor.undo()
    print(f"  After undo: {editor}")
    editor.undo()
    print(f"  After undo: {editor}")
    editor.undo()
    print(f"  After undo: {editor}")

    _verify()
    print("[OK] exercise_day_32.py verification passed")
