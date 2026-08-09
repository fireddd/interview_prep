# Text Editor

> Build the core of an editor: a buffer that survives edits in the middle of a large file, a
> cursor with selection, undo and redo through commands, and find/replace that undoes in one step.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/text-editor)

## Problem


Start with the question that decides everything else: what data structure holds the text? A single
Python string or a `char[]` is the obvious answer and it is quadratic - inserting one character in
the middle of a ten-megabyte file copies five megabytes, and a user types eighty characters a
minute. A list of lines is better and breaks down on a file with one very long line, which is
exactly what minified JavaScript and log files are. The two real answers are the gap buffer, which
keeps a movable hole at the cursor so sequential typing is O(1), and the piece table, which never
mutates the text at all and instead keeps an ordered list of spans into two append-only buffers.

I picked the piece table. The reason is not raw speed - a gap buffer is faster for the common case
of typing in one place - it is that the piece table's immutability makes everything downstream
easier. Undo becomes cheap because the bytes for a deleted region were never destroyed; the
original file can stay memory-mapped and never be copied; and a span can carry metadata, which is
how real editors attach syntax highlighting or authorship to a region. The cost is that reading the
document means walking the piece list, and that the list fragments as editing proceeds. Both are
real, both have known mitigations, and being able to say which trade you made and why is most of
the credit on this question.

Above the buffer, the second idea is that no code mutates the document directly. Every change is an
`EditCommand` that knows how to apply itself and how to reverse itself, and the editor pushes it
onto an undo stack. That is what makes undo total rather than best-effort, and it makes replace-all
tractable: a thousand replacements become one composite command, so the user presses Ctrl-Z once
and gets their document back, which is what they expect and almost never what a naive
implementation does.

## Requirements


### Functional

1. Load a document, read its text, and report its length in O(1).
2. Insert at any offset and delete any range, in time independent of document size.
3. Maintain a caret and a selection with an anchor and a head, so a selection can be extended in
   either direction.
4. Typing over a non-empty selection replaces it, and the delete-then-insert pair undoes as one
   action.
5. Undo and redo any sequence of edits, restoring the caret position as well as the text.
6. Pushing a new edit after an undo discards the redo branch.
7. Find the next occurrence of a needle from the caret, wrapping around the end of the document,
   and select the match.
8. Replace all occurrences as a single undoable action.
9. Match-case behaviour is a swappable strategy, not a flag threaded through the search code.
10. Out-of-range offsets raise a specific error rather than corrupting the buffer.

### Non-functional

Insertion and deletion must not be proportional to document size. The original text is never
copied or mutated, so opening a large file is cheap and stays cheap. Undo must be exact - the same
text and the same caret - because approximate undo is worse than no undo. Everything here is
single-threaded: an editor buffer with concurrent writers is a collaborative editing problem with
an entirely different answer, and conflating them is a mistake.

### Out of scope

Line and column mapping (a real editor keeps a line-start index alongside the piece list),
syntax highlighting, word wrap and rendering, files on disk and encodings, multiple cursors,
regular-expression search, collaborative editing and operational transforms, and the
seconds-based coalescing rule that decides how many keystrokes make up one undo step.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The governing promise: **every mutating call becomes exactly one undo entry.** Not "usually one" —
one, structurally, because there is no path from the API to the buffer that bypasses the history.

### `Editor(text='', search=None)`
- **Guarantees** the initial text is never copied or mutated afterwards, so opening a large
  document is cheap and stays cheap however much editing happens.
- **Caller must** treat this object as **single-threaded**. There are no locks and that is
  deliberate: two concurrent writers is a merge problem, not a locking problem, and a mutex here
  would produce a buffer that is thread-safe and still loses data.

### `type_text(text) -> None`
- **Guarantees** that typing over a non-empty selection replaces it, and that the replacement is
  **one undo step**. A single undo restores both the deleted text and the caret — the user does not
  press Ctrl-Z twice and does not get their selection back with the typed characters still sitting
  next to it.

### `backspace() -> None` / `delete_selection() -> None`
- **Guarantees** `backspace` with a non-empty selection deletes the *selection*, not one character.
  With an empty selection at offset 0 it is a no-op and pushes nothing onto the history.
- `delete_selection` on an empty selection is a no-op, and specifically does **not** clear the redo
  branch.

### `move_to(pos, extend=False) -> None` / `select(start, end) -> None`
Caret and selection only; nothing is recorded, so **cursor movement is not undoable**.
- **Guarantees** out-of-range positions are **clamped** to the document, not rejected. This is the
  opposite of the buffer's behaviour and the asymmetry is intentional: a caret past the end is a
  UI event to absorb, an edit past the end is a bug to surface.
- `extend=True` keeps the existing anchor, so a selection can be grown in either direction and
  `start`/`end` are derived rather than assumed ordered.

### `find_next(needle, from_pos=None) -> int`
Searches from the caret (or `from_pos`) and **wraps around the end of the document** once.
- **Guarantees** on a hit the match is selected and the offset returned; on a miss it returns `-1`
  and leaves caret and selection **untouched**.
- Case sensitivity is fixed at construction by the search strategy, not per call.

### `replace_all(needle, replacement) -> int`
Returns the number of replacements.
- **Guarantees one undo entry** for the whole operation, however many hits there were.
- **Guarantees termination** even when the replacement contains the needle: `replace_all("a", "aa")`
  replaces each pre-existing occurrence once and stops. Positions are resolved against the
  pre-edit text, so newly written text is never rescanned.
- **Guarantees** that zero hits is a true no-op: nothing is applied, and the redo branch survives.

### `undo() -> str | None` / `redo() -> str | None`
Return the label of the action reversed or reapplied, or `None` when the corresponding stack is
empty. Both are safe to call at any time.
- **Guarantees exactness**: undo restores the caret as well as the text, not only the text.
- **Guarantees** that any successful edit discards the redo branch. History is linear; there is no
  branching and no way to recover a discarded branch through this API.
- **Bounded, not total.** The undo stack is capped, and edits older than the cap are permanently
  unreachable. A long session cannot be undone to its beginning.

### `text -> str`
- **A snapshot**, rebuilt on each read, and O(n) rather than free. A string held across an edit is
  stale and will not raise to tell you so — do not compute an offset from one read and apply it
  after another.

### Errors
`PositionError` is raised for an edit whose range falls outside the document, and the buffer is
left untouched. It is the only exception this API raises.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
