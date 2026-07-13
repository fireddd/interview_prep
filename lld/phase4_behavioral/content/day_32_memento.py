"""
=============================================================================
MODULE 4.9: Memento Pattern
=============================================================================

INTENT: Without violating encapsulation, capture and externalize an
        object's internal state so the object can be restored to this
        state later.

ANALOGY: Save game feature — you save your progress, and if you die,
         you can reload from the save point.

WHEN TO USE:
  - Undo/redo functionality
  - Save/restore checkpoints (games, editors)
  - Transaction rollback
  - History/versioning of object state

=============================================================================
1. CLASSIC MEMENTO
=============================================================================

Components:
  Originator → the object whose state we want to save
  Memento    → snapshot of the originator's state
  Caretaker  → manages memento storage (doesn't peek inside)
"""

from dataclasses import dataclass, field
from copy import deepcopy
from datetime import datetime


@dataclass(frozen=True)
class EditorMemento:
    """Memento: immutable snapshot of editor state."""
    content: str
    cursor_position: int
    selection: tuple
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class TextEditor:
    """Originator: the object whose state is saved/restored."""
    def __init__(self):
        self._content = ""
        self._cursor = 0
        self._selection = (0, 0)

    def type_text(self, text: str):
        self._content = (self._content[:self._cursor] +
                        text +
                        self._content[self._cursor:])
        self._cursor += len(text)

    def delete(self, count: int = 1):
        start = max(0, self._cursor - count)
        self._content = self._content[:start] + self._content[self._cursor:]
        self._cursor = start

    def move_cursor(self, position: int):
        self._cursor = max(0, min(position, len(self._content)))

    def save(self) -> EditorMemento:
        """Create a memento (snapshot)."""
        return EditorMemento(
            content=self._content,
            cursor_position=self._cursor,
            selection=self._selection,
        )

    def restore(self, memento: EditorMemento):
        """Restore from a memento."""
        self._content = memento.content
        self._cursor = memento.cursor_position
        self._selection = memento.selection

    def __repr__(self):
        before = self._content[:self._cursor]
        after = self._content[self._cursor:]
        return f'"{before}|{after}"'


class EditorHistory:
    """Caretaker: manages mementos without knowing their internals."""
    def __init__(self, editor: TextEditor):
        self._editor = editor
        self._undo_stack: list[EditorMemento] = []
        self._redo_stack: list[EditorMemento] = []

    def save(self):
        self._undo_stack.append(self._editor.save())
        self._redo_stack.clear()

    def undo(self):
        if not self._undo_stack:
            return
        self._redo_stack.append(self._editor.save())
        memento = self._undo_stack.pop()
        self._editor.restore(memento)

    def redo(self):
        if not self._redo_stack:
            return
        self._undo_stack.append(self._editor.save())
        memento = self._redo_stack.pop()
        self._editor.restore(memento)


"""
=============================================================================
2. PYTHONIC MEMENTO — Using copy.deepcopy or dict
=============================================================================
"""


"""
-----------------------------------------------------------------------------
THE GOTCHA: WHY `deepcopy` AND NOT A PLAIN COPY OF `__dict__`
-----------------------------------------------------------------------------

WHY THIS MATTERS —
A snapshot is only trustworthy if it is FROZEN — decoupled from the live object
so later mutations can't reach back and rewrite history. A shallow copy does NOT
give you that when any field is a MUTABLE CONTAINER (list, dict, set, custom
object), and this is the single most common Memento bug.

THE ALIASING FAILURE, walked step by step. `self.__dict__` is
`{'player': ..., 'health': 100, 'inventory': [], ...}`. Consider each option:

  - `self.__dict__` (no copy): the snapshot IS the live dict. Useless — any
    change to the object changes the "saved" state too.

  - `self.__dict__.copy()` or `dict(self.__dict__)` (SHALLOW): you get a NEW
    dict, but its VALUES are the SAME objects. For `health` (an int, immutable)
    that's fine — reassigning `self.health = 10` rebinds the live dict's key and
    the snapshot's `100` is untouched. But `inventory` is a LIST, and both the
    live object and the snapshot hold the SAME list object. So:

        snap = self.__dict__.copy()     # snap['inventory'] IS self.inventory
        self.inventory.append("sword")  # mutates the ONE shared list
        # snap['inventory'] is now ['sword'] too — the "old" save is corrupted!

    You never touched the snapshot, yet it changed. `append` mutates in place,
    and the shallow copy only duplicated the POINTER, not the list. Every save
    would alias the same growing list — your entire history collapses to the
    current inventory.

  - `deepcopy(self.__dict__)`: recursively clones the dict AND the list AND
    anything mutable inside it, so the snapshot shares NO mutable object with
    the live state. Now `self.inventory.append(...)` touches a different list;
    the saved one stays as it was. This is the only correct choice whenever a
    field is mutable.

RESTORE NEEDS IT TOO — note `restore` also deepcopies: `self.__dict__.update(
deepcopy(state))`. Otherwise the RESTORED object would alias the saved list, and
mutating the game after loading would silently rewrite the save you loaded from,
breaking a second restore. Snapshot and restore must BOTH sever the aliasing.

RULE OF THUMB: immutable-only state (ints, strs, tuples of immutables) is safe
to shallow-copy; the moment a field can be mutated in place, snapshot it with
deepcopy — or make the memento immutable (the frozen dataclass in section 1 is
the other way to guarantee the snapshot can't be aliased into).
-----------------------------------------------------------------------------
"""


class GameState:
    """Simple memento using __dict__ copy."""
    def __init__(self, player_name):
        self.player = player_name
        self.health = 100
        self.level = 1
        self.inventory = []
        self.position = (0, 0)

    def save(self) -> dict:
        return deepcopy(self.__dict__)

    def restore(self, state: dict):
        self.__dict__.update(deepcopy(state))

    def __repr__(self):
        return (f"Game({self.player}: hp={self.health}, "
                f"lv={self.level}, pos={self.position}, "
                f"inv={self.inventory})")


"""
=============================================================================
3. VERSION HISTORY — Multiple Named Checkpoints
=============================================================================
"""


class VersionedDocument:
    def __init__(self, content=""):
        self._content = content
        self._versions: list[tuple[str, str, str]] = []  # (name, content, timestamp)

    @property
    def content(self):
        return self._content

    @content.setter
    def content(self, value):
        self._content = value

    def save_version(self, name: str):
        self._versions.append((
            name,
            self._content,
            datetime.now().isoformat(),
        ))

    def list_versions(self) -> list[str]:
        return [f"{name} ({ts})" for name, _, ts in self._versions]

    def restore_version(self, name: str):
        for vname, content, _ in reversed(self._versions):
            if vname == name:
                self._content = content
                return
        raise ValueError(f"Version not found: {name}")


"""
=============================================================================
4. MEMENTO vs COMMAND (for Undo)
=============================================================================

| Aspect      | Memento                      | Command                    |
|-------------|------------------------------|----------------------------|
| Stores      | Full state snapshot           | Operation + inverse        |
| Memory      | High (full state each time)   | Low (just the delta)       |
| Complexity  | Simple (save/restore)         | Complex (undo logic)       |
| Best for    | Small state, many changes     | Large state, simple ops    |

Memento: "Save everything, restore everything"
Command: "Remember what was done, reverse it"

TIP: For text editors with small docs → Memento.
     For graphic editors with large canvases → Command.


=============================================================================
5. WHEN TO USE
=============================================================================

USE when:
  ✅ Object state needs to be saved and restored
  ✅ Direct access to state would break encapsulation
  ✅ Simple undo (full state snapshots)
  ✅ Checkpoints and versioning

DON'T USE when:
  ❌ State is very large (memory expensive)
  ❌ Only one or two fields change (use Command instead)
  ❌ Frequent saves with large objects


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Memento captures object state for later restoration
2. Three roles: Originator (creates), Memento (stores), Caretaker (manages)
3. Memento should be opaque to the Caretaker (encapsulation)
4. Pythonic: deepcopy of __dict__, frozen dataclass, or dict snapshot
5. Trade-off vs Command: Memento = simple but memory-heavy
6. Common uses: text editors, games, transactions, version control
"""

if __name__ == "__main__":
    print("=== Text Editor with Undo/Redo ===")
    editor = TextEditor()
    history = EditorHistory(editor)

    history.save()
    editor.type_text("Hello")
    print(f"  {editor}")

    history.save()
    editor.type_text(" World")
    print(f"  {editor}")

    history.save()
    editor.type_text("!")
    print(f"  {editor}")

    history.undo()
    print(f"  Undo: {editor}")

    history.undo()
    print(f"  Undo: {editor}")

    history.redo()
    print(f"  Redo: {editor}")

    print("\n=== Game Save/Load ===")
    game = GameState("Hero")
    saves = []

    saves.append(game.save())
    game.health = 75
    game.level = 2
    game.inventory.append("sword")
    print(f"  After battle: {game}")

    saves.append(game.save())
    game.health = 10
    game.inventory.append("potion")
    game.position = (5, 3)
    print(f"  Near death: {game}")

    game.restore(saves[0])
    print(f"  Loaded save 1: {game}")

    game.restore(saves[1])
    print(f"  Loaded save 2: {game}")

    print("\n=== Versioned Document ===")
    doc = VersionedDocument("Draft v1")
    doc.save_version("v1")
    doc.content = "Revised content v2"
    doc.save_version("v2")
    doc.content = "Final content v3"
    doc.save_version("v3")
    print(f"  Current: {doc.content}")
    doc.restore_version("v1")
    print(f"  Restored v1: {doc.content}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Memento: capture and restore an object's state
#   without violating encapsulation
#   https://refactoring.guru/design-patterns/memento
# - SourceMaking -- Memento: originator, caretaker, and memento roles
#   https://sourcemaking.com/design_patterns/memento
# - GoF, "Design Patterns" -- Memento chapter (no stable URL)
# =============================================================================
