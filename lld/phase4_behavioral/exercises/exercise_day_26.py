"""
Module 4.3: Command Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Command pattern encapsulate?
# A) Object creation
# B) A request as an object, with execute and optionally undo
# C) A notification
# D) A strategy

# Q2: In Python, what can replace Command objects for simple cases?
# A) Metaclasses
# B) Functions + closures or functools.partial
# C) Generators only
# D) Decorators only

# Q3: What is the key benefit of Command pattern?
# A) Faster execution
# B) Enables undo/redo, queuing, logging, and macro commands
# C) Reduces memory
# D) Simplifies code always

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Command encapsulates a request as an object
# Q2: B — Functions and closures can replace simple Command classes
# Q3: B — Undo/redo, queuing, and logging are key benefits


# ============================================================================
# EXERCISE 1: Text Editor with Undo/Redo
# ============================================================================
# Task: Build a text editor with:
#   - Commands: InsertText, DeleteText, ReplaceText
#   - Each command has execute() and undo()
#   - Editor has undo() and redo() support
#   - Command history stack

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class Command(ABC):
    @abstractmethod
    def execute(self):
        pass

    @abstractmethod
    def undo(self):
        pass


class TextEditor:
    def __init__(self):
        self._text = ""
        self._history = []
        self._redo_stack = []

    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, value):
        self._text = value

    def execute(self, command):
        command.execute()
        self._history.append(command)
        self._redo_stack.clear()

    def undo(self):
        if not self._history:
            print("Nothing to undo")
            return
        command = self._history.pop()
        command.undo()
        self._redo_stack.append(command)

    def redo(self):
        if not self._redo_stack:
            print("Nothing to redo")
            return
        command = self._redo_stack.pop()
        command.execute()
        self._history.append(command)


class InsertText(Command):
    def __init__(self, editor, position, text):
        self._editor = editor
        self._position = position
        self._text = text

    def execute(self):
        current = self._editor.text
        self._editor.text = current[:self._position] + self._text + current[self._position:]

    def undo(self):
        current = self._editor.text
        self._editor.text = current[:self._position] + current[self._position + len(self._text):]


class DeleteText(Command):
    def __init__(self, editor, position, length):
        self._editor = editor
        self._position = position
        self._length = length
        self._deleted = ""

    def execute(self):
        current = self._editor.text
        self._deleted = current[self._position:self._position + self._length]
        self._editor.text = current[:self._position] + current[self._position + self._length:]

    def undo(self):
        current = self._editor.text
        self._editor.text = current[:self._position] + self._deleted + current[self._position:]


class ReplaceText(Command):
    def __init__(self, editor, old_text, new_text):
        self._editor = editor
        self._old_text = old_text
        self._new_text = new_text

    def execute(self):
        self._editor.text = self._editor.text.replace(self._old_text, self._new_text, 1)

    def undo(self):
        self._editor.text = self._editor.text.replace(self._new_text, self._old_text, 1)


# ============================================================================
# EXERCISE 2: Macro Command (Composite Command)
# ============================================================================
# Task: Create a MacroCommand that executes multiple commands as one.
#   Undo reverses all in reverse order.

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class MacroCommand(Command):
    def __init__(self, commands):
        self._commands = list(commands)

    def execute(self):
        for cmd in self._commands:
            cmd.execute()

    def undo(self):
        for cmd in reversed(self._commands):
            cmd.undo()


def _verify():
    # Command execute mutates state; undo restores exactly; redo re-applies
    ed = TextEditor()
    ed.execute(InsertText(ed, 0, "Hello World"))
    assert ed.text == "Hello World"
    ed.execute(InsertText(ed, 5, ", Beautiful"))
    assert ed.text == "Hello, Beautiful World"
    ed.execute(DeleteText(ed, 5, 11))
    assert ed.text == "Hello World"
    ed.undo()  # undo delete -> restores deleted text
    assert ed.text == "Hello, Beautiful World"
    ed.undo()  # undo second insert
    assert ed.text == "Hello World"
    ed.redo()  # redo second insert
    assert ed.text == "Hello, Beautiful World"

    # A fresh execute after undo clears the redo stack
    ed.undo()
    assert ed.text == "Hello World"
    ed.execute(InsertText(ed, 0, "X"))
    assert ed.text == "XHello World"
    ed.redo()  # nothing to redo (stack cleared)
    assert ed.text == "XHello World"

    # ReplaceText round-trips via undo
    ed2 = TextEditor()
    ed2.execute(InsertText(ed2, 0, "Hello World"))
    ed2.execute(ReplaceText(ed2, "World", "Python"))
    assert ed2.text == "Hello Python"
    ed2.undo()
    assert ed2.text == "Hello World"

    # MacroCommand executes all in order, undo reverses all
    ed3 = TextEditor()
    macro = MacroCommand([
        InsertText(ed3, 0, "Hello"),
        InsertText(ed3, 5, " World"),
        InsertText(ed3, 11, "!"),
    ])
    ed3.execute(macro)
    assert ed3.text == "Hello World!"
    ed3.undo()
    assert ed3.text == ""


if __name__ == "__main__":
    print("=== Exercise 1: Text Editor ===")
    editor = TextEditor()

    editor.execute(InsertText(editor, 0, "Hello World"))
    print(f"After insert: '{editor.text}'")

    editor.execute(InsertText(editor, 5, ", Beautiful"))
    print(f"After insert: '{editor.text}'")

    editor.execute(DeleteText(editor, 5, 11))
    print(f"After delete: '{editor.text}'")

    editor.undo()
    print(f"After undo:   '{editor.text}'")

    editor.undo()
    print(f"After undo:   '{editor.text}'")

    editor.redo()
    print(f"After redo:   '{editor.text}'")

    print("\n=== Exercise 2: Macro Command ===")
    editor2 = TextEditor()
    macro = MacroCommand([
        InsertText(editor2, 0, "Hello"),
        InsertText(editor2, 5, " World"),
        InsertText(editor2, 11, "!"),
    ])
    editor2.execute(macro)
    print(f"After macro:  '{editor2.text}'")

    editor2.undo()
    print(f"After undo:   '{editor2.text}'")

    _verify()
    print("[OK] exercise_day_26.py verification passed")
