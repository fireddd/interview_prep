"""Extension 1 (SDE-1) -- whole-word search and a case-transform command.

Adds two things, each dropping into a seam the core already published:

* ``WholeWordSearch`` is a ``SearchStrategy`` that *decorates another strategy*. It asks the
  delegate for candidate hits and rejects the ones whose neighbours are word characters, so
  "cat" no longer matches inside "concatenate". Because it is a strategy like any other, it
  works for ``find_next`` and for ``replace_all`` without either of them knowing it exists.
* ``TransformRange`` is an ``EditCommand`` that applies a pure ``str -> str`` function to a
  range. Upper-case, lower-case and title-case are three one-line callers. Internally it is a
  ``MacroCommand`` of the existing ``DeleteRange`` + ``InsertText``, so undo and redo are the
  core's, not new code.

Client-contract delta: none. ``Editor``, ``PieceTable``, ``UndoStack`` and the command protocol
are untouched; the new strategy is passed to the existing ``search`` slot and the new command is
pushed onto the existing history. A caller that never imports this module sees no change.
"""

from __future__ import annotations

from typing import Callable

from solution import (
    CaseInsensitiveSearch,
    DeleteRange,
    Document,
    EditCommand,
    Editor,
    InsertText,
    MacroCommand,
    PlainSearch,
    SearchStrategy,
)

# ---------------------------------------------------------------------------
# Whole-word search: a strategy that wraps a strategy
# ---------------------------------------------------------------------------


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class WholeWordSearch(SearchStrategy):
    """Filter another strategy's hits down to the ones standing alone.

    Decorating rather than subclassing is what lets "whole word" and "ignore case" be two
    independent toggles in the find bar instead of four hand-written strategy classes.
    """

    def __init__(self, delegate: SearchStrategy | None = None) -> None:
        self.delegate = delegate or PlainSearch()
        self.name = f"whole-word/{self.delegate.name}"

    def find(self, haystack: str, needle: str, start: int) -> int:
        if not needle:
            return -1
        pos = max(0, start)
        while (hit := self.delegate.find(haystack, needle, pos)) != -1:
            if self._standalone(haystack, hit, len(needle)):
                return hit
            pos = hit + 1
        return -1

    @staticmethod
    def _standalone(haystack: str, hit: int, length: int) -> bool:
        before_ok = hit == 0 or not _is_word_char(haystack[hit - 1])
        end = hit + length
        after_ok = end >= len(haystack) or not _is_word_char(haystack[end])
        return before_ok and after_ok


# ---------------------------------------------------------------------------
# Case transform: a command built out of the commands that already exist
# ---------------------------------------------------------------------------


class TransformRange(EditCommand):
    """Replace ``[pos, pos+length)`` with ``fn`` applied to it, as one undoable action."""

    def __init__(self, pos: int, length: int, fn: Callable[[str], str], label: str) -> None:
        self.pos = pos
        self.length = length
        self.fn = fn
        self.label = label
        self._macro: MacroCommand | None = None

    def execute(self, doc: Document) -> None:
        if self._macro is None:  # first run: decide the replacement, then never re-decide
            original = doc.buffer.substring(self.pos, self.length)
            self._macro = MacroCommand(
                self.label,
                [DeleteRange(self.pos, self.length), InsertText(self.pos, self.fn(original))],
            )
        self._macro.execute(doc)

    def undo(self, doc: Document) -> None:
        assert self._macro is not None, "undo before execute"
        self._macro.undo(doc)


def transform_selection(editor: Editor, fn: Callable[[str], str], label: str) -> bool:
    """Apply ``fn`` to the selection. Returns False (and edits nothing) if nothing is selected."""
    selection = editor.doc.selection
    if selection.empty:
        return False
    command = TransformRange(selection.start, selection.length, fn, label)
    editor.history.apply(editor.doc, command)
    return True


def upper_case_selection(editor: Editor) -> bool:
    return transform_selection(editor, str.upper, "upper case")


def lower_case_selection(editor: Editor) -> bool:
    return transform_selection(editor, str.lower, "lower case")


def title_case_selection(editor: Editor) -> bool:
    return transform_selection(editor, str.title, "title case")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    text = "the cat concatenates cat scat"
    plain = Editor(text)
    word = Editor(text, search=WholeWordSearch())

    print(f"document: {text!r}")
    plain_hits = list(PlainSearch().find_all(text, "cat"))
    word_hits = list(word.search.find_all(text, "cat"))
    print(f"  case-sensitive hits for 'cat' : {plain_hits}")
    print(f"  whole-word    hits for 'cat' : {word_hits}")
    assert plain_hits == [4, 11, 21, 26], plain_hits
    assert word_hits == [4, 21], word_hits

    print("\nfind_next uses the strategy, so it skips the embedded matches for free")
    assert plain.find_next("cat", from_pos=0) == 4
    assert plain.find_next("cat") == 11, "plain search walks into 'concatenates'"
    assert word.find_next("cat", from_pos=0) == 4
    assert word.find_next("cat") == 21, "whole-word skips it"
    assert word.doc.selected_text() == "cat"
    print(f"  from caret 7: plain -> 11, whole-word -> {word.find_next('cat', from_pos=7)}")

    print("\nand it wraps, exactly like the core strategy does")
    word.move_to(len(text))
    assert word.find_next("cat") == 4, "wrapped to the first standalone hit"

    print("\nreplace_all inherits the toggle without knowing about it")
    victim = Editor("cat concat cat", search=WholeWordSearch())
    count = victim.replace_all("cat", "dog")
    print(f"  {count} replacements -> {victim.text!r}")
    assert count == 2 and victim.text == "dog concat dog", victim.text
    assert victim.history.depths == (1, 0), victim.history.depths
    victim.undo()
    assert victim.text == "cat concat cat"

    print("\ncomposing with the ignore-case strategy needs no new class")
    loud = Editor("CAT concatenates", search=WholeWordSearch(CaseInsensitiveSearch()))
    assert loud.search.name == "whole-word/ignore-case", loud.search.name
    assert loud.find_next("cat", from_pos=0) == 0
    assert loud.search.find(loud.text, "cat", 1) == -1, "'concatenates' is not a whole word"
    assert loud.find_next("cat", from_pos=1) == 0, "nothing ahead, so find_next wraps to 'CAT'"
    print(f"  strategy {loud.search.name!r}: 'cat' matches 'CAT' at 0 and nothing else")

    print("\ncase transform is one undoable action")
    editor = Editor("the quick brown fox")
    editor.select(4, 9)
    assert editor.doc.selected_text() == "quick"
    depth_before = editor.history.depths[0]
    assert upper_case_selection(editor) is True
    print(f"  {editor.text!r}")
    assert editor.text == "the QUICK brown fox", editor.text
    assert editor.history.depths[0] == depth_before + 1, editor.history.depths
    assert editor.doc.caret == 9, editor.doc.caret

    label = editor.undo()
    print(f"  undo of {label!r} -> {editor.text!r}")
    assert label == "upper case", label
    assert editor.text == "the quick brown fox", editor.text
    assert editor.redo() == "upper case" and editor.text == "the QUICK brown fox"
    assert editor.undo() == "upper case" and editor.text == "the quick brown fox"

    print("\ntransforms are just functions: title case reuses the same command")
    editor.select(0, len(editor.text))
    assert title_case_selection(editor) is True
    assert editor.text == "The Quick Brown Fox", editor.text
    print(f"  {editor.text!r}")
    assert lower_case_selection(editor) is False, "selection collapsed after the edit"
    assert editor.text == "The Quick Brown Fox", "a no-op must not touch the buffer"
    assert editor.history.depths == (1, 0), editor.history.depths

    editor.select(0, 3)
    assert lower_case_selection(editor) is True
    assert editor.text == "the Quick Brown Fox", editor.text

    print("\nempty selections and empty documents stay quiet")
    blank = Editor("")
    assert upper_case_selection(blank) is False
    assert blank.text == "" and blank.history.depths == (0, 0)
    assert blank.find_next("cat") == -1

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
